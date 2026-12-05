import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from .config import Settings
from .db import Database
from .schemas import AnswerRequest, AnswerResponse, Chapter, ErrorResponse, GenerateRequest, HealthResponse, UploadResponse, public_chapter
from .services.documents import MAX_UPLOAD_BYTES, parse_document
from .services.errors import ServiceError
from .services.pipeline import Pipeline
from .quiz import create_router as create_quiz_router
from .quiz.bank import pick_panel

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger(__name__)


def create_app(settings=None, *, agents=None, renderer=None):
    settings = settings or Settings.from_env()
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    database = Database(settings.database_url)
    pipeline = Pipeline(settings, agents, renderer)

    @asynccontextmanager
    async def lifespan(app):
        await run_in_threadpool(database.initialize)
        yield
        await run_in_threadpool(database.close)

    app = FastAPI(title="ZoomerSpan API", version="1.0.0", lifespan=lifespan,
                  responses={code: {"model": ErrorResponse} for code in (400, 404, 413, 415, 422, 500, 502, 503, 504)})
    app.state.database, app.state.pipeline, app.state.settings = database, pipeline, settings
    quiz_router, quiz_store = create_quiz_router(database, settings)
    app.include_router(quiz_router)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                       allow_credentials=False, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
    app.mount("/media", StaticFiles(directory=settings.media_dir, follow_symlink=False), name="media")

    @app.exception_handler(ServiceError)
    async def service_error(_, error):
        return JSONResponse(status_code=error.status_code, content={"detail": error.detail})

    @app.exception_handler(RequestValidationError)
    async def request_error(_, error):
        # Never echo request values, source text, or Pydantic context in an error.
        return JSONResponse(status_code=422, content={"detail": "Invalid request. Check required fields, UUIDs, and integer answer indices."})

    @app.exception_handler(HTTPException)
    async def http_error(_, error):
        detail = error.detail if isinstance(error.detail, str) else "Invalid HTTP request."
        return JSONResponse(status_code=error.status_code, content={"detail": detail}, headers=error.headers)

    @app.exception_handler(Exception)
    async def unexpected_error(_, error):
        log.error("request_failed error_type=%s", type(error).__name__)
        return JSONResponse(status_code=500, content={"detail": "An internal error occurred. Please retry."})

    @app.get("/api/health", response_model=HealthResponse)
    async def health():
        return HealthResponse()

    @app.post("/api/upload", response_model=UploadResponse)
    async def upload(file: UploadFile = File(...)):
        try:
            content = await file.read(MAX_UPLOAD_BYTES + 1)
            log.info("upload input_bytes=%s", len(content))
            parsed = await run_in_threadpool(parse_document, file.filename or "", content)
            document = await run_in_threadpool(database.add_document, parsed)
            log.info("upload document=%s output_pages=%s truncated=%s", document["id"], len(document["pages"]), document["truncated"])
            return UploadResponse(document_id=document["id"], title=document["title"],
                                  page_count=document["page_count"], truncated=document["truncated"])
        finally:
            await file.close()

    @app.post("/api/generate", response_model=Chapter)
    async def generate(request: GenerateRequest):
        document = await run_in_threadpool(database.document, str(request.document_id))
        record = await pipeline.generate(document, request.genre, request.difficulty)
        chapter = public_chapter(record)
        await run_in_threadpool(database.add_chapter, record)
        return chapter

    @app.post("/api/answer", response_model=AnswerResponse)
    async def answer(request: AnswerRequest):
        # Commit before any external generation. A failed continuation must not lose the attempt.
        result = await run_in_threadpool(database.record_answer, str(request.chapter_id), request.quiz_id, request.selected_index)
        previous = result["chapter"]
        concept = next((c for c in previous["concepts"] if c["id"] == previous["draft"]["quiz"]["concept_id"]), None) or {}
        try:  # quiz_attempts feeds the future review feature; never block grading on it
            await run_in_threadpool(lambda: quiz_store.record_attempt(
                request.user_id or "demo", previous["draft"]["quiz"]["concept_id"], result["correct"], request.quiz_id,
                chapter_id=str(request.chapter_id), session_id="checkpoint"))
        except Exception as exc:
            log.warning("quiz_attempt record failed error_type=%s", type(exc).__name__)
        source = {"concept_id": concept.get("id"), "explanation": result["feedback"], "source_page": concept.get("source_page"),
                  "section_id": concept.get("section_id"), "source_excerpt": concept.get("source_excerpt"),
                  "panel_id": pick_panel(previous["draft"]["panels"], {"concept_id": concept.get("id"), "prompt": previous["draft"]["quiz"]["question"], "explanation": result["feedback"]})}
        document = await run_in_threadpool(database.document, previous["document_id"])
        feedback = {"kind": "advancement" if result["correct"] else "remediation",
                    "concept_id": previous["draft"]["quiz"]["concept_id"], "quiz_id": request.quiz_id,
                    "selected_index": request.selected_index, "correct": result["correct"],
                    "explanation": result["feedback"], "mastery": result["mastery"]}
        try:
            record = await pipeline.generate(document, previous["genre"], previous["difficulty"], previous, feedback)
        except ServiceError as error:
            raise ServiceError(error.status_code, "Your answer was saved, but continuation generation failed. " + error.detail) from None
        chapter = public_chapter(record)
        await run_in_threadpool(database.add_chapter, record)
        mastery = await run_in_threadpool(database.mastery, previous["document_id"])
        return AnswerResponse(correct=result["correct"], feedback=result["feedback"], mastery=mastery, next_chapter=chapter, **source)

    return app


app = create_app()
