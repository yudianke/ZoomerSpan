"""HTTP surface of the knowledge layer: search, concept wiki pages, concept graph, manual indexing."""
import logging
from typing import Literal

import html

from fastapi import APIRouter, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from ..auth.access import visible_document_ids
from ..services.errors import ServiceError
from .service import Knowledge, set_default

log = logging.getLogger("app.knowledge.api")
router = APIRouter(tags=["knowledge"])


def marked_html(snippet, ranges):
    """HTML-escape the snippet and wrap highlight ranges in <mark>."""
    out, pos = [], 0
    for start, end in sorted(ranges):
        if start < pos:
            continue
        out += [html.escape(snippet[pos:start]), "<mark>", html.escape(snippet[start:end]), "</mark>"]
        pos = end
    out.append(html.escape(snippet[pos:]))
    return "".join(out)


def get_kg(request: Request) -> Knowledge:
    app = request.app
    if getattr(app.state, "knowledge", None) is None:
        app.state.knowledge = Knowledge(app.state.database, app.state.settings)
    set_default(app.state.knowledge)
    return app.state.knowledge


async def _document_exists(kg, document_id):
    await run_in_threadpool(kg.database.document, document_id)  # raises 404 ServiceError


@router.get("/api/search")
async def search(request: Request, response: Response, q: str = Query(..., min_length=1, max_length=300), document_id: str | None = None,
                 type: Literal["chunk", "concept"] = "chunk", k: int = Query(10, ge=1, le=50)):
    kg = get_kg(request)
    if document_id:
        await _document_exists(kg, document_id)
    await kg.ensure_indexed(document_id)
    results = await run_in_threadpool(kg.search, q, document_id, type, k)
    allowed = visible_document_ids(request) if not document_id else None  # accounts on: only documents the caller may see
    if allowed is not None:
        results = [r for r in results if r.get("document_id") in allowed]
    response.headers["X-Search-Mode"] = "hybrid" if kg.embedder else "keyword"
    for item in results:
        item["title"] = item["name"] if item["type"] == "concept" else f"Page {item['page']}"
        item["snippet_html"] = marked_html(item["snippet"], item["highlights"])
    return results


@router.get("/api/concepts")
async def concepts(request: Request, document_id: str | None = None, section_id: str | None = None):
    kg = get_kg(request)
    if document_id:
        await _document_exists(kg, document_id)
    await kg.ensure_indexed(document_id)
    items = await run_in_threadpool(kg.list_concepts, document_id, section_id)
    allowed = visible_document_ids(request) if not document_id else None
    if allowed is not None:
        items = [i for i in items if i.get("document_id") in allowed]
    return items


@router.get("/api/concepts/{concept_id}")
async def concept(request: Request, concept_id: str):
    kg = get_kg(request)
    found = await run_in_threadpool(kg.concept, concept_id)
    if found is None:
        raise ServiceError(404, "Concept not found.")
    allowed = visible_document_ids(request)
    if allowed is not None:  # a concept is shared across documents: show only the appearances the caller may see
        found["appearances"] = [a for a in found.get("appearances", []) if a.get("document_id") in allowed]
        if found.get("document_id") not in (None, *allowed) and not found["appearances"]:
            raise ServiceError(404, "Concept not found.")
    return found


@router.get("/api/documents/{document_id}/graph")
async def graph(request: Request, document_id: str):
    kg = get_kg(request)
    await _document_exists(kg, document_id)
    await kg.ensure_indexed(document_id)
    return await run_in_threadpool(kg.graph, document_id)


@router.post("/api/knowledge/index/{document_id}")
async def reindex(request: Request, document_id: str, force: bool = False):
    """Hook for the extraction step: call after a document's text is ready."""
    kg = get_kg(request)
    await _document_exists(kg, document_id)
    return await kg.index_document(document_id, force=force)
