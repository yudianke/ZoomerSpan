"""HTTP surface for jobs: poll, SSE, cancel, retry, and a submit endpoint for chapter generation."""
import asyncio
import json
import logging
import os
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from typing import Annotated

from app.schemas import Slug
from app.services.errors import ServiceError
from . import store as S

log = logging.getLogger(__name__)
HEARTBEAT_SECONDS = 15
MAX_QUEUED_JOBS = int(os.getenv("JOBS_MAX_QUEUED", "20"))  # queued + running + retrying
router = APIRouter(prefix="/api/jobs", tags=["jobs"])


class GenerateJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: UUID
    genre: Slug = "fantasy"
    difficulty: Slug = "beginner"
    section_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$")] | None = None


def public_job(job: dict) -> dict:
    """Drop internal payload from the API view; the client already knows what it asked for."""
    return {k: v for k, v in job.items() if k != "payload"}


async def require(manager, job_id):
    job = await manager.get(job_id)
    if job is None:
        raise ServiceError(404, "Job not found.")
    return job


def sse(event_id, event, data):
    return f"id: {event_id}\nevent: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/generate")
async def submit_generate(body: GenerateJobRequest, request: Request):
    """Start chapter generation in the background. Returns at once with the job id."""
    manager = request.app.state.jobs
    await asyncio.to_thread(request.app.state.database.document, str(body.document_id))  # 404 early
    active = await asyncio.to_thread(manager.store.count_active)
    if active >= MAX_QUEUED_JOBS:  # a full queue means paid generation is already backed up
        log.warning("jobs submit rejected: queue full active=%s cap=%s", active, MAX_QUEUED_JOBS)
        raise ServiceError(429, "The generation queue is full. Please try again in a minute.")
    key = f"generate_chapter:{body.document_id}:{body.section_id}:{body.genre}:{body.difficulty}"
    job_id, created = await manager.enqueue_ex("generate_chapter", {
        "document_id": str(body.document_id), "section_id": body.section_id, "genre": body.genre,
        "difficulty": body.difficulty}, key)
    job = await manager.get(job_id)
    return {"job_id": job_id, "status": job["status"], "deduped": not created}


@router.get("")
async def list_jobs(request: Request, status: str | None = None, kind: str | None = None,
                    limit: int = Query(50, ge=1, le=200)):
    return {"jobs": [public_job(j) for j in await request.app.state.jobs.list(status, kind, limit)]}


@router.get("/{job_id}")
async def get_job(job_id: str, request: Request):
    return public_job(await require(request.app.state.jobs, job_id))


@router.post("/{job_id}/cancel")
async def cancel_job(job_id: str, request: Request):
    manager = request.app.state.jobs
    await require(manager, job_id)
    return public_job(await manager.cancel(job_id))


@router.post("/{job_id}/retry")
async def retry_job(job_id: str, request: Request):
    manager = request.app.state.jobs
    job = await require(manager, job_id)
    if job["status"] not in (S.FAILED, S.CANCELLED, S.INTERRUPTED):
        raise ServiceError(409, f"Only failed, cancelled or interrupted jobs can be retried (status is {job['status']}).")
    return public_job(await manager.retry(job_id))


@router.get("/{job_id}/events")
async def job_events(job_id: str, request: Request, after: int = Query(0, ge=0)):
    """Server-sent events. Replays history after `after` / Last-Event-ID, then streams until the job ends.

    The final event is `end`; clients should close the EventSource on it to avoid reconnecting.
    """
    manager = request.app.state.jobs
    await require(manager, job_id)
    try:
        last = max(after, int(request.headers.get("last-event-id", 0)))
    except ValueError:
        last = after

    async def stream():
        cursor = last
        wake = manager.subscribe()
        try:
            log.info("jobs sse open id=%s after=%s", job_id, cursor)
            while True:
                wake.clear()
                job = await manager.get(job_id)  # read status first: a terminal job's last event is already stored
                events = await manager.events_after(job_id, cursor)
                for event in events:
                    cursor = event["id"]
                    yield sse(cursor, event["type"], {"job_id": job_id, **event["data"], "at": event["at"]})
                if events:
                    continue  # re-check: the terminal event may have just been delivered
                if job is None or job["status"] in S.TERMINAL:
                    yield sse(cursor, "end", {"job_id": job_id, "status": job["status"] if job else "missing"})
                    return
                if await request.is_disconnected():
                    return
                try:
                    await asyncio.wait_for(wake.wait(), HEARTBEAT_SECONDS)
                except TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            manager.unsubscribe(wake)
            log.info("jobs sse close id=%s", job_id)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
