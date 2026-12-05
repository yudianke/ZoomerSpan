"""Job kinds. `generate_chapter` runs the existing Pipeline with a progress callback."""
import logging

from starlette.concurrency import run_in_threadpool

from app.schemas import public_chapter
from app.services.library import language_options

log = logging.getLogger(__name__)

# Overall percent at the start of each step; visuals spans 60..95 by panel.
STEP_START = {"extract": 0, "story": 15, "validate": 45, "visuals": 60, "save": 95}
STEP_END = {"extract": 15, "story": 45, "validate": 60, "visuals": 95, "save": 100}


def make_generate_handler(database, pipeline, library=None):
    async def generate_chapter(ctx):
        payload = ctx.payload
        document = await run_in_threadpool(database.document, payload["document_id"])
        previous = None
        if payload.get("previous_chapter_id"):
            previous = await run_in_threadpool(database.chapter, payload["previous_chapter_id"])

        async def progress(step, *, current=None, total=None, message=None, partial=None):
            start, end = STEP_START.get(step, 0), STEP_END.get(step, 100)
            percent = start if not (current and total) else round(start + (end - start) * current / total)
            await ctx.progress(step, current=current, total=total, message=message, percent=percent, partial=partial)

        lang = language_options(payload.get("output_language"), payload.get("keep_terms_in_source_language", True))
        if library is not None:  # section-scoped: only that section's pages reach the agents, figures are linked
            origin = "answer" if previous else "generate"
            chapter = await library.generate(document["id"], payload.get("section_id") or (previous or {}).get("section_id"),
                                             payload["genre"], payload["difficulty"], previous=previous,
                                             feedback=payload.get("feedback"), origin=origin, progress=progress,
                                             language=lang)
            await progress("save", message="Saved chapter")
            return {"result": chapter.model_dump(mode="json"), "ref": {"type": "chapter", "id": str(chapter.chapter_id)}}
        record = await pipeline.generate(document, payload["genre"], payload["difficulty"], previous,
                                         payload.get("feedback"), progress=progress, language=lang)
        await progress("save", message="Saving chapter")
        chapter = public_chapter(record)
        await run_in_threadpool(database.add_chapter, record)
        log.info("jobs generate_chapter job=%s chapter=%s document=%s", ctx.job_id, record["id"], document["id"])
        return {"result": chapter.model_dump(mode="json"), "ref": {"type": "chapter", "id": record["id"]}}

    return generate_chapter


def make_section_handler(library):
    """`generate_section` job: payload {document_id, section_id, genre, difficulty, regenerate}."""
    from app.schemas import Preferences

    async def generate_section(ctx):
        payload = ctx.payload

        async def progress(step, *, current=None, total=None, message=None, partial=None):
            start, end = STEP_START.get(step, 0), STEP_END.get(step, 100)
            percent = start if not (current and total) else round(start + (end - start) * current / total)
            await ctx.progress(step, current=current, total=total, message=message, percent=percent, partial=partial)

        prefs = Preferences(genre=payload["genre"], difficulty=payload["difficulty"], regenerate=bool(payload.get("regenerate")),
                           output_language=payload.get("output_language", "auto"),
                           keep_terms_in_source_language=payload.get("keep_terms_in_source_language", True))
        chapter = await library.generate_section(payload["document_id"], payload["section_id"], prefs, progress=progress)
        await progress("save", message="Saved chapter")
        log.info("jobs generate_section job=%s document=%s section=%s chapter=%s", ctx.job_id, payload["document_id"],
                 payload["section_id"], chapter.chapter_id)
        return {"result": chapter.model_dump(mode="json"), "ref": {"type": "chapter", "id": str(chapter.chapter_id)}}

    return generate_section
