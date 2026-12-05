"""Latency behaviour of the live pipeline: independent steps overlap, steps time out, partial text comes first."""
import asyncio
import os
import time
from copy import deepcopy

from fastapi.testclient import TestClient

from app.agents import llm
from app.main import create_app
from app.services import demo
from test_api import generate, upload

DELAY = 0.4


class SlowAgents:
    """Fake agents that take DELAY seconds each and log when they start and finish."""

    def __init__(self, validate_delay=DELAY, render_delay=DELAY, extract_delay=DELAY):
        self.marks, self.validate_delay, self.render_delay, self.extract_delay = [], validate_delay, render_delay, extract_delay

    async def extract_knowledge(self, pages):
        self.marks.append(("extract", "start", time.monotonic()))
        await asyncio.sleep(self.extract_delay)
        self.marks.append(("extract", "end", time.monotonic()))
        return demo.concepts_for(pages)

    async def generate_chapter(self, concepts, genre, difficulty, previous_chapter=None, feedback=None):
        await asyncio.sleep(0.01)
        return demo.chapter_draft(previous_chapter, feedback)

    async def validate_chapter(self, pages, concepts, draft):
        self.marks.append(("validate", "start", time.monotonic()))
        await asyncio.sleep(self.validate_delay)
        self.marks.append(("validate", "end", time.monotonic()))
        return {"status": "passed", "notes": []}

    async def render(self, draft, chapter_id):
        self.marks.append(("render", "start", time.monotonic()))
        await asyncio.sleep(self.render_delay)
        self.marks.append(("render", "end", time.monotonic()))
        return {"images": {}, "visual_mode": "placeholder"}

    def functions(self):
        return {name: getattr(self, name) for name in ("extract_knowledge", "generate_chapter", "validate_chapter")}

    def at(self, step, edge):
        return next(t for s, e, t in self.marks if s == step and e == edge)


class SlowCast:
    def __init__(self):
        self.marks = []

    async def prepare(self, document_id):
        self.marks.append(("start", time.monotonic()))
        await asyncio.sleep(DELAY)
        self.marks.append(("end", time.monotonic()))
        return None


def test_extract_and_cast_run_concurrently(settings, lesson):
    settings.app_mode = "live"
    agents = SlowAgents(validate_delay=0.01, render_delay=0.01)
    cast = SlowCast()
    with TestClient(create_app(settings, agents=agents.functions(), renderer=agents.render)) as client:
        client.app.state.pipeline.cast_service = cast
        assert generate(client, upload(client, lesson).json()["document_id"]).status_code == 200
    cast_start, cast_end = cast.marks[0][1], cast.marks[1][1]
    assert agents.at("extract", "start") < cast_end and cast_start < agents.at("extract", "end")


def test_rendering_overlaps_validation(settings, lesson):
    settings.app_mode = "live"
    agents = SlowAgents()
    with TestClient(create_app(settings, agents=agents.functions(), renderer=agents.render)) as client:
        assert generate(client, upload(client, lesson).json()["document_id"]).status_code == 200
    assert agents.at("render", "start") < agents.at("validate", "end")
    assert agents.at("validate", "start") < agents.at("render", "end")


def test_generation_step_timeout_is_a_504(settings, lesson):
    settings.app_mode = "live"
    agents = SlowAgents(extract_delay=5)
    settings.generation_timeout_seconds = 0.05
    with TestClient(create_app(settings, agents=agents.functions(), renderer=agents.render)) as client:
        started = time.monotonic()
        result = generate(client, upload(client, lesson).json()["document_id"])
        assert result.status_code == 504 and "timed out" in result.json()["detail"]
        assert time.monotonic() - started < 3  # the slow step was abandoned, not awaited


def test_visual_timeout_falls_back_to_placeholders(settings, lesson):
    settings.app_mode = "live"
    settings.visual_timeout_seconds = 0.05
    agents = SlowAgents(validate_delay=0.01, render_delay=5)
    with TestClient(create_app(settings, agents=agents.functions(), renderer=agents.render)) as client:
        started = time.monotonic()
        result = generate(client, upload(client, lesson).json()["document_id"])
        assert result.status_code == 200 and result.json()["visual_mode"] == "placeholder"
        assert time.monotonic() - started < 3


def test_story_text_is_reported_before_validation_and_art():
    from app.services.pipeline import Pipeline
    from app.config import Settings
    events = []

    async def progress(step, **info):
        events.append((step, info.get("partial")))

    agents = SlowAgents(validate_delay=0.01, render_delay=0.01)
    pages = [{"page": 1, "text": (demo.SOURCE_PATH.read_text(encoding="utf-8"))}]
    pipeline = Pipeline(Settings(app_mode="live"), agents.functions(), agents.render)
    record = asyncio.run(pipeline.generate({"id": "d", "pages": pages}, "fantasy", "beginner", progress=progress))
    assert record["status"] == "ready"
    steps = [s for s, _ in events]
    ready = next(i for i, (s, p) in enumerate(events) if s == "story" and p)
    assert ready < steps.index("validate") and ready < steps.index("visuals")
    text = events[ready][1]["draft_panels"]
    assert text and {"id", "scene", "dialogue"} <= set(text[0])


def test_thinking_is_off_for_deepseek_and_overridable(monkeypatch):
    for name in ("LLM_THINKING", "LLM_THINKING_VALIDATE", "LLM_API_STYLE", "LLM_TEXT_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_API_STYLE", "chat")
    monkeypatch.setenv("LLM_TEXT_MODEL", "deepseek/deepseek-flash")
    assert llm._settings("story")["extra_body"] == {"thinking": {"type": "disabled"}}
    monkeypatch.setenv("LLM_THINKING_VALIDATE", "on")
    assert llm._settings("validate")["extra_body"] is None
    assert llm._settings("story")["extra_body"] is not None
    monkeypatch.setenv("LLM_TEXT_MODEL", "gpt-6.2-sol")
    assert llm._settings("story")["extra_body"] is None
    monkeypatch.setenv("LLM_API_STYLE", "responses")
    monkeypatch.setenv("LLM_TEXT_MODEL", "deepseek/deepseek-flash")
    assert llm._settings("story")["extra_body"] is None
