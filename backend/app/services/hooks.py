"""Post-extract hooks: other components (search index, knowledge graph...) register a callback."""
import asyncio
import inspect
import logging

from starlette.concurrency import run_in_threadpool

log = logging.getLogger(__name__)
_post_extract = []


def register_post_extract(callback):
    """`callback(payload)` runs (sync in a worker thread, or async) after a document is stored.

    payload = {"document": {id, title, page_count, sections, figures, ...}, "pages": [page records]}.
    A failing callback is logged and never fails the upload."""
    _post_extract.append(callback)
    return callback


def clear_post_extract():
    _post_extract.clear()


async def run_post_extract(payload):
    for callback in list(_post_extract):
        name = getattr(callback, "__name__", repr(callback))
        try:
            if inspect.iscoroutinefunction(callback):
                await asyncio.wait_for(callback(payload), 60)
            else:
                await run_in_threadpool(callback, payload)
            log.info("hook post_extract=%s document=%s ok", name, payload["document"]["id"])
        except Exception as exc:
            log.warning("hook post_extract=%s document=%s error_type=%s", name, payload["document"]["id"], type(exc).__name__)
