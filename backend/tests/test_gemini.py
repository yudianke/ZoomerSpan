"""Google compatibility uses fake completions only; tests never consume quota."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services import demo
from app.services.adapters import AgentGateway
from app.services.gemini import GOOGLE_OPENAI_BASE_URL, provider_error
from test_api import answer, assert_public, generate, upload


def test_gemini_real_agents_end_to_end_raw_cache_and_no_paid_images(settings, lesson, tmp_path, monkeypatch):
    settings.app_mode = "live"
    settings.text_provider = "gemini"
    settings.agent_cache_enabled = True
    monkeypatch.setenv("GEMINI_API_KEY", "fake-google-key")
    monkeypatch.setenv("OPENAI_API_KEY", "fake-openai-key-must-not-be-used")
    monkeypatch.setenv("OPENAI_TEXT_MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setenv("AGENT_RAW_DIR", str(tmp_path / "raw"))
    concept = {**demo.concepts_for([{"page":1, "text":lesson.decode()}])[0],
               "definitions":[], "formulas":[], "examples":[], "learning_objective":"Calculate energy"}
    def draft(feedback=None):
        data = demo.chapter_draft(feedback=feedback)
        data.pop("visual_style")
        for panel in data["panels"]:
            panel.pop("image_url")
            panel["concept_ids"] = ["energy_and_power"]
        data["quiz"]["concept_id"] = "energy_and_power"
        return data
    review = {"issues":[], "covered_concept_ids":["energy_and_power"], "answer_correct":True}
    outputs = [{"concepts":[concept]}, draft(), review, draft({"kind":"remediation"}), review]
    requests, clients = [], []
    class FakeSDK:
        def __init__(self, **kwargs):
            assert kwargs["api_key"] == "fake-google-key"
            assert kwargs["base_url"] == GOOGLE_OPENAI_BASE_URL
            assert kwargs["max_retries"] == 0
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))
            self.closed = False
            clients.append(self)
        async def create(self, **kwargs):
            requests.append(kwargs)
            text = json.dumps(outputs.pop(0))
            raw = {"choices":[{"message":{"content":text}}]}
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                                   model_dump_json=lambda: json.dumps(raw))
        async def close(self):
            self.closed = True
    monkeypatch.setattr("openai.AsyncOpenAI", FakeSDK)
    async def forbidden_image_call(*args, **kwargs):
        pytest.fail("Gemini text-only profile must never call any renderer")
    with TestClient(create_app(settings, renderer=forbidden_image_call)) as client:
        document_id = upload(client, lesson).json()["document_id"]
        response = generate(client, document_id)
        assert response.status_code == 200, response.text
        chapter = response.json()
        assert_public(chapter)
        assert chapter["generation_mode"] == "live" and chapter["validation"]["status"] == "passed"
        assert chapter["visual_mode"] == "placeholder"
        assert all(panel["image_url"] is None for panel in chapter["panels"])
        assert generate(client, document_id).status_code == 200
        assert len(requests) == 3  # same inputs reuse backend cache
        result = answer(client, chapter, 0)
        assert result.status_code == 200, result.text
        assert result.json()["next_chapter"]["title"] == "One Hour at a Time"
        assert_public(result.json()["next_chapter"])
    assert not outputs and all(client.closed for client in clients)
    for request in requests:
        assert request["model"] == "gemini-3.1-flash-lite"
        assert request["messages"][0]["role"] == "system"
        assert request["response_format"]["json_schema"]["strict"] is True
    raw_files = list((tmp_path / "raw").glob("*.raw.json"))
    assert len(raw_files) == 5
    assert all("choices" in json.loads(path.read_text()) for path in raw_files)


def test_gemini_missing_key_and_wrong_model_are_actionable(settings, lesson, monkeypatch):
    settings.app_mode = "live"
    settings.text_provider = "gemini"
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_TEXT_MODEL", "gemini-3.1-flash-lite")
    with TestClient(create_app(settings)) as client:
        document_id = upload(client, lesson).json()["document_id"]
        response = generate(client, document_id)
        assert response.status_code == 503 and "GEMINI_API_KEY" in response.json()["detail"]
        monkeypatch.setenv("OPENAI_TEXT_MODEL", "gpt-6.2-sol")
        response = generate(client, document_id)
        assert response.status_code == 503 and "OPENAI_TEXT_MODEL" in response.json()["detail"]


def test_gemini_cast_and_search_never_use_paid_providers(settings, lesson, monkeypatch):
    settings.app_mode = "live"
    settings.text_provider = "gemini"
    monkeypatch.setenv("OPENAI_API_KEY", "unrelated-key")
    monkeypatch.setenv("EMBEDDING_API_KEY", "unrelated-embedding-key")
    monkeypatch.setenv("VISUAL_MODE", "live")
    def forbidden_client(*args, **kwargs):
        pytest.fail("Cast and knowledge extras must stay offline for Gemini")
    monkeypatch.setattr("openai.AsyncOpenAI", forbidden_client)
    monkeypatch.setattr("openai.OpenAI", forbidden_client)
    app = create_app(settings)
    assert app.state.knowledge.embedder is None and not app.state.knowledge.use_llm
    with TestClient(app) as client:
        document_id = upload(client, lesson).json()["document_id"]
        cast_url = f"/api/documents/{document_id}/cast"
        assert client.get(cast_url).json()["live_refs"] is False
        response = client.post(cast_url + "/regenerate", json={})
        assert response.status_code == 200, response.text
        assert all(c["ref_mode"] == "placeholder" for c in response.json()["characters"])
        response = client.get("/api/search", params={"q":"energy", "document_id":document_id})
        assert response.status_code == 200 and response.headers["X-Search-Mode"] == "keyword"


@pytest.mark.parametrize("status,expected", [(429,429), (401,503), (403,503), (402,503)])
def test_gemini_provider_errors_are_sanitized(status, expected):
    error = RuntimeError("private provider response and key")
    error.status_code = status
    wrapped = RuntimeError("AgentError")
    wrapped.__cause__ = error
    result = provider_error(wrapped)
    assert result.status_code == expected
    assert "private provider" not in result.detail


def test_cache_identity_includes_provider_and_model(settings, monkeypatch):
    settings.agent_cache_enabled = True
    calls = []
    async def fake(pages, *, client=None):
        calls.append(client is not None)
        return [{"id":"a"}]
    class NoNetworkClient:
        def __init__(self, timeout): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
    monkeypatch.setattr("app.services.adapters.GeminiClient", NoNetworkClient)
    monkeypatch.setenv("OPENAI_TEXT_MODEL", "gemini-3.1-flash-lite")
    gateway = AgentGateway(settings, {"extract_knowledge":fake})
    asyncio.run(gateway.call("extract_knowledge", []))
    settings.text_provider = "gemini"
    asyncio.run(gateway.call("extract_knowledge", []))
    asyncio.run(gateway.call("extract_knowledge", []))
    monkeypatch.setenv("OPENAI_TEXT_MODEL", "gemini-test-other")
    asyncio.run(gateway.call("extract_knowledge", []))
    assert calls == [False, True, True]
