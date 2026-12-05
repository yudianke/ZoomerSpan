"""Dependency-free pieces shared by deps.py (imported by progress.router) and the rest of the package."""
from dataclasses import dataclass
from datetime import datetime

RESERVED_PREFIX = "user-"  # progress learner ids of accounts; anonymous ids may not use it


@dataclass(frozen=True)
class AuthUser:
    id: str
    email: str
    learner_id: str
    created_at: datetime | None = None

    def public(self) -> dict:
        return {"id": self.id, "email": self.email, "created_at": self.created_at}
