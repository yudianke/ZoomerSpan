import asyncio
import logging
import os
import time
from uuid import uuid4

from pydantic import TypeAdapter, ValidationError

from app.schemas import Concept, Draft, ValidationResult
from app.visuals.cast import GENRES
from . import demo
from .adapters import AgentGateway, VisualGateway
from .errors import ServiceError
from .library import language_options

log = logging.getLogger(__name__)


def validate_concepts(value, pages):
    try:
        concepts = TypeAdapter(list[Concept]).validate_python(value)
    except ValidationError:
        raise ServiceError(502, "Knowledge extraction returned an invalid concept structure.") from None
    ids = [concept.id for concept in concepts]
    if not ids or len(set(ids)) != len(ids):
        raise ServiceError(502, "Knowledge extraction must return nonempty, unique concept IDs.")
    source = {page["page"]: demo.normalize(page["text"]) for page in pages}
    for concept in concepts:
        if not demo.normalize(concept.source_excerpt).strip() or demo.normalize(concept.source_excerpt) not in source.get(concept.source_page, ""):
            raise ServiceError(502, "A concept citation does not match a processed source page.")
    return [concept.model_dump(mode="json") for concept in concepts]


def validate_draft(value, concepts, previous=None):
    try:
        draft = Draft.model_validate(value).model_dump(mode="json")
    except ValidationError:
        raise ServiceError(502, "Story generation returned an invalid draft or private quiz.") from None
    ids = {concept["id"] for concept in concepts}
    if draft["quiz"]["concept_id"] not in ids or any(not set(panel["concept_ids"]) <= ids for panel in draft["panels"]):
        raise ServiceError(502, "The chapter references an unknown concept ID.")
    if previous:
        characters = {character["id"]: character for character in draft["characters"]}
        if any(characters.get(character["id"]) != character for character in previous["characters"]):
            raise ServiceError(502, "The continuation did not preserve the previous characters.")
    # Only the visual adapter may assign media references.
    for panel in draft["panels"]:
        panel["image_url"] = None
    return draft


async def _none():
    return None


class Pipeline:
    def __init__(self, settings, agents=None, renderer=None):
        self.settings = settings
        self.agents = AgentGateway(settings, agents)
        self.visuals = VisualGateway(settings, renderer)
        self.cast_service = None  # set by visuals.cast_router.install
        self.story_service = None  # set by main.create_app: the per-document story bible

    async def _render_after(self, previous, timed, visual_draft, chapter_id):
        await asyncio.gather(previous, return_exceptions=True)
        return await timed("visuals", self.visuals.render(visual_draft, chapter_id))

    async def generate(self, document, genre, difficulty, previous=None, feedback=None, progress=None, language=None):
        """`progress(step, current=, total=, message=, partial=)` is optional and never affects the result."""
        async def notify(step, **info):
            if progress is None:
                return
            try:
                await progress(step, **info)
            except Exception as exc:  # reporting must not break generation
                log.warning("pipeline progress_callback_failed step=%s error_type=%s", step, type(exc).__name__)

        chapter_id = str(uuid4())
        log.info("pipeline chapter=%s document=%s mode=%s input_ready", chapter_id, document["id"], self.settings.app_mode)
        prior_draft = previous["draft"] if previous else None
        if self.settings.app_mode == "demo":
            await notify("extract", message="Using the bundled demo lesson")
            await notify("story", message="Using the bundled demo chapter")
            await notify("validate", message="Validation skipped in demo mode")
            if demo.is_fixture(document["pages"]):
                if (genre, difficulty) != ("fantasy", "beginner"):
                    raise ServiceError(422, "The bundled demo lesson supports genre=fantasy and difficulty=beginner only.")
                concepts = demo.concepts_for(document["pages"])
                draft = validate_draft(demo.chapter_draft(prior_draft, feedback), concepts, prior_draft)
                validation = {"status": "not_run", "notes": ["Demo fixture; live academic validation was not run."]}
            else:  # any other document: templated placeholder built from the section's own sentences
                concepts = previous["concepts"] if previous else demo.generic_concepts(document["pages"], document.get("title"))
                concepts = validate_concepts(concepts, document["pages"])
                draft = validate_draft(demo.generic_draft(concepts, document.get("title"), document["pages"], prior_draft, feedback),
                                       concepts, prior_draft)
                validation = {"status": "not_run", "notes": ["Demo mode: templated placeholder chapter, not AI-generated or validated."]}
            visual = await self.visuals.sketch(draft, chapter_id)  # demo mode: hand-drawn SVG placeholders, no provider call
        else:
            await notify("extract", message="Extracting concepts")
            cast_enabled = self.cast_service is not None and os.getenv("CAST_ENABLED", "true").lower() in ("1", "true", "yes")
            t0 = time.monotonic()

            async def timed(name, coro):
                started = time.monotonic()
                try:
                    return await coro
                finally:
                    log.info("pipeline chapter=%s step=%s elapsed=%.1fs at=%.1fs", chapter_id, name, time.monotonic() - started, time.monotonic() - t0)

            # Concept extraction and the cast portraits do not depend on each other: run them side by side.
            async def get_concepts():
                return previous["concepts"] if previous else await self.agents.call("extract_knowledge", document["pages"])
            concepts, cast = await asyncio.gather(
                timed("extract", get_concepts()),
                timed("cast", self.cast_service.prepare(document["id"])) if cast_enabled else _none())
            concepts = validate_concepts(concepts, document["pages"])
            await notify("story", message="Writing the chapter")
            cast_kwargs = {}
            if cast:
                # One rule: the request's genre wins and is what the chapter stores; the cast genre is the default.
                genre = genre or cast["genre"]
                cast["story"]["genre"] = cast["render"]["genre"] = genre if genre in GENRES else cast["genre"]
                cast_kwargs = {"cast": cast["story"]}
                if prior_draft:
                    prior_draft = {**prior_draft, "characters": cast["characters"]}
                log.info("pipeline chapter=%s cast style=%s genre=%s", chapter_id, cast["style"], cast["genre"])
            bible_view = None
            if self.story_service is not None and os.getenv("STORY_BIBLE_ENABLED", "true").lower() in ("1", "true", "yes"):
                bible_view = await self.story_service.prepare(document, cast)
            # pages/document_id let the story agent cite verbatim source quotes (older agents ignore them).
            extras = {"pages": document["pages"], "document_id": str(document["id"]),
                      "earlier_story": document.get("earlier_story") or []}
            if bible_view:
                extras["story_bible"] = bible_view
            extras.update(language or language_options())  # output_language is always "en"
            raw = await timed("story", self.agents.call("generate_chapter", concepts, genre, difficulty,
                                                        previous_chapter=prior_draft, feedback=feedback, optional=extras, **cast_kwargs))
            draft = validate_draft(raw, concepts, prior_draft)

            def visual_draft_of(d):
                out = {**d, "concepts": concepts, "genre": genre, "difficulty": difficulty}
                if cast:
                    out["cast"] = cast["render"]
                return out

            panel_ids = [panel["id"] for panel in draft["panels"]]
            # First readable screen: the text panels are available as soon as the story is, before checks and art.
            await notify("story", message="Story ready", partial={"draft_panels": [
                {"id": p["id"], "scene": p["scene"], "alt_text": p["alt_text"], "dialogue": p["dialogue"]} for p in draft["panels"]]})
            await notify("visuals", current=0, total=len(panel_ids), message="Drawing panels")
            watcher = None
            if progress is not None:
                from app.jobs.panels import PanelWatcher
                watcher = PanelWatcher(self.settings.media_dir, chapter_id, panel_ids, notify)
                await watcher.__aenter__()
            # Panels are drawn while the draft is being validated: the images only depend on the story.
            # If validation asks for a correction, the corrected draft is rendered afterwards (unchanged
            # prompts hit the visual cache) and the speculative images are simply overwritten.
            render_task = asyncio.create_task(timed("visuals", self.visuals.render(visual_draft_of(draft), chapter_id)))
            try:
                for attempt in range(2):
                    await notify("validate", message="Checking accuracy" if attempt == 0 else "Re-checking after correction")
                    result = await timed("validate", self.agents.call("validate_chapter", document["pages"], concepts, draft))
                    try:
                        validation = ValidationResult.model_validate(result).model_dump(mode="json")
                    except ValidationError:
                        raise ServiceError(502, "Academic validation returned an invalid result.") from None
                    if validation["status"] == "passed":
                        break
                    if validation["status"] != "failed":
                        raise ServiceError(502, "Live academic validation must return passed or failed.")
                    if attempt == 1:
                        raise ServiceError(502, "Academic validation failed after one correction. No live chapter was published.")
                    log.info("pipeline chapter=%s validation=failed correction=1", chapter_id)
                    correction = {"kind": "validation_correction", "notes": validation["notes"],
                                  "learning_feedback": feedback, "draft_to_revise": draft}
                    raw = await timed("story_correction", self.agents.call("generate_chapter", concepts, genre, difficulty,
                                                                           previous_chapter=prior_draft, feedback=correction, optional=extras, **cast_kwargs))
                    draft = validate_draft(raw, concepts, prior_draft)
                    # Re-validate at once; the corrected art starts after the speculative run so its cache is filled first.
                    render_task = asyncio.create_task(self._render_after(render_task, timed, visual_draft_of(draft), chapter_id))
                visual = await render_task
                if watcher is not None:
                    await watcher.scan()
                    await watcher.finish(visual["images"])
            finally:
                if not render_task.done():
                    render_task.cancel()
                    await asyncio.gather(render_task, return_exceptions=True)
                if watcher is not None:
                    await watcher.__aexit__(None, None, None)
            if bible_view:  # fold this lesson into the series bible (plants, payoffs, character growth)
                await self.story_service.record(document, draft)
        for panel in draft["panels"]:
            panel["image_url"] = visual["images"].get(panel["id"])
            panel["visual_mode"] = (visual.get("panel_modes") or {}).get(panel["id"])
        log.info("pipeline chapter=%s output_ready validation=%s", chapter_id, validation["status"])
        return {"id": chapter_id, "document_id": document["id"], "genre": genre, "difficulty": difficulty,
                "concepts": concepts, "draft": draft, "validation": validation,
                "generation_mode": self.settings.app_mode, "visual_mode": visual["visual_mode"], "status": "ready"}
