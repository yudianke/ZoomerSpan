"""review_* tables (registered on the shared Base; created idempotently)."""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class ReviewCard(Base):
    """One flashcard of one learner. FSRS memory state lives in the same row (stability, difficulty, due, ...)."""
    __tablename__ = "review_card"
    __table_args__ = (UniqueConstraint("learner_id", "source_key", name="uq_review_card_source"),
                      Index("ix_review_card_due", "learner_id", "due"))
    id: Mapped[str] = mapped_column(String, primary_key=True)
    learner_id: Mapped[str] = mapped_column(String, index=True)
    document_id: Mapped[str] = mapped_column(String, index=True)
    kind: Mapped[str] = mapped_column(String)          # concept | quiz | panel
    source_key: Mapped[str] = mapped_column(String)    # idempotency key, e.g. "concept:<id>"
    concept: Mapped[str] = mapped_column(String)       # concept name = progress_concept.concept
    concept_id: Mapped[str | None] = mapped_column(String, nullable=True)
    section_id: Mapped[str | None] = mapped_column(String, nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    front: Mapped[dict] = mapped_column(JSON)          # {"text", "options"?, "image_url"?}
    back: Mapped[dict] = mapped_column(JSON)           # {"text", "explanation"?, "source"?}
    # FSRS state (py-fsrs Card fields)
    state: Mapped[int] = mapped_column(Integer, default=1)       # 1 learning, 2 review, 3 relearning
    step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stability: Mapped[float | None] = mapped_column(Float, nullable=True)
    difficulty: Mapped[float | None] = mapped_column(Float, nullable=True)
    due: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_review: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reps: Mapped[int] = mapped_column(Integer, default=0)
    lapses: Mapped[int] = mapped_column(Integer, default=0)
    suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReviewLog(Base):
    __tablename__ = "review_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    card_id: Mapped[str] = mapped_column(String, index=True)
    learner_id: Mapped[str] = mapped_column(String, index=True)
    document_id: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String)
    grade: Mapped[int] = mapped_column(Integer)        # 1 again, 2 hard, 3 good, 4 easy
    correct: Mapped[bool] = mapped_column(Boolean)
    was_new: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_before: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_after: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    stability_after: Mapped[float | None] = mapped_column(Float, nullable=True)
    xp: Mapped[int] = mapped_column(Integer, default=0)
