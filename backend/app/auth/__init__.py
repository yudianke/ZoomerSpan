"""Optional accounts: email + password, httpOnly session cookie, anonymous-data merge. See service.py / deps.py."""
import logging

from .deps import Identity, get_current_learner, get_identity
from .router import router
from .service import AuthService

__all__ = ["AuthService", "Identity", "get_current_learner", "get_identity", "install", "router"]


def install(app):
    """Mount /api/auth/* and expose app.state.auth. Always installed: with AUTH_ENABLED=false only /me answers."""
    app.state.auth = AuthService(app.state.database, app.state.settings)
    app.include_router(router)
    logging.getLogger("app.auth").info("auth installed enabled=%s", app.state.settings.auth_enabled)
