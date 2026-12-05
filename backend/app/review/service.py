"""Review service: card generation (idempotent), due queue, answers, stats. Synchronous; call from threadpool."""
import logging
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, inspect, select, text

from ..db import ChapterRecord
from ..progress import rules, service as progress_module
from ..progress.models import ConceptState, SectionState, XpEvent
from ..services.errors import ServiceError
from . import scheduler, sources
from .models import Base, ReviewCard, ReviewLog

log = logging.getLogger("app.review")
_TABLES = [m.__table__ for m in (ReviewCard, ReviewLog)]
NEW_PER_DAY = 15
QUEUE_LIMIT = 50
SYNC_TTL = 20.0  # seconds: skip regenerating cards for the same learner and document this soon after a sync
XP_BY_GRADE = {1: 0, 2: 2, 3: 4, 4: 5}  # again earns nothing and costs nothing
RECENT_RESULT = {1: False, 2: True, 3: True, 4: True}


def now_utc() -> datetime:
    return progress_module.utcnow()  # shares the progress clock, so tests patch one function


def _n(dt: datetime) -> datetime:
    """Naive UTC for SQL bind parameters (SQLite stores wall time without tz)."""
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def local_day_bounds(now: datetime, tz: str | None, offset_days: int = 0) -> tuple[datetime, datetime]:
    """[start, end) of the learner's local day, in UTC."""
    try:
        zone = ZoneInfo(tz) if tz else timezone.utc
    except Exception:
        zone = timezone.utc
    day = now.astimezone(zone).date() + timedelta(days=offset_days)
    start = datetime.combine(day, datetime.min.time(), tzinfo=zone)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)


class ReviewService:
    def __init__(self, database, progress):
        self.db = database
        self.progress = progress  # ProgressService: the only writer of XP, streaks and mastery
        Base.metadata.create_all(database.engine, tables=_TABLES)  # idempotent
        self._synced: dict[tuple[str, str], float] = {}

    # ---------------- card generation ----------------
    def needs_sync(self, learner_id: str, document_id: str) -> bool:
        return time.monotonic() - self._synced.get((learner_id, document_id), -1e9) > SYNC_TTL

    def chapters(self, document_id: str) -> list[dict]:
        with self.db.sessions() as s:
            rows = s.scalars(select(ChapterRecord).where(ChapterRecord.document_id == document_id).order_by(ChapterRecord.created_at))
            return [{"id": r.id, "section_id": r.section_id, "concepts": r.concepts or [], "draft": r.draft or {}} for r in rows]

    def quiz_attempts(self, learner_id: str, chapters: list[dict]) -> list[dict]:
        """quiz_attempts of this learner on this document's chapters (table belongs to the quiz feature).
        The quiz API defaults user_id to "demo" when the client does not send the learner id; use those rows
        when the learner has none of their own."""
        if not inspect(self.db.engine).has_table("quiz_attempts") or not chapters:
            return []
        ids = [c["id"] for c in chapters]
        marks = ",".join(f":c{i}" for i in range(len(ids)))
        query = text(f"SELECT chapter_id, concept, question_id, correct FROM quiz_attempts WHERE user_id=:u AND chapter_id IN ({marks}) ORDER BY id")
        params = {f"c{i}": cid for i, cid in enumerate(ids)}
        with self.db.sessions() as s:
            for user in (learner_id, "demo"):
                rows = s.execute(query, {**params, "u": user}).mappings().all()
                if rows:
                    return [{"chapter_id": r["chapter_id"], "concept": r["concept"], "question_id": r["question_id"], "correct": bool(r["correct"])} for r in rows]
        return []

    def banks(self, chapters: list[dict]) -> dict[str, list[dict]]:
        """Private question banks written by the quiz feature; chapters without one fall back to the draft quiz."""
        out: dict[str, list[dict]] = {}
        has_table = inspect(self.db.engine).has_table("quiz_questions")
        with self.db.sessions() as s:
            for chapter in chapters:
                payload = s.execute(text("SELECT payload FROM quiz_questions WHERE chapter_id=:c"), {"c": chapter["id"]}).scalar() if has_table else None
                out[chapter["id"]] = sources.parse_bank(payload) or sources.draft_quiz_bank(chapter)
        return out

    def sync(self, learner_id: str, document_id: str, known_concepts: list[dict] | None = None, force: bool = False) -> int:
        """Create the learner's missing cards for this document. Returns the number of new cards."""
        if not force and not self.needs_sync(learner_id, document_id):
            return 0
        now = now_utc()
        chapters = self.chapters(document_id)
        with self.db.sessions() as s:
            learned = {sources.norm(c) for (c,) in s.execute(select(ConceptState.concept).where(
                ConceptState.learner_id == learner_id, ConceptState.document_id == document_id))}
            done = {sid for (sid,) in s.execute(select(SectionState.section_id).where(
                SectionState.learner_id == learner_id, SectionState.document_id == document_id, SectionState.completed.is_(True)))}
        known = list(known_concepts or [])
        have = {sources.norm(c["name"]) for c in known}
        for chapter in chapters:  # chapter concepts cover names the knowledge layer did not extract
            for c in chapter["concepts"]:
                if sources.norm(c.get("name")) not in have:
                    have.add(sources.norm(c["name"]))
                    known.append({"id": f"{chapter['id']}:{c['id']}", "name": c["name"], "aliases": [], "definition": c.get("explanation"),
                                  "page": c.get("source_page"), "section_id": chapter["section_id"]})
        attempts = self.quiz_attempts(learner_id, chapters)
        names = {(ch["id"], c["id"]): c["name"] for ch in chapters for c in ch["concepts"]}
        learned |= {sources.norm(names[(a["chapter_id"], a["concept"])]) for a in attempts if (a["chapter_id"], a["concept"]) in names}
        candidates = (sources.concept_cards(known, learned, done)
                      + sources.quiz_cards(attempts, self.banks([c for c in chapters if c["id"] in {a["chapter_id"] for a in attempts}]), names)
                      + sources.panel_cards(chapters, learned))
        created = 0
        with self.db.sessions.begin() as s:
            existing = set(s.scalars(select(ReviewCard.source_key).where(ReviewCard.learner_id == learner_id, ReviewCard.document_id == document_id)))
            for c in candidates:
                if c["source_key"] in existing:
                    continue
                memory = scheduler.new_memory(now)
                s.add(ReviewCard(id=uuid4().hex, learner_id=learner_id, document_id=document_id, kind=c["kind"], source_key=c["source_key"],
                                 concept=c["concept"], concept_id=c.get("concept_id"), section_id=c.get("section_id"), page=c.get("page"),
                                 front=c["front"], back=c["back"], state=memory.state, step=memory.step, stability=None, difficulty=None,
                                 due=memory.due, last_review=None, reps=0, lapses=0, created_at=now))
                existing.add(c["source_key"])
                created += 1
        self._synced[(learner_id, document_id)] = time.monotonic()
        log.info("review_sync learner=%s document=%s candidates=%s created=%s learned=%s attempts=%s", learner_id, document_id,
                 len(candidates), created, len(learned), len(attempts))
        return created

    def document_ids(self, learner_id: str) -> list[str]:
        with self.db.sessions() as s:
            ids = set(s.scalars(select(ReviewCard.document_id).where(ReviewCard.learner_id == learner_id).distinct()))
            ids |= set(s.scalars(select(ConceptState.document_id).where(ConceptState.learner_id == learner_id).distinct()))
        return sorted(ids)

    # ---------------- queue ----------------
    @staticmethod
    def _view(card: ReviewCard, now: datetime) -> dict:
        memory = scheduler.Memory(card.state, card.step, card.stability, card.difficulty, scheduler.aware(card.due), scheduler.aware(card.last_review))
        return {"id": card.id, "kind": card.kind, "document_id": card.document_id, "concept": card.concept, "concept_id": card.concept_id,
                "section_id": card.section_id, "page": card.page, "front": card.front, "back": card.back,
                "is_new": card.reps == 0, "reps": card.reps, "lapses": card.lapses, "due": scheduler.aware(card.due).isoformat(),
                "retrievability": (None if scheduler.retrievability(memory, now) is None else round(scheduler.retrievability(memory, now), 3))}

    def _new_budget(self, s, learner_id, now, tz) -> int:
        start, end = local_day_bounds(now, tz)
        used = s.scalar(select(func.count()).select_from(ReviewLog).where(
            ReviewLog.learner_id == learner_id, ReviewLog.was_new.is_(True), ReviewLog.reviewed_at >= _n(start), ReviewLog.reviewed_at < _n(end))) or 0
        return max(0, NEW_PER_DAY - used)

    def due_cards(self, s, learner_id, document_id, now, tz) -> tuple[list[ReviewCard], int]:
        """(cards to show, total due). Learned cards come first, oldest due first; new cards fill the daily budget."""
        base = [ReviewCard.learner_id == learner_id, ReviewCard.suspended.is_(False), ReviewCard.due <= _n(now)]
        if document_id:
            base.append(ReviewCard.document_id == document_id)
        review = list(s.scalars(select(ReviewCard).where(*base, ReviewCard.reps > 0).order_by(ReviewCard.due)))
        fresh = list(s.scalars(select(ReviewCard).where(*base, ReviewCard.reps == 0).order_by(ReviewCard.created_at, ReviewCard.id)))
        fresh = fresh[:self._new_budget(s, learner_id, now, tz)]
        return review + fresh, len(review) + len(fresh)

    def queue(self, learner_id: str, document_id: str | None, limit: int = QUEUE_LIMIT, tz: str | None = None) -> dict:
        now = now_utc()
        with self.db.sessions() as s:
            cards, total = self.due_cards(s, learner_id, document_id, now, tz)
            tomorrow = self._count_due_between(s, learner_id, document_id, max(now, local_day_bounds(now, tz, 1)[0]), local_day_bounds(now, tz, 1)[1])
            out = {"document_id": document_id, "due_count": total, "new_count": sum(c.reps == 0 for c in cards),
                   "tomorrow_count": tomorrow, "cards": [self._view(c, now) for c in cards[:limit]]}
        log.info("review_queue learner=%s document=%s due=%s returned=%s tomorrow=%s", learner_id, document_id, total, len(out["cards"]), tomorrow)
        return out

    @staticmethod
    def _count_due_between(s, learner_id, document_id, start, end) -> int:
        where = [ReviewCard.learner_id == learner_id, ReviewCard.suspended.is_(False), ReviewCard.due > _n(start), ReviewCard.due < _n(end)]
        if document_id:
            where.append(ReviewCard.document_id == document_id)
        return s.scalar(select(func.count()).select_from(ReviewCard).where(*where)) or 0

    # ---------------- answer ----------------
    def answer(self, learner_id: str, card_id: str, grade, tz: str | None = None) -> dict:
        try:
            g = scheduler.parse_grade(grade)
        except ValueError as exc:
            raise ServiceError(422, str(exc)) from None
        now = now_utc()
        correct = g >= 2
        with self.db.sessions.begin() as s:
            card = s.get(ReviewCard, card_id)
            if card is None or card.learner_id != learner_id:
                raise ServiceError(404, "Card not found.")
            due_before = scheduler.aware(card.due)
            if due_before > now:
                raise ServiceError(409, "This card is not due yet.")
            was_new = card.reps == 0
            memory = scheduler.Memory(card.state, card.step, card.stability, card.difficulty, due_before, scheduler.aware(card.last_review))
            after = scheduler.review(memory, g, now)
            card.state, card.step, card.stability, card.difficulty = after.state, after.step, after.stability, after.difficulty
            card.due, card.last_review, card.reps = after.due, after.last_review, card.reps + 1
            if g == 1 and not was_new:
                card.lapses += 1
            document_id, concept, kind = card.document_id, card.concept, card.kind
            interval_days = round((after.due - now).total_seconds() / 86400, 2)
            due_after, stability = after.due, after.stability
        link = self.apply_to_progress(learner_id, document_id, concept, g, now, tz)
        with self.db.sessions.begin() as s:
            s.add(ReviewLog(card_id=card_id, learner_id=learner_id, document_id=document_id, kind=kind, grade=g, correct=correct, was_new=was_new,
                            reviewed_at=now, due_before=due_before, due_after=due_after, stability_after=stability, xp=link["xp_gained"]))
        remaining = self.queue(learner_id, None, 0, tz)
        log.info("review_answer learner=%s card=%s kind=%s grade=%s new=%s next_due=%s interval_days=%s xp=%s level=%s->%s streak=%s",
                 learner_id, card_id, kind, scheduler.GRADE_NAMES[g], was_new, due_after.isoformat(), interval_days, link["xp_gained"],
                 link["concept"]["previous_level"], link["concept"]["level"], link["streak_days"])
        return {"card_id": card_id, "grade": scheduler.GRADE_NAMES[g], "correct": correct, "next_due": due_after.isoformat(),
                "interval_days": interval_days, "remaining": remaining["due_count"], "tomorrow_count": remaining["tomorrow_count"], **link}

    def apply_to_progress(self, learner_id, document_id, concept, grade, now, tz) -> dict:
        """Feed the answer into the progress system: concept mastery, XP and the study streak. All rules (levels,
        mastery window, streak freezes, badges) are progress's own functions."""
        today = progress_module.today_for(tz, now)
        xp = XP_BY_GRADE[grade]
        with self.progress.db.sessions.begin() as s:
            learner = self.progress._learner(s, learner_id, now, today)
            level_before = rules.level_for_xp(learner.xp)
            state = s.get(ConceptState, (learner_id, document_id, concept))
            if state is None:  # match an existing row case-insensitively so quiz and review share one mastery record
                key = sources.norm(concept)
                state = next((r for r in s.scalars(select(ConceptState).where(ConceptState.learner_id == learner_id, ConceptState.document_id == document_id))
                              if sources.norm(r.concept) == key), None)
            previous = state.level if state else None
            if state is None:
                state = ConceptState(learner_id=learner_id, document_id=document_id, concept=concept, recent=[])
                s.add(state)
            state.recent = (list(state.recent or []) + [RECENT_RESULT[grade]])[-rules.WINDOW:]
            state.level = rules.mastery_level(state.recent)
            if xp:
                s.add(XpEvent(learner_id=learner_id, document_id=document_id, section_id=None, kind="review", xp=xp, created_at=now))
                learner.xp += xp
            # a review counts as studying today: it keeps the streak alive (freezes still apply)
            learner.streak_days, learner.freezes, _ = rules.advance_streak(learner.streak_days, learner.last_active, learner.freezes, today)
            learner.last_active = today
            learner.longest_streak = max(learner.longest_streak, learner.streak_days)
            s.flush()
            badges = self.progress._grant_badges(s, learner, document_id, now)
            level_after = rules.level_for_xp(learner.xp)
            return {"xp_gained": xp, "xp": learner.xp, "level": level_after, "level_up": level_after > level_before,
                    "streak_days": learner.streak_days, "badges": badges,
                    "concept": {"name": state.concept, "level": state.level, "previous_level": previous}}

    # ---------------- stats ----------------
    def stats(self, learner_id: str, document_id: str | None = None, tz: str | None = None) -> dict:
        now = now_utc()
        today_start, today_end = local_day_bounds(now, tz)
        where = [ReviewCard.learner_id == learner_id, ReviewCard.suspended.is_(False)]
        if document_id:
            where.append(ReviewCard.document_id == document_id)
        with self.db.sessions() as s:
            _, due_count = self.due_cards(s, learner_id, document_id, now, tz)
            cards = list(s.execute(select(ReviewCard.kind, ReviewCard.reps, ReviewCard.state, ReviewCard.due).where(*where)))
            log_where = [ReviewLog.learner_id == learner_id, ReviewLog.reviewed_at >= _n(today_start), ReviewLog.reviewed_at < _n(today_end)]
            reviewed_today = s.scalar(select(func.count()).select_from(ReviewLog).where(*log_where)) or 0
            week = list(s.execute(select(ReviewLog.correct).where(ReviewLog.learner_id == learner_id, ReviewLog.reviewed_at >= _n(now - timedelta(days=7)))))
            forecast = [self._count_due_between(s, learner_id, document_id, max(now, local_day_bounds(now, tz, d)[0]), local_day_bounds(now, tz, d)[1])
                        for d in range(1, 8)]
            due_later_today = self._count_due_between(s, learner_id, document_id, now, today_end)
        prog = self.progress.stats(learner_id, tz)
        by_kind: dict[str, int] = {}
        for kind, *_ in cards:
            by_kind[kind] = by_kind.get(kind, 0) + 1
        return {"learner_id": learner_id, "document_id": document_id, "due_count": due_count, "due_later_today": due_later_today,
                "tomorrow_count": forecast[0], "forecast_7d": forecast, "total_cards": len(cards), "by_kind": by_kind,
                "new_cards": sum(c.reps == 0 for c in cards), "mature_cards": sum(c.reps > 0 and (c.state == 2) for c in cards),
                "reviewed_today": reviewed_today, "retention_7d": round(sum(c for (c,) in week) / len(week), 3) if week else None,
                "reviews_7d": len(week), "xp": prog["xp"], "level": prog["level"], "xp_into_level": prog["xp_into_level"], "xp_for_next": prog["xp_for_next"],
                "streak_days": prog["streak_days"], "streak": prog["streak"], "algorithm": "FSRS-6", "desired_retention": scheduler.DESIRED_RETENTION}
