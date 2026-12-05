"""Who is calling? `get_current_learner` is the one dependency every per-learner route uses.

AUTH_ENABLED=false : the learner is the X-Learner-Id header (or "anonymous"), exactly as before accounts existed.
AUTH_ENABLED=true  : a valid session cookie wins and the learner is the account's "user-<id>"; without a session the
                     header still works, so the product stays usable before login.
"""
import re
from dataclasses import dataclass

from fastapi import Header, Request

from ..services.errors import ServiceError
from .types import RESERVED_PREFIX, AuthUser

LEARNER_RE = re.compile(r"^[A-Za-z0-9_-]{6,80}$")


@dataclass(frozen=True)
class Identity:
    learner_id: str  # key into progress_* tables
    user: AuthUser | None = None
    anon_id: str | None = None  # the validated X-Learner-Id, if any (merged into the account at login)

    @property
    def owner_id(self) -> str | None:
        return self.user.id if self.user else None


def auth_service(request: Request):
    return getattr(request.app.state, "auth", None)


def resolve(request: Request, x_learner_id: str | None, strict: bool) -> Identity:
    anon = x_learner_id or None
    if anon and not LEARNER_RE.match(anon):
        if strict:
            raise ServiceError(422, "X-Learner-Id must be 6-80 characters of letters, digits, '_' or '-'.")
        anon = None
    auth = auth_service(request)
    if auth is None or not auth.settings.auth_enabled:
        return Identity(anon or "anonymous", None, anon)
    if anon and anon.startswith(RESERVED_PREFIX):  # account learner ids are never client-chosen
        if strict:
            raise ServiceError(422, f"X-Learner-Id must not start with '{RESERVED_PREFIX}'.")
        anon = None
    user = auth.user_for_token(request.cookies.get(auth.settings.auth_cookie_name))
    if user:
        return Identity(user.learner_id, user, anon)
    return Identity(anon or "anonymous", None, anon)


def get_identity(request: Request, x_learner_id: str | None = Header(None)) -> Identity:
    """Lenient: a malformed X-Learner-Id is ignored (library, upload and auth routes never rejected it)."""
    return resolve(request, x_learner_id, strict=False)


def get_current_learner(request: Request, x_learner_id: str | None = Header(None)) -> str:
    """Strict: the learner id for progress_* routes; a malformed header is a 422, as it always was."""
    return resolve(request, x_learner_id, strict=True).learner_id
