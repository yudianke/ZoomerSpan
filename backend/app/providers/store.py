"""data/settings.json: user overrides saved by the settings page. Never committed; written 0600."""
import json
import logging
import os
import tempfile
from pathlib import Path

from ..config import BACKEND_ROOT, absolute_path
from .catalog import BY_KEY, PRESETS, PROVIDERS

log = logging.getLogger("app.providers.store")


def settings_path() -> Path:
    return absolute_path(os.environ.get("SETTINGS_FILE") or BACKEND_ROOT / "data" / "settings.json")


def load(path: Path | None = None) -> dict:
    """Return {"preset": str|None, "llm": {key: str}, ...}. A corrupt or missing file yields {}."""
    path = path or settings_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.warning("settings file unreadable (%s): %s; ignoring it", path, type(exc).__name__)
        return {}
    if not isinstance(raw, dict):
        return {}
    clean: dict = {}
    if raw.get("preset") in PRESETS:
        clean["preset"] = raw["preset"]
    for provider in PROVIDERS:
        section = raw.get(provider)
        if isinstance(section, dict):
            values = {k: v for k, v in section.items() if (provider, k) in BY_KEY and isinstance(v, str)}
            if values:
                clean[provider] = values
    return clean


def save(data: dict, path: Path | None = None) -> None:
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".settings-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            json.dump(data, handle, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    log.info("settings saved path=%s preset=%s sections=%s", path, data.get("preset"), [p for p in PROVIDERS if p in data])
