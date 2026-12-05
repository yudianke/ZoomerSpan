import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import JSON, ForeignKey, Integer, String, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env.local")
DATA = ROOT / os.getenv("ZOOMER_DATA_DIR", "data")
DATA.mkdir(parents=True, exist_ok=True)
ASSETS = DATA / "assets"
ASSETS.mkdir(exist_ok=True)
engine = create_engine(f"sqlite:///{DATA / 'zoomerspan.sqlite3'}")


@event.listens_for(engine, "connect")
def configure_sqlite(connection, _):
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")


Session = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]
    digest: Mapped[str]
    sample: Mapped[bool]
    pages: Mapped[list] = mapped_column(JSON)
    chapters: Mapped[list] = mapped_column(JSON)


class Episode(Base):
    __tablename__ = "episodes"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    chapter: Mapped[int]
    preferences: Mapped[dict] = mapped_column(JSON)
    predecessor: Mapped[str | None] = mapped_column(ForeignKey("episodes.id"))
    cache_key: Mapped[str] = mapped_column(String, unique=True)
    stage: Mapped[str]
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None]
    payload: Mapped[dict | None] = mapped_column(JSON)


class Learning(Base):
    __tablename__ = "learning"
    episode_id: Mapped[str] = mapped_column(ForeignKey("episodes.id"), primary_key=True)
    panel: Mapped[int] = mapped_column(default=1)
    furthest: Mapped[int] = mapped_column(default=0)
    bookmark: Mapped[int | None]
    attempts: Mapped[list] = mapped_column(JSON, default=list)
