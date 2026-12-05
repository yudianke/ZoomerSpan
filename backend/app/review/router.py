import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from ..knowledge.api import get_kg
from ..auth.deps import get_current_learner
from ..progress.router import service as progress_service
from .service import QUEUE_LIMIT, ReviewService

log = logging.getLogger("app.review")
router = APIRouter(prefix="/api/review", tags=["review"])


class AnswerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grade: int | str  # 1-4 or again | hard | good | easy


def service(request: Request) -> ReviewService:
    state = request.app.state
    if getattr(state, "review", None) is None:
        state.review = ReviewService(state.database, progress_service(request))
    return state.review


async def prepare(request: Request, svc: ReviewService, learner_id: str, document_ids: list[str]) -> None:
    """Make sure the learner's cards exist: concepts from the knowledge layer, quiz banks built on demand."""
    for document_id in document_ids:
        if not svc.needs_sync(learner_id, document_id):
            continue
        known: list[dict] = []
        try:
            kg = get_kg(request)
            await kg.ensure_indexed(document_id)
            known = await run_in_threadpool(kg.list_concepts, document_id, None)
        except Exception as exc:  # knowledge is optional: chapter concepts still make concept cards
            log.warning("review knowledge unavailable document=%s error=%s", document_id, type(exc).__name__)
        await warm_quiz_banks(request, svc, learner_id, document_id)
        await run_in_threadpool(svc.sync, learner_id, document_id, known)


async def warm_quiz_banks(request: Request, svc: ReviewService, learner_id: str, document_id: str) -> None:
    """Quiz banks are built lazily by the quiz service; ask it to build the ones this learner has attempts on."""
    try:
        from ..quiz import service as quiz_service
        from ..quiz.store import QuizStore
        chapters = await run_in_threadpool(svc.chapters, document_id)
        attempted = {a["chapter_id"] for a in await run_in_threadpool(svc.quiz_attempts, learner_id, chapters)}
        store = QuizStore(request.app.state.database)
        for chapter in chapters:
            if chapter["id"] in attempted:
                full = await run_in_threadpool(request.app.state.database.chapter, chapter["id"])
                await quiz_service.load_bank(store, request.app.state.settings, full)
    except Exception as exc:
        log.warning("review quiz bank warmup skipped document=%s error=%s", document_id, type(exc).__name__)


@router.get("/queue")
async def get_queue(request: Request, document_id: str | None = None, limit: Annotated[int, Query(ge=0, le=200)] = QUEUE_LIMIT,
                    learner_id: str = Depends(get_current_learner), x_timezone: str | None = Header(None)):
    svc, who = service(request), learner_id
    await prepare(request, svc, who, [document_id] if document_id else await run_in_threadpool(svc.document_ids, who))
    return await run_in_threadpool(svc.queue, who, document_id, limit, x_timezone)


@router.post("/{card_id}/answer")
async def post_answer(card_id: str, body: AnswerBody, request: Request, learner_id: str = Depends(get_current_learner), x_timezone: str | None = Header(None)):
    return await run_in_threadpool(service(request).answer, learner_id, card_id, body.grade, x_timezone)


@router.get("/stats")
async def get_stats(request: Request, document_id: str | None = None, learner_id: str = Depends(get_current_learner), x_timezone: str | None = Header(None)):
    svc, who = service(request), learner_id
    await prepare(request, svc, who, [document_id] if document_id else await run_in_threadpool(svc.document_ids, who))
    return await run_in_threadpool(svc.stats, who, document_id, x_timezone)
