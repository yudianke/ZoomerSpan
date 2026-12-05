"""Adapters that turn stored documents into Chunk lists.

`chunks_from_pages` reads the current `documents.pages` JSON ([{page, text}]). When the PDF
extraction work lands real sections, register a better source with `Knowledge.chunk_source`
(a callable `(database, document_id) -> list[Chunk]`); nothing else changes.
"""
import logging
import re

from .quality import normalize, usable_text
from .types import Chunk

log = logging.getLogger("app.knowledge.chunking")
MAX_INDEX_CHARS = 600_000  # per document; the rest is dropped (logged) so one huge upload cannot starve the server
MAX_CHUNKS = 1_500
MIN_PAGE_QUALITY = 0.6  # pdf_extract.text_quality; below this a page is an OCR candidate, not index material

MAX_CHARS = 700
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")


def _hard_wrap(piece: str, max_chars: int) -> list[str]:
    """Cut pieces that stay longer than 2x max_chars (no sentence breaks, e.g. one huge line) on spaces."""
    if len(piece) <= 2 * max_chars:
        return [piece]
    out = []
    while len(piece) > max_chars:
        cut = piece.rfind(" ", 0, max_chars)
        cut = cut if cut > max_chars // 2 else max_chars
        out.append(piece[:cut].strip())
        piece = piece[cut:].strip()
    return out + ([piece] if piece else [])


def split_text(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    """Paragraph split, then greedy sentence packing for long paragraphs."""
    out = []
    for para in re.split(r"\n\s*\n", text):
        para = " ".join(para.split())
        if not para:
            continue
        if len(para) <= max_chars:
            out.append(para)
            continue
        cur = ""
        for sent in _SENT.split(para):
            if cur and len(cur) + len(sent) + 1 > max_chars:
                out.append(cur)
                cur = sent
            else:
                cur = f"{cur} {sent}".strip()
        if cur:
            out.append(cur)
    return [w for piece in out for w in _hard_wrap(piece, max_chars) if w]


def section_for_page(sections, page):
    """Narrowest section whose page range covers `page` (deeper level wins ties); None if no section does."""
    best = None
    for sec in sections or []:
        try:
            lo, hi = int(sec["page_start"]), int(sec["page_end"])
        except (KeyError, TypeError, ValueError):
            continue
        if lo <= page <= hi:
            key = (hi - lo, -int(sec.get("level") or 1), -int(sec.get("order") or 0))
            if best is None or key < best[0]:
                best = (key, sec["id"])
    return best[1] if best else None


def chunks_from_pages(document_id: str, pages: list[dict], sections: list[dict] | None = None) -> list[Chunk]:
    """Pages -> chunks. Ligatures are folded (NFKC); pages with a low `text_quality` and chunks that are
    mostly garbled are skipped. `section_id` is the real section id when `sections` is given, else p{page}-s{n}."""
    chunks, skipped_pages, skipped_chunks, budget, truncated = [], [], 0, MAX_INDEX_CHARS, False
    for page in pages or []:
        if budget <= 0 or len(chunks) >= MAX_CHUNKS:
            truncated = True
            break
        number = int(page.get("page", page.get("page_number", 1)))
        quality = page.get("text_quality")
        if quality is not None and quality < MIN_PAGE_QUALITY:
            skipped_pages.append(number)
            continue
        section = section_for_page(sections, number)
        raw = (page.get("text") or "")[:budget]
        if len(raw) < len(page.get("text") or ""):
            truncated = True
        budget -= len(raw)
        for i, piece in enumerate(split_text(normalize(raw)), 1):
            if len(chunks) >= MAX_CHUNKS:
                truncated = True
                break
            if not usable_text(piece):
                skipped_chunks += 1
                continue
            chunks.append(Chunk(document_id, section or f"p{number}-s{i}", number, piece))
    if truncated:
        log.warning("chunking document=%s truncated to %d chars / %d chunks (limits %d / %d)", document_id,
                    MAX_INDEX_CHARS - budget, len(chunks), MAX_INDEX_CHARS, MAX_CHUNKS)
    if skipped_pages or skipped_chunks:
        log.info("chunking document=%s skipped_low_quality_pages=%s skipped_garbled_chunks=%d kept=%d",
                 document_id, skipped_pages, skipped_chunks, len(chunks))
    return chunks


def sanitize_chunks(document_id: str, chunks: list[Chunk]) -> list[Chunk]:
    """Applied to every chunk source: fold ligatures, drop garbled chunks, enforce the per-document caps."""
    out, budget, garbled, truncated = [], MAX_INDEX_CHARS, 0, False
    for c in chunks:
        if budget <= 0 or len(out) >= MAX_CHUNKS:
            truncated = True
            break
        text = normalize(c.text)
        if not usable_text(text):
            garbled += 1
            continue
        text = text[:budget]
        budget -= len(text)
        out.append(Chunk(c.doc_id, c.section_id, c.page, text) if text != c.text else c)
    if truncated:
        log.warning("sanitize document=%s truncated to %d chunks / %d chars (limits %d / %d)", document_id, len(out),
                    MAX_INDEX_CHARS - budget, MAX_CHUNKS, MAX_INDEX_CHARS)
    if garbled:
        log.info("sanitize document=%s dropped_garbled_chunks=%d kept=%d", document_id, garbled, len(out))
    return out
