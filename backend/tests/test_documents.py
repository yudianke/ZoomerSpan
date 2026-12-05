import io
from uuid import uuid4

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.services import hooks, demo
from app.services.pdf_extract import caption_label, find_references
from pdf_factory import build_textbook, png
from test_api import upload
from test_pipeline import FakeAgents


def post_doc(client, content, name="book.pdf"):
    response = client.post("/api/documents", files={"file": (name, content)})
    assert response.status_code == 200, response.text
    return response.json()


def test_label_parsing():
    assert caption_label("Figure 3.2: Energy flow")[:2] == ("figure", "3.2")
    assert caption_label("Fig. 4 Something")[:2] == ("figure", "4")
    assert caption_label("Table 1. Units")[:2] == ("table", "1")
    assert caption_label("图3-2 能量")[:2] == ("figure", "3-2")
    assert caption_label("Figure 3.2 shows the energy") is None  # body text, not a caption
    assert [(k, n) for _, k, n in find_references("see Figures 1.1 and 1.2, and Table 2.")] == [
        ("figure", "1.1"), ("figure", "1.2"), ("table", "2")]
    assert find_references("We can figure out the table 3 hours later")[0][2] == "3"  # lowercase still matches a number
    assert find_references("figure it out") == []


def test_textbook_extraction_structure(client):
    doc = post_doc(client, build_textbook())
    assert doc["page_count"] == 3 and doc["processed_page_count"] == 3 and doc["status"] == "ready"
    pages = [client.get(f"/api/documents/{doc['id']}/pages/{n}").json() for n in (1, 2, 3)]
    text = " ".join(b["text"] for p in pages for b in p["blocks"])
    assert "Physics 101" not in text and "Page 2" not in text  # running header/footer and page numbers removed
    kinds = {f["id"].split("-", 5)[-1]: f for f in doc["figures"]}
    labels = sorted(f["label"] for f in doc["figures"])
    assert labels == ["Figure 1.1", "Figure 1.2", "Table 1"], labels  # the repeated logo is not a figure
    by_label = {f["label"]: f for f in doc["figures"]}
    assert by_label["Figure 1.1"]["kind"] == "raster" and by_label["Figure 1.1"]["page"] == 1
    assert by_label["Figure 1.1"]["caption"].startswith("Figure 1.1: Energy flow")
    assert by_label["Figure 1.2"]["kind"] == "vector" and by_label["Figure 1.2"]["page"] == 2
    assert by_label["Table 1"]["type"] == "table"
    assert all(0 <= v <= 1 for f in doc["figures"] for v in f["bbox"])
    heads = [(b["text"], b["level"]) for p in pages for b in p["blocks"] if b["type"] == "heading"]
    assert heads[0] == ("Chapter 1 Energy", 1) and ("1.1 Power and energy", 2) in heads
    # references resolve to the right figure ids
    refs = {(r["text"], p["page"]): r for p in pages for r in p["references"]}
    p1 = pages[0]["references"]
    assert {r["label"]: r["target_figure_id"] for r in p1} == {"Figure 1.1": by_label["Figure 1.1"]["id"], "Table 1": by_label["Table 1"]["id"]}
    p2 = {r["label"]: r["target_figure_id"] for r in pages[1]["references"]}
    assert p2 == {"Figure 1.1": by_label["Figure 1.1"]["id"], "Figure 1.2": by_label["Figure 1.2"]["id"]}
    p3 = {r["label"]: r["target_figure_id"] for r in pages[2]["references"]}
    assert p3["Figure 1.2"] == by_label["Figure 1.2"]["id"] and p3["Figure 9.9"] is None
    # two columns: left column read before the right column
    order = [b["text"].split()[0] for b in pages[1]["blocks"] if b["text"].split()[0].endswith(("ONE", "TWO"))]
    assert order == ["LEFTONE", "LEFTTWO", "RIGHTONE", "RIGHTTWO"]
    assert kinds


def test_figure_and_page_images_are_served(client):
    doc = post_doc(client, build_textbook())
    for figure in doc["figures"]:
        response = client.get(figure["url"])
        assert response.status_code == 200
        image = Image.open(io.BytesIO(response.content))
        assert image.size == (figure["width"], figure["height"]) and max(image.size) <= 1600
        assert response.headers["content-type"] == ("image/webp" if figure["kind"] == "raster" else "image/png")
        assert response.headers["x-content-type-options"] == "nosniff"
    page = client.get(f"/api/documents/{doc['id']}/pages/1/image?scale=1")
    assert page.status_code == 200 and page.content[:4] == b"\x89PNG"
    assert client.get(f"/api/documents/{doc['id']}/pages/9/image").status_code == 404
    assert client.get(f"/api/documents/{doc['id']}/pages/99").status_code == 404


def test_figure_access_is_scoped_to_its_document(client, settings):
    doc = post_doc(client, build_textbook())
    local = doc["figures"][0]["id"].split("-", 5)[-1]
    for bad in ["x", "../../etc/passwd", f"{uuid4()}-{local}", f"{doc['id']}-nope", f"{doc['id']}-../../source.pdf", doc["id"] + "-" + "a" * 90]:
        assert client.get(f"/api/figures/{bad}").status_code in (404, 422), bad
    assert client.get(f"/api/figures/..%2f..%2fapp.db").status_code in (404, 422)
    assert client.get(f"/api/documents/{uuid4()}/pages/1").status_code == 404
    assert client.get(f"/api/documents/{doc['id']}/pages/1/image?scale=99").status_code == 422


def test_extraction_is_cached_by_file_hash(client, settings):
    content = build_textbook()
    first, second = post_doc(client, content), post_doc(client, content)
    assert first["id"] != second["id"]
    assert len([p for p in settings.assets_dir.iterdir() if not p.name.startswith(".")]) == 1
    assert [f["label"] for f in first["figures"]] == [f["label"] for f in second["figures"]]
    assert first["figures"][0]["id"] != second["figures"][0]["id"]  # ids are per document
    assert [d["id"] for d in client.get("/api/documents").json()][:2] == [second["id"], first["id"]]


def test_sections_from_outline_and_hierarchy(client, settings):
    settings.min_section_words = 10
    doc = post_doc(client, build_textbook(pages=4, outline=True))
    assert doc["outline_source"] == "outline"
    sections = doc["sections"]
    assert [s["order"] for s in sections] == list(range(len(sections)))
    assert sections[0]["level"] == 1 and sections[0]["kind"] == "module" and sections[0]["parent_id"] is None
    assert all(s["module_id"] == sections[0]["id"] for s in sections)
    lessons = [s for s in sections if s["level"] == 2]
    assert lessons and all(s["parent_id"] == sections[0]["id"] and s["kind"] == "lesson" for s in lessons)
    assert any(f for s in sections for f in s["figure_ids"])
    listed = client.get("/api/documents").json()[0]
    assert listed["section_count"] == len(sections) and listed["page_count"] == 4


def test_sections_from_detected_headings_and_chunk_split(client, settings):
    settings.chunk_max_chars = 300
    settings.min_section_words = 10
    doc = post_doc(client, build_textbook(pages=3))
    assert doc["outline_source"] == "headings"
    assert any(s["parts"] > 1 for s in doc["sections"])
    parts = [s for s in doc["sections"] if s["parts"] > 1]
    assert all("part" in s["title"] for s in parts)
    assert all(s["word_count"] > 0 for s in doc["sections"])


def test_scanned_pdf_and_limits(client, settings):
    with pymupdf.open() as pdf:  # image-only page: no text layer
        pdf.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), stream=png(size=(300, 400)))
        response = upload(client, pdf.tobytes(), "scan.pdf")
    assert response.status_code == 422 and "OCR" in response.json()["detail"]
    settings.max_pdf_pages = 2
    doc = post_doc(client, build_textbook(pages=3))
    assert doc["page_count"] == 3 and doc["processed_page_count"] == 2 and doc["truncated"] is True
    assert any("first 2 of 3" in w for w in doc["warnings"])
    settings.max_pdf_pages = 600
    settings.extract_timeout_seconds = 1e-9
    before = len(list(settings.assets_dir.iterdir()))
    doc = post_doc(client, build_textbook(pages=4))
    assert doc["truncated"] is True and doc["processed_page_count"] == 1 and any("time limit" in w for w in doc["warnings"])
    assert len(list(settings.assets_dir.iterdir())) == before  # timed-out extractions are not cached


def test_partial_text_layer_warns(client):
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 200), "A text page about energy and power in joules and watts.")
        pdf.new_page()
        doc = post_doc(client, pdf.tobytes())
    assert any("no text layer" in w for w in doc["warnings"])


def test_section_generation_live_flow_links_figures(settings):
    settings.min_section_words = 10
    settings.app_mode = "live"
    seen = []
    agents = FakeAgents()
    functions = agents.functions()

    async def extract(pages):
        seen.append(pages)
        page = next(p for p in pages if "Energy equals power" in p["text"])
        return [{"id": "concept_1", "name": "Energy", "explanation": "E = P x t", "source_page": page["page"],
                 "source_excerpt": "Energy equals power multiplied by time, E = P x t."}]
    functions["extract_knowledge"] = extract
    with TestClient(create_app(settings, agents=functions, renderer=agents.render)) as client:
        doc = post_doc(client, build_textbook(pages=4, outline=True))
        lesson = next(s for s in doc["sections"] if s["title"] == "1.1 Power and energy")
        assert doc["sections"][0]["generation"] == "none"
        url = f"/api/documents/{doc['id']}/sections/{lesson['id']}/generate"
        wait = url + "?wait=true"
        assert client.get(url).status_code == 404
        chapter = client.post(wait, json={"genre": "fantasy", "difficulty": "beginner"})
        assert chapter.status_code == 200, chapter.text
        chapter = chapter.json()
        assert chapter["section_id"] == lesson["id"] and chapter["source_pages"] == [1]
        assert [p["page"] for p in seen[0]] == [1]  # only this lesson's page reaches the agents
        assert "Physics 101" not in seen[0][0]["text"] and "Chapter 1 Energy" not in seen[0][0]["text"].split("1.1")[0]
        assert chapter["concepts"][0]["figure_ids"] == [] or chapter["figures"]
        for figure in chapter["figures"]:
            assert client.get(figure["url"]).status_code == 200
        calls = len(agents.events)
        again = client.post(wait, json={"genre": "fantasy", "difficulty": "beginner"}).json()
        assert again["chapter_id"] == chapter["chapter_id"] and len(agents.events) == calls  # cached
        assert client.get(url).json()["chapter_id"] == chapter["chapter_id"]
        fresh = client.post(wait, json={"regenerate": True}).json()
        assert fresh["chapter_id"] != chapter["chapter_id"]
        status = {s["id"]: s for s in client.get(f"/api/documents/{doc['id']}").json()["sections"]}
        assert status[lesson["id"]]["generation"] == "ready" and status[lesson["id"]]["chapter_id"] == fresh["chapter_id"]
        assert client.post(f"/api/documents/{doc['id']}/sections/nope/generate?wait=true").status_code == 404
        # an answer continues inside the same section
        nxt = client.post("/api/answer", json={"chapter_id": fresh["chapter_id"], "quiz_id": "q1", "selected_index": 1})
        assert nxt.status_code == 200 and nxt.json()["next_chapter"]["section_id"] == lesson["id"]


def test_post_extract_hook(client):
    received = []
    hooks.register_post_extract(received.append)
    hooks.register_post_extract(lambda payload: 1 / 0)  # a failing hook never breaks the upload
    try:
        doc = post_doc(client, build_textbook())
    finally:
        hooks.clear_post_extract()
    assert received[0]["document"]["id"] == doc["id"] and len(received[0]["pages"]) == 3
    assert received[0]["document"]["figures"] and received[0]["document"]["sections"]


def test_text_upload_has_one_section_and_no_images(client, lesson):
    doc = post_doc(client, lesson, "lesson.txt")
    assert len(doc["sections"]) == 1 and doc["figures"] == []
    assert client.get(f"/api/documents/{doc['id']}/pages/1/image").status_code == 404
    page = client.get(f"/api/documents/{doc['id']}/pages/1").json()
    assert page["image_url"] is None and page["blocks"]


def test_demo_section_generation_runs_as_a_job_for_any_pdf(client, settings):
    import time
    settings.min_section_words = 10
    doc = post_doc(client, build_textbook(pages=4, outline=True))
    lesson = next(s for s in doc["sections"] if s["title"] == "1.1 Power and energy")
    url = f"/api/documents/{doc['id']}/sections/{lesson['id']}/generate"
    queued = client.post(url, json={})
    assert queued.status_code == 200, queued.text
    queued = queued.json()
    assert queued["job_id"] and queued["status"] in ("queued", "running", "succeeded") and "chapter" not in queued
    again = client.post(url, json={}).json()
    assert again.get("job_id") in (None, queued["job_id"])  # active job is deduplicated
    for _ in range(100):
        job = client.get(f"/api/jobs/{queued['job_id']}").json()
        if job["status"] in ("succeeded", "failed"):
            break
        time.sleep(0.05)
    assert job["status"] == "succeeded", job
    chapter = job["result"]
    assert chapter["section_id"] == lesson["id"] and chapter["generation_mode"] == "demo"
    assert chapter["concepts"][0]["source_page"] == 1
    from app.services.demo import normalize
    page1 = client.get(f"/api/documents/{doc['id']}/pages/1").json()
    assert normalize(chapter["concepts"][0]["source_excerpt"]) in normalize(" ".join(b["text"] for b in page1["blocks"]))
    status = {s["id"]: s for s in client.get(f"/api/documents/{doc['id']}").json()["sections"]}
    assert status[lesson["id"]]["generation"] == "ready" and status[lesson["id"]]["chapter_id"] == chapter["chapter_id"]
    cached = client.post(url, json={}).json()
    assert cached["status"] == "ready" and cached["chapter"]["chapter_id"] == chapter["chapter_id"]
    # another section stays untouched
    assert status[doc["sections"][-1]["id"]]["generation"] == "none"


def test_locate_quote_exact_normalized_and_fuzzy(client, settings):
    settings.min_section_words = 10
    doc = post_doc(client, build_textbook(pages=4, outline=True))
    base = f"/api/documents/{doc['id']}/locate"
    hit = client.get(base, params={"page": 1, "quote": "Energy equals power multiplied by time"}).json()
    assert hit["page"] == 1 and hit["method"] == "exact" and hit["bboxes_pt"]
    assert all(0 <= v <= 1 for b in hit["bboxes"] for v in b)
    assert hit["width"] and abs(hit["bboxes"][0][0] - hit["bboxes_pt"][0][0] / hit["width"]) < 1e-3
    messy = client.get(base, params={"page": 1, "quote": "Energy   equals  power\nmultiplied by time"}).json()
    assert messy["method"] in ("exact", "normalized") and messy["bboxes"]
    fuzzy = client.get(base, params={"page": 1, "quote": "Energy equals powr multiplied by tyme, E = P x t."}).json()
    assert fuzzy["method"] in ("windows", "fuzzy", "block") and fuzzy["bboxes"]
    anywhere = client.get(base, params={"quote": "LEFTTWO Energy is the capacity"}).json()
    assert anywhere["page"] == 2
    section = next(s["id"] for s in doc["sections"] if s["page_end"] < 2)
    assert client.get(base, params={"quote": "LEFTTWO Energy is the capacity", "section_id": section}).status_code == 404
    assert client.get(base, params={"page": 1, "quote": "nothing like this appears anywhere in the book"}).status_code == 404
    assert client.get(base, params={"quote": "ab"}).status_code == 422


def test_repaired_pdf_is_accepted_with_warning(client):
    good = build_textbook(pages=3)
    broken = good.replace(b"startxref", b"startxrex")
    doc = post_doc(client, broken)
    assert doc["page_count"] == 3
    assert any("repaired" in w for w in doc["warnings"])
    assert upload(client, b"%PDF-1.7\nnot really a pdf at all", "x.pdf").status_code == 422


def test_title_ligatures_and_text_quality(client):
    from app.services.pdf_extract import LIGATURE_TABLE, text_quality
    assert "\ufb01rst \ufb02ow e\ufb03cient o\ufb00ice".translate(LIGATURE_TABLE) == "first flow efficient office"
    assert text_quality("Energy is the capacity to do work.") > 0.9
    assert text_quality("") == 0.0
    assert text_quality("\ue001\ue002\ue003 \ue004\ue005 \ufffd\ufffd") < 0.3
    assert text_quality("Xkq vtz rrp hmn bvx qzt wrn plk") < 0.6  # vowel-less soup from a broken font encoding
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 100), "A line of ordinary body text that is long enough to be the base size.", fontsize=11)
        page.insert_text((72, 140), "Section title with enough text to be readable here.", fontsize=20)
        doc = post_doc(client, pdf.tobytes(), "My_Textbook.pdf")
    page1 = client.get(f"/api/documents/{doc['id']}/pages/1").json()
    assert page1["text_quality"] > 0.8
    assert doc["title"] == "My Textbook"  # no metadata, cover page or outline: the file name


def test_outline_wrapper_levels_become_module_and_lesson(client, settings):
    settings.min_section_words = 10
    from pdf_factory import LOREM, para
    titles = ["book.pdf", "Part A", "Topic 1", "Lesson 1.1", "Lesson 1.2", "Topic 2", "Lesson 2.1", "Lesson 2.2"]
    levels = [1, 2, 3, 4, 4, 3, 4, 4]
    with pymupdf.open() as pdf:
        for i, title in enumerate(titles):
            page = pdf.new_page()
            para(page, 100, title, size=16, font="hebo", height=30)
            if i >= 2:
                para(page, 150, LOREM, height=80)
        pdf.set_toc([[lvl, t, i + 1] for i, (lvl, t) in enumerate(zip(levels, titles))])
        doc = post_doc(client, pdf.tobytes(), "book.pdf")
    got = [(s["title"], s["level"], s["kind"]) for s in doc["sections"]]
    assert got == [("Topic 1", 1, "module"), ("Lesson 1.1", 2, "lesson"), ("Lesson 1.2", 2, "lesson"), ("Topic 2", 1, "module"),
                   ("Lesson 2.1", 2, "lesson"), ("Lesson 2.2", 2, "lesson")], got  # wrappers fold into the first module
    assert doc["sections"][1]["parent_id"] == doc["sections"][0]["id"] and doc["sections"][1]["outline_level"] == 4
    assert doc["title"] == "book"  # the outline root "book.pdf" is a file name, not a title


def test_unstructured_long_text_is_split_into_balanced_sections(client, settings):
    settings.max_section_words = 100
    text = "\n\n".join(f"Paragraph {i}: " + " ".join(["energy transfers heat through matter"] * 4) + "." for i in range(30)).encode()
    doc = post_doc(client, text, "long.txt")
    words = [s["word_count"] for s in doc["sections"]]
    assert len(words) >= 5 and max(words) <= 130 and min(words) >= 40, words
    assert sum(words) == len(text.split())
    assert [s["part"] for s in doc["sections"]] == list(range(1, len(words) + 1))


def test_get_generated_section_without_preferences_returns_latest(client, settings):
    doc = post_doc(client, b"Plants make food by photosynthesis in their green leaves using sunlight and water. Roots absorb water from the soil for the plant.", "p.txt")
    url = f"/api/documents/{doc['id']}/sections/{doc['sections'][0]['id']}/generate"
    assert client.get(url).status_code == 404
    chapter = client.post(url + "?wait=true", json={}).json()
    assert client.get(url).json()["chapter_id"] == chapter["chapter_id"]
    assert client.get(url, params={"genre": "fantasy", "difficulty": "beginner"}).status_code == 200
    assert client.get(url, params={"genre": "horror"}).status_code == 404


def test_output_language_is_always_english(settings):
    settings.app_mode = "live"
    agents = FakeAgents()
    with TestClient(create_app(settings, agents=agents.functions(), renderer=agents.render)) as client:
        doc = post_doc(client, open_lesson_bytes(), "lesson.txt")
        url = f"/api/documents/{doc['id']}/sections/{doc['sections'][0]['id']}/generate"
        default = client.post(url + "?wait=true", json={}).json()
        cached = client.post(url, json={"output_language": "zh-CN"}).json()  # treated as "en": same cache entry
        assert cached["status"] == "ready" and cached["chapter"]["chapter_id"] == default["chapter_id"]
        assert client.get(url, params={"output_language": "en"}).json()["chapter_id"] == default["chapter_id"]


def open_lesson_bytes():
    from pathlib import Path
    return (Path(__file__).parent / "fixtures/renewable_energy.txt").read_bytes()


def test_knowledge_indexes_real_section_ids(client, settings):
    settings.min_section_words = 10
    doc = post_doc(client, build_textbook(pages=4, outline=True))
    knowledge = client.app.state.knowledge
    chunks = knowledge.chunk_source(doc["id"])
    section_ids = {s["id"] for s in doc["sections"]}
    assert chunks and {c.section_id for c in chunks} <= section_ids and not any(c.section_id.startswith("p") for c in chunks)
    assert all(c.doc_id == doc["id"] and c.page >= 1 for c in chunks)
    hits = client.get("/api/search", params={"q": "solar panel electricity", "document_id": doc["id"]}).json()
    assert hits and hits[0]["section_id"] in section_ids


def test_cancelled_job_shows_none_and_failed_job_shows_error(client, settings):
    from uuid import uuid4

    from app.jobs.store import JobRow
    settings.min_section_words = 10
    doc = post_doc(client, build_textbook(pages=4, outline=True))
    store = client.app.state.jobs.store
    first, second = doc["sections"][1]["id"], doc["sections"][2]["id"]
    # Rows are inserted already terminal (never "queued"), so the live job worker cannot claim or overwrite them.
    with store.sessions.begin() as session:
        for sid, final in ((first, "cancelled"), (second, "failed")):
            payload = {"document_id": doc["id"], "section_id": sid, "genre": "fantasy", "difficulty": "beginner"}
            session.add(JobRow(id=str(uuid4()), kind="generate_section", payload=payload, dedupe_key=f"{doc['id']}:{sid}:x",
                               status=final, attempts=1, max_attempts=1, error="boom" if final == "failed" else None))
    status = {s["id"]: s["generation"] for s in client.get(f"/api/documents/{doc['id']}").json()["sections"]}
    assert status[first] == "none" and status[second] == "error", status


def test_title_order_metadata_cover_outline_root_filename():
    from app.services.documents import _pdf_title
    page = {"page": 1, "blocks": [{"type": "paragraph", "text": "Natural Sciences and Technology", "size": 34.0},
                                  {"type": "paragraph", "text": "Grade 5-A (CAPS)", "size": 12.0}]}
    page2 = {"page": 2, "blocks": [{"type": "paragraph", "text": "Published by Somebody", "size": 9.0}]}
    toc = [[1, "Life and Living", 3], [2, "Plants", 4]]
    assert _pdf_title({"title": "Metadata Title"}, [page], toc, "f.pdf", 1, None) == "Metadata Title"
    assert _pdf_title({}, [page, page2], toc, "f.pdf", 1, "Life and Living") == "Natural Sciences and Technology"
    # no cover page: the outline root only counts when it does not look like a chapter or the first section
    assert _pdf_title({}, [page2], [[1, "Physics for Everyone Cover", 1]], "f.pdf", None, "Intro") == "Physics for Everyone"
    assert _pdf_title({}, [page2], [[1, "Chapter 1 Energy", 1]], "my_book.pdf", None, "Intro") == "my book"
    assert _pdf_title({}, [page2], [[1, "Life and Living", 1]], "my_book.pdf", None, "Life and Living") == "my book"
    assert _pdf_title({}, [page2], [[1, "gr5A.pdf", 1]], "my_book.pdf", None, "x") == "my book"
    # wrapped titles span several blocks of the biggest size; garbled text is skipped
    wrapped = {"page": 1, "blocks": [{"type": "paragraph", "text": "Natural Sciences and", "size": 28.0},
                                     {"type": "paragraph", "text": "Technology", "size": 28.0},
                                     {"type": "paragraph", "text": "Grade 5-A", "size": 28.0},
                                     {"type": "paragraph", "text": "CAPS", "size": 16.0}]}
    assert _pdf_title({}, [wrapped], [], "f.pdf", 1, None) == "Natural Sciences and Technology Grade 5-A"
    garbled = {"page": 1, "blocks": [{"type": "paragraph", "text": "QU4ST8ONS: āĂ", "size": 30.0}]}
    assert _pdf_title({}, [garbled], [], "my_book.pdf", 1, None) == "my book"


def test_cover_page_title_comes_from_the_biggest_text_on_the_cover(client, settings):
    settings.min_section_words = 10
    from pdf_factory import LOREM, para
    with pymupdf.open() as pdf:
        cover = pdf.new_page()
        para(cover, 200, "Natural Sciences", size=40, font="hebo", height=90, x1=560)
        para(cover, 270, "Grade 5 learner book", size=14, height=30)
        for i in range(3):
            page = pdf.new_page()
            para(page, 100, f"Chapter {i + 1} Heading", size=16, font="hebo", height=30)
            para(page, 150, LOREM, height=80)
        pdf.set_toc([[1, "Chapter 1 Heading", 2], [1, "Chapter 2 Heading", 3], [1, "Chapter 3 Heading", 4]])
        doc = post_doc(client, pdf.tobytes(), "book.pdf")
    assert doc["title"] == "Natural Sciences"
