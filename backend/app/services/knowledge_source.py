"""Chunk source for the knowledge layer built on real sections: Chunk(doc_id, section_id, page, text)."""
import logging

from app.knowledge.chunking import chunks_from_pages, split_text
from app.knowledge.types import Chunk
from .sections import section_pages

log = logging.getLogger(__name__)


def sections_chunk_source(database):
    def source(document_id):
        document = database.document(document_id)
        if not document["sections"]:  # documents stored before sections existed
            return chunks_from_pages(document_id, database.document(document_id, with_pages=True)["pages"])
        chunks = []
        for section in document["sections"]:
            records = database.pages(document_id, section["page_start"], section["page_end"])
            for page in section_pages(section, records):
                chunks += [Chunk(document_id, section["id"], page["page"], piece) for piece in split_text(page["text"])]
        log.info("knowledge_source document=%s sections=%s chunks=%s", document_id, len(document["sections"]), len(chunks))
        return chunks
    return source
