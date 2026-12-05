"""In-process asyncio job runner backed by the SQLite store. No external infrastructure."""
import asyncio
import logging
from dataclasses import dataclass, field

from starlette.concurrency import run_in_threadpool

from . import store as S
from .config import JobsConfig

log = logging.getLogger(__name__)


class PermanentError(Exception):
    """Raise from a handler to fail the job without retrying."""
    retryable = False


def is_retryable(exc: Exception) -> bool:
    flag = getattr(exc, "retryable", None)
    if flag is not None:
        return bool(flag)
    code = getattr(exc, "status_code", None)  # ServiceError: 5xx/429 are transient, 4xx are not
    if isinstance(code, int):
        return code >= 500 or code in (408, 429)
    return True


def error_message(exc: Exception) -> str:
    detail = getattr(exc, "detail", None)
    return detail if isinstance(detail, str) and detail else f"Job failed ({type(exc).__name__})."


@dataclass
class JobContext:
    """What a handler sees. progress() persists the step, emits an event, and merges partial results."""
    job_id: str
    kind: str
    payload: dict
    attempt: int
    partial: dict = field(default_factory=dict)  # accumulated partial results from earlier attempts
    _manager: "JobManager" = None

    async def progress(self, step, *, current=None, total=None, message=None, percent=None, partial=None):
        info = {"step": step, "current": current, "total": total, "message": message, "percent": percent}
        await self._manager._progress(self, {k: v for k, v in info.items() if v is not None}, partial)


class JobManager:
    def __init__(self, database, config: JobsConfig | None = None):
        self.config = config or JobsConfig.from_env()
        self.store = S.JobStore(database)
        self.handlers = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._dispatcher = None
        self._wake = asyncio.Event()
        self._stopping = False
        self._listeners: set[asyncio.Event] = set()

    def register(self, kind, handler):
        self.handlers[kind] = handler

    async def start(self):
        await run_in_threadpool(self.store.initialize)
        interrupted = await run_in_threadpool(self.store.recover, self.config.auto_resume)
        if interrupted:
            log.warning("jobs recovered_interrupted=%s auto_resume=%s ids=%s", len(interrupted), self.config.auto_resume, interrupted)
        self._stopping = False
        self._dispatcher = asyncio.create_task(self._dispatch_loop(), name="jobs-dispatcher")
        log.info("jobs started max_concurrency=%s max_attempts=%s", self.config.max_concurrency, self.config.max_attempts)

    async def stop(self):
        """Stop dispatching; running jobs are marked interrupted so the next start can resume them."""
        self._stopping = True
        if self._dispatcher:
            self._dispatcher.cancel()
            await asyncio.gather(self._dispatcher, return_exceptions=True)
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        log.info("jobs stopped")

    # ---- public API -------------------------------------------------------------------
    async def enqueue(self, kind, payload=None, dedupe_key=None, max_attempts=None) -> str:
        """Queue a job and return its id. An active job with the same dedupe_key is returned instead."""
        job_id, _ = await self.enqueue_ex(kind, payload, dedupe_key, max_attempts)
        return job_id

    async def enqueue_ex(self, kind, payload=None, dedupe_key=None, max_attempts=None):
        job_id, created = await run_in_threadpool(
            self.store.enqueue, kind, payload or {}, dedupe_key, max_attempts or self.config.max_attempts,
            self.config.max_queued)
        log.info("jobs enqueue id=%s kind=%s dedupe_key=%s created=%s", job_id, kind, dedupe_key, created)
        if created:
            self._notify()
        return job_id, created

    async def get(self, job_id):
        return await run_in_threadpool(self.store.get, job_id)

    async def list(self, status=None, kind=None, limit=50):
        return await run_in_threadpool(self.store.list, status, kind, limit)

    async def cancel(self, job_id):
        job, running = await run_in_threadpool(self.store.request_cancel, job_id)
        if job is None:
            return None
        if running and (task := self._tasks.get(job_id)):
            log.info("jobs cancel id=%s running=true", job_id)
            task.cancel()
        else:
            log.info("jobs cancel id=%s status=%s", job_id, job["status"])
        self._notify()
        return await self.get(job_id)

    async def retry(self, job_id):
        """Requeue a failed, cancelled or interrupted job (attempt counter restarts for failed/cancelled)."""
        job = await self.get(job_id)
        if job is None:
            return None
        requeued = await run_in_threadpool(self.store.requeue, job_id, reset_attempts=job["status"] != S.INTERRUPTED)
        log.info("jobs retry id=%s requeued=%s", job_id, requeued is not None)
        self._notify()
        return await self.get(job_id)

    async def wait(self, job_id, timeout=10.0):
        """Block until the job is terminal (test and script helper)."""
        async with asyncio.timeout(timeout):
            while True:
                job = await self.get(job_id)
                if job is None or job["status"] in S.TERMINAL:
                    return job
                await asyncio.sleep(0.02)

    async def events_after(self, job_id, after_id=0):
        return await run_in_threadpool(self.store.events_after, job_id, after_id)

    def subscribe(self):
        event = asyncio.Event()
        self._listeners.add(event)
        return event

    def unsubscribe(self, event):
        self._listeners.discard(event)

    # ---- internals ----------------------------------------------------------------------
    def _notify(self):
        self._wake.set()
        for event in self._listeners:
            event.set()

    async def _progress(self, ctx, info, partial):
        event_id = await run_in_threadpool(self.store.progress, ctx.job_id, info, partial)
        if event_id:
            log.info("jobs progress id=%s step=%s current=%s total=%s", ctx.job_id, info.get("step"), info.get("current"), info.get("total"))
            self._notify()

    async def _dispatch_loop(self):
        while True:
            try:
                while len(self._tasks) < self.config.max_concurrency:
                    job = await run_in_threadpool(self.store.claim_next)
                    if job is None:
                        break
                    self._notify()
                    self._tasks[job["id"]] = asyncio.create_task(self._run(job), name=f"job-{job['id']}")
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), self.config.poll_interval_seconds)
                except TimeoutError:
                    pass
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("jobs dispatcher error")
                await asyncio.sleep(1)

    async def _finish(self, job_id, status, **kwargs):
        await run_in_threadpool(lambda: self.store.finish(job_id, status, **kwargs))
        self._notify()

    async def _run(self, job):
        job_id, kind = job["id"], job["kind"]
        try:
            handler = self.handlers.get(kind)
            if handler is None:
                await self._finish(job_id, S.FAILED, error=f"No handler registered for job kind {kind!r}.")
                return
            if (await self.get(job_id) or {}).get("cancel_requested"):  # cancelled between claim and start
                await self._finish(job_id, S.CANCELLED)
                return
            ctx = JobContext(job_id, kind, job["payload"], job["attempts"], job["partial"], self)
            log.info("jobs run id=%s kind=%s attempt=%s/%s", job_id, kind, job["attempts"], job["max_attempts"])
            out = await asyncio.wait_for(handler(ctx), self.config.job_timeout_seconds)
            out = out or {}
            await self._finish(job_id, S.SUCCEEDED, result=out.get("result"), result_ref=out.get("ref"))
            log.info("jobs succeeded id=%s", job_id)
        except asyncio.CancelledError:
            # stop() interrupts (resumable on restart); a user cancel is final.
            if self._stopping:
                await asyncio.shield(self._finish(job_id, S.INTERRUPTED, error="Server stopped while the job was running."))
                log.warning("jobs interrupted id=%s reason=shutdown", job_id)
            else:
                await asyncio.shield(self._finish(job_id, S.CANCELLED))
                log.info("jobs cancelled id=%s", job_id)
        except Exception as exc:
            message = error_message(exc)
            retry = is_retryable(exc) and job["attempts"] < job["max_attempts"]
            if retry:
                delay = min(self.config.backoff_base_seconds * 2 ** (job["attempts"] - 1), self.config.backoff_max_seconds)
                log.warning("jobs retry id=%s attempt=%s/%s in=%.2fs error_type=%s", job_id, job["attempts"], job["max_attempts"], delay, type(exc).__name__)
                await self._finish(job_id, S.FAILED, error=message, retry_in=delay)
            else:
                log.warning("jobs failed id=%s attempt=%s error_type=%s", job_id, job["attempts"], type(exc).__name__)
                await self._finish(job_id, S.FAILED, error=message)
        finally:
            self._tasks.pop(job_id, None)
            self._notify()
