"""progress_* tables (registered on the shared Base; created idempotently)."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .rules import FREEZE_START


class Learner(Base):
    __tablename__ = "progress_learner"
    learner_id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str | None] = mapped_column(String, nullable=True)  # reserved for a future account system
    xp: Mapped[int] = mapped_column(Integer, default=0)
    streak_days: Mapped[int] = mapped_column(Integer, default=0)
    longest_streak: Mapped[int] = mapped_column(Integer, default=0)
    last_active: Mapped[date | None] = mapped_column(Date, nullable=True)
    freezes: Mapped[int] = mapped_column(Integer, default=FREEZE_START)
    freeze_week: Mapped[str | None] = mapped_column(String, nullable=True)
    combo: Mapped[int] = mapped_column(Integer, default=0)
    best_combo: Mapped[int] = mapped_column(Integer, default=0)
    sections_completed: Mapped[int] = mapped_column(Integer, default=0)
    modules_completed: Mapped[int] = mapped_column(Integer, default=0)
    quizzes_passed: Mapped[int] = mapped_column(Integer, default=0)
    perfect_quizzes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DocState(Base):
    __tablename__ = "progress_doc"
    learner_id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str] = mapped_column(String, primary_key=True)
    mode: Mapped[str] = mapped_column(String, default="free")
    mode_chosen: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_section_id: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SectionState(Base):
    __tablename__ = "progress_section"
    learner_id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str] = mapped_column(String, primary_key=True)
    section_id: Mapped[str] = mapped_column(String, primary_key=True)
    read_pct: Mapped[float] = mapped_column(Float, default=0)
    quiz_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    best_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)            # formal quiz attempts
    practice_attempts: Mapped[int] = mapped_column(Integer, default=0)   # practice questions: never scored
    has_quiz: Mapped[bool] = mapped_column(Boolean, default=True)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)      # sticky across mode switches
    read_awarded: Mapped[bool] = mapped_column(Boolean, default=False)
    quiz_awarded: Mapped[bool] = mapped_column(Boolean, default=False)
    perfect_awarded: Mapped[bool] = mapped_column(Boolean, default=False)
    xp_earned: Mapped[int] = mapped_column(Integer, default=0)
    time_spent_sec: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    concepts: Mapped[list] = mapped_column(JSON, default=list)


class ConceptState(Base):
    __tablename__ = "progress_concept"
    learner_id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str] = mapped_column(String, primary_key=True)
    concept: Mapped[str] = mapped_column(String, primary_key=True)
    recent: Mapped[list] = mapped_column(JSON, default=list)  # last results, newest last
    level: Mapped[str] = mapped_column(String, default="attempted")


class ModuleState(Base):
    __tablename__ = "progress_module"
    learner_id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str] = mapped_column(String, primary_key=True)
    module_id: Mapped[str] = mapped_column(String, primary_key=True)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict] = mapped_column(JSON)


class BadgeAward(Base):
    __tablename__ = "progress_badge"
    learner_id: Mapped[str] = mapped_column(String, primary_key=True)
    badge_id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str | None] = mapped_column(String, nullable=True)
    awarded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class XpEvent(Base):
    __tablename__ = "progress_xp_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    learner_id: Mapped[str] = mapped_column(String, index=True)
    document_id: Mapped[str] = mapped_column(String)
    section_id: Mapped[str | None] = mapped_column(String, nullable=True)
    kind: Mapped[str] = mapped_column(String)
    xp: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DocConfig(Base):
    __tablename__ = "progress_config"
    document_id: Mapped[str] = mapped_column(String, primary_key=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
