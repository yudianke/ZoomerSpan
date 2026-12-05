"""Per-document story bible: load or create it, hand a lesson-sized view to the story agent, record results."""
import asyncio
import logging

from starlette.concurrency import run_in_threadpool

from ..agents.bible import bible_view, update_bible
from .errors import ServiceError

log = logging.getLogger(__name__)


def outline(document):
    return [{"id": s["id"], "title": s.get("title", ""), "module_id": s.get("module_id") or s["id"],
             "kind": s.get("kind", "lesson")} for s in document.get("sections") or []]


class StoryService:
    def __init__(self, database, pipeline):
        self.database, self.pipeline = database, pipeline
        self.locks = {}

    def lock(self, document_id):
        return self.locks.setdefault(document_id, asyncio.Lock())

    async def prepare(self, document, cast=None):
        """Return the bible view for this lesson, or None (no sections, or the bible could not be made)."""
        sections, section_id = document.get("sections") or [], document.get("section_id")
        if not sections or not section_id:
            return None
        async with self.lock(document["id"]):
            bible = await run_in_threadpool(self.database.story_bible, document["id"])
            if bible is None:
                log.info("story_bible document=%s creating from %d sections", document["id"], len(sections))
                characters = (cast or {}).get("characters", [])
                try:
                    bible = await self.pipeline.agents.call("make_bible", document.get("title") or "", sections, characters)
                except ServiceError as error:  # the bible improves the story but must not block it
                    log.warning("story_bible document=%s creation failed: %s", document["id"], error.detail)
                    return None
                await run_in_threadpool(self.database.save_story_bible, document["id"], bible)
        ids = [s["id"] for s in sections]
        entry = next((s for s in sections if s["id"] == section_id), None)
        if entry is None:
            return None
        nxt = ids.index(section_id) + 1
        next_title = sections[nxt]["title"] if nxt < len(sections) else None
        return bible_view(bible, entry["module_id"], next_title)

    async def record(self, document, draft):
        """Fold a finished lesson into the stored bible (only first-time section generations)."""
        section_id = document.get("section_id")
        if not document.get("update_bible") or not section_id:
            return
        entry = next((s for s in document.get("sections") or [] if s["id"] == section_id), None)
        async with self.lock(document["id"]):
            bible = await run_in_threadpool(self.database.story_bible, document["id"])
            if bible is None or entry is None:
                return
            update_bible(bible, draft, section_id, entry["module_id"])
            await run_in_threadpool(self.database.save_story_bible, document["id"], bible)
