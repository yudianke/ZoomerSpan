"""Lazy teammate imports and private JSON result caching; demo imports neither module."""
import asyncio
import hashlib
import importlib
import inspect
import json
import logging
import os
import tempfile
import time
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from .errors import ServiceError

log = logging.getLogger(__name__)
MODULES = {
    "extract_knowledge": "app.agents.knowledge",
    "generate_chapter": "app.agents.story",
    "validate_chapter": "app.agents.validation",
    "make_bible": "app.agents.bible",
    "revise_panels": "app.agents.story",
    "generate_opening": "app.agents.story",
    "generate_chapter_rest": "app.agents.story",
}


def normalize_agent_result(name, result):
    """Accept v1 plus the already-shipped Task 2 envelopes, without editing agents/."""
    if name == "extract_knowledge" and isinstance(result, dict) and "concepts" in result:
        return result["concepts"]
    if name == "validate_chapter" and isinstance(result, dict) and "status" not in result and type(result.get("passed")) is bool:
        issues = result.get("issues")
        instructions = result.get("correction_instructions")
        uncovered = result.get("uncovered_concept_ids")
        if (not isinstance(issues, list) or not all(isinstance(issue, dict) for issue in issues)
                or not isinstance(instructions, list) or not all(isinstance(note, str) for note in instructions)
                or not isinstance(uncovered, list) or type(result.get("answer_correct")) is not bool):
            raise ServiceError(502, "Academic validation returned an invalid Task 2 report.")
        passed = (result["passed"] and result["answer_correct"] and not uncovered
                  and not any(issue.get("severity") == "error" for issue in issues))
        notes = [f"{issue.get('location', 'chapter')}: {issue.get('message', '')}" for issue in issues]
        notes.extend(note for note in instructions if note not in notes)
        if not result["answer_correct"]:
            notes.append("Correct the quiz answer and ensure exactly one option is correct.")
        if uncovered:
            notes.append("Teach all uncovered concepts: " + ", ".join(str(cid) for cid in uncovered))
        return {"status": "passed" if passed else "failed", "notes": notes}
    return result


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            json.dump(value, output, ensure_ascii=False)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def read_cache(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class AgentGateway:
    def __init__(self, settings, implementations=None):
        self.settings = settings
        self.implementations = implementations or {}

    async def call(self, name, *args, optional=None, **kwargs):
        """optional kwargs are passed only to implementations that declare them (or **kwargs)."""
        log.info("agent step=%s input_ready", name)
        optional = optional or {}
        payload = json.dumps([self.settings.agent_cache_namespace, name, args, kwargs, optional], sort_keys=True)
        key = hashlib.sha256(payload.encode()).hexdigest()
        path = self.settings.agent_cache_dir / name / f"{key}.json"
        if self.settings.agent_cache_enabled:
            cached = await run_in_threadpool(read_cache, path)
            if cached is not None:
                log.info("agent step=%s output=cache", name)
                return normalize_agent_result(name, cached)
        try:
            function = self.implementations.get(name)
            if function is None:
                module = importlib.import_module(MODULES[name])
                function = getattr(module, name)
            if not inspect.iscoroutinefunction(function):
                raise ServiceError(503, f"Live module {name} must export an async function.")
            params = inspect.signature(function).parameters
            if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
                kwargs = {**kwargs, **optional}
            else:
                kwargs = {**kwargs, **{k: v for k, v in optional.items() if k in params}}
            log.info("agent step=%s model_call", name)
            started = time.monotonic()
            result = await asyncio.wait_for(function(*args, **kwargs), timeout=self.settings.generation_timeout_seconds)
            # Save the unvalidated module result before applying backend schema parsing.
            # Provider SDK responses must additionally be saved before parsing inside agents.
            if self.settings.agent_cache_enabled:
                await run_in_threadpool(atomic_json, path, result)
            log.info("agent step=%s output_received elapsed=%.1fs", name, time.monotonic() - started)
            return normalize_agent_result(name, result)
        except ServiceError:
            raise
        except (ImportError, AttributeError):
            log.warning("agent step=%s module_unavailable", name)
            raise ServiceError(503, f"Live module {name} is unavailable. Integrate Task 2 or use APP_MODE=demo with the bundled lesson.") from None
        except TimeoutError:
            log.warning("agent step=%s timeout", name)
            raise ServiceError(504, f"AI step {name} timed out. Please retry.") from None
        except Exception as exc:
            log.warning("agent step=%s error_type=%s", name, type(exc).__name__)
            raise ServiceError(502, f"AI step {name} failed. Please retry or check the server configuration.") from None


class VisualGateway:
    def __init__(self, settings, renderer=None):
        self.settings, self.renderer = settings, renderer

    async def render(self, draft, chapter_id):
        """Render the chapter's panels. Timeouts are per panel (inside the renderer); the whole call only has a
        generous ceiling of `visual_timeout_seconds` per panel. Panels already drawn are kept on any failure and
        only the missing ones get SVG sketches. Result: images, panel_modes and visual_mode (live, cached,
        placeholder or partial)."""
        panels = draft["panels"]
        started = time.monotonic()
        result, failure = None, None
        try:
            function = self.renderer or getattr(importlib.import_module("app.visuals.generator"), "render_panels")
            # Task 3 already supports this optional kwarg; keep its files and public API intact.
            kwargs = {"media_root": self.settings.media_dir} if "media_root" in inspect.signature(function).parameters else {}
            log.info("visual chapter=%s model_call panels=%d", chapter_id, len(panels))
            ceiling = self.settings.visual_timeout_seconds * max(1, len(panels))
            result = await asyncio.wait_for(function(draft, chapter_id, **kwargs), ceiling)
            if not isinstance(result, dict) or not isinstance(result.get("images"), dict):
                raise ValueError("Invalid visual output")
        except Exception as exc:
            failure, result = type(exc).__name__, None
            log.warning("visual chapter=%s render_failed error_type=%s elapsed=%.1fs", chapter_id, failure, time.monotonic() - started)
        images, modes = {}, {}
        reported = (result or {}).get("panel_modes") or {}
        overall = (result or {}).get("visual_mode")
        for panel in panels:
            pid = panel["id"]
            url = (result or {}).get("images", {}).get(pid)
            if not (isinstance(url, str) and url.startswith(f"/media/{chapter_id}/")):
                # Failed run: recover panels the renderer already wrote to disk.
                url = f"/media/{chapter_id}/{pid}.webp" if result is None else None
            valid = False
            if url:
                path = (self.settings.media_dir / url.removeprefix("/media/")).resolve()
                valid = (path.is_relative_to(self.settings.media_dir / chapter_id)
                         and path.suffix.lower() in {".webp", ".png", ".jpg", ".jpeg", ".svg"}
                         and await run_in_threadpool(path.is_file))
            if not valid:
                images[pid], modes[pid] = None, "placeholder"
                continue
            images[pid] = url
            mode = reported.get(pid) or (overall if overall in {"live", "cached"} else None)
            modes[pid] = mode if mode in {"live", "cached", "placeholder"} else ("placeholder" if url.endswith(".svg") else "live")
        missing = {pid for pid, url in images.items() if url is None}
        if missing:  # no art for these panels: hand-drawn SVG sketches instead of an empty slot
            images.update((await self.sketch(draft, chapter_id, only=missing))["images"])
        kinds = set(modes.values())
        if kinds == {"placeholder"}:
            mode = "placeholder"
        elif "placeholder" in kinds:
            mode = "partial"
        else:
            mode = "live" if "live" in kinds else "cached"
        log.info("visual chapter=%s output=%s real=%d sketched=%d failure=%s elapsed=%.1fs", chapter_id, mode,
                 sum(1 for m in modes.values() if m != "placeholder"), len(missing), failure, time.monotonic() - started)
        return {"images": images, "visual_mode": mode, "panel_modes": modes}

    async def sketch(self, draft, chapter_id, only=None):
        """Write deterministic hand-drawn SVG placeholders for the chapter's panels (never raises)."""
        try:
            from app.visuals.sketch import render_chapter_svgs
            return await run_in_threadpool(render_chapter_svgs, draft, chapter_id, self.settings.media_dir, only)
        except Exception as exc:
            log.warning("visual chapter=%s sketch_failed error_type=%s", chapter_id, type(exc).__name__)
            return {"images": {}, "visual_mode": "placeholder"}
