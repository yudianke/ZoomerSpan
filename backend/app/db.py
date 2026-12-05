"""Short-lived synchronous sessions, invoked in workers; never span AI awaits."""
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, create_engine, event, inspect, or_, select, text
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
    pages: Mapped[list] = mapped_column(JSON, default=list)  # legacy documents only; new pages live in DocumentPage
    figures: Mapped[list | None] = mapped_column(JSON, nullable=True)
    sections: Mapped[list | None] = mapped_column(JSON, nullable=True)
    warnings: Mapped[list | None] = mapped_column(JSON, nullable=True)
    asset_key: Mapped[str | None] = mapped_column(String, nullable=True)
    processed_pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outline_source: Mapped[str | None] = mapped_column(String, nullable=True)
    owner_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)  # reserved for accounts
    learner_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)  # reserved for per-learner progress
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=lambda: datetime.now(timezone.utc))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # soft delete: set = off the shelf, nothing else touched


class DocumentPage(Base):
    """One extracted page (blocks, references); loaded one page or one section at a time."""
    __tablename__ = "document_pages"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), primary_key=True)
    page: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)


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
    section_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    origin: Mapped[str | None] = mapped_column(String, nullable=True)  # "generate" (cacheable) or "answer" (continuation)
    language: Mapped[str | None] = mapped_column(String, nullable=True)  # "auto" or "<lang>:<keep source terms 0|1>"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class StoryBibleRecord(Base):
    """Series-level story plan and progress, one row per document."""
    __tablename__ = "story_bibles"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), primary_key=True)
    bible: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Attempt(Base):
    __tablename__ = "attempts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    chapter_id: Mapped[str] = mapped_column(ForeignKey("chapters.id"))
    learner_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)  # who answered; NULL = before per-learner records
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
        # create_all never alters existing tables: add the columns introduced after the first release.
        inspector = inspect(self.engine)
        with self.engine.begin() as connection:
            for table in (Document, ChapterRecord, Attempt):
                present = {column["name"] for column in inspector.get_columns(table.__tablename__)}
                for column in table.__table__.columns:
                    if column.name not in present:
                        kind = column.type.compile(self.engine.dialect)
                        connection.execute(text(f'ALTER TABLE {table.__tablename__} ADD COLUMN "{column.name}" {kind}'))

    def close(self):
        self.engine.dispose()

    def add_document(self, parsed: dict) -> dict:
        parsed = dict(parsed)
        pages = parsed.pop("pages")
        parsed.setdefault("id", str(uuid4()))
        with self.sessions.begin() as session:
            row = Document(pages=[], **parsed)
            session.add(row)
            session.flush()
            session.add_all(DocumentPage(document_id=row.id, page=p["page"], data=p) for p in pages)
            result = snapshot(row)
        result["pages"] = pages
        return result

    def document(self, document_id: str, with_pages: bool = False) -> dict:
        with self.sessions() as session:
            row = session.get(Document, document_id)
            if row is None:
                raise ServiceError(404, "Document not found.")
            result = snapshot(row)
        for name in ("figures", "sections", "warnings"):
            result[name] = result[name] or []
        if with_pages:
            result["pages"] = self.pages(document_id) or result["pages"]
        return result

    def access_row(self, document_id: str):
        """(owner_id, learner_id) of a document, or None when it does not exist. Cheap: used by every guarded request."""
        with self.sessions() as session:
            return session.execute(select(Document.owner_id, Document.learner_id).where(Document.id == document_id)).first()

    def set_archived(self, document_id: str, archived: bool) -> dict:
        """Soft delete / restore. Idempotent: archiving an archived document keeps its first archived_at."""
        with self.sessions.begin() as session:
            row = session.get(Document, document_id)
            if row is None:
                raise ServiceError(404, "Document not found.")
            if archived and row.archived_at is None:
                row.archived_at = datetime.now(timezone.utc)
            elif not archived:
                row.archived_at = None
            return {**{k: v for k, v in snapshot(row).items() if k not in ("pages", "figures")}, "section_count": len(row.sections or [])}

    def rename_document(self, document_id: str, title: str) -> dict:
        with self.sessions.begin() as session:
            row = session.get(Document, document_id)
            if row is None:
                raise ServiceError(404, "Document not found.")
            row.title = title
            return {**{k: v for k, v in snapshot(row).items() if k not in ("pages", "figures")}, "section_count": len(row.sections or [])}

    def documents(self, visible_to: tuple[str | None, str | None] | None = None, archived: bool = False) -> list[dict]:
        """`visible_to=(owner_id, learner_id)` limits the shelf to that caller plus unowned documents.
        `archived=False` lists the shelf, `True` lists only archived documents."""
        query = select(Document).order_by(Document.created_at.desc())
        query = query.where(Document.archived_at.is_not(None) if archived else Document.archived_at.is_(None))
        if visible_to is not None:
            owner, learner = visible_to
            allowed = [Document.owner_id.is_(None) & Document.learner_id.is_(None)]
            if owner:
                allowed.append(Document.owner_id == owner)
            if learner:
                allowed.append(Document.owner_id.is_(None) & (Document.learner_id == learner))
            query = query.where(or_(*allowed))
        with self.sessions() as session:
            rows = session.scalars(query).all()
            return [{**{k: v for k, v in snapshot(row).items() if k not in ("pages", "figures")},
                     "section_count": len(row.sections or [])} for row in rows]

    def pages(self, document_id: str, start: int | None = None, end: int | None = None) -> list[dict]:
        query = select(DocumentPage).where(DocumentPage.document_id == document_id).order_by(DocumentPage.page)
        if start is not None:
            query = query.where(DocumentPage.page >= start, DocumentPage.page <= end)
        with self.sessions() as session:
            return [row.data for row in session.scalars(query)]

    def page(self, document_id: str, number: int) -> dict:
        with self.sessions() as session:
            row = session.get(DocumentPage, (document_id, number))
            if row is None:
                raise ServiceError(404, "Page not found.")
            return row.data

    def section_chapters(self, document_id: str) -> dict:
        """Newest chapter id per section, for the library's generation status."""
        with self.sessions() as session:
            rows = session.execute(select(ChapterRecord.section_id, ChapterRecord.id).where(
                ChapterRecord.document_id == document_id, ChapterRecord.origin == "generate",
                ChapterRecord.section_id.is_not(None)).order_by(ChapterRecord.created_at)).all()
        return {section: chapter for section, chapter in rows}

    def cached_chapter(self, document_id: str, section_id: str, genre: str | None = None,
                       difficulty: str | None = None, language: str | None = None) -> dict | None:
        """Newest chapter generated for the section; genre/difficulty/language narrow it when given."""
        query = select(ChapterRecord).where(ChapterRecord.document_id == document_id, ChapterRecord.section_id == section_id,
                                            ChapterRecord.origin == "generate")
        if genre:
            query = query.where(ChapterRecord.genre == genre)
        if difficulty:
            query = query.where(ChapterRecord.difficulty == difficulty)
        if language == "auto":  # rows from before the column existed are "auto"
            query = query.where((ChapterRecord.language == "auto") | ChapterRecord.language.is_(None))
        elif language:
            query = query.where(ChapterRecord.language == language)
        with self.sessions() as session:
            row = session.scalars(query.order_by(ChapterRecord.created_at.desc())).first()
            return snapshot(row) if row else None

    def story_bible(self, document_id: str) -> dict | None:
        with self.sessions() as session:
            row = session.get(StoryBibleRecord, document_id)
            return dict(row.bible) if row else None

    def save_story_bible(self, document_id: str, bible: dict) -> None:
        with self.sessions.begin() as session:
            row = session.get(StoryBibleRecord, document_id)
            if row is None:
                session.add(StoryBibleRecord(document_id=document_id, bible=bible))
            else:
                row.bible, row.updated_at = bible, datetime.now(timezone.utc)

    def section_summaries(self, document_id: str, section_ids: list) -> list:
        """Story summaries of already generated sections, in the order of section_ids (latest chapter wins)."""
        if not section_ids:
            return []
        with self.sessions() as session:
            rows = session.scalars(select(ChapterRecord).where(
                ChapterRecord.document_id == document_id, ChapterRecord.section_id.in_(section_ids),
                ChapterRecord.origin == "generate").order_by(ChapterRecord.created_at)).all()
            latest = {r.section_id: r for r in rows}
            return [{"section_id": sid, "title": latest[sid].draft.get("title", ""),
                     "summary": latest[sid].draft.get("story_summary") or ""}
                    for sid in section_ids if sid in latest and latest[sid].draft.get("story_summary")]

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

    def record_answer(self, chapter_id: str, quiz_id: str, selected_index: int, learner_id: str | None = None) -> dict:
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
                                learner_id=learner_id, quiz_id=quiz_id, concept_id=quiz["concept_id"],
                                selected_index=selected_index, correct=correct))
            session.flush()
            mastery = self._mastery(session, chapter.document_id, learner_id)
            return {"correct": correct, "feedback": quiz["explanation"], "mastery": mastery,
                    "chapter": snapshot(chapter)}

    @staticmethod
    def _mastery(session, document_id, learner_id=None):
        # Latest attempt per document/concept wins; no score accumulation. learner_id None = every learner (tests, tools).
        query = select(Attempt).where(Attempt.document_id == document_id)
        if learner_id is not None:
            query = query.where(Attempt.learner_id == learner_id)
        attempts = session.scalars(query.order_by(Attempt.id))
        return {attempt.concept_id: int(attempt.correct) for attempt in attempts}

    def mastery(self, document_id: str, learner_id: str | None = None) -> dict:
        with self.sessions() as session:
            return self._mastery(session, document_id, learner_id)
