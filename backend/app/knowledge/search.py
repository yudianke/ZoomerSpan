"""Hybrid retrieval: SQLite FTS5 BM25 + embedding cosine (numpy), fused with Reciprocal Rank Fusion."""
import hashlib
import logging
import re

import numpy as np

from .extract import STOP
from .store import unpack

log = logging.getLogger("app.knowledge.search")
RRF_K = 60
POOL = 50
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-']*")


def query_terms(query):
    terms = [t.lower() for t in _TOKEN.findall(query)]
    useful = [t for t in terms if t not in STOP and len(t) > 1]
    return useful or terms


def fts_query(query):
    terms = query_terms(query)
    return " OR ".join('"' + t.replace('"', "") + '"' for t in terms)


def rrf(rankings, k=RRF_K):
    scores = {}
    for ranking in rankings:
        for rank, ident in enumerate(ranking, 1):
            scores[ident] = scores.get(ident, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


def highlight(text, query, width=240):
    """Return (snippet, [[start, end], ...]) with ranges relative to the snippet."""
    terms = sorted({t for t in query_terms(query) if len(t) > 1}, key=len, reverse=True)
    if not terms:
        return text[:width], []
    rx = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(re.escape(t) for t in terms) + r")[A-Za-z0-9]*", re.I)
    matches = list(rx.finditer(text))
    if not matches:
        return text[:width], []
    first = matches[0].start()
    start = max(0, first - width // 3)
    if start:
        space = text.find(" ", start)
        start = space + 1 if 0 <= space < first else start
    end = min(len(text), start + width)
    snippet = text[start:end]
    prefix = "…" if start else ""
    suffix = "…" if end < len(text) else ""
    marks = [[m.start() - start + len(prefix), min(m.end(), end) - start + len(prefix)]
             for m in matches if m.start() >= start and m.start() < end]
    return prefix + snippet + suffix, marks


def _embed_query(conn, embedder, query):
    h = hashlib.sha256(query.encode()).hexdigest()
    row = conn.execute("SELECT vec FROM kg_vectors WHERE hash=? AND model=?", (h, embedder.name)).fetchone()
    if row:
        return unpack(row["vec"])
    vec = np.asarray(embedder.embed([query])[0], dtype=np.float32)
    from .store import pack
    conn.execute("INSERT OR REPLACE INTO kg_vectors(hash, model, dim, vec) VALUES (?,?,?,?)",
                 (h, embedder.name, len(vec), pack(vec)))
    return vec


def _vector_ranking(conn, embedder, query, items):
    """items: list of (id, hash). Returns ids ranked by cosine similarity (only those with vectors)."""
    if embedder is None or not items:
        return []
    try:
        q = _embed_query(conn, embedder, query)
    except Exception as exc:  # network/auth: degrade to keyword-only
        log.warning("query embedding failed (%s); keyword-only", type(exc).__name__)
        return []
    ids, rows = [], []
    for ident, h in items:
        r = conn.execute("SELECT vec, dim FROM kg_vectors WHERE hash=? AND model=?", (h, embedder.name)).fetchone()
        if r and r["dim"] == len(q):
            ids.append(ident)
            rows.append(unpack(r["vec"]))
    if not rows:
        return []
    m = np.vstack(rows)
    norms = np.linalg.norm(m, axis=1) * (np.linalg.norm(q) or 1.0)
    sims = (m @ q) / np.where(norms == 0, 1.0, norms)
    order = np.argsort(-sims)[:POOL]
    return [ids[i] for i in order if sims[i] > 0.05]


def search_chunks(conn, query, document_id=None, k=8, embedder=None):
    fq = fts_query(query)
    where, args = "", []
    if document_id:
        where = " AND document_id = ?"
        args = [document_id]
    bm25 = []
    if fq:
        rows = conn.execute(
            f"SELECT chunk_id FROM kg_chunks_fts WHERE kg_chunks_fts MATCH ?{where} ORDER BY bm25(kg_chunks_fts) LIMIT {POOL}",
            [fq, *args]).fetchall()
        bm25 = [r["chunk_id"] for r in rows]
    if document_id:
        items = conn.execute("SELECT id, hash FROM kg_chunks WHERE document_id=?", (document_id,)).fetchall()
    else:
        items = conn.execute("SELECT id, hash FROM kg_chunks").fetchall() if embedder else []
    vec = _vector_ranking(conn, embedder, query, [(r["id"], r["hash"]) for r in items])
    fused = rrf([bm25, vec])[:k]
    out = []
    for chunk_id, score in fused:
        c = conn.execute("SELECT * FROM kg_chunks WHERE id=?", (chunk_id,)).fetchone()
        if c is None:
            continue
        snippet, marks = highlight(c["text"], query)
        concepts = conn.execute(
            "SELECT DISTINCT c.id, c.name FROM kg_mentions m JOIN kg_concepts c ON c.id=m.concept_id WHERE m.chunk_id=?",
            (chunk_id,)).fetchall()
        out.append({"type": "chunk", "id": chunk_id, "document_id": c["document_id"], "page": c["page"],
                    "section_id": c["section_id"], "score": round(score, 6), "text": c["text"],
                    "snippet": snippet, "highlights": marks,
                    "in_keyword": chunk_id in bm25, "in_vector": chunk_id in vec,
                    "concepts": [{"id": r["id"], "name": r["name"]} for r in concepts]})
    log.info("search chunks q=%r doc=%s bm25=%d vec=%d returned=%d", query, document_id, len(bm25), len(vec), len(out))
    return out


def search_concepts(conn, query, document_id=None, k=8, embedder=None):
    fq = fts_query(query)
    where, args = "", []
    if document_id:
        where = " AND document_id = ?"
        args = [document_id]
    bm25 = []
    if fq:
        rows = conn.execute(
            f"SELECT concept_id FROM kg_concepts_fts WHERE kg_concepts_fts MATCH ?{where} "
            f"ORDER BY bm25(kg_concepts_fts, 10.0, 5.0, 1.0) LIMIT {POOL}", [fq, *args]).fetchall()
        bm25 = [r["concept_id"] for r in rows]
    q = "SELECT id, hash FROM kg_concepts" + (" WHERE document_id=?" if document_id else "")
    items = conn.execute(q, args).fetchall() if embedder else []
    vec = _vector_ranking(conn, embedder, query, [(r["id"], r["hash"]) for r in items])
    out = []
    for cid, score in rrf([bm25, vec])[:k]:
        c = conn.execute("SELECT * FROM kg_concepts WHERE id=?", (cid,)).fetchone()
        if c is None:
            continue
        snippet, marks = highlight(c["definition"], query)
        out.append({"type": "concept", "id": cid, "concept_id": cid, "name": c["name"], "document_id": c["document_id"],
                    "page": c["page"], "section_id": c["section_id"], "score": round(score, 6),
                    "snippet": snippet, "highlights": marks, "aliases": _aliases(c)})
    log.info("search concepts q=%r doc=%s bm25=%d vec=%d returned=%d", query, document_id, len(bm25), len(vec), len(out))
    return out


def _aliases(row):
    import json
    return json.loads(row["aliases"])
