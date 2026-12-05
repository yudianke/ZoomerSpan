"""Lazy teammate imports and private JSON result caching; demo imports neither module."""
import asyncio
import hashlib
import importlib
import inspect
import json
import logging
import os
import tempfile
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from .errors import ServiceError
from .gemini import GeminiClient, configured_model, provider_error

log = logging.getLogger(__name__)
MODULES = {
    "extract_knowledge": "app.agents.knowledge",
    "generate_chapter": "app.agents.story",
    "validate_chapter": "app.agents.validation",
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

    async def call(self, name, *args, **kwargs):
        log.info("agent step=%s input_ready", name)
        provider = self.settings.text_provider
        model = configured_model() if provider == "gemini" else os.getenv("OPENAI_TEXT_MODEL", "gpt-6.2-sol")
        payload = json.dumps([self.settings.agent_cache_namespace, provider, model, name, args, kwargs], sort_keys=True)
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
            log.info("agent step=%s model_call", name)
            async def invoke():
                if provider == "gemini":
                    if "client" not in inspect.signature(function).parameters:
                        raise ServiceError(503, f"Live module {name} must accept client= for Gemini integration.")
                    async with GeminiClient(self.settings.generation_timeout_seconds) as client:
                        return await function(*args, **kwargs, client=client)
                return await function(*args, **kwargs)
            result = await asyncio.wait_for(invoke(), timeout=self.settings.generation_timeout_seconds)
            # Save the unvalidated module result before applying backend schema parsing.
            # Provider SDK responses must additionally be saved before parsing inside agents.
            if self.settings.agent_cache_enabled:
                await run_in_threadpool(atomic_json, path, result)
            log.info("agent step=%s output_received", name)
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
            if provider == "gemini" and (mapped := provider_error(exc)):
                raise mapped from None
            raise ServiceError(502, f"AI step {name} failed. Please retry or check the server configuration.") from None


class VisualGateway:
    def __init__(self, settings, renderer=None):
        self.settings, self.renderer = settings, renderer

    async def render(self, draft, chapter_id):
        fallback = {"images": {}, "visual_mode": "placeholder"}
        if self.settings.text_provider == "gemini":
            # This profile is for free-tier text. Never invoke a paid image provider,
            # even when an unrelated OPENAI_API_KEY happens to exist in the environment.
            log.info("visual chapter=%s mode=placeholder provider=gemini_text_only", chapter_id)
            return fallback
        try:
            function = self.renderer or getattr(importlib.import_module("app.visuals.generator"), "render_panels")
            # Task 3 already supports this optional kwarg; keep its files and public API intact.
            kwargs = {"media_root": self.settings.media_dir} if "media_root" in inspect.signature(function).parameters else {}
            log.info("visual chapter=%s model_call", chapter_id)
            result = await asyncio.wait_for(function(draft, chapter_id, **kwargs), self.settings.visual_timeout_seconds)
            if not isinstance(result, dict) or not isinstance(result.get("images"), dict):
                raise ValueError("Invalid visual output")
            mode = result.get("visual_mode")
            if mode == "mixed":
                # v1 has no mixed enum: conservatively report any missing art as placeholder.
                modes = set(result.get("panel_modes", {}).values())
                mode = "placeholder" if not modes or "placeholder" in modes else "live" if "live" in modes else "cached"
            if mode not in {"live", "cached", "placeholder"}:
                raise ValueError("Invalid visual mode")
            images = {}
            for panel in draft["panels"]:
                url = result["images"].get(panel["id"])
                valid = False
                if isinstance(url, str) and url.startswith(f"/media/{chapter_id}/"):
                    path = (self.settings.media_dir / url.removeprefix("/media/")).resolve()
                    valid = (path.is_relative_to(self.settings.media_dir / chapter_id)
                             and path.suffix.lower() in {".webp", ".png", ".jpg", ".jpeg"}
                             and await run_in_threadpool(path.is_file))
                images[panel["id"]] = url if valid else None
                if not valid:
                    mode = "placeholder"
            log.info("visual chapter=%s output=%s", chapter_id, mode)
            return {"images": images, "visual_mode": mode}
        except Exception as exc:
            log.warning("visual chapter=%s fallback=placeholder error_type=%s", chapter_id, type(exc).__name__)
            return fallback
