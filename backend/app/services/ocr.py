"""OCR for pages whose text layer is missing (scans) or garbled (broken font encoding).

`ocr_page(pdf, page_no, settings)` returns `[{"text", "bbox"}]` with bbox in PDF points (page.rect coordinates), the same
space as the blocks `pdf_extract` produces, so figure matching, references, citation lookup and highlights work unchanged.

Engines are replaceable: `OCR_PROVIDER=llm|tesseract|off` (default off); `register_provider` adds more (tests use a fake).
Results are cached per (file hash, page, engine); the raw paid LLM response is written to disk before it is parsed.
CPU/IO-bound; callers run it in a worker thread.
"""
import base64
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- text quality (garbled font encodings)
_MIXED = re.compile(r"\b(?:[A-Za-z]+\d+[A-Za-z]*|\d+[A-Za-z]{2,})\b")
_OK_MIXED = re.compile(r"^(?:\d+(?:st|nd|rd|th|s|km|cm|mm|kg|mg|ml|m|g|l|hz|khz|mhz|gb|mb|kb|px|pt|am|pm|d|x)"
                       r"|[A-Z][a-z]?\d+[A-Za-z]?|[A-Za-z]{1,3}\d+)$", re.IGNORECASE)
_PUNCT_OK = set("’‘“”–—…•·°±×÷µ©®™§¶€£¢½¼¾²³¹")


def _odd_char(c):
    """Latin Extended / private-use / replacement chars that appear when a font maps glyphs to the wrong code points."""
    o = ord(c)
    if o < 128 or c in _PUNCT_OK or 0xFB00 <= o <= 0xFB06:  # ASCII, common punctuation, fi/fl ligatures
        return False
    if 0x100 <= o <= 0x24F or 0xE000 <= o <= 0xF8FF or o == 0xFFFD:
        return True
    return unicodedata.category(c).startswith(("C", "S")) and not c.isalnum()


def text_quality(text: str) -> float:
    """0-1; 1 = clean. Penalises odd code points and digits inside words ("3an" for "Can", "QU4ST8ONS")."""
    if sum(c.isalpha() for c in text) < 20:
        return 1.0
    compact = len(re.sub(r"\s", "", text)) or 1
    odd_ratio = sum(_odd_char(c) for c in text) / compact
    words = text.split()
    mixed = [w for w in _MIXED.findall(text) if not _OK_MIXED.match(w)]
    mixed_ratio = len(mixed) / max(len(words), 1)
    return round(max(0.0, 1 - min(1.0, 6 * odd_ratio) - min(1.0, 5 * mixed_ratio)), 3)


# ---------------------------------------------------------------- providers
_PROVIDERS = {}


def register_provider(name, fn):
    """fn(image: bytes, mime: str, size: (w_px, h_px), settings, raw_path: Path | None) -> [{"text", "bbox" (px), "lines"?, "role"?}]."""
    _PROVIDERS[name] = fn


LLM_PROMPT = (
    "You are an OCR engine. Transcribe all text on this page image exactly as printed, including headings, captions, "
    "table cell text and footnotes; do not translate, summarise or fix spelling. Skip page decoration with no words. "
    "Group the text into blocks (a paragraph, a heading, a caption, a list item, a table row) in natural reading order "
    "(left column before right). Reply with JSON only, no prose: "
    '{"blocks":[{"text":"...","bbox":[x0,y0,x1,y1],"role":"heading|paragraph|caption"}]} '
    "where bbox is the block's bounding box on this image, in integers from 0 to 1000 relative to the image width and "
    "height (x0,y0 = top-left, x1,y1 = bottom-right).")


def _env(*names):
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def _json_from(text):
    text = (text or "").strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if match:
        text = match.group(1)
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1] if 0 <= start < end else text)


def _estimate_boxes(blocks, w, h):
    """Blocks without a usable bbox: stack them top to bottom in proportion to their text length."""
    total = sum(len(b["text"]) for b in blocks) or 1
    top, usable = 0.06 * h, 0.88 * h
    for b in blocks:
        height = usable * len(b["text"]) / total
        b["bbox"] = [0.08 * w, top, 0.92 * w, top + height]
        top += height
        b["bbox_estimated"] = True
    return blocks


def _llm_provider(image, mime, size, settings, raw_path):
    from openai import OpenAI

    base_url, api_key = _env("LLM_BASE_URL", "OPENAI_BASE_URL"), _env("LLM_API_KEY", "OPENAI_API_KEY")
    if not (api_key and settings.ocr_model):
        raise RuntimeError("OCR_PROVIDER=llm needs LLM_API_KEY (or OPENAI_API_KEY) and OCR_MODEL")
    client = OpenAI(api_key=api_key, base_url=base_url or None, timeout=settings.ocr_timeout_seconds, max_retries=1)
    data_url = f"data:{mime};base64,{base64.b64encode(image).decode()}"
    response = client.chat.completions.create(
        model=settings.ocr_model, max_tokens=8000,
        messages=[{"role": "user", "content": [{"type": "text", "text": LLM_PROMPT},
                                               {"type": "image_url", "image_url": {"url": data_url}}]}])
    if raw_path is not None:  # paid response first, parse second
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(response.model_dump_json(), encoding="utf-8")
    usage = getattr(response, "usage", None)
    log.info("ocr llm model=%s prompt_tokens=%s completion_tokens=%s", settings.ocr_model,
             getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None))
    data = _json_from(response.choices[0].message.content)
    w, h = size
    blocks, estimated = [], False
    for item in data.get("blocks", data) if isinstance(data, dict) else data:
        text = " ".join(str(item.get("text", "")).split())
        if not text:
            continue
        block = {"text": text, "role": item.get("role") if item.get("role") in ("heading", "caption") else "paragraph"}
        try:
            x0, y0, x1, y1 = (float(v) for v in item["bbox"])
            x0, x1 = sorted((min(max(x0, 0), 1000), min(max(x1, 0), 1000)))
            y0, y1 = sorted((min(max(y0, 0), 1000), min(max(y1, 0), 1000)))
            if x1 - x0 < 5 or y1 - y0 < 3:
                raise ValueError("degenerate bbox")
            block["bbox"] = [x0 * w / 1000, y0 * h / 1000, x1 * w / 1000, y1 * h / 1000]
        except (KeyError, TypeError, ValueError):
            estimated = True
        blocks.append(block)
    if estimated:  # a mix of real and missing boxes is unreliable: stack everything
        blocks = _estimate_boxes(blocks, w, h)
    return blocks


def _tesseract_provider(image, mime, size, settings, raw_path):
    exe = shutil.which("tesseract")
    if not exe:
        raise RuntimeError("tesseract is not installed")
    with tempfile.TemporaryDirectory(prefix="zs-ocr-") as tmp:
        path = Path(tmp) / "page.png"
        path.write_bytes(image)
        result = subprocess.run([exe, str(path), "stdout", "-l", settings.ocr_lang, "--psm", "3", "tsv"],
                                capture_output=True, text=True, timeout=settings.ocr_timeout_seconds)
    if result.returncode != 0:
        raise RuntimeError(f"tesseract exited {result.returncode}: {result.stderr.strip()[:200]}")
    return parse_tesseract_tsv(result.stdout)


def parse_tesseract_tsv(tsv):
    """Paragraph blocks (block_num, par_num) with line counts; tall short blocks get role=heading."""
    paragraphs = {}
    rows = tsv.splitlines()
    for row in rows[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5":  # level 5 = word
            continue
        text, conf = cols[11].strip(), float(cols[10])
        if not text or conf < 0:
            continue
        key, line = (int(cols[2]), int(cols[3])), int(cols[4])
        left, top, width, height = (int(v) for v in cols[6:10])
        par = paragraphs.setdefault(key, {"lines": {}, "box": [left, top, left + width, top + height]})
        par["lines"].setdefault(line, []).append(text)
        box = par["box"]
        box[:] = [min(box[0], left), min(box[1], top), max(box[2], left + width), max(box[3], top + height)]
    blocks = []
    for key in sorted(paragraphs):
        par = paragraphs[key]
        lines = [" ".join(words) for _, words in sorted(par["lines"].items())]
        blocks.append({"text": " ".join(lines), "bbox": par["box"], "lines": len(lines), "role": "paragraph"})
    heights = sorted((b["bbox"][3] - b["bbox"][1]) / b["lines"] for b in blocks)
    median = heights[len(heights) // 2] if heights else 0
    for b in blocks:
        line_h = (b["bbox"][3] - b["bbox"][1]) / b["lines"]
        if median and line_h >= 1.3 * median and b["lines"] <= 3 and len(b["text"]) <= 120:
            b["role"] = "heading"
    return blocks


register_provider("llm", _llm_provider)
register_provider("tesseract", _tesseract_provider)


def provider_status(settings):
    """(usable provider name | None, reason when None). Never installs or reads anything."""
    name = (settings.ocr_provider or "off").lower()
    if name == "off":
        return None, "OCR is off"
    if name not in _PROVIDERS:
        return None, f"unknown OCR_PROVIDER={name!r}"
    if name == "tesseract" and not shutil.which("tesseract"):
        return None, "OCR_PROVIDER=tesseract but the tesseract binary is not on PATH"
    if name == "llm" and not (_env("LLM_API_KEY", "OPENAI_API_KEY") and settings.ocr_model):
        return None, "OCR_PROVIDER=llm needs LLM_API_KEY and OCR_MODEL"
    return name, ""


# ---------------------------------------------------------------- caching and page OCR
def file_hash(content: bytes):
    return hashlib.sha256(content).hexdigest()[:40]


def _page_fingerprint(pdf, page):
    """Stand-in for the file hash when the caller has only an opened document: hashes this page's own content."""
    digest = hashlib.sha256(page.read_contents())
    digest.update(repr(tuple(page.rect)).encode())
    for item in page.get_images(full=True):
        try:
            digest.update(pdf.xref_stream_raw(item[0]))
        except Exception:
            digest.update(str(item[0]).encode())
    return "pg" + digest.hexdigest()[:38]


def _cache_dir(settings, fhash):
    slug = re.sub(r"[^a-z0-9.]+", "-", f"{settings.ocr_provider}-{settings.ocr_model}".lower()).strip("-")
    return settings.assets_dir / "_ocr" / fhash / f"{slug}-d{settings.ocr_dpi}"


def config_tag(settings):
    """Part of the extraction cache key: changing the OCR setup must not reuse an extraction made without it."""
    name, _ = provider_status(settings)
    if not name:
        return ""
    digest = hashlib.sha1(f"{name}|{settings.ocr_model}|{settings.ocr_page_limit}|{settings.ocr_dpi}|"
                          f"{settings.ocr_min_text_quality}".encode()).hexdigest()[:6]
    return f"o{digest}"


def _render(page, settings):
    rect = page.rect
    scale = min(settings.ocr_dpi / 72, 2200 / max(rect.width, rect.height, 1))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    if settings.ocr_provider == "llm":
        return pix.tobytes("jpeg", jpg_quality=80), "image/jpeg", pix, rect
    return pix.tobytes("png"), "image/png", pix, rect


def _clean(blocks, pix, rect):
    """Pixel boxes -> PDF points, clipped to the page; drop empty text."""
    sx, sy = rect.width / pix.width, rect.height / pix.height
    out = []
    for b in blocks:
        text = " ".join(str(b.get("text", "")).split())
        if not text:
            continue
        x0, y0, x1, y1 = (float(v) for v in b["bbox"])
        box = [max(min(x0, x1) * sx + rect.x0, rect.x0), max(min(y0, y1) * sy + rect.y0, rect.y0),
               min(max(x0, x1) * sx + rect.x0, rect.x1), min(max(y0, y1) * sy + rect.y0, rect.y1)]
        item = {"text": text, "bbox": [round(v, 1) for v in box]}
        for extra in ("lines", "role", "bbox_estimated"):
            if b.get(extra):
                item[extra] = b[extra]
        out.append(item)
    return out


def ocr_pages(pdf, page_nos, settings, fhash=None):
    """OCR several pages (1-based). Returns ({page_no: blocks}, report). Failed pages are absent and are not cached."""
    started = time.monotonic()
    name, reason = provider_status(settings)
    report = {"provider": name, "model": settings.ocr_model if name == "llm" else "", "pages": [], "cached": [], "failed": []}
    if not name:
        log.warning("ocr skipped: %s", reason)
        report["failed"] = list(page_nos)
        report["reason"] = reason
        return {}, report
    results, jobs = {}, []
    for number in page_nos:
        cache = _cache_dir(settings, fhash or _page_fingerprint(pdf, pdf[number - 1]))
        path = cache / f"p{number}.json"
        try:
            results[number] = json.loads(path.read_text(encoding="utf-8"))["blocks"]
            report["cached"].append(number)
            log.info("ocr page=%s provider=%s cache=hit blocks=%s", number, name, len(results[number]))
            continue
        except (OSError, ValueError, KeyError):
            pass
        image, mime, pix, rect = _render(pdf[number - 1], settings)  # PyMuPDF is not thread-safe: render here
        jobs.append((number, image, mime, pix, rect, cache))

    def run(job):
        number, image, mime, pix, rect, cache_dir = job
        t0 = time.monotonic()
        try:
            raw_path = cache_dir / f"p{number}.raw.json" if name == "llm" else None
            blocks = _clean(_PROVIDERS[name](image, mime, (pix.width, pix.height), settings, raw_path), pix, rect)
            cache_dir.mkdir(parents=True, exist_ok=True)
            (cache_dir / f"p{number}.json").write_text(
                json.dumps({"provider": name, "model": settings.ocr_model, "blocks": blocks}, ensure_ascii=False), encoding="utf-8")
            log.info("ocr page=%s provider=%s model=%s blocks=%s chars=%s image_bytes=%s elapsed=%.2fs", number, name,
                     settings.ocr_model, len(blocks), sum(len(b["text"]) for b in blocks), len(image), time.monotonic() - t0)
            return number, blocks
        except Exception as exc:
            log.warning("ocr page=%s provider=%s failed=%s: %s elapsed=%.2fs", number, name, type(exc).__name__,
                        str(exc)[:200], time.monotonic() - t0)
            return number, None

    if jobs:
        with ThreadPoolExecutor(max_workers=max(1, min(settings.ocr_workers, len(jobs)))) as pool:
            for number, blocks in pool.map(run, jobs):
                if blocks is None:
                    report["failed"].append(number)
                else:
                    results[number] = blocks
    report["pages"] = sorted(results)
    log.info("ocr done provider=%s requested=%s ok=%s cached=%s failed=%s elapsed=%.2fs", name, len(page_nos),
             len(results), len(report["cached"]), len(report["failed"]), time.monotonic() - started)
    return results, report


def ocr_page(pdf, page_no, settings, fhash=None):
    """OCR one page (1-based) -> [{"text", "bbox"}] in PDF points. Empty list when OCR is off or fails."""
    results, _ = ocr_pages(pdf, [page_no], settings, fhash)
    return results.get(page_no, [])


# ---------------------------------------------------------------- which pages need OCR
def plan(pdf, limit, settings):
    """Classify the first `limit` pages. Returns (candidates [(page_no, reason)], stats).

    reasons: "scan" (no text layer but has images), "garbled" (text_quality below OCR_MIN_TEXT_QUALITY). When most text
    pages are garbled the font encoding is broken document-wide, so pages with any quality signal are included too.
    """
    scans, quality = [], {}
    for index in range(limit):
        page = pdf[index]
        text = page.get_text("text")
        if sum(c.isalnum() for c in text) < 3:
            try:
                has_image = bool(page.get_images())
            except Exception:
                has_image = False
            if has_image:
                scans.append(index + 1)
            continue
        quality[index + 1] = text_quality(text)
    threshold = settings.ocr_min_text_quality
    bad = [n for n, q in quality.items() if q < threshold]
    whole_doc = bool(quality) and len(bad) >= max(1, 0.3 * len(quality))
    if whole_doc:
        bad = [n for n, q in quality.items() if q < 1.0]
    candidates = [(n, "scan") for n in scans] + [(n, "garbled") for n in sorted(bad, key=lambda n: quality[n])]
    return candidates, {"scans": len(scans), "garbled": len(bad), "whole_doc_garbled": whole_doc}
