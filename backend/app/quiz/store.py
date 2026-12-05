"""quiz_attempts persistence. record_attempt() is the hook the future review feature reads from."""
import logging
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, Integer, String, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

log = logging.getLogger(__name__)


class QuizBase(DeclarativeBase):
    pass


class QuizAttempt(QuizBase):
    __tablename__ = "quiz_attempts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String, index=True)
    concept: Mapped[str] = mapped_column(String, index=True)
    question_id: Mapped[str] = mapped_column(String)
    correct: Mapped[bool] = mapped_column(Boolean)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    chapter_id: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    session_id: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    difficulty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class QuizQuestions(QuizBase):
    """Persisted question bank per chapter, so a live-generated bank stays stable between requests."""
    __tablename__ = "quiz_questions"
    chapter_id: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[str] = mapped_column(String)


_current = None


class QuizStore:
    def __init__(self, database):
        self.database = database
        self.ready = False
        global _current
        _current = self

    def ensure(self):
        if not self.ready:  # idempotent: create_all uses checkfirst
            QuizBase.metadata.create_all(self.database.engine)
            self.ready = True

    def record_attempt(self, user_id, concept, correct, question_id, *, chapter_id=None, session_id=None,
                       difficulty=None, score=None):
        self.ensure()
        with self.database.sessions.begin() as session:
            session.add(QuizAttempt(user_id=user_id, concept=concept, question_id=question_id,
                                    correct=bool(correct), score=float(correct if score is None else score),
                                    chapter_id=chapter_id, session_id=session_id, difficulty=difficulty))
        log.info("quiz_attempt user=%s concept=%s question=%s correct=%s session=%s", user_id, concept,
                 question_id, correct, session_id)

    def attempts(self, user_id, chapter_id, session_id=None):
        self.ensure()
        with self.database.sessions() as session:
            query = select(QuizAttempt).where(QuizAttempt.user_id == user_id, QuizAttempt.chapter_id == chapter_id)
            if session_id is not None:
                query = query.where(QuizAttempt.session_id == session_id)
            rows = session.scalars(query.order_by(QuizAttempt.id)).all()
            return [{"question_id": r.question_id, "concept": r.concept, "correct": r.correct, "score": r.score,
                     "difficulty": r.difficulty, "session_id": r.session_id} for r in rows]

    def load_bank(self, chapter_id):
        self.ensure()
        with self.database.sessions() as session:
            row = session.get(QuizQuestions, chapter_id)
            return row.payload if row else None

    def update_bank(self, chapter_id, payload):
        self.ensure()
        with self.database.sessions.begin() as session:
            row = session.get(QuizQuestions, chapter_id)
            if row is None:
                session.add(QuizQuestions(chapter_id=chapter_id, payload=payload))
            else:
                row.payload = payload

    def save_bank(self, chapter_id, payload):
        self.ensure()
        with self.database.sessions.begin() as session:
            if session.get(QuizQuestions, chapter_id) is None:
                session.add(QuizQuestions(chapter_id=chapter_id, payload=payload))


def record_attempt(user_id, concept, correct, question_id, **extra):
    """Module-level entry point: record_attempt(user_id, concept, correct, question_id)."""
    if _current is None:
        log.warning("record_attempt called before the quiz store was created")
        return
    _current.record_attempt(user_id, concept, correct, question_id, **extra)
