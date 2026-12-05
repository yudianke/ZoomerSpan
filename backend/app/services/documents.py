"""CPU-bound parsing; callers must run this module in a worker thread."""
import copy
import logging
import re
import time
from pathlib import Path

import pymupdf

from . import assets
from .errors import ServiceError
from .pdf_extract import extract_pdf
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


def _pdf_title(pdf, pages):
    meta = (pdf.metadata or {}).get("title", "") if pdf is not None else ""
    if meta and len(meta.strip()) >= 3 and not re.match(r"^(untitled|microsoft word|[\w-]+\.(docx?|tex|indd))", meta.strip(), re.I):
        return meta.strip()[:120]
    for page in pages:
        for block in page["blocks"]:
            if block["type"] == "heading":
                return block["text"][:120]
    return next((line.strip() for p in pages for line in p["text"].splitlines() if line.strip()), "")[:120]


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
        pdf_title_source = None
        if extraction is not None:
            log.info("parse extraction=cache key=%s", key)
        try:
            with pymupdf.open(stream=content, filetype="pdf") as pdf:
                if pdf.needs_pass or pdf.is_repaired or not pdf.page_count:
                    raise ServiceError(422, "The PDF is damaged, encrypted, or empty.")
                if extraction is None:
                    extraction = extract_pdf(pdf, settings, key.split("-")[0])
                    if not extraction["timed_out"]:
                        assets.store_extraction(settings, key, content, extraction)
                pdf_title_source = pdf
                data = bind_ids(extraction, document_id)
                title = _pdf_title(pdf_title_source, data["pages"])
        except ServiceError:
            raise
        except Exception as exc:
            log.warning("parse pdf_error=%s", type(exc).__name__)
            raise ServiceError(422, "The PDF could not be parsed.") from None
        if not any(p["text"].strip() for p in data["pages"]):
            tried = (extraction.get("ocr") or {}).get("provider")
            raise ServiceError(422, "OCR could not read any text from this scanned PDF." if tried else
                               "This PDF has no text layer (scanned or image-only). Set OCR_PROVIDER=llm or tesseract to enable OCR, or upload a text-based PDF.")
        if extraction.get("timed_out") and key:
            log.warning("parse extraction_timed_out key=%s", key)
        pages, figures, toc = data["pages"], data["figures"], data["toc"]
        page_count, truncated, warnings = data["page_count"], data["truncated"], data["warnings"]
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
        pages = [{"page": 1, "width": None, "height": None, "text": text, "blocks": blocks, "references": []}]
        figures, toc, page_count, truncated, warnings = [], [], 1, False, []
        title = next(line.strip() for line in text.splitlines() if line.strip())[:120]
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
