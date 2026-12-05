"""Run PDF extraction in a child process that can be killed (SEC-11).

PyMuPDF calls such as get_text/get_drawings cannot be interrupted, so a hostile page could pin a server thread for
good. The child parses the file, returns plain dicts through a pipe, and is killed when the hard timeout passes.
"""
import logging
import multiprocessing as mp
import sys
import threading
import time

from .errors import ServiceError

log = logging.getLogger(__name__)
_ctx = mp.get_context("spawn")  # never fork a threaded server
_lock = threading.Lock()
_slots = None


def _semaphore(count):
    global _slots
    with _lock:
        if _slots is None:
            _slots = threading.BoundedSemaphore(count)
        return _slots


def _limit_memory(megabytes):
    if sys.platform.startswith("linux"):
        try:
            import resource
            limit = megabytes * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        except (ImportError, ValueError, OSError):
            pass


def extract_worker(conn, content, settings, file_hash):
    """Child entry point: parse `content`, send ("ok", {"info", "extraction"}) or ("error", name)."""
    try:
        _limit_memory(settings.extract_memory_mb)
        import pymupdf
        from .pdf_extract import extract_pdf
        with pymupdf.open(stream=content, filetype="pdf") as pdf:
            info = {"needs_pass": bool(pdf.needs_pass), "page_count": pdf.page_count, "is_repaired": bool(pdf.is_repaired),
                    "metadata": {k: v for k, v in (pdf.metadata or {}).items() if k == "title"}}
            extraction = None if info["needs_pass"] or not info["page_count"] else extract_pdf(pdf, settings, file_hash)
        conn.send(("ok", {"info": info, "extraction": extraction}))
    except BaseException as exc:  # noqa: BLE001 - report anything, the parent decides
        try:
            conn.send(("error", type(exc).__name__))
        except Exception:
            pass
    finally:
        conn.close()


def hard_timeout(settings):
    budget = settings.extract_hard_timeout_seconds
    if (settings.ocr_provider or "off").lower() != "off":  # OCR time is excluded from the soft limit, so budget it here
        per_page = 3 if settings.ocr_provider.lower() == "tesseract" else settings.ocr_timeout_seconds  # tesseract takes ~1 s a page
        budget += settings.ocr_page_limit * per_page / max(1, settings.ocr_workers)
    return budget


def run_extraction(content, settings, file_hash=None, *, worker=None, timeout=None):
    """Return {"info", "extraction"}; raises ServiceError(422) on timeout or a crashed child, 503 when all slots are busy."""
    worker = worker or extract_worker
    timeout = timeout or hard_timeout(settings)
    slots = _semaphore(settings.extract_processes)
    if not slots.acquire(timeout=min(timeout, 30)):
        log.warning("extract_proc busy slots=%s", settings.extract_processes)
        raise ServiceError(503, "The server is busy extracting other documents. Please retry shortly.")
    started = time.monotonic()
    receiver, sender = _ctx.Pipe(duplex=False)
    process = _ctx.Process(target=worker, args=(sender, content, settings, file_hash), daemon=True)
    try:
        process.start()
        sender.close()
        if not receiver.poll(timeout):
            log.warning("extract_proc timeout after=%.1fs limit=%ss pid=%s killed", time.monotonic() - started, timeout, process.pid)
            raise ServiceError(422, "This PDF took too long to process and was stopped. It may be malformed or too complex; "
                                    "try a smaller or simpler file.")
        try:
            kind, payload = receiver.recv()
        except (EOFError, OSError):
            log.warning("extract_proc child_died pid=%s exitcode=%s", process.pid, process.exitcode)
            raise ServiceError(422, "The PDF could not be processed (the parser stopped unexpectedly).") from None
        if kind != "ok":
            log.warning("extract_proc child_error=%s", payload)
            raise ServiceError(422, "The PDF could not be parsed.")
        log.info("extract_proc done elapsed=%.2fs pid=%s", time.monotonic() - started, process.pid)
        return payload
    finally:
        receiver.close()
        if process.is_alive():
            process.kill()
        process.join(5)
        slots.release()
