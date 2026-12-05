"""Merge environment, settings file and preset into one effective configuration."""
import logging
import os
from collections.abc import MutableMapping
from dataclasses import dataclass, field

from .catalog import (APP_MODE_ENV, FIELDS, IMAGE_ENDPOINT, INHERIT_EMBEDDING, INHERITED, LEGACY, PRESET_DEFAULTS, PRESET_ENV,
                      PRESETS, Field)

log = logging.getLogger("app.providers.resolve")

# env var -> value this module put in os.environ. Anything else in os.environ is "real" environment.
_applied: dict[str, str] = {}


@dataclass
class Value:
    value: str
    source: str  # env | file | inherited | preset | unset


@dataclass
class Resolved:
    preset: str
    preset_source: str
    app_mode: Value
    fields: dict[str, Value] = field(default_factory=dict)  # keyed by env name
    derived: dict[str, Value] = field(default_factory=dict)  # OPENAI_* for the image module

    def get(self, env: str) -> str:
        return self.fields[env].value


def mask_secret(value: str) -> dict:
    """Never the plaintext: only whether a key exists and, for long keys, its last 4 characters."""
    return {"configured": bool(value), "last4": value[-4:] if len(value) >= 12 else None}


def _external(environ, name: str) -> str | None:
    value = environ.get(name, "")
    if value == "" or _applied.get(name) == value:
        return None
    return value


def resolve(environ=None, file_data: dict | None = None) -> Resolved:
    environ = os.environ if environ is None else environ
    file_data = file_data or {}
    explicit_mode = _external(environ, APP_MODE_ENV)

    preset, preset_source = "demo", "default"
    if _external(environ, PRESET_ENV):
        preset, preset_source = _external(environ, PRESET_ENV), "env"
        if preset not in PRESETS:
            log.warning("%s=%r is not one of %s; using demo", PRESET_ENV, preset, PRESETS)
            preset = "demo"
    elif file_data.get("preset") in PRESETS:
        preset, preset_source = file_data["preset"], "file"
    elif explicit_mode == "live":
        preset, preset_source = "cloud", "env"  # legacy: APP_MODE=live meant OpenAI
    defaults = PRESET_DEFAULTS[preset]

    if explicit_mode in ("demo", "live"):
        app_mode = Value(explicit_mode, "env")
    else:
        app_mode = Value("demo" if preset == "demo" else "live", "preset")

    result = Resolved(preset, preset_source, app_mode)
    by_env: dict[str, Field] = {f.env: f for f in FIELDS}
    for env, spec in by_env.items():
        if (external := _external(environ, env)) is not None:
            result.fields[env] = Value(external, "env")
        elif preset != "local" and (legacy := LEGACY.get(env)) and (old := _external(environ, legacy)) is not None:
            result.fields[env] = Value(old, "env")  # older variable name, still honoured by the text agents
        elif spec.key in file_data.get(spec.provider, {}):
            result.fields[env] = Value(file_data[spec.provider][spec.key], "file")
        elif env in defaults:
            result.fields[env] = Value(defaults[env], "preset")
        else:
            result.fields[env] = Value("", "unset")
    # Embeddings reuse the LLM endpoint and key in the hosted presets unless set explicitly.
    if preset in INHERIT_EMBEDDING:
        for env, parent in INHERITED.items():
            if result.fields[env].source == "unset" and result.fields[parent].value:
                result.fields[env] = Value(result.fields[parent].value, "inherited")
    # The OpenAI image path reads OPENAI_API_KEY / OPENAI_BASE_URL: give it the LLM endpoint unless set for real.
    if preset != "demo" and result.get("IMAGE_PROVIDER") in ("", "openai"):
        for env, parent in IMAGE_ENDPOINT.items():
            if (external := _external(environ, env)) is not None:
                result.derived[env] = Value(external, "env")
            elif env == "OPENAI_BASE_URL" and _external(environ, "OPENAI_API_KEY") is not None:
                continue  # the user brought their own OpenAI key: keep the SDK's default endpoint
            elif result.fields[parent].value:
                result.derived[env] = Value(result.fields[parent].value, "inherited")
    return result


def apply_environment(file_data: dict | None = None, environ: MutableMapping | None = None) -> Resolved:
    """Push the effective values into os.environ so modules that read it at call time pick them up.

    Variables set by the real environment are never touched; previously applied ones are updated or removed.
    """
    target = os.environ if environ is None else environ
    resolved = resolve(target, file_data)
    wanted: dict[str, Value] = dict(resolved.fields)
    wanted[APP_MODE_ENV] = resolved.app_mode
    wanted.update(resolved.derived)
    for name in {*wanted, *IMAGE_ENDPOINT}:
        if target.get(name) == "":
            target.pop(name, None)  # empty means unset (docker compose passes unset variables as ""): let defaults apply
        item = wanted.get(name)
        if item is not None and item.source == "env":
            continue
        if item is not None and item.value:
            target[name] = item.value
            _applied[name] = item.value
        elif name in _applied:
            target.pop(name, None)
            _applied.pop(name, None)
    log.info("providers applied preset=%s(%s) app_mode=%s sources=%s", resolved.preset, resolved.preset_source,
             resolved.app_mode.value, {e: v.source for e, v in resolved.fields.items() if v.value})
    return resolved


def reset_applied() -> None:
    """Forget what was applied (tests)."""
    _applied.clear()
