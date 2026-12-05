"""Story bible persistence, the lesson view handed to the story agent, and GET /api/documents/{id}/story."""
import asyncio
import copy
import json
from pathlib import Path

from app.services.story_bible import StoryService
from test_api import upload

SAMPLE = json.loads((Path(__file__).parents[1] / "app/agents/samples/pipeline.json").read_text())
SECTIONS = [{"id": "s1", "title": "Intro", "module_id": "m1", "kind": "lesson"},
            {"id": "s2", "title": "Food chains", "module_id": "m1", "kind": "lesson"},
            {"id": "s3", "title": "Energy flow", "module_id": "m2", "kind": "lesson"}]
PLAN = {"logline": "Two kids restore a meadow.", "protagonist_goal": "Save the meadow",
        "central_conflict": "The food chain is breaking", "climax": "They rebuild it",
        "modules": [{"module_id": "m1", "arc_title": "Who eats whom", "summary": "s", "conflict": "c", "resolution": "r"},
                    {"module_id": "m2", "arc_title": "Where energy goes", "summary": "s", "conflict": "c", "resolution": "r"}],
        "character_arcs": [{"name": "Nova", "role": "protagonist", "start": "guesses", "growth": "tests", "end": "reasons"}],
        "foreshadowing": [{"id": "f1", "text": "a silent pond", "pays_off_in_module": "m2"}],
        "progress": {"sections": [], "character_growth": {}, "planted": [], "resolved": []}}


def test_bible_created_once_viewed_recorded_and_public(client, lesson):
    document_id = upload(client, lesson).json()["document_id"]
    calls = []

    async def make_bible(title, sections, characters=None):
        calls.append((title, [s["id"] for s in sections]))
        return copy.deepcopy(PLAN)

    pipeline = client.app.state.pipeline
    pipeline.agents.implementations["make_bible"] = make_bible
    service = StoryService(client.app.state.database, pipeline)
    document = {"id": document_id, "title": "Meadow", "sections": SECTIONS, "section_id": "s2", "update_bible": True}

    assert client.get(f"/api/documents/{document_id}/story").json()["status"] == "none"
    view = asyncio.run(service.prepare(document))
    assert view["current_module"]["arc_title"] == "Who eats whom"
    assert view["next_lesson_title"] == "Energy flow" and calls == [("Meadow", ["s1", "s2", "s3"])]
    assert asyncio.run(service.prepare({**document, "section_id": "s3"}))["next_lesson_title"] is None
    assert len(calls) == 1  # created once, then read from the database

    draft = copy.deepcopy(SAMPLE["chapter"])
    draft["arc"]["planted_foreshadowing"] = ["a silent pond"]
    asyncio.run(service.record({**document, "update_bible": False}, draft))  # continuations do not update it
    assert client.get(f"/api/documents/{document_id}/story").json()["modules"][0]["started"] is False
    asyncio.run(service.record(document, draft))
    story = client.get(f"/api/documents/{document_id}/story").json()
    assert story["status"] == "ready" and story["logline"] == PLAN["logline"]
    assert [m["arc_title"] for m in story["modules"]] == ["Who eats whom", "Where energy goes"]
    assert story["modules"][0]["started"] is True and story["characters"][0]["name"] == "Nova"
    assert "climax" not in story and "foreshadowing" not in json.dumps(story)
    stored = client.app.state.database.story_bible(document_id)
    assert [p["id"] for p in stored["progress"]["planted"]] == ["f1"]


def test_bible_failure_does_not_block_generation(client, lesson):
    document_id = upload(client, lesson).json()["document_id"]

    async def broken(*args):
        raise RuntimeError("provider down")

    pipeline = client.app.state.pipeline
    pipeline.agents.implementations["make_bible"] = broken
    service = StoryService(client.app.state.database, pipeline)
    document = {"id": document_id, "title": "Meadow", "sections": SECTIONS, "section_id": "s1"}
    assert asyncio.run(service.prepare(document)) is None
    assert asyncio.run(service.prepare({"id": document_id, "sections": [], "section_id": None})) is None
    assert client.get(f"/api/documents/{document_id}/story").json()["status"] == "none"
