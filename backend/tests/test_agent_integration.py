"""Exercise Task 2's real exports with fake provider responses, never a paid SDK call."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agents import knowledge, llm, story, validation
from app.main import create_app
from app.services import demo
from app.services.adapters import normalize_agent_result
from test_api import answer, assert_public, generate, upload


@pytest.mark.parametrize("requires_correction", [False, True])
def test_real_agent_exports_through_backend_with_fake_provider(settings, lesson, tmp_path, monkeypatch, requires_correction):
    settings.app_mode = "live"
    monkeypatch.setenv("STORY_STAGED", "false")  # this test scripts the single-call story; see the staged test below
    monkeypatch.setenv("AGENT_RAW_DIR", str(tmp_path / "provider_raw"))
    monkeypatch.setenv("OPENAI_API_KEY", "")
    for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_TEXT_MODEL", "LLM_API_STYLE"):
        monkeypatch.setenv(name, "")
    concepts = demo.concepts_for([{"page": 1, "text": lesson.decode()}])
    concept = {**concepts[0], "definitions": [], "formulas": ["E = P x t"], "examples": [],
               "learning_objective":"Calculate energy"}
    # Task 2 assigns IDs from names; fake story outputs must reference that resulting ID.
    concept_id = "energy_and_power"
    def output_draft(feedback=None):
        draft = demo.chapter_draft(feedback=feedback)
        draft.pop("visual_style")
        draft.pop("segments")  # derived from strips by the story agent
        for panel in draft["panels"]:
            panel.pop("beat")  # derived from arc_beat by the story agent
            panel.pop("image_url")
            panel["concept_ids"] = [concept_id]
            # "verified" is added by the story agent, never produced by the model.
            panel["source"].pop("verified")
            panel["sources"] = [panel["source"]]
        draft["quiz"]["concept_id"] = concept_id
        return draft
    passed = {"issues": [], "covered_concept_ids": [concept_id], "answer_correct": True, "panel_checks": []}
    failed = {"issues": [{"severity":"error", "location":"p1", "message":"Clarify assumptions",
                          "correction":"Mention constant power and no losses"}],
              "covered_concept_ids":[concept_id], "answer_correct":True, "panel_checks":[]}
    corrected = output_draft()
    corrected["panels"][0]["dialogue"][0]["text"] += " We assume constant power and no losses."
    outputs = [{"concepts":[concept]}, output_draft()]
    # A failed panel triggers a partial revision: the reviewer named p1, so only its strip (p1-p4) is rewritten.
    revision = {"panels": corrected["panels"][:4]}
    outputs += [failed, revision, passed] if requires_correction else [passed]
    outputs += [output_draft({"kind":"remediation"}), passed]
    calls = []
    async def create(**kwargs):
        calls.append(kwargs)
        payload = json.dumps(outputs.pop(0))
        return SimpleNamespace(output_text=payload, model_dump_json=lambda: json.dumps({"text":payload}))
    fake_client = SimpleNamespace(responses=SimpleNamespace(create=create))
    async def fake_ask(step, instructions, payload, schema, **kwargs):
        return await llm.ask(step, instructions, payload, schema, client=fake_client, check=kwargs.get("check"))
    for module in (knowledge, story, validation):
        monkeypatch.setattr(module, "ask", fake_ask)
    async def placeholder(*args):
        return {"images":{}, "visual_mode":"placeholder"}
    # No injected agent implementations: lazy imports resolve the actual teammate exports.
    with TestClient(create_app(settings, renderer=placeholder)) as client:
        response = generate(client, upload(client, lesson).json()["document_id"])
        assert response.status_code == 200, response.text
        chapter = response.json()
        assert chapter["validation"]["status"] == "passed"
        assert chapter["concepts"][0]["id"] == concept_id
        result = answer(client, chapter, 0)
        assert result.status_code == 200, result.text
        assert result.json()["correct"] is False
        assert result.json()["next_chapter"]["title"] == "One Hour at a Time"
        assert_public(result.json()["next_chapter"])
        feedback = json.loads(calls[-2]["input"])["feedback"]
        assert feedback["kind"] == "remediation" and feedback["concept_id"] == concept_id
        if requires_correction:
            revise = json.loads(calls[3]["input"])
            assert revise["notes"] and [p["id"] for p in revise["strips_to_rewrite"]] == ["p1", "p2", "p3", "p4"]
            assert "p5" in [p["id"] for p in revise["rest_of_lesson"]]
        assert not outputs
    raw = list((tmp_path / "provider_raw").glob("*.raw.json"))
    assert raw and all(json.loads(path.read_text()) for path in raw)


def test_inconsistent_task2_validation_cannot_pass():
    result = {"passed":True, "issues":[], "uncovered_concept_ids":[],
              "answer_correct":False, "correction_instructions":[]}
    assert normalize_agent_result("validate_chapter", result)["status"] == "failed"
    result["answer_correct"] = True
    assert normalize_agent_result("validate_chapter", result)["status"] == "passed"
    assert normalize_agent_result("extract_knowledge", {"learning_objectives":[], "concepts":[{"id":"c1"}]}) == [{"id":"c1"}]


def test_staged_story_shows_first_strip_before_the_rest(settings, lesson, tmp_path, monkeypatch):
    """Opening strip (4 panels) is reported as soon as its call returns; the second call completes the lesson."""
    import asyncio
    settings.app_mode = "live"
    monkeypatch.setenv("AGENT_RAW_DIR", str(tmp_path / "provider_raw"))
    monkeypatch.setenv("OPENAI_API_KEY", "")
    concepts = demo.concepts_for([{"page": 1, "text": lesson.decode()}])
    concept = {**concepts[0], "definitions": [], "formulas": ["E = P x t"], "examples": [], "learning_objective": "Calculate energy"}
    concept_id = "energy_and_power"
    full = demo.chapter_draft()
    full.pop("visual_style"), full.pop("segments")
    for panel in full["panels"]:
        panel.pop("image_url"), panel.pop("beat")
        panel["concept_ids"] = [concept_id]
        panel["source"].pop("verified")
        panel["sources"] = [panel["source"]]
    full["quiz"]["concept_id"] = concept_id
    first = {"title": full["title"], "characters": full["characters"], "panels": full["panels"][:4],
             "strips": full["strips"][:1]}
    rest = {"panels": full["panels"][4:], "strips": full["strips"][1:], "story_summary": full["story_summary"],
            "arc": full["arc"], "quiz": full["quiz"]}
    passed = {"issues": [], "covered_concept_ids": [concept_id], "answer_correct": True, "panel_checks": []}
    outputs, calls = [{"concepts": [concept]}, first, rest, passed], []

    async def create(**kwargs):
        calls.append(kwargs)
        payload = json.dumps(outputs.pop(0))
        return SimpleNamespace(output_text=payload, model_dump_json=lambda: json.dumps({"text": payload}))

    fake_client = SimpleNamespace(responses=SimpleNamespace(create=create))

    async def fake_ask(step, instructions, payload, schema, **kwargs):
        return await llm.ask(step, instructions, payload, schema, client=fake_client, check=kwargs.get("check"))
    for module in (knowledge, story, validation):
        monkeypatch.setattr(module, "ask", fake_ask)

    async def placeholder(*args):
        return {"images": {}, "visual_mode": "placeholder"}

    events = []

    async def progress(step, **info):
        events.append((step, len(calls), [p["id"] for p in (info.get("partial") or {}).get("draft_panels", [])]))

    with TestClient(create_app(settings, renderer=placeholder)) as client:
        document_id = upload(client, lesson).json()["document_id"]
        chapter = asyncio.run(client.app.state.library.generate(document_id, None, "fantasy", "beginner", progress=progress))
    assert [p.id for p in chapter.panels] == [f"p{i}" for i in range(1, 9)]
    assert [s.panel_ids for s in chapter.strips] == [[f"p{i}" for i in range(1, 5)], [f"p{i}" for i in range(5, 9)]]
    assert chapter.arc.hook and chapter.quiz.id == "q1"
    first_ready = [e for e in events if e[2] == ["p1", "p2", "p3", "p4"]]
    assert first_ready and first_ready[0][1] == 2  # reported after exactly extract + opening, before the rest was requested
    assert "part 1 of 2" in calls[1]["instructions"] and "part 2 of 2" in calls[2]["instructions"]
    assert json.loads(calls[2]["input"])["opening"]["panels"][0]["id"] == "p1"
    assert not outputs
