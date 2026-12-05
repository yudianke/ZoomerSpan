import logging
from contextlib import asynccontextmanager
from dataclasses import replace

from fastapi import FastAPI, File, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from .config import Settings
from .db import Database
from .knowledge import install as install_knowledge
from .progress import router as progress_router
from .schemas import AnswerRequest, AnswerResponse, Chapter, ErrorResponse, GenerateRequest, HealthResponse, UploadResponse, public_chapter
from .services.documents import MAX_UPLOAD_BYTES, parse_document
from .services.errors import ServiceError
from .services.pipeline import Pipeline
from .visuals.cast_router import install as install_cast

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
                  responses={code: {"model": ErrorResponse} for code in (400, 404, 413, 415, 422, 429, 500, 502, 503, 504)})
    app.state.database, app.state.pipeline, app.state.settings = database, pipeline, settings
    # Gemini's text-only profile retains cast editing and offline portraits, but
    # must not activate paid reference generation even if an OpenAI key exists.
    cast_settings = replace(settings, app_mode="demo") if settings.text_provider == "gemini" else settings
    install_cast(app, database, cast_settings, pipeline)  # /api/documents/{id}/cast*
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                       allow_credentials=False, allow_methods=["GET", "POST", "PUT"], allow_headers=["Content-Type", "X-Learner-Id", "X-Timezone"])
    app.include_router(progress_router)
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

    install_knowledge(app)
    if settings.text_provider == "gemini":
        # Install does no model calls. Set the optional graph/search layer to its
        # offline mode before accepting requests, including background autoindex.
        # If initialization failed, fail startup rather than allow the lazy API
        # initializer to select an unrelated paid provider later.
        from .knowledge import Knowledge, set_default
        kg = app.state.knowledge
        if kg is None:
            kg = Knowledge(database, settings, embedder=None, use_llm=False)
            app.state.knowledge = kg
        kg.embedder, kg.use_llm = None, False
        set_default(kg)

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
        return AnswerResponse(correct=result["correct"], feedback=result["feedback"], mastery=mastery, next_chapter=chapter)

    return app


app = create_app()
