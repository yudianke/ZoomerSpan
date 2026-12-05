import asyncio
import hashlib
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from openai import APIStatusError
from sqlalchemy import select

from .contracts import EpisodeRequest, QuizSubmission, ReadingUpdate
from .db import ASSETS, ROOT, Base, Document, Episode, Learning, Session, engine
from .demo import DEMO_DIR, DEMO_ID, load_demo
from .documents import extract
from .pipeline import IMAGE_MODEL, QUALITY, TEXT_MODEL, Provider, generate

log = logging.getLogger(__name__)
tasks = set()
job_lock = asyncio.Lock()
terminal = {"ready", "failed"}


@asynccontextmanager
async def lifespan(_):
    Base.metadata.create_all(engine)
    with Session.begin() as db:
        for job in db.scalars(select(Episode).where(Episode.stage.not_in(terminal))):
            job.stage, job.error = "failed", "The server restarted. Start generation again to retry."
    yield
    for task in list(tasks):
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="ZoomerSpan", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=[os.getenv("ZOOMER_FRONTEND_ORIGIN", "http://localhost:3000")],
    allow_methods=["GET", "POST", "PATCH"], allow_headers=["Content-Type"],
)


def require(db, model, identifier):
    item = db.get(model, identifier)
    if item is None:
        raise HTTPException(404, "Item not found.")
    return item


def document_view(doc):
    return {"id": doc.id, "name": doc.name, "sample": doc.sample, "chapters": doc.chapters}


def status(job):
    return {"id": job.id, "stage": job.stage, "progress": job.progress, "error": job.error}


def public_storyboard(board):
    return {**board, "quiz": [
        {key: value for key, value in question.items() if key not in {"correct", "explanation"}}
        for question in board["quiz"]
    ]}


def episode_view(db, job, detail=False):
    doc = require(db, Document, job.document_id)
    progress = db.get(Learning, job.id)
    payload = job.payload
    board = payload["storyboard"] if payload else None
    chapter = doc.chapters[job.chapter]
    view = {**status(job), "document_id": doc.id, "source": doc.name, "sample": doc.sample,
            "chapter": job.chapter, "offline_demo": job.id == DEMO_ID, "title": board["title"] if board else chapter["title"],
            "preferences": job.preferences, "predecessor": job.predecessor,
            "learning": {"panel": progress.panel, "furthest": progress.furthest,
                         "bookmark": progress.bookmark, "attempts": progress.attempts}
            if progress else {"panel": 1, "furthest": 0, "bookmark": None, "attempts": []}}
    if detail and board:
        view["payload"] = {**payload, "storyboard": public_storyboard(board)}
    return view


def register(name, raw, sample=False):
    digest = hashlib.sha256(raw).hexdigest()
    identifier = hashlib.sha256(f"{name}:{sample}:{digest}".encode()).hexdigest()[:24]
    with Session.begin() as db:
        existing = db.get(Document, identifier)
        if existing:
            return document_view(existing)
        try:
            pages, chapters = extract(name, raw)
        except Exception as exc:
            raise HTTPException(422, str(exc) if isinstance(exc, ValueError) else "The document could not be read.") from exc
        doc = Document(id=identifier, name=name, digest=digest, sample=sample, pages=pages, chapters=chapters)
        db.add(doc)
        return document_view(doc)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/documents")
def upload(file: UploadFile = File(...), permission: bool = Form(False)):
    if not permission:
        raise HTTPException(422, "Confirm that you have permission to adapt this material.")
    raw = file.file.read(20 * 1024 * 1024 + 1)
    if len(raw) > 20 * 1024 * 1024:
        raise HTTPException(413, "Uploads are limited to 20 MB.")
    return register(Path(file.filename or "notes.txt").name, raw)


@app.post("/sample")
def sample():
    path = ROOT / "sample" / "gradient-descent.txt"
    return register(path.name, path.read_bytes(), True)


@app.post("/demo")
async def demo():
    try:
        async with job_lock:
            job = load_demo()
    except (OSError, ValueError) as exc:
        log.warning("Offline demo package could not load (%s)", type(exc).__name__)
        raise HTTPException(503, "The offline demo package could not be loaded.") from exc
    return status(job)


@app.get("/documents")
def documents():
    with Session() as db:
        return [document_view(doc) for doc in db.scalars(select(Document).where(Document.id != DEMO_ID))]


@app.get("/episodes")
def episodes():
    with Session() as db:
        return [episode_view(db, job) for job in db.scalars(select(Episode))]


@app.get("/episodes/{identifier}")
def episode(identifier: str):
    with Session() as db:
        return episode_view(db, require(db, Episode, identifier), detail=True)


@app.get("/episodes/{identifier}/sources/{page_number}")
def source_page(identifier: str, page_number: int):
    with Session() as db:
        job = require(db, Episode, identifier)
        if job.stage != "ready" or job.id == DEMO_ID:
            raise HTTPException(404, "Source page unavailable.")
        doc = require(db, Document, job.document_id)
        chapter = doc.chapters[job.chapter]
        if not chapter["start"] <= page_number <= chapter["end"]:
            raise HTTPException(404, "Source page unavailable.")
        return {"source": doc.name, "page": page_number, "text": doc.pages[page_number - 1]["text"]}


async def run_job(identifier, pages, prefs, previous):
    async def report(stage, progress):
        with Session.begin() as db:
            job = db.get(Episode, identifier)
            job.stage, job.progress = stage, progress

    try:
        folder = ASSETS / identifier
        provider = Provider()
        async with provider.client:
            payload = await generate(pages, prefs, previous, folder, report, provider)
        output = folder / "storyboard.json"
        export = public_storyboard(payload["storyboard"])
        output.write_text(json.dumps(export, ensure_ascii=False, indent=2), encoding="utf-8")
        with Session.begin() as db:
            job = db.get(Episode, identifier)
            job.payload, job.stage, job.progress = payload, "ready", 100
    except Exception as exc:
        log.warning("Generation %s failed (%s)", identifier, type(exc).__name__)
        if isinstance(exc, APIStatusError) and (
            exc.type == "insufficient_quota" or exc.code in {"insufficient_quota", "credit_balance_exhausted"}
        ):
            message = "The OpenAI project has insufficient API quota. Check its billing balance and spend limits."
        elif isinstance(exc, APIStatusError) and exc.status_code == 429:
            message = "OpenAI rate-limited generation. Wait briefly and retry this episode."
        elif isinstance(exc, APIStatusError):
            message = f"OpenAI returned HTTP {exc.status_code}. Check project billing, limits and model access."
        elif isinstance(exc, ValueError):
            message = str(exc)
        else:
            message = "Generation failed while connecting to the provider or writing output. Try again."
        with Session.begin() as db:
            job = db.get(Episode, identifier)
            job.stage, job.error = "failed", message


@app.post("/episodes")
async def create_episode(body: EpisodeRequest):
    async with job_lock:
        with Session.begin() as db:
            doc = require(db, Document, body.document_id)
            if doc.id == DEMO_ID:
                raise HTTPException(422, "Open this pre-generated episode with the offline demo button.")
            if body.chapter >= len(doc.chapters):
                raise HTTPException(422, "Choose a chapter from this document.")
            chapter = doc.chapters[body.chapter]
            pages = doc.pages[chapter["start"] - 1:chapter["end"]]
            if sum(len(page["text"]) for page in pages) > 100_000:
                raise HTTPException(422, "This chapter is too long. Upload a shorter excerpt.")
            previous = None
            if body.predecessor:
                prior = require(db, Episode, body.predecessor)
                if prior.stage != "ready" or prior.document_id != doc.id or prior.chapter >= body.chapter:
                    raise HTTPException(422, "Choose a completed earlier chapter from the same document.")
                learning = db.get(Learning, prior.id)
                missed = learning.attempts[-1]["missed"] if learning and learning.attempts else []
                previous = {"world": prior.payload["world"], "events": prior.payload["storyboard"]["continuity"],
                            "known_concepts": [c["name"] for c in prior.payload["knowledge"]["concepts"]],
                            "review_concepts": missed}
            prefs = body.preferences.model_dump()
            key = hashlib.sha256(json.dumps(
                [doc.id, body.chapter, prefs, body.predecessor, previous, TEXT_MODEL, IMAGE_MODEL, QUALITY, 2],
                sort_keys=True,
            ).encode()).hexdigest()
            job = db.scalar(select(Episode).where(Episode.cache_key == key))
            if job and job.stage != "failed":
                return status(job)
            if not os.getenv("OPENAI_API_KEY"):
                raise HTTPException(503, "Configure the server's OpenAI API key before generating.")
            if job is None:
                job = Episode(id=uuid4().hex, document_id=doc.id, chapter=body.chapter, preferences=prefs,
                              predecessor=body.predecessor, cache_key=key, stage="queued", progress=0)
                db.add(job)
            else:
                job.stage, job.progress, job.error = "queued", 0, None
            snapshot = status(job)
        task = asyncio.create_task(run_job(job.id, pages, prefs, previous))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        return snapshot


@app.get("/episodes/{identifier}/events")
def events(identifier: str):
    with Session() as db:
        require(db, Episode, identifier)

    async def stream():
        previous = None
        while True:
            with Session() as db:
                snapshot = status(require(db, Episode, identifier))
            if snapshot != previous:
                yield f"data: {json.dumps(snapshot)}\n\n"
                previous = snapshot
            else:
                yield ": keepalive\n\n"
            if snapshot["stage"] in terminal:
                break
            await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/episodes/{identifier}/assets/{name}")
def asset(identifier: str, name: str):
    with Session() as db:
        job = require(db, Episode, identifier)
        if job.stage != "ready" or not re.fullmatch(r"cast\.png|panel-(?:[1-9]|1[0-2])\.png|storyboard\.json", name):
            raise HTTPException(404, "Asset not found.")
        if name == "storyboard.json" and identifier == DEMO_ID:
            return JSONResponse(
                public_storyboard(job.payload["storyboard"]),
                headers={"Content-Disposition": 'attachment; filename="storyboard.json"'},
            )
    path = (DEMO_DIR if identifier == DEMO_ID else ASSETS / identifier) / name
    if not path.is_file():
        raise HTTPException(404, "Asset not found.")
    return FileResponse(path)


def learner(db, job):
    if job.stage != "ready":
        raise HTTPException(409, "The episode is still being generated.")
    progress = db.get(Learning, job.id)
    if not progress:
        progress = Learning(episode_id=job.id, panel=1, furthest=0, attempts=[])
        db.add(progress)
    return progress


@app.patch("/episodes/{identifier}/learning")
async def reading(identifier: str, update: ReadingUpdate):
    with Session.begin() as db:
        job = require(db, Episode, identifier)
        progress = learner(db, job)
        count = len(job.payload["storyboard"]["panels"])
        if update.panel is not None:
            progress.panel = min(update.panel, count)
            progress.furthest = max(progress.furthest, progress.panel)
        if "bookmark" in update.model_fields_set:
            progress.bookmark = min(update.bookmark, count) if update.bookmark else None
        return {"panel": progress.panel, "furthest": progress.furthest, "bookmark": progress.bookmark}


@app.post("/episodes/{identifier}/quiz")
async def assess(identifier: str, submission: QuizSubmission):
    with Session.begin() as db:
        job = require(db, Episode, identifier)
        progress = learner(db, job)
        questions = job.payload["storyboard"]["quiz"]
        if len(submission.answers) != len(questions) or any(
            not 0 <= answer < len(q["options"]) for answer, q in zip(submission.answers, questions)
        ):
            raise HTTPException(422, "Choose a valid answer for every question.")
        feedback = [{"correct": answer == q["correct"], "answer": q["correct"], "explanation": q["explanation"]}
                    for answer, q in zip(submission.answers, questions)]
        missed_ids = {q["concept_id"] for q, result in zip(questions, feedback) if not result["correct"]}
        missed = [c["name"] for c in job.payload["knowledge"]["concepts"] if c["id"] in missed_ids]
        result = {"score": sum(f["correct"] for f in feedback), "total": len(questions), "missed": missed}
        progress.attempts = [*progress.attempts[-19:], result]
        return {**result, "feedback": feedback}
