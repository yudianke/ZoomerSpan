"""Unified provider configuration: presets, settings file, environment, settings API.

Entry points: `apply_environment()` (called by Settings.from_env) and `install(app)` (called by main.py).
"""
from .resolve import apply_environment, resolve
from .router import router


def install(app):
    app.include_router(router)


__all__ = ["apply_environment", "install", "resolve", "router"]
