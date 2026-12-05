"""Knowledge graph + retrieval-augmented context. See service.py (logic) and api.py (HTTP)."""
from .api import router
from .service import Knowledge, aretrieve, retrieve, set_default
from .types import Chunk

__all__ = ["Chunk", "Knowledge", "aretrieve", "install", "retrieve", "router", "set_default"]


def install(app):
    """Mount the routes and make `retrieve()` usable. The only integration point with main.py."""
    import logging
    app.include_router(router)
    try:
        app.state.knowledge = Knowledge(app.state.database, app.state.settings)
        set_default(app.state.knowledge)
    except Exception as exc:  # never block startup; routes retry lazily
        logging.getLogger(__name__).warning("knowledge init deferred: %s", exc)
        app.state.knowledge = None
