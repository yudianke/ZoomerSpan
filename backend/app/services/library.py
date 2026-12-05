"""Document library: section-scoped, on-demand generation with per-(document, section, preferences) caching."""
import asyncio
import logging

from starlette.concurrency import run_in_threadpool

from app.schemas import public_chapter
from .errors import ServiceError
from .story_bible import outline as story_outline
from .sections import concept_figures, section_pages


def language_options(output_language="en", keep_terms=True):
    """Agent kwargs for the language choice. The product is English-only: any other value is treated as "en"."""
    if output_language not in (None, "en"):
        logging.getLogger(__name__).info("output_language=%r is not supported; using 'en'", output_language)
    return {"output_language": "en", "keep_terms_in_source_language": bool(keep_terms)}

def language_key(language):
    """Cache key part for a language choice: "en:<keep source terms 0|1>"."""
    language = language or language_options()
    return f"{language['output_language']}:{int(language['keep_terms_in_source_language'])}"


log = logging.getLogger(__name__)


class Library:
    def __init__(self, database, pipeline):
        self.database, self.pipeline = database, pipeline
        self.running: set[tuple] = set()
        self.after_save = None  # async callback(record): e.g. quiz bank prewarm; must never fail the chapter
        self._background: set = set()
        self.errors: dict[tuple, str] = {}

    def statuses(self, document_id, sections, jobs=None):
        """Per-section (generation, chapter_id, job_id) from cached chapters, in-process runs and the jobs table."""
        ready = self.database.section_chapters(document_id)
        jobs = jobs or {}
        active = {"queued", "running", "retrying"}
        out = {}
        for section in sections:
            sid = section["id"]
            job_status, job_id = jobs.get(sid, (None, None))
            if job_status in active or any(k[:2] == (document_id, sid) for k in self.running):
                out[sid] = ("generating", ready.get(sid), job_id)
            elif job_status in ("failed", "interrupted") and sid not in ready:  # a cancelled job is simply "none"
                out[sid] = ("error", None, job_id)
            elif sid in ready:
                out[sid] = ("ready", ready[sid], job_id)
            elif (document_id, sid) in self.errors:
                out[sid] = ("error", None, job_id)
            else:
                out[sid] = ("none", None, job_id)
        return out

    @staticmethod
    def figure_index(document):
        return {f["id"]: f for f in document["figures"]}

    async def source(self, document, section_id):
        """(section entry or None, pages for the agents, full page records of the section range)."""
        sections = document["sections"]
        if not sections:  # documents stored before sections existed
            legacy = await run_in_threadpool(self.database.document, document["id"], True)
            return None, [p for p in legacy["pages"]][:5], legacy["pages"]
        entry = next((s for s in sections if s["id"] == (section_id or sections[0]["id"])), None)
        if entry is None:
            raise ServiceError(404, "Section not found.")
        records = await run_in_threadpool(self.database.pages, document["id"], entry["page_start"], entry["page_end"])
        return entry, section_pages(entry, records), records

    def link(self, record, entry, records, figures):
        for concept in record["concepts"]:
            concept["figure_ids"] = concept_figures(concept, entry or {"figure_ids": []}, records, figures)

    async def generate_section(self, document_id, section_id, prefs, progress=None):
        """On-demand generation of one section (called by the HTTP wait path and the `generate_section` job).

        `prefs`: genre, difficulty, regenerate. `progress(step, ...)` reports extract/story/validate/visuals/save."""
        return await self.generate(document_id, section_id, prefs.genre, prefs.difficulty, regenerate=prefs.regenerate,
                                   progress=progress,
                                   language=language_options(prefs.output_language, prefs.keep_terms_in_source_language))

    async def _after_save(self, record):
        """Run the post-save callback. Demo mode awaits it (instant); live mode runs it in the background so the
        job finishes without waiting for the LLM. A failure never affects the saved chapter."""
        callback = self.after_save
        if callback is None:
            return
        try:
            if self.pipeline.settings.app_mode == "live":
                task = asyncio.ensure_future(callback(record))
                self._background.add(task)
                task.add_done_callback(self._background.discard)
            else:
                await callback(record)
        except Exception as exc:
            log.warning("library after_save failed error_type=%s", type(exc).__name__)

    def cached(self, document_id, section_id, genre=None, difficulty=None, language=None):
        return self.database.cached_chapter(document_id, section_id, genre, difficulty, language)

    async def generate(self, document_id, section_id, genre, difficulty, *, regenerate=True, previous=None,
                       feedback=None, origin="generate", progress=None, language=None):
        document = await run_in_threadpool(self.database.document, document_id)
        entry, pages, records = await self.source(document, section_id)
        section_id = entry["id"] if entry else None
        figures = self.figure_index(document)
        lang_key = language_key(language)
        if not regenerate and section_id:
            cached = await run_in_threadpool(self.database.cached_chapter, document_id, section_id, genre, difficulty, lang_key)
            if cached:
                log.info("library document=%s section=%s cache=hit chapter=%s", document_id, section_id, cached["id"])
                return public_chapter(cached, figures)
        key = (document_id, section_id, genre, difficulty, lang_key)
        if key in self.running:
            raise ServiceError(409, "This section is already being generated. Poll the document for its status.")
        self.running.add(key)
        log.info("library document=%s section=%s pages=%s chars=%s start", document_id, section_id, len(pages),
                 sum(len(p["text"]) for p in pages))
        try:
            extra = {"progress": progress} if progress else {}
            earlier = []
            if section_id and document.get("sections"):
                ids = [s["id"] for s in document["sections"]]
                if section_id in ids:  # the story so far, for cross-section continuity
                    earlier = await run_in_threadpool(self.database.section_summaries, document_id, ids[:ids.index(section_id)])
            log.info("library document=%s section=%s earlier_story=%d", document_id, section_id, len(earlier))
            record = await self.pipeline.generate({"id": document_id, "pages": pages, "earlier_story": earlier,
                                                  "sections": story_outline(document), "section_id": section_id,
                                                  "update_bible": origin == "generate",
                                                  "title": entry["title"] if entry else document["title"]}, genre, difficulty, previous, feedback, language=language, **extra)
            self.link(record, entry, records, figures)
            record["section_id"], record["origin"], record["language"] = section_id, origin, lang_key
            chapter = public_chapter(record, figures)
            await run_in_threadpool(self.database.add_chapter, record)
            await self._after_save(record)
            self.errors.pop((document_id, section_id), None)
            log.info("library document=%s section=%s done chapter=%s figures=%s", document_id, section_id, record["id"], len(chapter.figures))
            return chapter
        except ServiceError as error:
            self.errors[(document_id, section_id)] = error.detail
            log.warning("library document=%s section=%s failed status=%s", document_id, section_id, error.status_code)
            raise
        finally:
            self.running.discard(key)
