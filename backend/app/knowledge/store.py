"""SQLite storage for the knowledge layer. All tables carry the kg_ prefix; creation is idempotent.

Why plain SQLite (blob vectors + numpy cosine) instead of sqlite-vec / FAISS / a vector DB:
one chapter-to-textbook scale means thousands of chunks, where a brute-force matmul over a
float32 matrix takes well under a millisecond, and it adds no native extension, no server and
no second place for data to live. Swap in an ANN index only if chunks reach the millions.
"""
import logging
import sqlite3
from contextlib import contextmanager

import numpy as np

log = logging.getLogger("app.knowledge.store")

SCHEMA = """
CREATE TABLE IF NOT EXISTS kg_docs (
    document_id TEXT PRIMARY KEY, content_hash TEXT NOT NULL, mode TEXT NOT NULL,
    n_chunks INTEGER NOT NULL, n_concepts INTEGER NOT NULL, n_relations INTEGER NOT NULL,
    embedded_model TEXT, indexed_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS kg_chunks (
    id TEXT PRIMARY KEY, document_id TEXT NOT NULL, section_id TEXT NOT NULL, page INTEGER NOT NULL,
    idx INTEGER NOT NULL, text TEXT NOT NULL, hash TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS kg_chunks_doc ON kg_chunks(document_id, idx);
CREATE VIRTUAL TABLE IF NOT EXISTS kg_chunks_fts USING fts5(
    text, chunk_id UNINDEXED, document_id UNINDEXED, tokenize='porter unicode61');
CREATE TABLE IF NOT EXISTS kg_concepts (
    id TEXT PRIMARY KEY, document_id TEXT NOT NULL, slug TEXT NOT NULL, name TEXT NOT NULL,
    aliases TEXT NOT NULL, definition TEXT NOT NULL, page INTEGER NOT NULL, section_id TEXT NOT NULL,
    source TEXT NOT NULL, score REAL NOT NULL DEFAULT 0, hash TEXT NOT NULL, evidence TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS kg_concepts_doc ON kg_concepts(document_id);
CREATE VIRTUAL TABLE IF NOT EXISTS kg_concepts_fts USING fts5(
    name, aliases, definition, concept_id UNINDEXED, document_id UNINDEXED, tokenize='porter unicode61');
CREATE TABLE IF NOT EXISTS kg_mentions (
    concept_id TEXT NOT NULL, chunk_id TEXT NOT NULL, document_id TEXT NOT NULL,
    page INTEGER NOT NULL, section_id TEXT NOT NULL, snippet TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS kg_mentions_concept ON kg_mentions(concept_id);
CREATE INDEX IF NOT EXISTS kg_mentions_chunk ON kg_mentions(chunk_id);
CREATE TABLE IF NOT EXISTS kg_relations (
    id TEXT PRIMARY KEY, document_id TEXT NOT NULL, source_id TEXT NOT NULL, target_id TEXT NOT NULL,
    type TEXT NOT NULL, evidence TEXT NOT NULL, page INTEGER NOT NULL, section_id TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS kg_relations_doc ON kg_relations(document_id);
CREATE INDEX IF NOT EXISTS kg_relations_src ON kg_relations(source_id);
CREATE INDEX IF NOT EXISTS kg_relations_tgt ON kg_relations(target_id);
CREATE TABLE IF NOT EXISTS kg_vectors (
    hash TEXT NOT NULL, model TEXT NOT NULL, dim INTEGER NOT NULL, vec BLOB NOT NULL,
    PRIMARY KEY (hash, model));
"""


@contextmanager
def connect(engine):
    """Yield a sqlite3 connection from the app's SQLAlchemy engine; commit on success."""
    raw = engine.raw_connection()
    try:
        conn = raw.driver_connection if hasattr(raw, "driver_connection") else raw.connection
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.row_factory = None
    finally:
        raw.close()


def ensure_schema(engine):
    with connect(engine) as conn:
        conn.executescript(SCHEMA)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(kg_concepts)")}
        if "evidence" not in cols:  # databases created before definitions carried evidence
            conn.execute("ALTER TABLE kg_concepts ADD COLUMN evidence TEXT NOT NULL DEFAULT ''")


def delete_document(conn, document_id):
    conn.execute("DELETE FROM kg_chunks_fts WHERE document_id=?", (document_id,))
    conn.execute("DELETE FROM kg_concepts_fts WHERE document_id=?", (document_id,))
    for table in ("kg_chunks", "kg_concepts", "kg_mentions", "kg_relations", "kg_docs"):
        conn.execute(f"DELETE FROM {table} WHERE document_id=?", (document_id,))


def pack(vec) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def unpack(blob) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)
