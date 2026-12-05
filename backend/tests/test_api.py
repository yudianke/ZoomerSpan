import json
from uuid import uuid4

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from app.config import BACKEND_ROOT, Settings
from app.db import Attempt, Database
from app.main import create_app


def upload(client, content, filename="lesson.txt"):
    return client.post("/api/upload", files={"file": (filename, content)})


def generate(client, document_id):
    return client.post("/api/generate", json={"document_id": document_id, "genre": "fantasy", "difficulty": "beginner"})


def answer(client, chapter, selected_index, quiz_id="q1"):
    return client.post("/api/answer", json={"chapter_id": chapter["chapter_id"], "quiz_id": quiz_id, "selected_index": selected_index})


def assert_public(chapter):
    assert "correct_index" not in json.dumps(chapter)
    assert "image_prompt" not in json.dumps(chapter)
    assert "explanation" not in chapter["quiz"]
    assert chapter["chapter_id"] and chapter["document_id"]
    assert 4 <= len(chapter["panels"]) <= 16


def test_health_and_cors(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    result = client.options("/api/generate", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
    assert result.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_demo_end_to_end_branches_mastery_and_restart(client, lesson, settings):
    document = upload(client, lesson).json()
    assert document["page_count"] == 1 and not document["truncated"]
    response = generate(client, document["document_id"])
    assert response.status_code == 200, response.text
    chapter = response.json()
    assert_public(chapter)
    assert chapter["generation_mode"] == "demo"
    assert chapter["validation"]["status"] == "not_run"
    assert chapter["visual_mode"] == "placeholder"
    # demo mode draws hand-drawn SVG sketches instead of leaving the slot empty
    for panel in chapter["panels"]:
        assert panel["image_url"].endswith(f"/{panel['id']}.svg")
        art = client.get(panel["image_url"])
        assert art.status_code == 200 and art.headers["content-type"].startswith("image/svg+xml")
        assert "<script" not in art.text and panel["dialogue"][0]["text"][:20] in art.text

    wrong = answer(client, chapter, 0)
    assert wrong.status_code == 200, wrong.text
    wrong = wrong.json()
    assert wrong["correct"] is False and wrong["mastery"] == {"concept_1": 0}
    assert wrong["next_chapter"]["title"] == "One Hour at a Time"
    correct = answer(client, chapter, 1).json()
    assert correct["correct"] is True and correct["mastery"] == {"concept_1": 1}
    assert correct["next_chapter"]["title"] == "Beyond the Lantern Bridge"
    for result in (wrong, correct):
        next_chapter = result["next_chapter"]
        assert_public(next_chapter)
        assert next_chapter["characters"] == chapter["characters"]
        assert next_chapter["concepts"] == chapter["concepts"]
    # Answer the advanced quiz using its own private answer, not the original q1's answer.
    advanced = answer(client, correct["next_chapter"], 0).json()
    assert advanced["correct"] is True
    assert answer(client, chapter, 1).json()["mastery"] == {"concept_1": 1}

    second = upload(client, lesson).json()
    second_chapter = generate(client, second["document_id"]).json()
    assert answer(client, second_chapter, 0).json()["mastery"] == {"concept_1": 0}
    assert client.app.state.database.mastery(document["document_id"]) == {"concept_1": 1}

    reopened = Database(settings.database_url)
    try:
        assert reopened.document(document["document_id"], with_pages=True)["pages"][0]["page"] == 1
        stored = reopened.chapter(chapter["chapter_id"])
        assert stored["draft"]["quiz"]["correct_index"] == 1
        assert stored["genre"] == "fantasy" and stored["difficulty"] == "beginner"
    finally:
        reopened.close()
    # An entirely new app can grade a chapter created before reopening the database.
    with TestClient(create_app(settings)) as restarted:
        assert answer(restarted, chapter, 1).status_code == 200


@pytest.mark.parametrize("filename,content,status", [
    ("empty.txt", b"", 422), ("blank.txt", b" \n\t", 422),
    ("bad.txt", b"\xff\xfe", 422), ("binary.txt", b"a\x00b", 422),
    ("fake.pdf", b"Not a PDF", 422), ("broken.pdf", b"%PDF-1.7\ninvalid", 422),
    ("image.png", b"abc", 415), ("too_big.txt", b"a" * (5 * 1024 * 1024 + 1), 413),
])
def test_invalid_uploads(client, filename, content, status):
    client.app.state.settings.max_upload_bytes = 5 * 1024 * 1024
    response = upload(client, content, filename)
    assert response.status_code == status
    assert isinstance(response.json()["detail"], str)


def test_unknown_ids_bad_quiz_and_strict_integer_indices(client, lesson):
    assert generate(client, str(uuid4())).status_code == 404
    assert answer(client, {"chapter_id": str(uuid4())}, 0).status_code == 404
    chapter = generate(client, upload(client, lesson).json()["document_id"]).json()
    assert answer(client, chapter, 0, "another_quiz").status_code == 404
    for index in [-1, 3, 200, True, False, "1", 1.0, None]:
        response = answer(client, chapter, index)
        assert response.status_code == 422, response.text
        assert isinstance(response.json()["detail"], str)
    for body in [{}, {"document_id": "not-a-uuid"}, {"document_id": str(uuid4()), "extra": "bad"}]:
        assert isinstance(client.post("/api/generate", json=body).json()["detail"], str)
    assert isinstance(client.post("/api/upload").json()["detail"], str)
    with client.app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Attempt)) == 0


def test_demo_templates_any_document_but_fixture_keeps_its_style_limit(client, lesson):
    text = (b"Rocks form in three ways. Igneous rocks cool from molten magma beneath the surface of the earth. "
            b"Sedimentary rocks are made of layers of sediment pressed together over millions of years. "
            b"Metamorphic rocks change form under intense heat and pressure deep underground.")
    chapter = generate(client, upload(client, text).json()["document_id"])
    assert chapter.status_code == 200, chapter.text
    chapter = chapter.json()
    assert chapter["generation_mode"] == "demo" and chapter["validation"]["status"] == "not_run"
    assert chapter["concepts"][0]["source_excerpt"] in text.decode()
    assert chapter["quiz"]["options"] and "correct_index" not in str(chapter)
    document_id = upload(client, lesson).json()["document_id"]
    response = client.post("/api/generate", json={"document_id": document_id, "genre": "mystery"})
    assert response.status_code == 422


def test_pdf_real_pages_total_count_truncation_and_no_ocr(client):
    client.app.state.settings.max_pdf_pages = 5
    with pymupdf.open() as pdf:
        for i in range(7):
            page = pdf.new_page()
            if i != 1:
                page.insert_text((72, 72), f"Original page {i + 1}. Energy = power times time.")
        content = pdf.tobytes()
    response = upload(client, content, "seven.pdf")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["page_count"] == 7 and result["truncated"] is True
    pages = client.app.state.database.document(result["document_id"], with_pages=True)["pages"]
    assert [page["page"] for page in pages] == [1, 2, 3, 4, 5]
    assert pages[1]["text"] == ""
    assert "Original page 3" in pages[2]["text"]
    assert "Original page 6" not in str(pages)
    with pymupdf.open() as pdf:
        pdf.new_page()
        assert upload(client, pdf.tobytes(), "blank.pdf").status_code == 422
    with pymupdf.open() as pdf:
        for i in range(6):
            page = pdf.new_page()
            if i == 5:
                page.insert_text((72, 72), "Text only on page six.")
        assert upload(client, pdf.tobytes(), "text_too_late.pdf").status_code == 422


def test_static_mount_exposes_only_media(client, settings):
    (settings.media_dir / "example.webp").write_bytes(b"sample-art")
    assert client.get("/media/example.webp").content == b"sample-art"
    assert client.get("/media/../app.db").status_code == 404
    assert client.get("/media/%2e%2e/app.db").status_code == 404
    assert client.get("/media/app.db").status_code == 404
    assert isinstance(client.get("/unknown").json()["detail"], str)


def test_openapi_public_models_do_not_include_private_fields(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    for name in ["Chapter", "Panel", "Quiz", "AnswerResponse"]:
        assert "correct_index" not in json.dumps(schemas[name])
        assert "image_prompt" not in json.dumps(schemas[name])
    assert schemas["ErrorResponse"]["properties"]["detail"]["type"] == "string"


def test_media_configuration_rejects_source_private_data_and_ancestors(settings):
    for path in [BACKEND_ROOT, BACKEND_ROOT.parent, BACKEND_ROOT / "app", BACKEND_ROOT / "uploads/subfolder",
                 BACKEND_ROOT / "data", settings.agent_cache_dir, settings.agent_cache_dir.parent]:
        with pytest.raises(ValueError, match="MEDIA_DIR"):
            Settings(database_url=settings.database_url, media_dir=path, agent_cache_dir=settings.agent_cache_dir)


def test_relative_paths_are_independent_of_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = Settings()
    assert config.media_dir == BACKEND_ROOT / "media"
    assert make_url(config.database_url).database == str(BACKEND_ROOT / "data/zoomerspan.db")


def test_bundled_public_fixture_matches_demo(client, lesson):
    from pathlib import Path
    example = json.loads((Path(__file__).parents[1] / "app/services/fixtures/chapter.public.json").read_text())
    actual = generate(client, upload(client, lesson).json()["document_id"]).json()
    for key in ("chapter_id", "document_id"):
        actual[key] = example[key]
    for panel in actual["panels"]:  # demo mode draws SVG sketches; the public fixture predates them
        assert panel.pop("image_url").endswith(".svg")
        assert panel.pop("visual_mode") == "placeholder"
    for panel in example["panels"]:
        panel.pop("image_url")
    assert actual == example
