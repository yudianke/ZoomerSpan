"""Paths are anchored to backend/, never the process working directory."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def absolute_path(value: str | Path) -> Path:
    path = Path(value).expanduser()
    return (path if path.is_absolute() else BACKEND_ROOT / path).resolve()


@dataclass
class Settings:
    app_mode: str = "demo"
    text_provider: str = "openai"
    database_url: str = "sqlite:///data/zoomerspan.db"
    media_dir: Path = field(default_factory=lambda: BACKEND_ROOT / "media")
    cors_origins: tuple[str, ...] = ("http://localhost:3000",)
    generation_timeout_seconds: float = 90
    visual_timeout_seconds: float = 120
    agent_cache_dir: Path = field(default_factory=lambda: BACKEND_ROOT / "data/agent_cache")
    agent_cache_enabled: bool = True
    agent_cache_namespace: str = "v1"

    def __post_init__(self):
        if self.app_mode not in {"demo", "live"}:
            raise ValueError("APP_MODE must be demo or live")
        if self.text_provider not in {"openai", "gemini"}:
            raise ValueError("TEXT_PROVIDER must be openai or gemini")
        if min(self.generation_timeout_seconds, self.visual_timeout_seconds) <= 0:
            raise ValueError("Generation timeouts must be positive")
        self.media_dir = absolute_path(self.media_dir)
        self.agent_cache_dir = absolute_path(self.agent_cache_dir)
        url = make_url(self.database_url)
        if url.drivername != "sqlite":
            raise ValueError("This MVP supports SQLite DATABASE_URL only")
        if url.database and url.database != ":memory:":
            url = url.set(database=str(absolute_path(url.database)))
        self.database_url = url.render_as_string(hide_password=False)
        # A misconfigured static mount must never expose source, uploads, or private data.
        source_roots = [BACKEND_ROOT, BACKEND_ROOT.parent]
        private_directories = [BACKEND_ROOT / name for name in ("app", "tests", "uploads", ".venv", "data", "visual_raw")]
        private_directories += [BACKEND_ROOT.parent / name for name in (".git", ".codex", ".agents", "frontend", "docs", "assets")]
        private_directories.append(self.agent_cache_dir)
        private_paths = source_roots + private_directories
        if url.database and url.database != ":memory:":
            private_paths.append(Path(url.database))
        if (any(path == self.media_dir or path.is_relative_to(self.media_dir) for path in private_paths)
                or any(self.media_dir.is_relative_to(path) for path in private_directories)):
            raise ValueError("MEDIA_DIR must be a dedicated directory outside private data and source roots")

    @classmethod
    def from_env(cls):
        load_dotenv(BACKEND_ROOT / ".env", override=False)
        return cls(
            app_mode=os.getenv("APP_MODE", "demo"),
            text_provider=os.getenv("TEXT_PROVIDER", "openai"),
            database_url=os.getenv("DATABASE_URL", "sqlite:///data/zoomerspan.db"),
            media_dir=Path(os.getenv("MEDIA_DIR", "media")),
            cors_origins=tuple(s.strip() for s in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if s.strip()),
            generation_timeout_seconds=float(os.getenv("GENERATION_TIMEOUT_SECONDS", "90")),
            visual_timeout_seconds=float(os.getenv("VISUAL_TIMEOUT_SECONDS", "120")),
            agent_cache_dir=Path(os.getenv("AGENT_CACHE_DIR", "data/agent_cache")),
            agent_cache_enabled=os.getenv("AGENT_CACHE_ENABLED", "true").lower() == "true",
            agent_cache_namespace=os.getenv("AGENT_CACHE_NAMESPACE", "v1"),
        )
