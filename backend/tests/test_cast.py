"""Cast endpoints, reference portraits, cast-aware rendering. No paid calls: a fake image client is injected."""
import base64
import io
import json
from copy import deepcopy
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.services import demo
from test_api import generate, upload


class FakeResponse:
    def __init__(self):
        out = io.BytesIO()
        Image.new("RGB", (64, 64), "blue").save(out, "PNG")
        self.data = [SimpleNamespace(b64_json=base64.b64encode(out.getvalue()).decode())]
        self.usage = None

    def model_dump_json(self):
        return json.dumps({"data": [{"b64_json": self.data[0].b64_json}]})


class FakeImages:
    def __init__(self):
        self.calls = []

    async def generate(self, **kwargs):
        self.calls.append(("generate", kwargs))
        return FakeResponse()

    async def edit(self, **kwargs):
        self.calls.append(("edit", kwargs))
        return FakeResponse()


class FakeAgents:
    def __init__(self):
        self.story_calls = []

    async def extract_knowledge(self, pages):
        return demo.concepts_for(pages)

    async def generate_chapter(self, concepts, genre, difficulty, previous_chapter=None, feedback=None, cast=None):
        self.story_calls.append(deepcopy({"genre": genre, "cast": cast, "previous": previous_chapter}))
        draft = demo.chapter_draft(previous_chapter, feedback)
        if cast:
            names = [c["name"] for c in cast["characters"]]
            draft["characters"] = [{k: c[k] for k in ("id", "name", "description")} for c in cast["characters"]]
            for panel in draft["panels"]:
                for line in panel["dialogue"]:
                    line["speaker"] = names[0]
                panel["image_prompt"] = f"{names[0]} and {names[1]} in a lantern-lit scene"
            draft["visual_style"] = cast["style"]
        return draft

    async def validate_chapter(self, pages, concepts, draft):
        return {"status": "passed", "notes": []}

    def functions(self):
        return {n: getattr(self, n) for n in ("extract_knowledge", "generate_chapter", "validate_chapter")}


def doc(client, lesson):
    return upload(client, lesson).json()["document_id"]


def test_cast_defaults_put_and_validation(client, lesson):
    did = doc(client, lesson)
    cast = client.get(f"/api/documents/{did}/cast").json()
    assert 2 <= len(cast["characters"]) <= 4 and cast["style"] == "manhwa"
    assert {s["id"] for s in cast["styles"]} == {"manga", "manhwa", "comic"}
    assert cast["characters"][0]["ref_url"] is None
    assert [s["label"] for s in cast["styles"]] == ["Manga (B&W)", "Manhwa / Webtoon (color)", "Western comic"]
    assert [g["label"] for g in cast["genres"]] == ["Adventure", "Mystery", "School", "Sci-fi", "Fantasy"]
    assert client.get(f"/api/documents/{did}/cast").json()["characters"] == cast["characters"]  # stable

    chars = [{k: c[k] for k in ("id", "name", "appearance", "palette", "personality", "catchphrase")} for c in cast["characters"]]
    chars[0]["appearance"] = "Tall, silver cape"
    updated = client.put(f"/api/documents/{did}/cast", json={"style": "comic", "genre": "scifi", "characters": chars})
    assert updated.status_code == 200, updated.text
    assert updated.json()["style"] == "comic" and updated.json()["genre"] == "scifi"
    assert updated.json()["characters"][0]["appearance"] == "Tall, silver cape"
    assert client.get(f"/api/documents/{did}/cast").json()["style"] == "comic"
    # style-only update keeps the characters
    assert client.put(f"/api/documents/{did}/cast", json={"style": "manga"}).json()["characters"][0]["name"] == chars[0]["name"]

    for bad in ({"style": "oil"}, {"genre": "cooking"}, {"characters": chars[:1]},
                {"characters": chars * 3}, {"characters": [{**chars[0], "name": "x" * 99}, chars[1]]},
                {"characters": [chars[0], {**chars[1], "name": chars[0]["name"], "id": "z"}]}, {"extra": 1}):
        assert client.put(f"/api/documents/{did}/cast", json=bad).status_code == 422, bad
    assert client.get("/api/documents/00000000-0000-0000-0000-000000000000/cast").status_code == 404


def test_regenerate_demo_makes_placeholder_without_paid_calls(client, lesson, settings):
    did = doc(client, lesson)
    cast = client.get(f"/api/documents/{did}/cast").json()
    first = cast["characters"][0]["id"]
    result = client.post(f"/api/documents/{did}/cast/regenerate", json={"character_id": first})
    assert result.status_code == 200, result.text
    char = result.json()["characters"][0]
    assert char["ref_mode"] == "placeholder" and char["ref_url"].startswith(f"/media/cast/{did}/")
    assert client.get(char["ref_url"]).status_code == 200
    assert client.post(f"/api/documents/{did}/cast/regenerate", json={"character_id": "nobody"}).status_code == 404
    # editing the look marks the reference stale
    chars = [{k: c[k] for k in ("id", "name", "appearance", "palette", "personality", "catchphrase")} for c in result.json()["characters"]]
    chars[0]["palette"] = "purple"
    stale = client.put(f"/api/documents/{did}/cast", json={"characters": chars}).json()["characters"][0]
    assert stale["ref_stale"] is True and stale["ref_url"] == char["ref_url"]


def test_live_refs_once_then_panels_get_reference_images(settings, lesson):
    settings.app_mode = "live"
    images, agents = FakeImages(), FakeAgents()
    rendered = {}

    async def render(draft, chapter_id):  # records what the pipeline hands the visual engine
        rendered["cast"] = draft.get("cast")
        return {"images": {}, "visual_mode": "placeholder"}

    app = create_app(settings, agents=agents.functions(), renderer=render)
    app.state.cast.client = SimpleNamespace(images=images)
    with TestClient(app) as client:
        did = doc(client, lesson)
        cast = client.get(f"/api/documents/{did}/cast").json()
        client.put(f"/api/documents/{did}/cast", json={"style": "manga", "genre": "mystery"})
        chapter = generate(client, did)
        assert chapter.status_code == 200, chapter.text
        n = len(cast["characters"])
        assert [c[0] for c in images.calls] == ["generate"] * n  # one reference per character
        assert all("manga" in c[1]["prompt"].lower() or "black and white" in c[1]["prompt"].lower() for c in images.calls)
        assert agents.story_calls[0]["genre"] == "fantasy" and agents.story_calls[0]["cast"]["style"] == "manga"
        # request genre wins and is what the chapter stores; the cast genre only supplies the mood when it is not a preset
        assert agents.story_calls[0]["cast"]["genre"] == "fantasy"
        assert app.state.database.chapter(chapter.json()["chapter_id"])["genre"] == "fantasy"
        noir = client.post("/api/generate", json={"document_id": did, "genre": "noir", "difficulty": "beginner"})
        assert noir.status_code == 200, noir.text
        assert agents.story_calls[-1]["genre"] == "noir" and agents.story_calls[-1]["cast"]["genre"] == "mystery"
        assert rendered["cast"]["genre"] == "mystery"
        assert app.state.database.chapter(noir.json()["chapter_id"])["genre"] == "noir"
        assert [c["name"] for c in chapter.json()["characters"]] == [c["name"] for c in cast["characters"]]
        refs = rendered["cast"]["characters"]
        assert len(refs) == n and all(r["ref_path"].endswith(".webp") for r in refs)
        # second chapter: no new reference calls
        before = len(images.calls)
        assert generate(client, did).status_code == 200
        assert len(images.calls) == before
        # forced regenerate of one character calls the model once more
        client.post(f"/api/documents/{did}/cast/regenerate", json={"character_id": cast["characters"][0]["id"]})
        assert len(images.calls) == before + 1
