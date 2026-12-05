"""Fold the data of an anonymous X-Learner-Id into an account. Idempotent: moved rows no longer exist under the
anonymous id, so a second run (or a second device with the same id) changes nothing."""
import logging

from sqlalchemy import func, inspect, select, update

from ..db import Document
from ..progress import rules
from .types import RESERVED_PREFIX
from ..progress.models import (BadgeAward, ConceptState, DocState, Learner, ModuleState, SectionState, XpEvent)

log = logging.getLogger("app.auth")


def mergeable(anon_id: str | None) -> bool:
    return bool(anon_id) and anon_id != "anonymous" and not anon_id.startswith(RESERVED_PREFIX)


def _keys(model):
    return [c for c in model.__table__.primary_key.columns if c.name != "learner_id"]


def _move_or_merge(s, model, src: str, dst: str, combine) -> int:
    """Re-key every `src` row of a composite-key table; rows that collide with an existing `dst` row are combined."""
    moved = 0
    for row in s.scalars(select(model).where(model.learner_id == src)).all():
        pk = tuple(getattr(row, c.name) for c in _keys(model))
        target = s.scalars(select(model).where(model.learner_id == dst, *[c == v for c, v in zip(_keys(model), pk)])).first()
        if target is None:
            s.execute(update(model).where(model.learner_id == src, *[c == v for c, v in zip(_keys(model), pk)]).values(learner_id=dst))
        else:
            combine(target, row)
            s.delete(row)
        moved += 1
    s.flush()
    s.expire_all()
    return moved


def _earliest(a, b):
    return min((x for x in (a, b) if x is not None), default=None)


def _latest(a, b):
    return max((x for x in (a, b) if x is not None), default=None)


def _combine_doc(dst: DocState, src: DocState):
    if src.mode_chosen and not dst.mode_chosen:
        dst.mode, dst.mode_chosen = src.mode, True
    if _later(src.updated_at, dst.updated_at):
        dst.last_section_id = src.last_section_id or dst.last_section_id
    dst.started_at = _earliest(dst.started_at, src.started_at)
    dst.updated_at = _latest(dst.updated_at, src.updated_at)


def _later(a, b) -> bool:
    return a is not None and (b is None or a.replace(tzinfo=None) > b.replace(tzinfo=None))


def _combine_section(dst: SectionState, src: SectionState):
    dst.read_pct = max(dst.read_pct or 0, src.read_pct or 0)
    dst.quiz_passed = bool(dst.quiz_passed or src.quiz_passed)
    scores = [x for x in (dst.best_score, src.best_score) if x is not None]
    dst.best_score = max(scores) if scores else None
    dst.attempts = (dst.attempts or 0) + (src.attempts or 0)
    dst.practice_attempts = (dst.practice_attempts or 0) + (src.practice_attempts or 0)
    dst.has_quiz = bool(dst.has_quiz or src.has_quiz)
    dst.completed = bool(dst.completed or src.completed)
    dst.read_awarded = bool(dst.read_awarded or src.read_awarded)
    dst.quiz_awarded = bool(dst.quiz_awarded or src.quiz_awarded)
    dst.perfect_awarded = bool(dst.perfect_awarded or src.perfect_awarded)
    dst.xp_earned = (dst.xp_earned or 0) + (src.xp_earned or 0)
    dst.time_spent_sec = (dst.time_spent_sec or 0) + (src.time_spent_sec or 0)
    dst.started_at = _earliest(dst.started_at, src.started_at)
    dst.completed_at = _earliest(dst.completed_at, src.completed_at)
    dst.concepts = list(dict.fromkeys([*(dst.concepts or []), *(src.concepts or [])]))


def _combine_concept(dst: ConceptState, src: ConceptState):
    dst.recent = (list(src.recent or []) + list(dst.recent or []))[-rules.WINDOW:]
    dst.level = rules.mastery_level(dst.recent)


def _combine_module(dst: ModuleState, src: ModuleState):
    if _later(dst.completed_at, src.completed_at):
        dst.completed_at, dst.result = src.completed_at, src.result


def _combine_badge(dst: BadgeAward, src: BadgeAward):
    if _later(dst.awarded_at, src.awarded_at):
        dst.awarded_at, dst.document_id = src.awarded_at, src.document_id


def _merge_learner_row(s, src: str, dst: str, user_id: str):
    a = s.get(Learner, src)
    if a is None:
        return
    b = s.get(Learner, dst)
    if b is None:
        s.execute(update(Learner).where(Learner.learner_id == src).values(learner_id=dst, user_id=user_id))
        s.expire_all()
        return
    b.user_id = user_id
    b.xp = (b.xp or 0) + (a.xp or 0)
    for name in ("streak_days", "longest_streak", "freezes", "best_combo", "combo"):
        setattr(b, name, max(getattr(a, name) or 0, getattr(b, name) or 0))
    b.quizzes_passed = (b.quizzes_passed or 0) + (a.quizzes_passed or 0)
    b.perfect_quizzes = (b.perfect_quizzes or 0) + (a.perfect_quizzes or 0)
    if a.last_active and (b.last_active is None or a.last_active > b.last_active):
        b.last_active, b.freeze_week = a.last_active, a.freeze_week
    b.created_at = _earliest(b.created_at, a.created_at)
    s.delete(a)


def _merge_review(s, src: str, dst: str) -> int:
    """Spaced-repetition cards (review_*; optional module): a card both sides have keeps the more-practised copy."""
    try:
        from ..review.models import ReviewCard, ReviewLog
    except ImportError:  # the review module needs the optional `fsrs` package
        return 0
    if not inspect(s.get_bind()).has_table(ReviewCard.__tablename__):
        return 0
    moved = 0
    for card in s.scalars(select(ReviewCard).where(ReviewCard.learner_id == src)).all():
        twin = s.scalars(select(ReviewCard).where(ReviewCard.learner_id == dst, ReviewCard.source_key == card.source_key)).first()
        if twin is None:
            card.learner_id = dst
        elif (card.reps or 0) > (twin.reps or 0):
            s.execute(update(ReviewLog).where(ReviewLog.card_id == twin.id).values(card_id=card.id))
            s.delete(twin)
            s.flush()
            card.learner_id = dst
        else:
            s.execute(update(ReviewLog).where(ReviewLog.card_id == card.id).values(card_id=twin.id))
            s.delete(card)
        moved += 1
        s.flush()
    s.execute(update(ReviewLog).where(ReviewLog.learner_id == src).values(learner_id=dst))
    return moved


def merge_anonymous(database, anon_id: str | None, user_id: str, learner_id: str) -> dict:
    """Move everything stored under `anon_id` (progress, XP, badges, uploaded documents) to the account."""
    if not mergeable(anon_id):
        return {}
    counts = {}
    with database.sessions.begin() as s:
        counts["sections"] = _move_or_merge(s, SectionState, anon_id, learner_id, _combine_section)
        counts["doc_states"] = _move_or_merge(s, DocState, anon_id, learner_id, _combine_doc)
        counts["concepts"] = _move_or_merge(s, ConceptState, anon_id, learner_id, _combine_concept)
        counts["modules"] = _move_or_merge(s, ModuleState, anon_id, learner_id, _combine_module)
        counts["badges"] = _move_or_merge(s, BadgeAward, anon_id, learner_id, _combine_badge)
        counts["review_cards"] = _merge_review(s, anon_id, learner_id)
        counts["xp_events"] = s.execute(update(XpEvent).where(XpEvent.learner_id == anon_id).values(learner_id=learner_id)).rowcount
        had_progress = s.get(Learner, anon_id) is not None
        _merge_learner_row(s, anon_id, learner_id, user_id)
        s.flush()
        target = s.get(Learner, learner_id)
        if target is not None and had_progress:
            # Counters are derived from the merged rows so a section present on both sides counts once.
            target.sections_completed = s.scalar(select(func.count()).select_from(SectionState).where(
                SectionState.learner_id == learner_id, SectionState.completed.is_(True)))
            target.modules_completed = s.scalar(select(func.count()).select_from(ModuleState).where(ModuleState.learner_id == learner_id))
        counts["documents"] = s.execute(update(Document).where(Document.learner_id == anon_id, Document.owner_id.is_(None)).values(
            owner_id=user_id, learner_id=learner_id)).rowcount
    counts["progress_profile"] = int(had_progress)
    log.info("auth_merge user=%s anon=%s counts=%s", user_id, anon_id, counts)
    return counts
