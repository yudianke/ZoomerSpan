"""Paths are anchored to backend/, never the process working directory."""
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def absolute_path(value: str | Path) -> Path:
    path = Path(value).expanduser()
    return (path if path.is_absolute() else BACKEND_ROOT / path).resolve()


LOCAL_ORIGIN_REGEX = r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"


def cors_origin_regex(settings) -> str | None:
    """Development (demo mode, or ENV not set to production) accepts the frontend on any localhost port;
    production uses the CORS_ORIGINS whitelist only."""
    production = os.getenv("ENV", "").lower() == "production"
    return None if production and settings.app_mode != "demo" else LOCAL_ORIGIN_REGEX


@dataclass
class Settings:
    app_mode: str = "demo"
    database_url: str = "sqlite:///data/zoomerspan.db"
    media_dir: Path = field(default_factory=lambda: BACKEND_ROOT / "media")
    cors_origins: tuple[str, ...] = ("http://localhost:3000",)
    generation_timeout_seconds: float = 90
    visual_timeout_seconds: float = 120
    agent_cache_dir: Path = field(default_factory=lambda: BACKEND_ROOT / "data/agent_cache")
    agent_cache_enabled: bool = True
    agent_cache_namespace: str = "v5-story-en"
    # Document ingestion. A whole textbook (hundreds of pages) must be extractable; generation is per section.
    max_upload_bytes: int = 50 * 1024 * 1024
    max_pdf_pages: int = 600
    extract_timeout_seconds: float = 90
    cover_timeout_seconds: float = 20  # picking and rendering one cover; a slower file answers 504 and keeps rendering in the background
    max_figures: int = 600
    chunk_max_chars: int = 20_000  # one LLM call; Task 2 rejects >60,000 chars
    min_section_words: int = 80
    # PDFs are parsed in a killable child process (SEC-11): a hostile page cannot pin a server thread.
    extract_subprocess: bool = True
    extract_hard_timeout_seconds: float = 120  # whole child process, plus the OCR budget when OCR is enabled
    extract_processes: int = 2  # concurrent extraction children
    extract_memory_mb: int = 3072  # RLIMIT_AS for the child (Linux only)
    max_section_words: int = 1500  # longer sections are split into balanced parts of roughly this size
    assets_dir: Path = field(default_factory=lambda: BACKEND_ROOT / "data/assets")
    # OCR for scanned or garbled-font pages (services/ocr.py). Off by default. llm = vision model through the OpenAI-compatible
    # gateway (LLM_BASE_URL, LLM_API_KEY, OCR_MODEL); tesseract = local binary if installed.
    ocr_provider: str = "off"
    ocr_model: str = ""
    ocr_max_pages: int | None = None  # OCR pages per document (cache hits count); None = engine default, see ocr_page_limit
    ocr_dpi: int = 150
    ocr_timeout_seconds: float = 90  # per page
    ocr_workers: int = 3
    ocr_lang: str = "eng"
    ocr_min_text_quality: float = 0.9  # text layer below this (0-1) is treated as garbled and re-read by OCR
    # Optional accounts (backend/app/auth). Off by default: the anonymous X-Learner-Id flow is unchanged.
    auth_enabled: bool = False
    auth_session_days: int = 30
    auth_cookie_name: str = "zs_session"
    auth_cookie_secure: bool = False  # set true behind HTTPS
    auth_min_password_length: int = 8
    auth_login_max_attempts: int = 5  # failed logins per IP+email per window; the per-IP cap is 6x
    auth_register_max_per_window: int = 10
    auth_rate_window_seconds: float = 900

    def __post_init__(self):
        if self.app_mode not in {"demo", "live"}:
            raise ValueError("APP_MODE must be demo or live")
        if min(self.generation_timeout_seconds, self.visual_timeout_seconds) <= 0:
            raise ValueError("Generation timeouts must be positive")
        if "*" in self.cors_origins:
            if self.app_mode == "live" or self.auth_enabled:  # credentials=True + '*' would reflect any origin
                raise ValueError("CORS_ORIGINS must list explicit origins, not '*', when APP_MODE=live or AUTH_ENABLED=true")
            logging.getLogger(__name__).warning("CORS_ORIGINS contains '*': any website can call this API from a browser")
        self.ocr_provider = (self.ocr_provider or "off").strip().lower()
        if min(self.ocr_max_pages or 1, self.ocr_dpi, self.ocr_timeout_seconds, self.ocr_workers) <= 0 or not 0 <= self.ocr_min_text_quality <= 1:
            raise ValueError("OCR limits must be positive and OCR_MIN_TEXT_QUALITY within 0-1")
        self.media_dir = absolute_path(self.media_dir)
        self.agent_cache_dir = absolute_path(self.agent_cache_dir)
        self.assets_dir = absolute_path(self.assets_dir)
        if min(self.max_upload_bytes, self.max_pdf_pages, self.extract_timeout_seconds, self.cover_timeout_seconds, self.max_figures,
               self.chunk_max_chars, self.min_section_words, self.max_section_words,
               self.extract_hard_timeout_seconds, self.extract_processes) <= 0 or self.chunk_max_chars > 55_000:
            raise ValueError("Document limits must be positive and CHUNK_MAX_CHARS at most 55000")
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
        private_directories += [self.agent_cache_dir, self.assets_dir]
        private_paths = source_roots + private_directories
        if url.database and url.database != ":memory:":
            private_paths.append(Path(url.database))
        if (any(path == self.media_dir or path.is_relative_to(self.media_dir) for path in private_paths)
                or any(self.media_dir.is_relative_to(path) for path in private_directories)):
            raise ValueError("MEDIA_DIR must be a dedicated directory outside private data and source roots")

    @property
    def ocr_page_limit(self) -> int:
        """OCR_MAX_PAGES when set; otherwise tesseract (local, free) covers a whole textbook and paid engines stay small."""
        if self.ocr_max_pages:
            return self.ocr_max_pages
        return 600 if (self.ocr_provider or "off").lower() == "tesseract" else 20

    @classmethod
    def from_env(cls):
        load_dotenv(BACKEND_ROOT / ".env", override=False)
        # environment > data/settings.json > preset: fills os.environ (incl. APP_MODE) for the provider modules.
        from .providers import apply_environment, store
        apply_environment(store.load())
        return cls(
            app_mode=os.getenv("APP_MODE", "demo"),
            database_url=os.getenv("DATABASE_URL", "sqlite:///data/zoomerspan.db"),
            media_dir=Path(os.getenv("MEDIA_DIR", "media")),
            cors_origins=tuple(s.strip() for s in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if s.strip()),
            generation_timeout_seconds=float(os.getenv("GENERATION_TIMEOUT_SECONDS", "90")),
            visual_timeout_seconds=float(os.getenv("VISUAL_TIMEOUT_SECONDS", "120")),
            agent_cache_dir=Path(os.getenv("AGENT_CACHE_DIR", "data/agent_cache")),
            agent_cache_enabled=os.getenv("AGENT_CACHE_ENABLED", "true").lower() == "true",
            agent_cache_namespace=os.getenv("AGENT_CACHE_NAMESPACE", "v5-story-en"),
            max_upload_bytes=int(float(os.getenv("MAX_UPLOAD_MB", "50")) * 1024 * 1024),
            max_pdf_pages=int(os.getenv("MAX_PDF_PAGES", "600")),
            extract_timeout_seconds=float(os.getenv("EXTRACT_TIMEOUT_SECONDS", "90")),
            cover_timeout_seconds=float(os.getenv("COVER_TIMEOUT_SECONDS", "20")),
            max_figures=int(os.getenv("MAX_FIGURES", "600")),
            chunk_max_chars=int(os.getenv("CHUNK_MAX_CHARS", "20000")),
            min_section_words=int(os.getenv("MIN_SECTION_WORDS", "80")),
            max_section_words=int(os.getenv("MAX_SECTION_WORDS", "1500")),
            extract_subprocess=os.getenv("EXTRACT_SUBPROCESS", "true").lower() != "false",
            extract_hard_timeout_seconds=float(os.getenv("EXTRACT_HARD_TIMEOUT_SECONDS", "120")),
            extract_processes=int(os.getenv("EXTRACT_PROCESSES", "2")),
            extract_memory_mb=int(os.getenv("EXTRACT_MEMORY_MB", "3072")),
            assets_dir=Path(os.getenv("ASSETS_DIR", "data/assets")),
            ocr_provider=os.getenv("OCR_PROVIDER", "off"),
            ocr_model=os.getenv("OCR_MODEL", ""),
            ocr_max_pages=int(os.getenv("OCR_MAX_PAGES") or 0) or None,
            ocr_dpi=int(os.getenv("OCR_DPI", "150")),
            ocr_timeout_seconds=float(os.getenv("OCR_TIMEOUT_SECONDS", "90")),
            ocr_workers=int(os.getenv("OCR_WORKERS", "3")),
            ocr_lang=os.getenv("OCR_LANG", "eng"),
            ocr_min_text_quality=float(os.getenv("OCR_MIN_TEXT_QUALITY", "0.9")),
            auth_enabled=os.getenv("AUTH_ENABLED", "false").lower() == "true",
            auth_session_days=int(os.getenv("AUTH_SESSION_DAYS", "30")),
            auth_cookie_secure=os.getenv("AUTH_COOKIE_SECURE", "false").lower() == "true",
            auth_login_max_attempts=int(os.getenv("AUTH_LOGIN_MAX_ATTEMPTS", "5")),
            auth_rate_window_seconds=float(os.getenv("AUTH_RATE_WINDOW_SECONDS", "900")),
        )


def quiz_pass_threshold() -> float:
    """Single source for the quiz pass mark (0-1): env QUIZ_PASS_THRESHOLD, default 0.7. Used by quiz and progress."""
    try:
        return min(1.0, max(0.0, float(os.getenv("QUIZ_PASS_THRESHOLD", "0.7"))))
    except ValueError:
        return 0.7
