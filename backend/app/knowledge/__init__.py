"""Knowledge graph + retrieval-augmented context. See service.py (logic) and api.py (HTTP)."""
from .api import router
from .service import Knowledge, aretrieve, retrieve, set_default
from .types import Chunk

__all__ = ["Chunk", "Knowledge", "aretrieve", "install", "retrieve", "router", "set_default"]


def install(app):
    """Mount the routes and make `retrieve()` usable. The only integration point with main.py."""
    import logging
    app.include_router(router)
    _install_autoindex(app)
    try:
        app.state.knowledge = Knowledge(app.state.database, app.state.settings)
        set_default(app.state.knowledge)
    except Exception as exc:  # never block startup; routes retry lazily
        logging.getLogger(__name__).warning("knowledge init deferred: %s", exc)
        app.state.knowledge = None


_tasks = set()


def _install_autoindex(app):
    """After any successful POST to /api/upload or /api/documents*, index new/changed documents in the
    background (incremental: unchanged documents are skipped by content hash). Keeps working whatever
    the extraction code does inside those endpoints."""
    import asyncio
    import logging

    log = logging.getLogger("app.knowledge.autoindex")

    @app.middleware("http")
    async def autoindex(request, call_next):
        response = await call_next(request)
        path = request.url.path
        if (request.method == "POST" and response.status_code < 300
                and (path == "/api/upload" or path.startswith("/api/documents"))
                and getattr(request.app.state, "knowledge", None) is not None):
            task = asyncio.create_task(request.app.state.knowledge.ensure_indexed())
            _tasks.add(task)
            task.add_done_callback(_tasks.discard)
            log.info("autoindex scheduled after %s %s", request.method, path)
        return response
