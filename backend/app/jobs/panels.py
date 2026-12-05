"""Report panel images as the visual engine writes them, without changing the engine.

The engine writes each /media/<chapter>/<panel>.webp (or .svg for hand-drawn placeholders) atomically, so a file that exists is complete.
"""
import asyncio
import logging
from pathlib import Path

log = logging.getLogger(__name__)
EXTENSIONS = (".webp", ".png", ".jpg", ".jpeg", ".svg")


class PanelWatcher:
    """Async context manager: while active, calls progress("visuals", ...) once per newly finished panel."""

    def __init__(self, media_dir, chapter_id, panel_ids, progress, interval=0.3):
        self.folder, self.chapter_id = Path(media_dir) / chapter_id, chapter_id
        self.panel_ids, self.progress, self.interval = list(panel_ids), progress, interval
        self.seen: set[str] = set()
        self._task = None

    def _url(self, panel_id):
        for ext in EXTENSIONS:
            if (self.folder / f"{panel_id}{ext}").is_file():
                return f"/media/{self.chapter_id}/{panel_id}{ext}"
        return None

    async def _report(self, panel_id, url):
        self.seen.add(panel_id)
        await self.progress("visuals", current=len(self.seen), total=len(self.panel_ids),
                            message=f"Panel {len(self.seen)}/{len(self.panel_ids)}",
                            partial={"panels": {panel_id: url}})

    async def scan(self):
        for panel_id in self.panel_ids:
            if panel_id not in self.seen and (url := await asyncio.to_thread(self._url, panel_id)):
                await self._report(panel_id, url)

    async def _loop(self):
        while True:
            await self.scan()
            await asyncio.sleep(self.interval)

    async def __aenter__(self):
        self._task = asyncio.create_task(self._loop())
        return self

    async def __aexit__(self, *exc):
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)

    async def finish(self, images):
        """Reconcile with the final result: report panels the watcher missed, including ones with no image."""
        for panel_id in self.panel_ids:
            if panel_id not in self.seen:
                await self._report(panel_id, images.get(panel_id))
