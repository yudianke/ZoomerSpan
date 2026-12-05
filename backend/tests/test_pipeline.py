import asyncio
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import Attempt, ChapterRecord
from app.main import create_app
from app.services import demo
from test_api import answer, assert_public, generate, upload


class FakeAgents:
    def __init__(self, failures=0):
        self.failures = failures
        self.events = []
        self.story_calls = []

    async def extract_knowledge(self, pages):
        self.events.append("extract")
        return demo.concepts_for(pages)

    async def generate_chapter(self, concepts, genre, difficulty, previous_chapter=None, feedback=None,
                               output_language=None, keep_terms_in_source_language=None):
        self.events.append("story")
        self.story_calls.append(deepcopy({"concepts": concepts, "genre": genre, "difficulty": difficulty,
                                         "previous_chapter": previous_chapter, "feedback": feedback,
                                         "output_language": output_language,
                                         "keep_terms": keep_terms_in_source_language}))
        return demo.chapter_draft(previous_chapter, (feedback or {}).get("learning_feedback", feedback))

    async def validate_chapter(self, pages, concepts, draft):
        self.events.append("validate")
        if self.failures:
            self.failures -= 1
            return {"status": "failed", "notes": ["Clarify constant power and no losses."]}
        return {"status": "passed", "notes": ["Fake validation for an offline orchestration test."]}

    async def render(self, draft, chapter_id):
        self.events.append("render")
        return {"images": {}, "visual_mode": "placeholder"}

    def functions(self):
        return {name: getattr(self, name) for name in ("extract_knowledge", "generate_chapter", "validate_chapter")}


def test_live_corrects_once_before_render_and_reuses_context(settings, lesson):
    settings.app_mode = "live"
    agents = FakeAgents(failures=1)
    with TestClient(create_app(settings, agents=agents.functions(), renderer=agents.render)) as client:
        chapter = generate(client, upload(client, lesson).json()["document_id"])
        assert chapter.status_code == 200, chapter.text
        # Art is drawn while the first draft is validated, and again for the corrected draft.
        assert [e for e in agents.events if e != "render"] == ["extract", "story", "validate", "story", "validate"]
        assert agents.events.count("render") == 2
        correction = agents.story_calls[1]["feedback"]
        assert correction["kind"] == "validation_correction" and correction["notes"]
        assert correction["draft_to_revise"]["quiz"]["correct_index"] == 1
        chapter = chapter.json()
        assert chapter["generation_mode"] == "live" and chapter["validation"]["status"] == "passed"
        assert_public(chapter)
        agents.events.clear()
        result = answer(client, chapter, 0)
        assert result.status_code == 200, result.text
        assert [e for e in agents.events if e != "render"] == ["story", "validate"]
        assert agents.events.count("render") == 1
        assert agents.story_calls[-1]["feedback"]["kind"] == "remediation"
        assert agents.story_calls[-1]["previous_chapter"]["characters"] == chapter["characters"]
        assert agents.story_calls[-1]["concepts"] == chapter["concepts"]
        assert agents.story_calls[-1]["genre"] == "fantasy"
        assert agents.story_calls[-1]["difficulty"] == "beginner"
        assert_public(result.json()["next_chapter"])


def test_persistent_validation_failure_publishes_with_warnings(settings, lesson):
    settings.app_mode = "live"
    agents = FakeAgents(failures=20)
    with TestClient(create_app(settings, agents=agents.functions(), renderer=agents.render)) as client:
        result = generate(client, upload(client, lesson).json()["document_id"])
        # A reviewer that never approves must not cost the learner the lesson: one correction, then publish.
        assert result.status_code == 200, result.text
        assert result.json()["validation"]["status"] == "warnings" and result.json()["validation"]["notes"]
        assert [e for e in agents.events if e != "render"] == ["extract", "story", "validate", "story", "validate"]
        with client.app.state.database.sessions() as session:
            assert session.scalar(select(func.count()).select_from(ChapterRecord)) == 1


def test_failed_panels_are_rewritten_alone_then_degraded_to_the_quote(settings, lesson):
    settings.app_mode = "live"
    agents = FakeAgents()
    revised = []

    async def validate(pages, concepts, draft):
        agents.events.append("validate")
        return {"status": "failed", "notes": ["p2: say only what the source says"],
                "issues": [{"severity": "error", "location": "p2", "message": "Claim not in the source", "correction": "fix"},
                           {"severity": "warning", "location": "p3", "message": "Wording is loose", "correction": "tighten"}]}

    async def revise_panels(concepts, draft, panel_ids, notes, **kwargs):
        revised.append(list(panel_ids))
        return draft  # the rewrite does not fix it: the second round fails again

    functions = {**agents.functions(), "validate_chapter": validate, "revise_panels": revise_panels}
    with TestClient(create_app(settings, agents=functions, renderer=agents.render)) as client:
        result = generate(client, upload(client, lesson).json()["document_id"])
        assert result.status_code == 200, result.text
        chapter = result.json()
        assert revised == [["p2"]] and agents.events.count("story") == 1  # only the failing strip, never the whole chapter
        assert chapter["validation"]["status"] == "warnings"
        p1, p2, p3 = chapter["panels"][:3]
        assert p2["quote_only"] and p2["dialogue"] == [{"speaker": "Textbook", "text": p2["source"]["quote"]}]
        assert p2["issues"] == ["Claim not in the source"] and p3["issues"] == ["Wording is loose"]
        assert not p1["quote_only"] and p1["issues"] == []
        assert any("p2" in note for note in chapter["validation"]["notes"])


def test_unavailable_validator_publishes_unchecked_lesson(settings, lesson):
    settings.app_mode = "live"
    agents = FakeAgents()

    async def validate(*args):
        raise RuntimeError("reviewer down")

    functions = {**agents.functions(), "validate_chapter": validate}
    with TestClient(create_app(settings, agents=functions, renderer=agents.render)) as client:
        result = generate(client, upload(client, lesson).json()["document_id"])
        assert result.status_code == 200, result.text
        assert result.json()["validation"]["status"] == "not_run"


def test_attempt_survives_failed_continuation_and_no_open_db_write_transaction(settings, lesson):
    settings.app_mode = "live"
    agents = FakeAgents()
    with TestClient(create_app(settings, agents=agents.functions(), renderer=agents.render)) as client:
        chapter = generate(client, upload(client, lesson).json()["document_id"]).json()
        async def fail_story(*args, **kwargs):
            # Independent transaction succeeds during the AI await; attempt is already committed.
            with client.app.state.database.sessions.begin() as session:
                assert session.scalar(select(func.count()).select_from(Attempt)) == 1
                session.execute(Attempt.__table__.update().values(correct=False))
            raise RuntimeError("private provider error, must not be exposed")
        client.app.state.pipeline.agents.implementations["generate_chapter"] = fail_story
        response = answer(client, chapter, 0)
        assert response.status_code == 502
        assert "Your answer was saved" in response.json()["detail"]
        assert "private provider" not in response.text
        assert client.app.state.database.mastery(chapter["document_id"]) == {"concept_1": 0}


def test_missing_live_modules_and_timeout_are_clear_errors(settings, lesson):
    settings.app_mode = "live"
    async def missing(*args, **kwargs):
        raise ImportError("No agent provider")
    with TestClient(create_app(settings, agents={"extract_knowledge": missing})) as client:
        document_id = upload(client, lesson).json()["document_id"]
        assert generate(client, document_id).status_code == 503
        async def slow(pages):
            await asyncio.sleep(1)
        settings.generation_timeout_seconds = 0.01
        client.app.state.pipeline.agents.implementations["extract_knowledge"] = slow
        result = generate(client, document_id)
        assert result.status_code == 504 and "timed out" in result.json()["detail"]


def test_visual_failure_keeps_validated_text(settings, lesson):
    settings.app_mode = "live"
    agents = FakeAgents()
    async def broken_renderer(*args):
        raise RuntimeError("private provider key must never be echoed")
    with TestClient(create_app(settings, agents=agents.functions(), renderer=broken_renderer)) as client:
        result = generate(client, upload(client, lesson).json()["document_id"])
        assert result.status_code == 200
        assert result.json()["validation"]["status"] == "passed"
        assert result.json()["visual_mode"] == "placeholder"
        assert all(p["image_url"].endswith(".svg") for p in result.json()["panels"])  # sketch placeholders
        assert "private provider" not in result.text


@pytest.mark.parametrize("failure", ["citation", "concept_reference", "answer_index"])
def test_bad_agent_output_is_rejected(settings, lesson, failure):
    settings.app_mode = "live"
    agents = FakeAgents()
    functions = agents.functions()
    if failure == "citation":
        async def extract(pages):
            concepts = demo.concepts_for(pages)
            concepts[0]["source_page"] = 6
            return concepts
        functions["extract_knowledge"] = extract
    else:
        async def story(*args, **kwargs):
            draft = demo.chapter_draft()
            if failure == "concept_reference":
                draft["panels"][0]["concept_ids"] = ["unknown"]
            else:
                draft["quiz"]["correct_index"] = 99
            return draft
        functions["generate_chapter"] = story
    with TestClient(create_app(settings, agents=functions, renderer=agents.render)) as client:
        result = generate(client, upload(client, lesson).json()["document_id"])
        assert result.status_code == 502
        assert "render" not in agents.events


def test_agent_cache_replays_without_provider_calls(settings, lesson):
    settings.app_mode = "live"
    settings.agent_cache_enabled = True
    agents = FakeAgents()
    with TestClient(create_app(settings, agents=agents.functions(), renderer=agents.render)) as client:
        document_id = upload(client, lesson).json()["document_id"]
        assert generate(client, document_id).status_code == 200
        assert len(list(settings.agent_cache_dir.rglob("*.json"))) == 3
        async def unavailable(*args, **kwargs):
            raise RuntimeError("Provider unavailable")
        client.app.state.pipeline.agents.implementations = {key: unavailable for key in agents.functions()}
        agents.events.clear()
        result = generate(client, document_id)
        assert result.status_code == 200 and agents.events == ["render"]
        assert result.json()["generation_mode"] == "live"


@pytest.mark.parametrize("panel_modes,expected", [
    (["live"] + ["cached"] * 7, "live"),
    (["live", "placeholder"] + ["cached"] * 6, "partial"),  # real art kept, one sketch
])
def test_task3_media_root_mixed_mode_and_safe_urls(settings, lesson, panel_modes, expected):
    settings.app_mode = "live"
    agents = FakeAgents()
    async def renderer(draft, chapter_id, *, media_root=None):
        assert media_root == settings.media_dir
        folder = media_root / chapter_id
        folder.mkdir()
        images, modes = {}, {}
        for panel, mode in zip(draft["panels"], panel_modes):
            filename = panel["id"] + ".webp"
            (folder / filename).write_bytes(b"fake image for routing test")
            images[panel["id"]] = f"/media/{chapter_id}/{filename}"
            modes[panel["id"]] = mode
        return {"images": images, "visual_mode": "mixed", "panel_modes": modes}
    with TestClient(create_app(settings, agents=agents.functions(), renderer=renderer)) as client:
        result = generate(client, upload(client, lesson).json()["document_id"])
        assert result.status_code == 200, result.text
        assert result.json()["visual_mode"] == expected
        for panel in result.json()["panels"]:
            assert client.get(panel["image_url"]).status_code == 200


def test_renderer_missing_files_and_outside_urls_become_placeholders(settings, lesson):
    settings.app_mode = "live"
    agents = FakeAgents()
    async def renderer(draft, chapter_id):
        return {"images": {"p1": f"/media/{chapter_id}/missing.webp", "p2": "/media/../app.db",
                           "p3": "https://untrusted.invalid/image.png", "p4": None}, "visual_mode": "live"}
    with TestClient(create_app(settings, agents=agents.functions(), renderer=renderer)) as client:
        result = generate(client, upload(client, lesson).json()["document_id"])
        assert result.status_code == 200
        assert result.json()["visual_mode"] == "placeholder"
        chapter_id = result.json()["chapter_id"]
        # every panel with unusable art gets a sketch inside its own media folder, never the untrusted URL
        assert all(panel["image_url"] == f"/media/{chapter_id}/{panel['id']}.svg" for panel in result.json()["panels"])


def test_changed_continuation_characters_are_rejected(settings, lesson):
    settings.app_mode = "live"
    agents = FakeAgents()
    with TestClient(create_app(settings, agents=agents.functions(), renderer=agents.render)) as client:
        chapter = generate(client, upload(client, lesson).json()["document_id"]).json()
        async def story(*args, **kwargs):
            draft = demo.chapter_draft()
            draft["characters"][0]["id"] = "stranger"
            return draft
        client.app.state.pipeline.agents.implementations["generate_chapter"] = story
        result = answer(client, chapter, 1)
        assert result.status_code == 502 and "preserve" in result.json()["detail"]


def test_only_first_five_pdf_pages_reach_live_agents(settings):
    import pymupdf
    settings.app_mode = "live"
    settings.max_pdf_pages = 5
    agents = FakeAgents()
    pages_seen = []
    async def extract(pages):
        pages_seen.extend(pages)
        return [{"id":"concept_1", "name":"Energy", "explanation":"Energy = power times time.",
                 "source_page":3, "source_excerpt":"Energy = power times time."}]
    functions = agents.functions()
    functions["extract_knowledge"] = extract
    with pymupdf.open() as pdf:
        for i in range(6):
            page = pdf.new_page()
            page.insert_text((72, 72), "Energy = power times time." if i == 2 else f"Page {i + 1}.")
        content = pdf.tobytes()
    with TestClient(create_app(settings, agents=functions, renderer=agents.render)) as client:
        document_id = upload(client, content, "six.pdf").json()["document_id"]
        result = generate(client, document_id)
        assert result.status_code == 200, result.text
        assert [page["page"] for page in pages_seen] == [1, 2, 3, 4, 5]
        assert result.json()["concepts"][0]["source_page"] == 3


def test_output_language_reaches_story_agent(settings, lesson):
    settings.app_mode = "live"
    agents = FakeAgents()
    with TestClient(create_app(settings, agents=agents.functions(), renderer=agents.render)) as client:
        doc = upload(client, lesson).json()["document_id"]
        assert generate(client, doc).status_code == 200
        assert agents.story_calls[-1]["output_language"] == "en"  # the default is English
        body = {"document_id": doc, "output_language": "zh-CN", "keep_terms_in_source_language": True}
        assert client.post("/api/generate", json=body).status_code == 200
        assert agents.story_calls[-1]["output_language"] == "en"  # anything else is treated as en
        assert agents.story_calls[-1]["keep_terms"] is True
