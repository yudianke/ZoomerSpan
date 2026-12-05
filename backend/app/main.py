import asyncio
import hashlib
import logging
from contextlib import asynccontextmanager

from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, File, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from . import auth
from .auth import Identity, get_current_learner, get_identity
from .auth import access
from .config import Settings, cors_origin_regex
from .db import Database
from . import jobs
from .knowledge import install as install_knowledge
from .schemas import (AnswerRequest, AnswerResponse, BlockOut, Chapter, DocumentOut, DocumentSummary, ErrorResponse,
                      GenerateRequest, HealthResponse, RenameBody, LocateResponse, PageOut, Preferences, ReferenceOut, SectionGenerateResponse, SectionOut, UploadResponse,
                      LANG_PATTERN, SLUG_PATTERN, StoryOut, figure_out, public_chapter)
from .services import assets, cover as covers, hooks
from .services.documents import parse_document
from .services import locate as locate_service
from .services.knowledge_source import sections_chunk_source
from .services.library import Library, language_key, language_options
from .progress import router as progress_router
from .providers import install as install_providers
from .security import SecurityMiddleware
from .services.errors import ServiceError
from .services.pipeline import Pipeline
from .services.story_bible import StoryService
from .agents.bible import public_bible
from .quiz import create_router as create_quiz_router
from .quiz.service import prewarm as quiz_prewarm
from .quiz.bank import pick_panel
from .visuals.cast_router import install as install_cast

logging.basicConfig(level=logging.INFO, format="%(asctime)s.%(msecs)03d %(levelname)s %(name)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger(__name__)


def create_app(settings=None, *, agents=None, renderer=None):
    settings = settings or Settings.from_env()
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    database = Database(settings.database_url)
    pipeline = Pipeline(settings, agents, renderer)
    library = Library(database, pipeline)

    @asynccontextmanager
    async def lifespan(app):
        await run_in_threadpool(database.initialize)
        await app.state.jobs.start()
        yield
        await app.state.jobs.stop()
        await run_in_threadpool(database.close)

    app = FastAPI(title="ZoomerSpan API", version="1.0.0", lifespan=lifespan, dependencies=[Depends(access.guard)],
                  responses={code: {"model": ErrorResponse} for code in (400, 404, 413, 415, 422, 500, 502, 503, 504)})
    app.state.database, app.state.pipeline, app.state.settings = database, pipeline, settings
    quiz_router, quiz_store = create_quiz_router(database, settings)
    library.after_save = lambda record: quiz_prewarm(quiz_store, settings, record)  # question bank ready before the learner asks
    app.include_router(quiz_router)
    app.state.library = library
    jobs.setup(app, database=database, pipeline=pipeline, library=library)
    pipeline.story_service = StoryService(database, pipeline)
    install_cast(app, database, settings, pipeline)  # /api/documents/{id}/cast*
    app.state.cors_origin_regex = cors_origin_regex(settings)  # dev: any localhost port; production: CORS_ORIGINS only
    # Added before CORS so CORS stays outermost and 413/429 responses stay readable by the browser.
    app.add_middleware(SecurityMiddleware, max_upload_bytes=settings.max_upload_bytes)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_origin_regex=app.state.cors_origin_regex,
                       allow_credentials=True, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                       allow_headers=["Content-Type", "Authorization", "X-Admin-Token", "X-Learner-Id", "X-Timezone"],
                       expose_headers=["X-Search-Mode", "Retry-After"])
    app.include_router(progress_router)
    install_providers(app)
    auth.install(app)  # /api/auth/*; a no-op for everything else unless AUTH_ENABLED=true
    try:  # spaced repetition needs the `fsrs` package (see requirements.txt); the rest of the API works without it
        from .review import router as review_router
        app.include_router(review_router)
    except ImportError as error:
        log.warning("review disabled, missing dependency: %s", error)
    app.mount("/media", StaticFiles(directory=settings.media_dir, follow_symlink=False), name="media")

    @app.exception_handler(ServiceError)
    async def service_error(_, error):
        return JSONResponse(status_code=error.status_code, content={"detail": error.detail}, headers=error.headers)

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
    if getattr(app.state, "knowledge", None) is not None:  # index real sections instead of page-derived ids
        app.state.knowledge.chunk_source = sections_chunk_source(database)

    @app.get("/api/health", response_model=HealthResponse)
    async def health():
        return HealthResponse()

    async def ingest(file: UploadFile, identity: Identity) -> dict:
        try:
            content = await file.read(settings.max_upload_bytes + 1)
            log.info("upload input_bytes=%s", len(content))
            document_id = str(uuid4())
            parsed = await run_in_threadpool(parse_document, file.filename or "", content, settings, document_id)
            if settings.auth_enabled:  # shelf ownership: account id when logged in, else the anonymous learner id
                parsed["owner_id"] = identity.owner_id
                parsed["learner_id"] = identity.learner_id if identity.user else identity.anon_id
            document = await run_in_threadpool(database.add_document, parsed)
            log.info("upload document=%s output_pages=%s figures=%s sections=%s truncated=%s", document["id"],
                     len(document["pages"]), len(document["figures"]), len(document["sections"]), document["truncated"])
            await ingest_cover(document)
            summary = {k: v for k, v in document.items() if k != "pages"}
            await hooks.run_post_extract({"document": summary, "pages": document["pages"]})
            return document
        finally:
            await file.close()

    def cover_fields(document) -> dict:
        """cover_url/cover_color from the cached cover metadata (a file read, no rendering). A document whose cover was
        not analysed yet advertises the URL and renders lazily on the first request; a known "none" advertises nothing."""
        if not document.get("asset_key"):
            return {"cover_url": None, "cover_color": None}
        meta = covers.read_meta(settings, document["asset_key"])
        if meta is not None and meta["method"] == "none":
            return {"cover_url": None, "cover_color": None}
        return {"cover_url": f"/api/documents/{document['id']}/cover", "cover_color": meta["color"] if meta else None}

    async def ingest_cover(document):
        """Best-effort cover at upload time, so the shelf card has its colour at once. Never fails the upload."""
        if not document.get("asset_key"):
            return
        try:
            await asyncio.wait_for(run_in_threadpool(covers.ensure_cover, settings, document["asset_key"]), settings.cover_timeout_seconds)
        except Exception as error:  # noqa: BLE001 - the cover is decoration; the first GET .../cover retries
            log.warning("upload document=%s cover_failed error_type=%s", document["id"], type(error).__name__)

    async def job_states(document_id):
        """section_id -> (status, job_id) of the newest generate_section job for each section of this document."""
        out = {}
        for job in await app.state.jobs.list(None, "generate_section", 500):  # newest first
            if (job.get("dedupe_key") or "").startswith(f"{document_id}:"):
                out.setdefault(job["payload"].get("section_id"), (job["status"], job["id"]))
        return out

    async def document_out(document):
        status = library.statuses(document["id"], document["sections"], await job_states(document["id"]))
        sections = [SectionOut(**{k: v for k, v in s.items() if k not in ("start_pos", "end_pos")},
                               generation=status[s["id"]][0], chapter_id=status[s["id"]][1], job_id=status[s["id"]][2])
                    for s in document["sections"]]
        return DocumentOut(id=document["id"], document_id=document["id"], title=document["title"],
                           page_count=document["page_count"], processed_page_count=document.get("processed_pages") or document["page_count"],
                           truncated=document["truncated"], warnings=document["warnings"], outline_source=document["outline_source"],
                           created_at=document["created_at"], sections=sections, **cover_fields(document),
                           figures=[figure_out(f) for f in document["figures"]])

    @app.post("/api/upload", response_model=UploadResponse)
    async def upload(file: UploadFile = File(...), identity: Identity = Depends(get_identity)):
        document = await ingest(file, identity)
        return UploadResponse(document_id=document["id"], title=document["title"],
                              page_count=document["page_count"], truncated=document["truncated"])

    @app.post("/api/documents", response_model=DocumentOut)
    async def create_document(file: UploadFile = File(...), identity: Identity = Depends(get_identity)):
        document = await ingest(file, identity)
        return await document_out(await run_in_threadpool(database.document, document["id"]))

    @app.get("/api/documents", response_model=list[DocumentSummary])
    async def list_documents(archived: bool = False, identity: Identity = Depends(get_identity)):
        # With accounts on, a shelf shows the caller's own documents plus unowned ones (samples, legacy uploads).
        # ?archived=1 lists the removed (archived) documents instead.
        visible = (identity.owner_id, identity.anon_id) if settings.auth_enabled else None
        rows = await run_in_threadpool(database.documents, visible, archived)
        return [{**row, **cover_fields(row)} for row in rows]

    async def manage(document_id: UUID, action: str, fn):
        """Shared rule for archive/restore/rename. The app-level guard already answers 404 to a caller who cannot see the
        document; on top of that, unowned documents (samples, legacy uploads) are read-only when accounts are on."""
        did = str(document_id)
        row = await run_in_threadpool(database.access_row, did)
        if row is None:
            raise ServiceError(404, "Document not found.")
        if settings.auth_enabled and row[0] is None and row[1] is None:
            log.warning("library %s refused document=%s reason=unowned", action, did)
            raise ServiceError(403, "Sample documents cannot be changed.")
        out = await run_in_threadpool(fn, did)
        log.info("library %s document=%s", action, did)
        return {**out, **cover_fields(out)}

    @app.delete("/api/documents/{document_id}", response_model=DocumentSummary)
    async def archive_document(document_id: UUID):
        return await manage(document_id, "archive", lambda d: database.set_archived(d, True))

    @app.post("/api/documents/{document_id}/restore", response_model=DocumentSummary)
    async def restore_document(document_id: UUID):
        return await manage(document_id, "restore", lambda d: database.set_archived(d, False))

    @app.patch("/api/documents/{document_id}", response_model=DocumentSummary)
    async def rename_document(document_id: UUID, body: RenameBody):
        title = " ".join(body.title.split())
        if not title:
            raise ServiceError(422, "Title must not be empty.")
        return await manage(document_id, "rename", lambda d: database.rename_document(d, title))

    @app.get("/api/documents/{document_id}", response_model=DocumentOut)
    async def get_document(document_id: UUID):
        return await document_out(await run_in_threadpool(database.document, str(document_id)))

    @app.get("/api/documents/{document_id}/pages/{number}", response_model=PageOut)
    async def get_page(document_id: UUID, number: int):
        document = await run_in_threadpool(database.document, str(document_id))
        page = await run_in_threadpool(database.page, str(document_id), number)
        w, h = page.get("width"), page.get("height")
        frac = (lambda b: [round(b[0] / w, 4), round(b[1] / h, 4), round(b[2] / w, 4), round(b[3] / h, 4)]) if w and h else (lambda b: b)
        return PageOut(
            page=number, width=w, height=h, text_quality=page.get("text_quality"),
            image_url=f"/api/documents/{document_id}/pages/{number}/image" if document["asset_key"] else None,
            blocks=[BlockOut(type=b["type"], text=b["text"], bbox=frac(b["bbox"]), level=b.get("level"), figure_id=b.get("figure_id"))
                    for b in page["blocks"]],
            figures=[figure_out(f) for f in document["figures"] if f["page"] == number],
            references=[ReferenceOut(text=r["text"], label=r["label"], target_figure_id=r["target_figure_id"], context=r["context"])
                        for r in page["references"]])

    def file_response(path, media_type):
        return FileResponse(path, media_type=media_type, headers={
            "Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/documents/{document_id}/pages/{number}/image")
    async def page_image(document_id: UUID, number: int, scale: float = Query(1.5, ge=0.5, le=3.0)):
        document = await run_in_threadpool(database.document, str(document_id))
        if not document["asset_key"]:
            raise ServiceError(404, "This document has no page images.")
        path = await run_in_threadpool(assets.page_image, settings, document["asset_key"], number, scale)
        return file_response(path, "image/png")

    @app.get("/api/documents/{document_id}/cover")
    async def get_cover(document_id: UUID):
        """The document's own cover thumbnail (WebP, ~480 px wide). Looked up by document id only; 404 = no real cover."""
        document = await run_in_threadpool(database.document, str(document_id))
        if not document["asset_key"]:
            raise ServiceError(404, "This document has no cover.")
        try:
            meta = await asyncio.wait_for(run_in_threadpool(covers.ensure_cover, settings, document["asset_key"]),
                                          settings.cover_timeout_seconds)
        except asyncio.TimeoutError:
            log.warning("cover document=%s timeout=%ss", document_id, settings.cover_timeout_seconds)
            raise ServiceError(504, "The cover is taking too long to render. Please retry.") from None
        if meta is None:
            raise ServiceError(404, "This document has no cover.")
        return file_response(covers.cover_path(settings, document["asset_key"]), "image/webp")

    @app.get("/api/documents/{document_id}/story", response_model=StoryOut)
    async def get_story(document_id: UUID):
        """Public part of the series story bible: synopsis, module arc titles, character arcs. No spoilers."""
        await run_in_threadpool(database.document, str(document_id))
        bible = await run_in_threadpool(database.story_bible, str(document_id))
        return public_bible(bible)

    @app.get("/api/documents/{document_id}/locate", response_model=LocateResponse)
    async def locate(document_id: UUID, quote: str = Query(..., min_length=3, max_length=2000), page: int | None = Query(None, ge=1),
                     section_id: str | None = None):
        document = await run_in_threadpool(database.document, str(document_id))
        hit = await run_in_threadpool(locate_service.locate, settings, document, database, quote, page, section_id)
        w, h = hit["width"], hit["height"]
        return LocateResponse(page=hit["page"], method=hit["method"], width=w, height=h, bboxes_pt=hit["points"],
                              bboxes=[[round(b[0] / w, 4), round(b[1] / h, 4), round(b[2] / w, 4), round(b[3] / h, 4)] for b in hit["points"]])

    @app.get("/api/figures/{figure_id}")
    async def get_figure(figure_id: str):
        # Ids are "<document uuid>-<local id>": the figure is looked up in that document's own list, never by path.
        try:
            document_id = str(UUID(figure_id[:36]))
        except ValueError:
            raise ServiceError(404, "Figure not found.") from None
        document = await run_in_threadpool(database.document, document_id)
        figure = next((f for f in document["figures"] if f["id"] == figure_id), None)
        if figure is None or not document["asset_key"]:
            raise ServiceError(404, "Figure not found.")
        path, media = await run_in_threadpool(assets.figure_image, settings, document["asset_key"], figure)
        return file_response(path, media)

    @app.post("/api/documents/{document_id}/sections/{section_id}/generate",
              response_model=SectionGenerateResponse | Chapter, response_model_exclude_none=True)
    async def generate_section(document_id: UUID, section_id: str, prefs: Preferences | None = None, wait: bool = False):
        """Cached chapter -> `{status:"ready", chapter}`. Otherwise queue a `generate_section` job -> `{job_id, status}`.
        `?wait=true` generates inline and returns the Chapter itself (scripts, tests)."""
        prefs = prefs or Preferences()
        if wait:
            return await library.generate_section(str(document_id), section_id, prefs)
        document = await run_in_threadpool(database.document, str(document_id))
        if not any(s["id"] == section_id for s in document["sections"]):
            raise ServiceError(404, "Section not found.")
        if not prefs.regenerate:
            lang = language_key(language_options(prefs.output_language, prefs.keep_terms_in_source_language))
            cached = await run_in_threadpool(library.cached, str(document_id), section_id, prefs.genre, prefs.difficulty, lang)
            if cached:
                return SectionGenerateResponse(status="ready", chapter=public_chapter(cached, library.figure_index(document)))
        key = f"{document_id}:{section_id}:{hashlib.sha1(f'{prefs.genre}|{prefs.difficulty}|{prefs.output_language}|{prefs.keep_terms_in_source_language}'.encode()).hexdigest()[:8]}"
        payload = {"document_id": str(document_id), "section_id": section_id, "genre": prefs.genre,
                   "difficulty": prefs.difficulty, "regenerate": prefs.regenerate,
                   "output_language": prefs.output_language,
                   "keep_terms_in_source_language": prefs.keep_terms_in_source_language}
        job_id = await app.state.jobs.enqueue("generate_section", payload, key)
        job = await app.state.jobs.get(job_id)
        return SectionGenerateResponse(status=job["status"], job_id=job_id)

    @app.get("/api/documents/{document_id}/sections/{section_id}/generate", response_model=Chapter)
    async def get_generated_section(document_id: UUID, section_id: str, genre: str | None = Query(None, pattern=SLUG_PATTERN), difficulty: str | None = Query(None, pattern=SLUG_PATTERN),
                                    output_language: str | None = Query(None, pattern=LANG_PATTERN), keep_terms_in_source_language: bool = True):
        document = await run_in_threadpool(database.document, str(document_id))
        lang = language_key(language_options(output_language, keep_terms_in_source_language)) if output_language else None
        cached = await run_in_threadpool(library.cached, str(document_id), section_id, genre, difficulty, lang)
        if cached is None:
            raise ServiceError(404, "This section has not been generated for these preferences.")
        return public_chapter(cached, library.figure_index(document))

    @app.post("/api/generate", response_model=Chapter)
    async def generate(request: GenerateRequest, http: Request):
        await run_in_threadpool(access.require_document, http, request.document_id)
        # Legacy entry point: always generates; defaults to the first section.
        return await library.generate(str(request.document_id), request.section_id, request.genre, request.difficulty,
                                      language=language_options(request.output_language, request.keep_terms_in_source_language))

    @app.post("/api/answer", response_model=AnswerResponse)
    async def answer(request: AnswerRequest, http: Request, learner: str = Depends(get_current_learner)):
        known = await run_in_threadpool(database.chapter, str(request.chapter_id))
        await run_in_threadpool(access.require_document, http, known["document_id"])
        # Commit before any external generation. A failed continuation must not lose the attempt.
        result = await run_in_threadpool(database.record_answer, str(request.chapter_id), request.quiz_id, request.selected_index, learner)
        previous = result["chapter"]
        concept = next((c for c in previous["concepts"] if c["id"] == previous["draft"]["quiz"]["concept_id"]), None) or {}
        try:  # quiz_attempts feeds the future review feature; never block grading on it
            await run_in_threadpool(lambda: quiz_store.record_attempt(
                learner, previous["draft"]["quiz"]["concept_id"], result["correct"], request.quiz_id,
                chapter_id=str(request.chapter_id), session_id="checkpoint"))
        except Exception as exc:
            log.warning("quiz_attempt record failed error_type=%s", type(exc).__name__)
        source = {"concept_id": concept.get("id"), "explanation": result["feedback"], "source_page": concept.get("source_page"),
                  "section_id": concept.get("section_id"), "source_excerpt": concept.get("source_excerpt"),
                  "panel_id": pick_panel(previous["draft"]["panels"], {"concept_id": concept.get("id"), "prompt": previous["draft"]["quiz"]["question"], "explanation": result["feedback"]})}
        feedback = {"kind": "advancement" if result["correct"] else "remediation",
                    "concept_id": previous["draft"]["quiz"]["concept_id"], "quiz_id": request.quiz_id,
                    "selected_index": request.selected_index, "correct": result["correct"],
                    "explanation": result["feedback"], "mastery": result["mastery"]}
        try:
            chapter = await library.generate(previous["document_id"], previous.get("section_id"), previous["genre"],
                                             previous["difficulty"], previous=previous, feedback=feedback, origin="answer")
        except ServiceError as error:
            raise ServiceError(error.status_code, "Your answer was saved, but continuation generation failed. " + error.detail) from None
        mastery = await run_in_threadpool(database.mastery, previous["document_id"], learner)
        return AnswerResponse(correct=result["correct"], feedback=result["feedback"], mastery=mastery, next_chapter=chapter, **source)

    return app


app = create_app()
