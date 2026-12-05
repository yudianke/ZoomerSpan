"""Adapters that turn stored documents into Chunk lists.

`chunks_from_pages` reads the current `documents.pages` JSON ([{page, text}]). When the PDF
extraction work lands real sections, register a better source with `Knowledge.chunk_source`
(a callable `(database, document_id) -> list[Chunk]`); nothing else changes.
"""
import re

from .types import Chunk

MAX_CHARS = 700
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")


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
    return out


def chunks_from_pages(document_id: str, pages: list[dict]) -> list[Chunk]:
    chunks = []
    for page in pages or []:
        number = int(page.get("page", page.get("page_number", 1)))
        for i, piece in enumerate(split_text(page.get("text") or ""), 1):
            chunks.append(Chunk(document_id, f"p{number}-s{i}", number, piece))
    return chunks
