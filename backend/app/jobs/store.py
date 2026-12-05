"""SQLite persistence for jobs (tables job_tasks, job_events). Synchronous; call from worker threads."""
import logging
import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import JSON, DateTime, Index, Integer, String, func, select, update, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.services.errors import ServiceError

log = logging.getLogger(__name__)

QUEUED, RUNNING, RETRYING, INTERRUPTED = "queued", "running", "retrying", "interrupted"
SUCCEEDED, FAILED, CANCELLED = "succeeded", "failed", "cancelled"
ACTIVE = (QUEUED, RUNNING, RETRYING, INTERRUPTED)
TERMINAL = (SUCCEEDED, FAILED, CANCELLED)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(value):
    return value.isoformat(timespec="milliseconds") + "Z" if value else None


class JobsBase(DeclarativeBase):
    pass


class JobRow(JobsBase):
    __tablename__ = "job_tasks"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String, index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    dedupe_key: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default=QUEUED, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    next_run_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    progress: Mapped[dict] = mapped_column(JSON, default=dict)
    partial: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    result_ref: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # At most one active job per dedupe_key, enforced by the database as well as the store lock.
    __table_args__ = (Index("job_tasks_active_dedupe", "dedupe_key", unique=True,
                            sqlite_where=text("dedupe_key IS NOT NULL AND status IN "
                                              "('queued','running','retrying','interrupted')")),)


class EventRow(JobsBase):
    __tablename__ = "job_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String, index=True)
    type: Mapped[str] = mapped_column(String)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


def merge(base: dict, patch: dict) -> dict:
    out = dict(base)
    for key, value in patch.items():
        out[key] = merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


def view(row: JobRow) -> dict:
    return {"id": row.id, "kind": row.kind, "status": row.status, "dedupe_key": row.dedupe_key,
            "attempts": row.attempts, "max_attempts": row.max_attempts, "progress": row.progress or {},
            "partial": row.partial or {}, "result": row.result, "result_ref": row.result_ref,
            "error": {"message": row.error} if row.error else None, "cancel_requested": row.cancel_requested,
            "payload": row.payload, "created_at": iso(row.created_at), "updated_at": iso(row.updated_at),
            "started_at": iso(row.started_at), "finished_at": iso(row.finished_at),
            "next_run_at": iso(row.next_run_at) if row.status in (QUEUED, RETRYING) else None}


class JobStore:
    def __init__(self, database):
        self.sessions = database.sessions
        self.engine = database.engine
        self.lock = threading.Lock()

    def initialize(self):
        JobsBase.metadata.create_all(self.engine)  # idempotent

    def _event(self, session, job_id, type_, data=None):
        row = EventRow(job_id=job_id, type=type_, data=data or {})
        session.add(row)
        session.flush()
        return row.id

    def enqueue(self, kind, payload, dedupe_key, max_attempts, max_active=None) -> tuple[str, bool]:
        """Return (job_id, created). An active job with the same dedupe_key wins."""
        with self.lock:
            for _ in range(2):
                try:
                    with self.sessions.begin() as session:
                        if dedupe_key:
                            existing = session.scalar(select(JobRow).where(
                                JobRow.dedupe_key == dedupe_key, JobRow.status.in_(ACTIVE)))
                            if existing:
                                return existing.id, False
                        if max_active:  # a backed-up queue means paid generation is already saturated
                            active = session.scalar(select(func.count()).select_from(JobRow).where(JobRow.status.in_(ACTIVE)))
                            if active >= max_active:
                                log.warning("jobs enqueue rejected: queue full active=%s cap=%s kind=%s", active, max_active, kind)
                                raise ServiceError(429, "The generation queue is full. Please try again in a minute.")
                        row = JobRow(id=str(uuid4()), kind=kind, payload=payload, dedupe_key=dedupe_key,
                                     max_attempts=max_attempts)
                        session.add(row)
                        session.flush()
                        self._event(session, row.id, "status", {"status": QUEUED})
                        return row.id, True
                except IntegrityError:  # lost a race with another process; loop to read the winner
                    continue
            raise RuntimeError("could not enqueue job")

    def get(self, job_id):
        with self.sessions() as session:
            row = session.get(JobRow, job_id)
            return view(row) if row else None

    def list(self, status=None, kind=None, limit=50):
        with self.sessions() as session:
            query = select(JobRow).order_by(JobRow.created_at.desc()).limit(limit)
            if status:
                query = query.where(JobRow.status == status)
            if kind:
                query = query.where(JobRow.kind == kind)
            return [view(r) for r in session.scalars(query)]

    def count_active(self):
        with self.sessions() as session:
            return session.scalar(select(func.count()).select_from(JobRow).where(JobRow.status.in_(ACTIVE))) or 0

    def claim_next(self):
        """Atomically move the oldest runnable job to running."""
        with self.lock, self.sessions.begin() as session:
            row = session.scalar(select(JobRow).where(
                JobRow.status.in_((QUEUED, RETRYING)), JobRow.next_run_at <= utcnow(),
                JobRow.cancel_requested.is_(False)).order_by(JobRow.next_run_at, JobRow.created_at).limit(1))
            if row is None:
                return None
            row.status, row.attempts = RUNNING, row.attempts + 1
            row.started_at = row.started_at or utcnow()
            row.updated_at = utcnow()
            self._event(session, row.id, "status", {"status": RUNNING, "attempt": row.attempts})
            return view(row)

    def progress(self, job_id, progress, patch=None):
        with self.sessions.begin() as session:
            row = session.get(JobRow, job_id)
            if row is None or row.status != RUNNING:
                return None
            row.progress = progress
            if patch:
                row.partial = merge(row.partial or {}, patch)
            row.updated_at = utcnow()
            data = dict(progress)
            if patch:
                data["partial"] = patch
            return self._event(session, job_id, "progress", data)

    def finish(self, job_id, status, *, result=None, result_ref=None, error=None, retry_in=None):
        """Move a running job to succeeded/failed/cancelled/interrupted, or to retrying when retry_in is set."""
        with self.sessions.begin() as session:
            row = session.get(JobRow, job_id)
            if row is None or row.status in TERMINAL:
                return None
            row.status = RETRYING if retry_in is not None else status
            row.error = error
            row.updated_at = utcnow()
            data = {"status": row.status}
            if retry_in is not None:
                row.next_run_at = utcnow() + timedelta(seconds=retry_in)
                data.update(retry_in=retry_in, next_run_at=iso(row.next_run_at), attempt=row.attempts)
            if status == SUCCEEDED:
                row.result, row.result_ref = result, result_ref
                row.progress = {**(row.progress or {}), "percent": 100}
                data["result_ref"] = result_ref
            if status in TERMINAL and retry_in is None:
                row.finished_at = utcnow()
            if error:
                data["error"] = {"message": error}
            self._event(session, job_id, "status", data)
            return view(row)

    def request_cancel(self, job_id):
        """Queued/retrying/interrupted jobs cancel immediately; running ones are flagged for the runner."""
        with self.sessions.begin() as session:
            row = session.get(JobRow, job_id)
            if row is None or row.status in TERMINAL:
                return (view(row) if row else None), False
            row.cancel_requested = True
            row.updated_at = utcnow()
            running = row.status == RUNNING
            if not running:
                row.status, row.finished_at = CANCELLED, utcnow()
                self._event(session, job_id, "status", {"status": CANCELLED})
            return view(row), running

    def requeue(self, job_id, *, reset_attempts, event="retry"):
        """Failed/cancelled/interrupted -> queued. Returns the view, or None if the state does not allow it."""
        with self.lock, self.sessions.begin() as session:
            row = session.get(JobRow, job_id)
            if row is None or row.status not in (FAILED, CANCELLED, INTERRUPTED):
                return None
            if row.dedupe_key and row.status in (FAILED, CANCELLED):
                clash = session.scalar(select(JobRow).where(JobRow.dedupe_key == row.dedupe_key,
                                                           JobRow.status.in_(ACTIVE), JobRow.id != row.id))
                if clash:
                    return view(clash)
            row.status, row.error, row.cancel_requested = QUEUED, None, False
            row.finished_at, row.next_run_at, row.updated_at = None, utcnow(), utcnow()
            if reset_attempts:
                row.attempts = 0
            self._event(session, job_id, "status", {"status": QUEUED, "reason": event})
            return view(row)

    def recover(self, auto_resume):
        """After a restart, no task can really be running: mark them interrupted, optionally requeue."""
        with self.lock, self.sessions.begin() as session:
            rows = list(session.scalars(select(JobRow).where(JobRow.status == RUNNING)))
            ids = []
            for row in rows:
                row.status, row.updated_at = INTERRUPTED, utcnow()
                self._event(session, row.id, "status", {"status": INTERRUPTED, "reason": "restart"})
                ids.append(row.id)
        if auto_resume:
            for job_id in ids + [j["id"] for j in self.list(status=INTERRUPTED, limit=500) if j["id"] not in ids]:
                self.requeue(job_id, reset_attempts=False, event="resumed")
        return ids

    def events_after(self, job_id, after_id=0, limit=500):
        with self.sessions() as session:
            rows = session.scalars(select(EventRow).where(EventRow.job_id == job_id, EventRow.id > after_id)
                                   .order_by(EventRow.id).limit(limit))
            return [{"id": r.id, "type": r.type, "data": r.data, "at": iso(r.created_at)} for r in rows]
