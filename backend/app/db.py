"""Short-lived synchronous sessions, invoked in workers; never span AI awaits."""
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, create_engine, event, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from .services.errors import ServiceError


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str]
    page_count: Mapped[int]
    truncated: Mapped[bool]
    pages: Mapped[list] = mapped_column(JSON)


class ChapterRecord(Base):
    __tablename__ = "chapters"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    genre: Mapped[str]
    difficulty: Mapped[str]
    concepts: Mapped[list] = mapped_column(JSON)
    draft: Mapped[dict] = mapped_column(JSON)
    validation: Mapped[dict] = mapped_column(JSON)
    generation_mode: Mapped[str]
    visual_mode: Mapped[str]
    status: Mapped[str] = mapped_column(default="ready")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Attempt(Base):
    __tablename__ = "attempts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    chapter_id: Mapped[str] = mapped_column(ForeignKey("chapters.id"))
    quiz_id: Mapped[str]
    concept_id: Mapped[str]
    selected_index: Mapped[int]
    correct: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


def snapshot(row) -> dict:
    return {column.name: getattr(row, column.name) for column in row.__table__.columns}


class Database:
    def __init__(self, url: str):
        db_path = make_url(url).database
        if db_path and db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        options = {"poolclass": StaticPool} if db_path in (None, "", ":memory:") else {}
        self.engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 15}, **options)

        @event.listens_for(self.engine, "connect")
        def configure_sqlite(connection, _):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=15000")
            if db_path not in (None, "", ":memory:"):
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    def initialize(self):
        Base.metadata.create_all(self.engine)

    def close(self):
        self.engine.dispose()

    def add_document(self, parsed: dict) -> dict:
        with self.sessions.begin() as session:
            row = Document(id=str(uuid4()), **parsed)
            session.add(row)
            session.flush()
            return snapshot(row)

    def document(self, document_id: str) -> dict:
        with self.sessions() as session:
            row = session.get(Document, document_id)
            if row is None:
                raise ServiceError(404, "Document not found.")
            return snapshot(row)

    def add_chapter(self, record: dict) -> dict:
        with self.sessions.begin() as session:
            row = ChapterRecord(**record)
            session.add(row)
            session.flush()
            return snapshot(row)

    def chapter(self, chapter_id: str) -> dict:
        with self.sessions() as session:
            row = session.get(ChapterRecord, chapter_id)
            if row is None:
                raise ServiceError(404, "Chapter not found.")
            return snapshot(row)

    def record_answer(self, chapter_id: str, quiz_id: str, selected_index: int) -> dict:
        with self.sessions.begin() as session:
            chapter = session.get(ChapterRecord, chapter_id)
            if chapter is None:
                raise ServiceError(404, "Chapter not found.")
            quiz = chapter.draft["quiz"]
            if quiz_id != quiz["id"]:
                raise ServiceError(404, "Quiz does not belong to this chapter.")
            if type(selected_index) is not int or not 0 <= selected_index < len(quiz["options"]):
                raise ServiceError(422, "selected_index must be an integer within the quiz options.")
            correct = selected_index == quiz["correct_index"]
            session.add(Attempt(document_id=chapter.document_id, chapter_id=chapter.id,
                                quiz_id=quiz_id, concept_id=quiz["concept_id"],
                                selected_index=selected_index, correct=correct))
            session.flush()
            mastery = self._mastery(session, chapter.document_id)
            return {"correct": correct, "feedback": quiz["explanation"], "mastery": mastery,
                    "chapter": snapshot(chapter)}

    @staticmethod
    def _mastery(session, document_id):
        # Single demo learner. Latest attempt per document/concept wins; no score accumulation.
        attempts = session.scalars(select(Attempt).where(Attempt.document_id == document_id).order_by(Attempt.id))
        return {attempt.concept_id: int(attempt.correct) for attempt in attempts}

    def mastery(self, document_id: str) -> dict:
        with self.sessions() as session:
            return self._mastery(session, document_id)
