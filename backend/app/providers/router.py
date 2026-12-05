"""GET/PUT /api/settings and POST /api/settings/test."""
import logging
import os
import re
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from . import probe, store
from .catalog import BY_KEY, FIELDS, PRESET_DEFAULTS, PRESET_INFO, PRESETS, PROVIDERS
from .guard import require_admin
from .resolve import Resolved, apply_environment, mask_secret, resolve

log = logging.getLogger("app.providers.router")
router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(require_admin)])
PROVIDER_LABELS = {"llm": "Text model (LLM)", "embedding": "Embeddings (search)", "image": "Image generation", "ocr": "Scanned pages (OCR)"}


class SettingsUpdate(BaseModel):
    """preset: choose a preset. llm/embedding/image: {field: value}; value null drops the override
    (back to the preset default), "" sets an explicit empty value. Omitted fields, and omitted keys, stay as they are."""
    model_config = ConfigDict(extra="forbid")
    preset: str | None = None
    llm: dict[str, str | None] | None = None
    embedding: dict[str, str | None] | None = None
    image: dict[str, str | None] | None = None
    ocr: dict[str, str | None] | None = None


class TestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    targets: list[str] | None = None


def _literal_ip_blocked(url: str) -> str:
    """Reject URLs whose host is an IP literal in a blocked range (names are checked when a test connects)."""
    host = urlsplit(url).hostname or ""
    try:
        return probe.blocked_reason(host)
    except ValueError:
        return ""


def build_view(resolved: Resolved, file_data: dict) -> dict:
    providers = {}
    for provider in PROVIDERS:
        fields = []
        for spec in (f for f in FIELDS if f.provider == provider):
            item = resolved.fields[spec.env]
            entry = {"key": spec.key, "env": spec.env, "label": spec.label, "hint": spec.hint, "secret": spec.secret,
                     "choices": list(spec.choices), "source": item.source, "locked": item.source == "env",
                     "saved": spec.key in file_data.get(provider, {})}
            default = PRESET_DEFAULTS[resolved.preset].get(spec.env, "")
            if spec.secret:
                entry.update(mask_secret(item.value))  # plaintext never leaves the server
            else:
                entry.update(value=item.value, preset_default=default)
            fields.append(entry)
        providers[provider] = {"label": PROVIDER_LABELS[provider], "fields": fields}
    return {
        "preset": resolved.preset, "preset_source": resolved.preset_source,
        "app_mode": resolved.app_mode.value, "app_mode_source": resolved.app_mode.source,
        "presets": [{"id": p, "description": PRESET_INFO[p],
                     "defaults": {e: v for e, v in PRESET_DEFAULTS[p].items() if e != "LLM_API_KEY"}} for p in PRESETS],
        "providers": providers,
        "access": "token" if os.environ.get("ADMIN_TOKEN") else "local",
    }


def _validate(update: SettingsUpdate) -> tuple[str | None, dict[str, dict[str, str | None]]]:
    if update.preset is not None and update.preset not in PRESETS:
        raise HTTPException(422, f"Unknown preset {update.preset!r}; expected one of {', '.join(PRESETS)}.")
    changes: dict[str, dict[str, str | None]] = {}
    for provider in PROVIDERS:
        section = getattr(update, provider)
        if not section:
            continue
        for key, value in section.items():
            spec = BY_KEY.get((provider, key))
            if spec is None:
                raise HTTPException(422, f"Unknown field {provider}.{key}.")
            if value is None:
                continue
            value = value.strip()
            section[key] = value
            if len(value) > 2000 or re.search(r"[\x00-\x1f\x7f]", value):
                raise HTTPException(422, f"{provider}.{key} contains invalid characters or is too long.")
            if value and spec.url and not re.fullmatch(r"https?://[^\s/]+(/\S*)?", value):
                raise HTTPException(422, f"{provider}.{key} must be an http(s) URL.")
            if value and spec.url and (reason := _literal_ip_blocked(value)):
                raise HTTPException(422, f"{provider}.{key}: this is {reason} and cannot be used.")
            if value and spec.number:
                try:
                    number = (int if spec.number == "int" else float)(value)
                except ValueError:
                    number = 0
                if number <= 0:
                    raise HTTPException(422, f"{provider}.{key} must be a positive {'integer' if spec.number == 'int' else 'number'}.")
            if value and spec.choices and value not in spec.choices:
                raise HTTPException(422, f"{provider}.{key} must be one of {', '.join(spec.choices)}.")
        changes[provider] = section
    return update.preset, changes


def refresh_ocr(settings) -> None:
    """Upload extraction reads settings.ocr_*: re-read them from the environment (same defaults as Settings.from_env)."""
    env = os.environ.get
    try:
        settings.ocr_provider = env("OCR_PROVIDER") or "off"
        settings.ocr_model = env("OCR_MODEL") or ""
        settings.ocr_max_pages = int(env("OCR_MAX_PAGES") or 0) or None  # unset = engine default
        settings.ocr_dpi = int(env("OCR_DPI") or 150)
        settings.ocr_timeout_seconds = float(env("OCR_TIMEOUT_SECONDS") or 90)
        settings.ocr_workers = int(env("OCR_WORKERS") or 3)
        settings.ocr_lang = env("OCR_LANG") or "eng"
        settings.ocr_min_text_quality = float(env("OCR_MIN_TEXT_QUALITY") or 0.9)
    except (ValueError, AttributeError) as exc:  # a bad real-environment value must not break saving
        log.warning("could not refresh OCR settings: %s", type(exc).__name__)


def refresh_dependents(app, resolved: Resolved) -> None:
    """Modules that cache a client at startup pick up the new environment."""
    app.state.settings.app_mode = resolved.app_mode.value
    refresh_ocr(app.state.settings)
    knowledge = getattr(app.state, "knowledge", None)
    if knowledge is not None:
        try:
            from ..knowledge.embeddings import get_embedder
            knowledge.embedder = get_embedder(app.state.settings)
        except Exception as exc:  # embedding config is optional; BM25 keeps working
            log.warning("could not refresh the knowledge embedder: %s", type(exc).__name__)


@router.get("")
async def get_settings():
    file_data = store.load()
    return build_view(resolve(file_data=file_data), file_data)


@router.put("")
async def put_settings(update: SettingsUpdate, request: Request):
    preset, changes = _validate(update)
    data = store.load()
    if preset:
        data["preset"] = preset
    for provider, section in changes.items():
        target = data.setdefault(provider, {})
        for key, value in section.items():
            if value is None:
                target.pop(key, None)
            else:
                target[key] = value
        if not target:
            data.pop(provider)
    store.save(data)
    resolved = apply_environment(data)
    refresh_dependents(request.app, resolved)
    log.info("settings updated preset=%s fields=%s", resolved.preset,
             {p: sorted(s) for p, s in changes.items()})  # field names only, never values
    return build_view(resolved, data)


@router.post("/test")
async def test_settings(body: TestRequest | None = None):
    targets = body.targets if body and body.targets else list(PROVIDERS)
    if bad := [t for t in targets if t not in PROVIDERS]:
        raise HTTPException(422, f"Unknown target {bad[0]!r}; expected one of {', '.join(PROVIDERS)}.")
    resolved = resolve(file_data=store.load())
    return {"preset": resolved.preset, "results": await probe.run(resolved, targets)}
