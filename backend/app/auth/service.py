"""Accounts and cookie sessions. Synchronous; call from sync routes (they run in FastAPI's threadpool)."""
import hashlib
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ..db import Base
from ..services.errors import ServiceError
from . import merge
from .models import AuthSession, User
from .passwords import hash_password, verify_password
from .ratelimit import RateLimiter
from .types import RESERVED_PREFIX, AuthUser

log = logging.getLogger("app.auth")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
MAX_PASSWORD = 256
_TABLES = [User.__table__, AuthSession.__table__]


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _tag(email: str) -> str:  # log a stable fingerprint, never the address
    return hashlib.sha256(email.encode()).hexdigest()[:8]


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class AuthService:
    def __init__(self, database, settings, limiter: RateLimiter | None = None):
        self.db, self.settings = database, settings
        self.limiter = limiter or RateLimiter()
        Base.metadata.create_all(database.engine, tables=_TABLES)  # idempotent, safe next to Database.initialize

    # ---------------- rate limits ----------------
    def _check(self, key: str, limit: int):
        wait = self.limiter.retry_after(key, limit, self.settings.auth_rate_window_seconds)
        if wait:
            log.warning("auth_rate_limited key=%s retry_after=%ss", key.split(":", 1)[0], wait)
            raise ServiceError(429, f"Too many attempts. Try again in {wait} seconds.", headers={"Retry-After": str(wait)})

    # ---------------- validation ----------------
    def _credentials(self, email, password) -> tuple[str, str]:
        email = (email or "").strip().lower() if isinstance(email, str) else ""
        if len(email) > 254 or not EMAIL_RE.match(email):
            raise ServiceError(422, "Enter a valid email address.")
        if not isinstance(password, str) or not self.settings.auth_min_password_length <= len(password) <= MAX_PASSWORD:
            raise ServiceError(422, f"Password must be {self.settings.auth_min_password_length}-{MAX_PASSWORD} characters.")
        return email, password

    # ---------------- accounts ----------------
    def register(self, email, password, ip: str, anon_ids: list[str]) -> tuple[AuthUser, str, dict]:
        self._check(f"register:{ip}", self.settings.auth_register_max_per_window)
        email, password = self._credentials(email, password)
        self.limiter.hit(f"register:{ip}", self.settings.auth_rate_window_seconds)
        user_id = uuid4().hex
        row = User(id=user_id, email=email, password_hash=hash_password(password), learner_id=f"{RESERVED_PREFIX}{user_id}")
        try:
            with self.db.sessions.begin() as s:
                s.add(row)
        except IntegrityError:
            log.info("auth_register_duplicate email=%s", _tag(email))
            raise ServiceError(409, "An account with this email already exists. Log in instead.") from None
        user = AuthUser(row.id, row.email, row.learner_id, row.created_at)
        log.info("auth_register user=%s email=%s", user.id, _tag(email))
        return user, self._open_session(user), self._merge(user, anon_ids)

    def login(self, email, password, ip: str, anon_ids: list[str]) -> tuple[AuthUser, str, dict]:
        email, password = (email or "").strip().lower() if isinstance(email, str) else "", password
        pair, ip_key = f"login:{ip}:{email}", f"login-ip:{ip}"
        self._check(pair, self.settings.auth_login_max_attempts)
        self._check(ip_key, self.settings.auth_login_max_attempts * 6)
        with self.db.sessions() as s:
            row = s.scalars(select(User).where(User.email == email)).first()
            stored = row.password_hash if row else None
        ok = isinstance(password, str) and len(password) <= MAX_PASSWORD and verify_password(stored, password)
        if not ok:
            self.limiter.hit(pair, self.settings.auth_rate_window_seconds)
            self.limiter.hit(ip_key, self.settings.auth_rate_window_seconds)
            log.info("auth_login_failed email=%s known=%s", _tag(email), row is not None)
            raise ServiceError(401, "Incorrect email or password.")
        self.limiter.reset(pair)
        user = AuthUser(row.id, row.email, row.learner_id, row.created_at)
        log.info("auth_login user=%s email=%s", user.id, _tag(email))
        return user, self._open_session(user), self._merge(user, anon_ids)

    def _merge(self, user: AuthUser, anon_ids: list[str]) -> dict:
        total: dict = {}
        for anon in anon_ids:
            for key, value in merge.merge_anonymous(self.db, anon, user.id, user.learner_id).items():
                total[key] = total.get(key, 0) + value
        return total

    # ---------------- sessions ----------------
    def _open_session(self, user: AuthUser) -> str:
        token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        with self.db.sessions.begin() as s:
            s.execute(delete(AuthSession).where(AuthSession.user_id == user.id, AuthSession.expires_at < now))
            s.add(AuthSession(token_hash=_hash(token), user_id=user.id, created_at=now,
                              expires_at=now + timedelta(days=self.settings.auth_session_days)))
        return token

    def user_for_token(self, token: str | None) -> AuthUser | None:
        if not token or len(token) > 200:
            return None
        with self.db.sessions() as s:
            session = s.get(AuthSession, _hash(token))
            if session is None or _aware(session.expires_at) <= datetime.now(timezone.utc):
                return None
            row = s.get(User, session.user_id)
            return AuthUser(row.id, row.email, row.learner_id, row.created_at) if row else None

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with self.db.sessions.begin() as s:
            removed = s.execute(delete(AuthSession).where(AuthSession.token_hash == _hash(token))).rowcount
        log.info("auth_logout removed=%s", removed)
