"""Who may open a document? One rule for every route that takes a document, chapter or job id.

AUTH_ENABLED=false: everything is open (single-user / demo), as before accounts existed.
AUTH_ENABLED=true : a document is visible when it has no owner (samples, legacy uploads), when it belongs to the
caller's account, or when the caller is the anonymous learner (X-Learner-Id) that uploaded it. Anything else answers
404, the same as a missing document, so ids cannot be probed.
"""
import logging
import re
from uuid import UUID

from fastapi import Request
from sqlalchemy import select

from ..services.errors import ServiceError
from .deps import Identity, resolve

log = logging.getLogger("app.auth.access")


def enabled(request: Request) -> bool:
    return bool(getattr(request.app.state.settings, "auth_enabled", False))


def identity_of(request: Request) -> Identity:
    return resolve(request, request.headers.get("x-learner-id"), strict=False)


def visible(row, identity: Identity) -> bool:
    """row = (owner_id, learner_id) of a document."""
    owner, learner = row
    if owner is None and learner is None:
        return True
    if owner is not None:
        return identity.owner_id == owner
    return identity.anon_id is not None and identity.anon_id == learner


def document_id_of(value) -> str | None:
    try:
        return str(UUID(str(value)))
    except ValueError:
        return None


def require_document(request: Request, document_id) -> None:
    """Raise 404 unless the caller may see `document_id`. A missing document is left to the route (it 404s itself)."""
    if not enabled(request):
        return
    did = document_id_of(document_id)
    if did is None:
        return
    row = request.app.state.database.access_row(did)
    if row is not None and not visible(row, identity_of(request)):
        log.warning("access denied document=%s path=%s", did, request.url.path)
        raise ServiceError(404, "Document not found.")


def visible_document_ids(request: Request) -> set[str] | None:
    """None = no filtering (accounts off); else the ids the caller may see."""
    if not enabled(request):
        return None
    identity = identity_of(request)
    rows = request.app.state.database.documents((identity.owner_id, identity.anon_id))
    return {r["id"] for r in rows}


def guard(request: Request) -> None:
    """App-level dependency: covers every route with `document_id` in the path or query, and /api/figures/{id}."""
    if not enabled(request):
        return
    params = request.path_params
    candidate = params.get("document_id") or request.query_params.get("document_id")
    if candidate is None and "figure_id" in params:
        candidate = params["figure_id"][:36]
    if candidate:
        require_document(request, candidate)
