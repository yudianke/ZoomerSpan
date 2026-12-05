"""Find a quoted passage on a page: PyMuPDF text search first, then normalized and fuzzy block matching."""
import difflib
import logging
import re
import unicodedata

import pymupdf

from . import assets
from .errors import ServiceError

log = logging.getLogger(__name__)


def normalize(text):
    text = unicodedata.normalize("NFKC", text).replace("­", "")
    text = re.sub(r"(?<=\w)-\s+(?=[a-z])", "", text)  # line-break hyphenation: "exam- ple" -> "example"
    return " ".join(text.replace("’", "'").replace("“", '"').replace("”", '"').split())


def _search(page, needle):
    rects = page.search_for(needle)
    return [[r.x0, r.y0, r.x1, r.y1] for r in rects]


def locate_on_page(pdf_page, record, quote):
    """Return (method, [bbox in PDF points]) or (None, [])."""
    exact = _search(pdf_page, quote.strip())
    if exact:
        return "exact", exact
    clean = normalize(quote)
    if clean and (found := _search(pdf_page, clean)):
        return "normalized", found
    words = clean.split()
    if len(words) >= 6:  # long quotes that wrap columns or pages: search overlapping word windows
        found = []
        step = 5
        for i in range(0, len(words), step):
            window = " ".join(words[i:i + step + 3])
            if len(window.split()) >= 3:
                found += _search(pdf_page, window)
        if found:
            return "windows", found
    target = clean.lower()
    best, best_score = None, 0.0
    for block in record["blocks"]:
        text = normalize(block["text"]).lower()
        if not text:
            continue
        if target and target in text:
            return "block", [block["bbox"]]
        score = difflib.SequenceMatcher(None, target[:400], text[:400], autojunk=False).ratio()
        if score > best_score:
            best, best_score = block, score
    if best is not None and best_score >= 0.6:
        return "fuzzy", [best["bbox"]]
    return None, []


def locate(settings, document, database, quote, page=None, section_id=None):
    if not document["asset_key"]:
        raise ServiceError(404, "This document has no page layout (text upload).")
    if page is not None:
        pages = [page]
    elif section_id:
        entry = next((s for s in document["sections"] if s["id"] == section_id), None)
        if entry is None:
            raise ServiceError(404, "Section not found.")
        pages = list(range(entry["page_start"], entry["page_end"] + 1))
    else:
        pages = list(range(1, document["page_count"] + 1))
    records = {r["page"]: r for r in database.pages(document["id"], min(pages), max(pages))}
    with assets._open(settings, document["asset_key"]) as pdf:
        for number in pages:
            if number not in records or not 1 <= number <= pdf.page_count:
                continue
            method, boxes = locate_on_page(pdf[number - 1], records[number], quote)
            if boxes:
                log.info("locate document=%s page=%s method=%s boxes=%s", document["id"], number, method, len(boxes))
                r = records[number]
                return {"page": number, "method": method, "width": r["width"], "height": r["height"], "points": boxes}
    log.info("locate document=%s quote_chars=%s not_found pages=%s", document["id"], len(quote), len(pages))
    raise ServiceError(404, "The quote was not found.")
