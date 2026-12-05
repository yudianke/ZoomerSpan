"""CPU-bound parsing; callers must run this module in a worker thread."""
import copy
import logging
import re
import time
from pathlib import Path

import pymupdf

from . import assets
from .errors import ServiceError
from .extract_proc import parse_open_pdf, run_extraction
from .pdf_extract import extract_pdf, text_quality
from .sections import attach_reference_figures, build_sections

log = logging.getLogger(__name__)


def bind_ids(extraction, document_id):
    """Make figure ids globally unique (`<document_id>-fig_p3_1`) so /api/figures/{id} needs no document id."""
    data = copy.deepcopy(extraction)
    prefix = lambda local: f"{document_id}-{local}"  # noqa: E731
    for figure in data["figures"]:
        figure["local_id"], figure["id"] = figure["id"], prefix(figure["id"])
    for page in data["pages"]:
        for block in page["blocks"]:
            if block.get("figure_id"):
                block["figure_id"] = prefix(block["figure_id"])
        for ref in page["references"]:
            if ref["target_figure_id"]:
                ref["target_figure_id"] = prefix(ref["target_figure_id"])
    return data


def _readable(text):
    """Looks like real words: mostly letters, no digit/letter soup ("QU4ST8ONS"), plausible vowels."""
    squashed = text.replace(" ", "")
    letters = sum(c.isalpha() for c in squashed)
    if letters < 3 or letters < 0.8 * len(squashed) or text_quality(text) < 0.6:
        return False
    if re.search("[\u0100-\u024f]", text):  # Latin Extended-A/B in English/Afrikaans titles means a broken font map
        return False
    return not re.search(r"[A-Za-z]\d+[A-Za-z]", text)  # digits wedged inside a word ("QU4ST8ONS"), not "Grade 5A" or "5-A"


def _extract_in_process(content, settings, file_hash):
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        return parse_open_pdf(pdf, settings, file_hash)


_CHAPTER_LIKE = re.compile(r"^((chapter|unit|module|lesson|part|term|section|topic|week|theme)\b|\d+[.)]?\s)", re.I)
_NOT_A_TITLE = re.compile(r"^(cover|front matter|contents|table of contents|title page|untitled)$", re.I)


def _cover_title(page):
    """Largest type on the cover page (consecutive blocks of the biggest size: titles wrap), if it reads as words."""
    blocks = [b for b in page["blocks"] if b["type"] != "caption" and b.get("size")]
    if not blocks:
        return None
    biggest = max(b["size"] for b in blocks)
    picked = []
    for block in blocks:
        if block["size"] >= 0.85 * biggest:
            picked.append(block["text"].strip())
        elif picked:
            break
        if len(picked) == 3:
            break
    title = " ".join(picked).strip()
    return title[:120] if title and _readable(title) and not _NOT_A_TITLE.match(title) else None


def _outline_root_title(toc, first_section_title):
    for level, title, _ in toc[:1]:
        title = re.sub(r"\s+(cover|title page)$", "", title.strip(), flags=re.I)
        if (_readable(title) and not re.search(r"\.(pdf|docx?|indd|tex)$", title, re.I) and not _NOT_A_TITLE.match(title)
                and not _CHAPTER_LIKE.match(title) and title.strip().lower() != (first_section_title or "").strip().lower()):
            return title[:120]
    return None


def _pdf_title(metadata, pages, toc, filename, cover_page=None, first_section_title=None):
    """metadata title, biggest text on the cover page, outline root (unless it reads like a chapter), then the file name."""
    meta = (metadata.get("title") or "").strip()
    if _readable(meta) and not re.match(r"^(untitled|microsoft word)", meta, re.I):
        return meta[:120]
    by_number = {p["page"]: p for p in pages}
    if cover_page and cover_page in by_number and (title := _cover_title(by_number[cover_page])):
        return title
    if title := _outline_root_title(toc, first_section_title):
        return title
    return Path(filename).stem.replace("_", " ").strip()[:120] or "Untitled document"


def parse_document(filename: str, content: bytes, settings, document_id: str) -> dict:
    started = time.monotonic()
    if len(content) > settings.max_upload_bytes:
        raise ServiceError(413, f"File exceeds the {settings.max_upload_bytes // (1024 * 1024)} MiB limit.")
    if not content:
        raise ServiceError(422, "The file is empty.")
    extension = Path(filename).suffix.lower()
    log.info("parse start filename_ext=%s bytes=%s", extension, len(content))
    key = None
    if extension == ".pdf":
        if not content.lstrip().startswith(b"%PDF-"):
            raise ServiceError(422, "The file is not a valid PDF.")
        key = assets.asset_key(content, settings)
        extraction = assets.load_extraction(settings, key)
        if extraction is not None:
            log.info("parse extraction=cache key=%s", key)
            info = extraction.get("pdf_info") or {"is_repaired": False, "metadata": {}}
        else:
            try:
                if settings.extract_subprocess:
                    result = run_extraction(content, settings, key.split("-")[0])
                else:  # in-process (tests, or EXTRACT_SUBPROCESS=false)
                    result = _extract_in_process(content, settings, key.split("-")[0])
            except ServiceError:
                raise
            except Exception as exc:
                log.warning("parse pdf_error=%s", type(exc).__name__)
                raise ServiceError(422, "The PDF could not be parsed.") from None
            info, extraction = result["info"], result["extraction"]
            if info["needs_pass"] or not info["page_count"] or extraction is None:
                raise ServiceError(422, "The PDF is encrypted, damaged beyond repair, or empty.")
            extraction["pdf_info"] = info
            if not extraction["timed_out"]:
                assets.store_extraction(settings, key, content, extraction)
        repaired = bool(info["is_repaired"])  # merged/exported PDFs often are: accept when pages and text can be read
        data = bind_ids(extraction, document_id)
        first_section = (build_sections(data["pages"], data["toc"], "Document", settings)[0] or [{}])[0].get("title")
        title = _pdf_title(info["metadata"], data["pages"], data["toc"], filename, extraction.get("cover_page"), first_section)
        if not any(p["text"].strip() for p in data["pages"]):
            tried = (extraction.get("ocr") or {}).get("provider")
            raise ServiceError(422, "OCR could not read any text from this scanned PDF." if tried else
                               "This PDF has no text layer (scanned or image-only). Set OCR_PROVIDER=llm or tesseract to enable OCR, or upload a text-based PDF.")
        if extraction.get("timed_out") and key:
            log.warning("parse extraction_timed_out key=%s", key)
        pages, figures, toc = data["pages"], data["figures"], data["toc"]
        page_count, truncated, warnings = data["page_count"], data["truncated"], list(data["warnings"])
        if repaired:
            warnings.append("The PDF structure was damaged and has been repaired; some content may be missing.")
            log.warning("parse pdf_repaired document=%s", document_id)
    elif extension == ".txt":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ServiceError(422, "TXT files must contain valid UTF-8 text.") from None
        if any(ord(c) < 32 and c not in "\n\r\t" for c in text) or text.lstrip().startswith("%PDF-"):
            raise ServiceError(422, "The TXT file contains binary or unsupported content.")
        text = text.strip()
        if not text:
            raise ServiceError(422, "No extractable text was found.")
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        blocks = [{"i": i, "type": "paragraph", "text": p, "bbox": [0, 0, 0, 0]} for i, p in enumerate(paragraphs)]
        pages = [{"page": 1, "width": None, "height": None, "text": text, "text_quality": text_quality(text), "blocks": blocks,
                  "references": []}]
        figures, toc, page_count, truncated, warnings = [], [], 1, False, []
        title = next((line.strip() for line in text.splitlines() if _readable(line.strip())), Path(filename).stem)[:120]
    else:
        raise ServiceError(415, "Only text-based PDF and UTF-8 TXT files are supported.")
    sections, source = build_sections(pages, toc, title, settings)
    attach_reference_figures(sections, pages)
    for section in sections:
        section.pop("start", None)
        section.pop("end", None)
    log.info("parse done document=%s pages=%s figures=%s sections=%s outline=%s truncated=%s elapsed=%.2fs",
             document_id, len(pages), len(figures), len(sections), source, truncated, time.monotonic() - started)
    return {"id": document_id, "title": title, "page_count": page_count, "truncated": truncated, "pages": pages, "processed_pages": len(pages),
            "figures": figures, "sections": sections, "warnings": warnings, "asset_key": key, "outline_source": source}
