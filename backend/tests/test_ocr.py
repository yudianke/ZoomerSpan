import shutil
import threading

import pymupdf
import pytest

from app.services import ocr
from app.services.pdf_extract import extract_pdf
from test_documents import post_doc
from test_api import upload

BODY = ("Photosynthesis lets green plants turn sunlight, water and carbon dioxide into sugar and oxygen. "
        "The chlorophyll in the leaves absorbs the light that powers the reaction. ") * 3
GARBLED = ("QU4ST8ONS: 3an you imagine how diﬃcult it must be to live on rocks being pounded by waves? "
           "ā. 3arefully study all the animals and ﬁnd things that 7elp them. Ă. 8nterdependence of 4arth and 1nimals.")


def scanned_pdf(texts):
    """Pages that carry only a rendered picture of the text, like a scan."""
    out = pymupdf.open()
    for text in texts:
        with pymupdf.open() as src:
            page = src.new_page()
            page.insert_textbox(pymupdf.Rect(72, 100, 523, 400), text, fontsize=12)
            page.insert_textbox(pymupdf.Rect(72, 50, 523, 90), "Chapter 2 Plants", fontsize=20, fontname="hebo")
            png = page.get_pixmap(dpi=100).tobytes("png")
        out.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), stream=png)
    data = out.tobytes()
    out.close()
    return data


class FakeOcr:
    """Pixel-space blocks like a real engine; counts calls."""
    def __init__(self, fail_pages=()):
        self.calls, self.lock = 0, threading.Lock()

    def __call__(self, image, mime, size, settings, raw_path):
        with self.lock:
            self.calls += 1
        w, h = size
        return [{"text": "Chapter 2 Plants", "bbox": [0.1 * w, 0.05 * h, 0.6 * w, 0.09 * h], "role": "heading"},
                {"text": BODY, "bbox": [0.1 * w, 0.12 * h, 0.9 * w, 0.40 * h], "role": "paragraph"}]


@pytest.fixture
def fake(settings):
    provider = FakeOcr()
    ocr.register_provider("fake", provider)
    settings.ocr_provider = "fake"
    yield provider
    ocr._PROVIDERS.pop("fake", None)


def test_ocr_off_by_default_still_rejects_scans(client):
    response = upload(client, scanned_pdf([BODY]), "scan.pdf")
    assert response.status_code == 422 and "OCR_PROVIDER" in response.json()["detail"]


def test_scanned_pages_get_text_blocks_and_bboxes(client, fake):
    doc = post_doc(client, scanned_pdf([BODY, BODY, BODY]), "scan.pdf")
    assert fake.calls == 3
    assert any("OCR applied to 3 page" in w for w in doc["warnings"])
    page = client.get(f"/api/documents/{doc['id']}/pages/1").json()
    assert [b["type"] for b in page["blocks"]] == ["heading", "paragraph"]
    assert "chlorophyll" in page["blocks"][1]["text"]
    assert page["blocks"][1]["bbox"] == pytest.approx([0.1, 0.12, 0.9, 0.40], abs=0.01)  # fractions of the page, usable for highlights
    assert page["figures"] == []  # the scan itself is not a figure
    assert page["image_url"]


def test_ocr_page_function_and_cache(settings, fake):
    with pymupdf.open(stream=scanned_pdf([BODY]), filetype="pdf") as pdf:
        blocks = ocr.ocr_page(pdf, 1, settings)
        again = ocr.ocr_page(pdf, 1, settings)
    assert fake.calls == 1 and blocks == again  # (file hash, page) cache
    assert blocks[0]["text"] == "Chapter 2 Plants"
    x0, y0, x1, y1 = blocks[1]["bbox"]
    assert 59 < x0 < 60 and 100 < y0 < 102 and 534 < x1 < 536  # PDF points on a 595x842 page


def test_ocr_max_pages(client, fake, settings):
    settings.ocr_max_pages = 2
    doc = post_doc(client, scanned_pdf([BODY] * 4), "scan.pdf")
    assert fake.calls == 2 and any("OCR processed only 2 of 4 page(s)" in w and "OCR_MAX_PAGES" in w for w in doc["warnings"])


def test_ocr_page_limit_defaults_per_engine():
    from app.config import Settings
    assert Settings(ocr_provider="tesseract").ocr_page_limit == 600
    assert Settings(ocr_provider="llm").ocr_page_limit == 20 and Settings(ocr_provider="off").ocr_page_limit == 20
    assert Settings(ocr_provider="tesseract", ocr_max_pages=50).ocr_page_limit == 50  # explicit setting wins
    assert Settings(ocr_provider="llm", ocr_max_pages=300).ocr_page_limit == 300


def test_failed_pages_keep_going_and_are_not_cached(client, settings):
    def broken(*args):
        raise RuntimeError("gateway down")
    ocr.register_provider("fake", broken)
    settings.ocr_provider = "fake"
    try:
        response = upload(client, scanned_pdf([BODY]), "scan.pdf")
    finally:
        ocr._PROVIDERS.pop("fake")
    assert response.status_code == 422 and "OCR could not read" in response.json()["detail"]
    assert not list((settings.assets_dir / "_ocr").rglob("p1.json"))


def test_garbled_font_pages_are_re_read(client, fake):
    with pymupdf.open() as pdf:
        for _ in range(3):
            pdf.new_page().insert_textbox(pymupdf.Rect(72, 100, 523, 400), GARBLED, fontsize=12)
        doc = post_doc(client, pdf.tobytes())
    assert fake.calls == 3
    page = client.get(f"/api/documents/{doc['id']}/pages/1").json()
    assert "QU4ST8ONS" not in " ".join(b["text"] for b in page["blocks"])


def test_text_quality():
    assert ocr.text_quality(BODY) == 1.0
    assert ocr.text_quality("The CO2 level rose 3rd time in 2D maps; H2O and 10km at 5pm, see Figure 1.2 and p3.") == 1.0
    assert ocr.text_quality(GARBLED) < 0.7
    assert ocr.text_quality("") == 1.0


def test_clean_text_pdf_never_calls_ocr(client, fake):
    with pymupdf.open() as pdf:
        pdf.new_page().insert_textbox(pymupdf.Rect(72, 100, 523, 400), BODY, fontsize=12)
        post_doc(client, pdf.tobytes())
    assert fake.calls == 0


def test_provider_unavailable_warns(client, settings):
    settings.ocr_provider = "llm"  # no OCR_MODEL / key in the test environment
    settings.ocr_model = ""
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 100), BODY[:300])
        pdf.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), stream=pymupdf.open(stream=scanned_pdf([BODY]), filetype="pdf")[0].get_pixmap(dpi=50).tobytes("png"))
        doc = post_doc(client, pdf.tobytes())
    assert any("no text layer" in w and "OCR_PROVIDER" in w for w in doc["warnings"])


def test_garbled_pages_with_ocr_off_keep_text_and_get_own_warning(client):
    with pymupdf.open() as pdf:
        for _ in range(3):
            pdf.new_page().insert_textbox(pymupdf.Rect(72, 100, 523, 400), GARBLED, fontsize=12)
        doc = post_doc(client, pdf.tobytes())
    assert any("3 page(s) have garbled text" in w for w in doc["warnings"])
    assert not any("scanned or image-only" in w for w in doc["warnings"])
    page = client.get(f"/api/documents/{doc['id']}/pages/1").json()
    assert "QU4ST8ONS" in page["blocks"][0]["text"]  # original layer used


def test_tesseract_parser():
    tsv = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n" + "\n".join(
        f"5\t1\t1\t1\t{ln}\t{i}\t{10 + 50 * i}\t{20 + 30 * ln}\t40\t20\t90\t{w}"
        for ln, words in enumerate(["Hello world", "second line"], 1) for i, w in enumerate(words.split(), 1))
    blocks = ocr.parse_tesseract_tsv(tsv)
    assert blocks == [{"text": "Hello world second line", "bbox": [60, 50, 150, 100], "lines": 2, "role": "paragraph"}]


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract not installed")
def test_tesseract_end_to_end(client, settings):
    settings.ocr_provider = "tesseract"
    doc = post_doc(client, scanned_pdf([BODY]), "scan.pdf")
    page = client.get(f"/api/documents/{doc['id']}/pages/1").json()
    text = " ".join(b["text"] for b in page["blocks"]).lower()
    assert "photosynthesis" in text and "chlorophyll" in text
