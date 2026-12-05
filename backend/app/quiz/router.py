import json
import logging
import re
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from app.auth import access, get_current_learner
from app.services.errors import ServiceError
from . import bank as bank_mod
from . import service
from .grading import correct_answer_text, grade_objective
from .models import (GradeRequest, GradeResponse, InlineRequest, InlineResponse, NextRequest, NextResponse)
from .store import QuizStore

log = logging.getLogger(__name__)
REVIEW = re.compile(r"^r_([0-9a-f]{32})_(.+)$")


def create_router(database, settings):
    store = QuizStore(database)
    router = APIRouter(prefix="/api/quiz", tags=["quiz"])

    async def chapter_bank(chapter_id, http):
        chapter = await run_in_threadpool(database.chapter, str(chapter_id))
        await run_in_threadpool(access.require_document, http, chapter["document_id"])  # accounts on: owner/learner only
        chapter = {**chapter, "concepts": chapter["concepts"]}
        return chapter, await service.load_bank(store, settings, chapter)

    async def review_pool(ids, user_id, session_seen, http):
        pool = []
        for cid in ids:
            try:
                _, bank = await chapter_bank(cid, http)
            except ServiceError:
                continue
            seen_before = {a["question_id"] for a in await run_in_threadpool(store.attempts, user_id, str(cid))}
            cands = [q for q in bank if q["difficulty"] <= 2 and q["type"] != "short"]
            cands.sort(key=lambda q: (q["id"] in seen_before, q["difficulty"], q["id"]))
            for q in cands[:1]:
                pool.append({**q, "id": f"r_{UUID(str(cid)).hex}_{q['id']}", "_orig": q["id"]})
        return pool

    async def extend_for_retry(chapter, bank, everything, session_id, needed):
        """Retry must not re-serve earlier questions: add variants when too few unseen ones remain."""
        seen = {a["question_id"] for a in everything if a["session_id"] != session_id}
        unseen = [q for q in bank if q["id"] not in seen]
        if len(unseen) >= needed:
            return bank
        rnd = len({a["session_id"] for a in everything if a["session_id"] != session_id}) or 1
        have = {q["id"] for q in bank}
        extra = [v for v in bank_mod.make_variants(bank, chapter["concepts"], rnd) if v["id"] not in have]
        if extra:
            bank = bank + extra
            await run_in_threadpool(store.update_bank, chapter["id"], json.dumps(bank, ensure_ascii=False))
        fresh = len([q for q in bank if q["id"] not in seen])
        log.info("quiz retry chapter=%s round=%s unseen_before=%s variants_added=%s unseen_now=%s degraded_to_repeats=%s",
                 chapter["id"], rnd, len(unseen), len(extra), fresh, fresh < needed)
        return bank

    @router.post("/next", response_model=NextResponse)
    async def next_question(req: NextRequest, http: Request, learner: str = Depends(get_current_learner)):
        chapter, bank = await chapter_bank(req.chapter_id, http)
        session_id = req.session_id or service.new_session_id()
        threshold = req.pass_threshold if req.pass_threshold is not None else service.default_threshold()
        everything = await run_in_threadpool(store.attempts, learner, str(req.chapter_id))
        history = service.first_attempts([a for a in everything if a["session_id"] == session_id])
        earlier = {a["question_id"] for a in everything if a["session_id"] != session_id} if req.retry else set()
        if req.retry:
            bank = await extend_for_retry(chapter, bank, everything, session_id, req.max_questions)
        reviews = await review_pool([str(i) for i in req.review_chapter_ids], learner, set(), http)
        reviews = reviews[:2]
        total = min(req.max_questions, len(bank) + len(reviews))
        n_review_asked = sum(1 for h in history if h["question_id"].startswith("r_"))
        history_for_choice = [h for h in history if not h["question_id"].startswith("r_")]
        log.info("quiz next chapter=%s session=%s answered=%s retry=%s reviews=%s", req.chapter_id, session_id, len(history), req.retry, len(reviews))
        if len(history) >= total:
            attempts_n = len({a["session_id"] for a in everything} | {session_id})
            summary = service.summarize(bank + reviews, history, threshold, attempts_n)
            log.info("quiz done session=%s score=%s passed=%s attempts=%s", session_id, summary.score, summary.passed, attempts_n)
            return NextResponse(done=True, progress=service.progress(history, total, bank + reviews), summary=summary, session_id=session_id)
        question, variant_of = None, None
        if reviews and n_review_asked < len(reviews) and len(history) in (1, 3) and total >= 3:
            question = reviews[n_review_asked]
        if question is None:
            question, variant_of = service.choose(bank, history_for_choice, earlier)
        if question is None:
            attempts_n = len({a["session_id"] for a in everything} | {session_id})
            summary = service.summarize(bank + reviews, history, threshold, attempts_n)
            return NextResponse(done=True, progress=service.progress(history, len(history), bank + reviews), summary=summary, session_id=session_id)
        item = service.public_item(question, variant_of)
        log.info("quiz serve session=%s question=%s type=%s difficulty=%s variant_of=%s", session_id, question["id"], question["type"], question["difficulty"], variant_of)
        return NextResponse(done=False, item=item, progress=service.progress(history, total, bank + reviews), session_id=session_id)

    @router.post("/inline", response_model=InlineResponse)
    async def inline(req: InlineRequest, http: Request):
        """Embedded 1-2 question checks after a concept: easy single/true-false only, ungraded practice."""
        _, bank = await chapter_bank(req.chapter_id, http)
        pool = [q for q in bank if q["type"] in ("single", "truefalse") and q["difficulty"] == 1
                and (req.concept_id is None or q["concept_id"] == req.concept_id)]
        pool = pool or [q for q in bank if q["type"] in ("single", "truefalse") and q["difficulty"] <= 2
                        and (req.concept_id is None or q["concept_id"] == req.concept_id)]
        return InlineResponse(items=[service.public_item(q) for q in pool[:req.limit]])

    @router.post("/grade", response_model=GradeResponse)
    async def grade(req: GradeRequest, http: Request, learner: str = Depends(get_current_learner)):
        match = REVIEW.match(req.question_id)
        source_chapter = UUID(match.group(1)) if match else req.chapter_id
        chapter, bank = await chapter_bank(source_chapter, http)
        wanted = match.group(2) if match else req.question_id
        q = next((x for x in bank if x["id"] == wanted), None)
        if q is None:
            raise ServiceError(404, "Question not found for this chapter.")
        session_id = "practice" if req.practice else (req.session_id or service.new_session_id())
        grader, extra = "exact", ""
        if q["type"] == "short":
            if req.text is None or not req.text.strip():
                raise ServiceError(422, "A written answer is required.")
            score, grader, extra, ratio = await service.grade_short(q, req.text, settings)
            correct = score >= ratio
            if grader == "keyword":
                score = min(1.0, score / ratio) if ratio else score
        else:
            score, answered = grade_objective(q, req)
            if not answered:
                raise ServiceError(422, "An answer is required for this question type.")
            correct = score == 1.0
        # In-session combo: count of consecutive correct before this answer.
        history = [] if req.practice else service.first_attempts(
            [a for a in await run_in_threadpool(store.attempts, learner, str(req.chapter_id), session_id)])
        already = any(h["question_id"] == req.question_id for h in history)
        combo_before = service.replay(history)[2]
        earned = service.points_for(q, combo_before) if correct and not already and not req.practice else 0
        if not already:
            await run_in_threadpool(lambda: store.record_attempt(
                learner, q["concept_id"], correct, req.question_id, chapter_id=str(req.chapter_id),
                session_id=session_id, difficulty=q["difficulty"], score=score))
        prog = None
        if not req.practice:
            history = service.first_attempts(await run_in_threadpool(store.attempts, learner, str(req.chapter_id), session_id))
            prog = service.progress(history, max(len(history), 1), bank)
        source = service.reveal(q, chapter, score, correct)
        log.info("quiz grade session=%s question=%s type=%s correct=%s score=%.2f grader=%s practice=%s",
                 session_id, req.question_id, q["type"], correct, score, grader, req.practice)
        return GradeResponse(correct=correct, score=round(score, 3), grader=grader,
                             feedback=service.feedback_text(correct, q, extra), explanation=q["explanation"],
                             correct_answer=correct_answer_text(q), concept_id=q["concept_id"],
                             concept_name=q["concept_name"], source=source, progress=prog,
                             points_earned=earned, session_id=session_id)

    return router, store
