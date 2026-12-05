"""auth_* tables (registered on the shared Base; created idempotently)."""
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "auth_user"
    id: Mapped[str] = mapped_column(String, primary_key=True)  # also Document.owner_id
    email: Mapped[str] = mapped_column(String, unique=True, index=True)  # stored lower-case
    password_hash: Mapped[str] = mapped_column(String)
    learner_id: Mapped[str] = mapped_column(String, unique=True)  # the progress_* key: "user-<id>"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuthSession(Base):
    """Only the SHA-256 of the cookie token is stored, so a leaked database cannot be replayed."""
    __tablename__ = "auth_session"
    token_hash: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("auth_user.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
