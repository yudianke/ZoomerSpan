"""Cover selection (cover page / blank first page / text only), the cover endpoint, its cache and the backfill."""
import io
import threading

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.backfill_covers import backfill
from app.db import Database
from app.main import create_app
from app.services import cover
from pdf_factory import LOREM, build_textbook, para


def artwork(color=(230, 130, 20), size=(600, 850)):
    image = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(image)
    draw.ellipse((120, 300, 480, 660), fill=(30, 60, 160))
    draw.rectangle((40, 40, 560, 120), fill=(250, 240, 200))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def cover_page(pdf):
    page = pdf.new_page()
    page.insert_image(page.rect, stream=artwork())
    para(page, 60, "Natural Sciences", size=36, font="hebo", height=60)
    para(page, 120, "Grade 5", size=18, height=30)
    return page


def text_page(pdf, title="1.1 More"):
    page = pdf.new_page()
    para(page, 70, title, size=15, font="hebo", height=30)
    for i in range(6):
        para(page, 110 + 90 * i, LOREM + " " + LOREM, height=80)


def build(*kinds):
    pdf = pymupdf.open()
    for kind in kinds:
        if kind == "cover":
            cover_page(pdf)
        elif kind == "blank":
            pdf.new_page()
        elif kind == "copyright":
            page = pdf.new_page()
            para(page, 700, "Copyright 2024 Example Press. All rights reserved. ISBN 978-0-00-000000-0. Published by Example Press.", size=9, height=50)
        else:
            text_page(pdf)
    data = pdf.tobytes()
    pdf.close()
    return data


def choose(data):
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        return cover.choose_cover(pdf)


def test_cover_on_page_one_is_chosen():
    chosen = choose(build("cover", "text", "text"))
    assert (chosen["method"], chosen["page"]) == ("page", 1)
    assert chosen["image"].width == 480 and chosen["image"].height > 480  # portrait thumbnail


def test_blank_first_page_falls_to_the_cover_on_page_two():
    chosen = choose(build("blank", "cover", "text"))
    assert (chosen["method"], chosen["page"]) == ("page", 2)


def test_copyright_first_page_is_skipped():
    chosen = choose(build("copyright", "cover", "text"))
    assert chosen["page"] == 2


def test_text_only_pdf_has_no_cover():
    assert choose(build("text", "text", "text")) is None


def test_all_blank_pdf_has_no_cover():
    assert choose(build("blank", "blank", "blank")) is None


def test_largest_picture_on_page_one_is_the_fallback():
    chosen = choose(build_textbook(pages=3))  # page 1: headline, a paragraph, one photo, no cover look
    assert chosen["method"] == "image" and chosen["page"] == 1
    assert chosen["image"].width > 100


def test_dominant_colour_is_the_artwork_not_the_paper():
    chosen = choose(build("cover", "text"))
    color = cover.dominant_color(chosen["image"])
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    assert r > 200 and 90 < g < 170 and b < 80  # orange background


@pytest.fixture
def shelf(settings):
    with TestClient(create_app(settings)) as client:
        yield client


def upload_pdf(client, data, name="book.pdf"):
    response = client.post("/api/documents", files={"file": (name, data)})
    assert response.status_code == 200, response.text
    return response.json()


def test_upload_returns_cover_fields_and_endpoint_serves_webp(shelf):
    doc = upload_pdf(shelf, build("cover", "text", "text", "text"))
    assert doc["cover_url"] == f"/api/documents/{doc['id']}/cover"
    assert doc["cover_color"].startswith("#") and len(doc["cover_color"]) == 7
    response = shelf.get(doc["cover_url"])
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert "max-age" in response.headers["cache-control"] and response.headers["x-content-type-options"] == "nosniff"
    image = Image.open(io.BytesIO(response.content))
    assert image.format == "WEBP" and image.width == 480
    assert shelf.get(f"/api/documents/{doc['id']}").json()["cover_url"] == doc["cover_url"]
    listed = next(d for d in shelf.get("/api/documents").json() if d["id"] == doc["id"])
    assert listed["cover_url"] == doc["cover_url"] and listed["cover_color"] == doc["cover_color"]
    assert "title" in listed and "section_count" in listed  # fields are only added


def test_text_only_document_has_null_cover(shelf):
    doc = upload_pdf(shelf, build("text", "text", "text"))
    assert doc["cover_url"] is None and doc["cover_color"] is None
    assert shelf.get(f"/api/documents/{doc['id']}/cover").status_code == 404
    listed = next(d for d in shelf.get("/api/documents").json() if d["id"] == doc["id"])
    assert listed["cover_url"] is None


def test_unknown_and_malformed_ids_are_rejected(shelf):
    assert shelf.get("/api/documents/00000000-0000-4000-8000-000000000000/cover").status_code == 404
    assert shelf.get("/api/documents/..%2F..%2Fetc%2Fpasswd/cover").status_code in (404, 422)
    assert shelf.get("/api/documents/not-a-uuid/cover").status_code == 422
    assert shelf.get("/api/documents/00000000-0000-4000-8000-000000000000/cover?path=/etc/passwd").status_code == 404


def test_cover_is_cached_by_file_hash(shelf, settings, monkeypatch):
    data = build("cover", "text")
    first, second = upload_pdf(shelf, data), upload_pdf(shelf, data, name="copy.pdf")  # same bytes -> same asset directory
    assert first["id"] != second["id"]
    monkeypatch.setattr(cover, "choose_cover", lambda pdf: pytest.fail("cover was analysed again"))
    assert shelf.get(first["cover_url"]).content == shelf.get(second["cover_url"]).content
    assert len(list(settings.assets_dir.glob("*/cover.webp"))) == 1


def test_existing_documents_get_their_cover_lazily(shelf, settings):
    doc = upload_pdf(shelf, build("cover", "text"))
    for path in settings.assets_dir.glob("*/cover.*"):  # a document stored before covers existed
        path.unlink()
    listed = next(d for d in shelf.get("/api/documents").json() if d["id"] == doc["id"])
    assert listed["cover_url"] and listed["cover_color"] is None  # advertised, colour unknown until rendered
    assert shelf.get(listed["cover_url"]).status_code == 200
    again = next(d for d in shelf.get("/api/documents").json() if d["id"] == doc["id"])
    assert again["cover_color"] == doc["cover_color"]


def test_backfill_script_fills_every_document(shelf, settings):
    ids = [upload_pdf(shelf, build("cover", "text"))["id"], upload_pdf(shelf, build("text", "text"))["id"]]
    for path in settings.assets_dir.glob("*/cover.*"):
        path.unlink()
    database = Database(settings.database_url)
    database.initialize()
    try:
        counts = backfill(settings, database)
    finally:
        database.close()
    assert counts == {"documents": 2, "cover": 1, "none": 1, "missing_file": 0, "failed": 0}
    assert len(list(settings.assets_dir.glob("*/cover.webp"))) == 1
    assert all(shelf.get("/api/documents").json())  # still serves


def test_slow_render_times_out_with_504(settings, monkeypatch):
    """Deterministic: the render blocks on an Event (no real elapsed-time dependence), and the upload, which also
    generates a cover, runs with the normal timeout; only the later GET sees the short one."""
    with TestClient(create_app(settings)) as client:
        doc = upload_pdf(client, build("cover", "text"))  # cover generated here, with the default (long) timeout
        for path in settings.assets_dir.glob("*/cover.*"):
            path.unlink()
        release = threading.Event()
        monkeypatch.setattr(cover, "choose_cover", lambda pdf: release.wait(30))
        monkeypatch.setattr(settings, "cover_timeout_seconds", 0.05)
        try:
            response = client.get(doc["cover_url"])
        finally:
            release.set()  # let the worker thread finish so nothing outlives the test
        assert response.status_code == 504 and "detail" in response.json()


def test_documents_without_a_source_file_have_no_cover(shelf):
    from app.services import demo  # noqa: F401  (sample documents stored without asset_key)
    response = shelf.post("/api/upload", files={"file": ("lesson.txt", b"Energy is the capacity to do work. " * 40)})
    assert response.status_code == 200
    doc = shelf.get(f"/api/documents/{response.json()['document_id']}").json()
    assert doc["cover_url"] is None
    assert shelf.get(f"/api/documents/{doc['id']}/cover").status_code == 404
