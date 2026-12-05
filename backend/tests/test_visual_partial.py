"""A slow or failed panel must not throw away panels that were already drawn."""
import asyncio
import base64
import io
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from app.config import Settings
from app.services.adapters import VisualGateway
from app.visuals.generator import render_panels


def png():
    out = io.BytesIO()
    Image.new("RGB", (64, 48), "green").save(out, "PNG")
    return out.getvalue()


def draft(n=4):
    return {"characters": [], "visual_style": "manhwa",
            "panels": [{"id": f"p{i}", "scene": f"scene {i}", "image_prompt": f"image {i}", "alt_text": "a", "dialogue": []}
                       for i in range(1, n + 1)]}


class StallingImages:
    """Draws panels normally, but the Nth call never returns."""
    def __init__(self, stall_on):
        self.stall_on, self.calls = stall_on, 0

    async def generate(self, **kwargs):
        self.calls += 1
        if self.calls == self.stall_on:
            await asyncio.sleep(30)
        data = base64.b64encode(png()).decode()
        return SimpleNamespace(data=[SimpleNamespace(b64_json=data)], usage=None,
                               model_dump_json=lambda: json.dumps({"data": [{"b64_json": data}]}))

    edit = generate


def settings_for(tmp_path, **kwargs):
    return Settings(database_url=f"sqlite:///{tmp_path / 'a.db'}", media_dir=tmp_path / "media", **kwargs)


def test_generator_times_out_one_panel_and_keeps_the_rest(tmp_path, monkeypatch):
    monkeypatch.setenv("VISUAL_MODE", "live")
    monkeypatch.setenv("VISUAL_TIMEOUT_SECONDS", "0.3")
    api = StallingImages(stall_on=3)
    result = asyncio.run(render_panels(draft(), "c1", client=SimpleNamespace(images=api), media_root=tmp_path / "media"))
    assert result["panel_modes"] == {"p1": "live", "p2": "live", "p3": "placeholder", "p4": "live"}
    assert result["errors"] == {"p3": "TimeoutError"}


def test_gateway_whole_render_timeout_keeps_drawn_panels_and_sketches_the_rest(tmp_path):
    settings = settings_for(tmp_path, visual_timeout_seconds=0.1)  # ceiling = 0.1 s x 4 panels

    async def renderer(d, chapter_id, *, media_root=None):
        for pid in ("p1", "p2"):  # two panels land on disk, then the third never finishes
            target = Path(media_root) / chapter_id / f"{pid}.webp"
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (64, 48), "blue").save(target, "WEBP")
        await asyncio.sleep(30)

    result = asyncio.run(VisualGateway(settings, renderer).render(draft(), "c2"))
    assert result["visual_mode"] == "partial"
    assert result["panel_modes"] == {"p1": "live", "p2": "live", "p3": "placeholder", "p4": "placeholder"}
    assert result["images"]["p1"] == "/media/c2/p1.webp" and result["images"]["p2"] == "/media/c2/p2.webp"
    for pid in ("p3", "p4"):
        assert result["images"][pid].endswith(".svg")
        assert (settings.media_dir / result["images"][pid].removeprefix("/media/")).is_file()
    assert (settings.media_dir / "c2" / "p1.webp").is_file()  # the real art was not replaced


def test_gateway_reports_real_modes_per_panel(tmp_path):
    settings = settings_for(tmp_path)

    async def renderer(d, chapter_id, *, media_root=None):
        return await render_panels(d, chapter_id, client=SimpleNamespace(images=StallingImages(stall_on=0)), media_root=media_root)

    import os
    os.environ["VISUAL_MODE"] = "live"
    try:
        result = asyncio.run(VisualGateway(settings, renderer).render(draft(), "c3"))
    finally:
        del os.environ["VISUAL_MODE"]
    assert result["visual_mode"] == "live" and set(result["panel_modes"].values()) == {"live"}


def test_chapter_api_exposes_partial_and_per_panel_modes(settings, lesson):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from test_api import generate, upload
    from test_cast import FakeAgents

    settings.app_mode = "live"
    agents = FakeAgents()

    async def renderer(d, chapter_id, *, media_root=None):
        ids = [p["id"] for p in d["panels"]]
        target = Path(media_root) / chapter_id / f"{ids[0]}.webp"
        target.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 48), "red").save(target, "WEBP")
        return {"images": {ids[0]: f"/media/{chapter_id}/{ids[0]}.webp"}, "visual_mode": "mixed",
                "panel_modes": {ids[0]: "live"}, "errors": {}}

    with TestClient(create_app(settings, agents=agents.functions(), renderer=renderer)) as client:
        chapter = generate(client, upload(client, lesson).json()["document_id"]).json()
    assert chapter["visual_mode"] == "partial"
    modes = [p["visual_mode"] for p in chapter["panels"]]
    assert modes[0] == "live" and set(modes[1:]) == {"placeholder"}
    assert chapter["panels"][0]["image_url"].endswith(".webp") and chapter["panels"][1]["image_url"].endswith(".svg")
