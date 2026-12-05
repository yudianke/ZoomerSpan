"""Indexing (incremental, hash-cached) and read queries for the knowledge layer."""
import asyncio
import hashlib
import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone

from sqlalchemy import text as sql

from . import search as search_mod
from .chunking import chunks_from_pages, sanitize_chunks
from .embeddings import get_embedder
from .extract import build_matcher, heuristic_extract, llm_extract, slugify, squash
from .store import connect, delete_document, ensure_schema, pack
from .types import Chunk

log = logging.getLogger("app.knowledge.service")
_default = None


def set_default(kg):
    global _default
    _default = kg


def get_default():
    if _default is None:
        raise RuntimeError("Knowledge is not initialised; create the app (or call set_default) first")
    return _default


def sha(*parts):
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def concept_id(document_id, slug):
    return "c_" + sha(document_id, slug)[:12]


class Knowledge:
    """Owns indexing + queries. `embedder=None` means keyword-only (BM25). `llm=None` + live mode
    means agents.llm.ask; pass an async callable `(step, instructions, payload, schema) -> dict` to fake it."""

    def __init__(self, database, settings=None, *, embedder="auto", llm=None, chunk_source=None, use_llm=None):
        self.database = database
        self.engine = database.engine
        self.settings = settings
        self.embedder = get_embedder(settings) if embedder == "auto" else embedder
        self.llm = llm
        self.use_llm = use_llm if use_llm is not None else (
            llm is not None or (getattr(settings, "app_mode", "demo") == "live"
                                and bool(os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY"))))
        self._tasks, self._enriching, self._attempted = {}, set(), set()
        self.chunk_source = chunk_source or self._pages_source
        self._lock = threading.Lock()
        self._async_locks = {}
        ensure_schema(self.engine)

    # ----- input adapter
    def _pages_source(self, document_id):
        doc = self.database.document(document_id, with_pages=True)  # pages live in document_pages
        return chunks_from_pages(document_id, doc["pages"], doc.get("sections"))

    def all_document_ids(self):
        with connect(self.engine) as conn:
            try:
                return [r[0] for r in conn.execute("SELECT id FROM documents ORDER BY rowid")]
            except Exception:
                return []

    # ----- indexing
    @property
    def mode(self):
        return ("llm" if self.use_llm else "heuristic") + ("+" + self.embedder.name if self.embedder else "")

    def _content_hash(self, chunks):
        """Depends on the text and the embedder only: the extractor upgrades (heuristic -> llm) in place."""
        return sha(self.embedder.name if self.embedder else "", *[f"{c.section_id}|{c.page}|{c.text}" for c in chunks])

    def _state(self, document_id, chunks):
        """(content unchanged, already LLM-enriched)."""
        with connect(self.engine) as conn:
            row = conn.execute("SELECT content_hash, mode FROM kg_docs WHERE document_id=?", (document_id,)).fetchone()
        if not row:
            return False, False
        return row["content_hash"] == self._content_hash(chunks), row["mode"].startswith("llm")

    def is_current(self, document_id, chunks):
        same, enriched = self._state(document_id, chunks)
        return same and (enriched or not self.use_llm)

    async def index_document(self, document_id, *, force=False, chunks=None, wait=False):
        """Index one document if its content changed. Phase 1 (heuristic concepts + BM25 + embeddings) is
        fast and finishes before this returns; with an LLM configured, phase 2 (concepts and definitions
        from section-batched LLM calls) runs as a background task. `wait=True` also awaits phase 2."""
        lock = self._async_locks.setdefault(document_id, asyncio.Lock())
        async with lock:
            if chunks is None:
                chunks = await asyncio.to_thread(self.chunk_source, document_id)
            chunks = await asyncio.to_thread(sanitize_chunks, document_id, chunks)
            same, enriched = await asyncio.to_thread(self._state, document_id, chunks)
            if same and not force:
                if self.use_llm and not enriched:
                    self._schedule_enrich(document_id, chunks, force)
                log.info("index skip document=%s reason=unchanged chunks=%d enriched=%s", document_id, len(chunks), enriched)
                result = {"document_id": document_id, "status": "unchanged", "chunks": len(chunks)}
            else:
                t0 = time.time()
                extracted = await asyncio.to_thread(heuristic_extract, chunks)
                result = await asyncio.to_thread(self._write, document_id, chunks, extracted, "heuristic")
                log.info("index done document=%s %s seconds=%.2f", document_id, result, time.time() - t0)
                if self.use_llm and chunks:
                    self._schedule_enrich(document_id, chunks, force)
        if wait:
            await self.wait_enrichment(document_id)
        return result

    def index_document_sync(self, document_id, *, force=False, chunks=None):
        return asyncio.run(self.index_document(document_id, force=force, chunks=chunks, wait=True))

    # ----- phase 2: LLM enrichment (background)
    def _schedule_enrich(self, document_id, chunks, force=False):
        key = (document_id, self._content_hash(chunks))
        if document_id in self._enriching or (key in self._attempted and not force):
            return
        self._attempted.add(key)
        self._enriching.add(document_id)
        task = asyncio.get_running_loop().create_task(self._enrich(document_id, chunks))
        self._tasks[document_id] = task
        log.info("llm enrichment scheduled document=%s chunks=%d", document_id, len(chunks))

    async def wait_enrichment(self, document_id=None):
        tasks = [self._tasks[document_id]] if document_id in self._tasks else ([] if document_id else list(self._tasks.values()))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _enrich(self, document_id, chunks):
        t0 = time.time()
        try:
            extracted = await llm_extract(chunks, self.llm)
            if not extracted["concepts"]:
                log.warning("llm enrichment produced no concepts document=%s; keeping heuristic index", document_id)
                return
            async with self._async_locks.setdefault(document_id, asyncio.Lock()):
                same, _ = await asyncio.to_thread(self._state, document_id, chunks)
                if not same:
                    log.info("llm enrichment discarded document=%s (content changed meanwhile)", document_id)
                    return
                result = await asyncio.to_thread(self._write, document_id, chunks, extracted, "llm")
            log.info("llm enrichment done document=%s %s seconds=%.1f", document_id, result, time.time() - t0)
        except Exception as exc:
            log.warning("llm enrichment failed document=%s error=%s; keeping heuristic index", document_id, type(exc).__name__)
        finally:
            self._enriching.discard(document_id)

    def _write(self, document_id, chunks, extracted, source):
        with self._lock, connect(self.engine) as conn:
            delete_document(conn, document_id)
            rows = []
            for i, c in enumerate(chunks):
                cid = "k_" + sha(document_id, c.section_id, str(i), c.text)[:14]
                rows.append((cid, c))
                conn.execute("INSERT INTO kg_chunks VALUES (?,?,?,?,?,?,?)",
                             (cid, document_id, c.section_id, c.page, i, c.text, sha(c.text)))
                conn.execute("INSERT INTO kg_chunks_fts(text, chunk_id, document_id) VALUES (?,?,?)", (c.text, cid, document_id))
            ids, texts_to_embed, kept = {}, {}, []
            for rank, c in enumerate(extracted["concepts"]):
                slug = slugify(c["name"])
                if slug in ids:
                    continue
                cid = concept_id(document_id, slug)
                ids[slug] = cid
                ids[c["name"].casefold()] = cid
                kept.append((cid, c))
                body = f'{c["name"]}: {c["definition"]}'.strip(": ")
                conn.execute("INSERT INTO kg_concepts(id, document_id, slug, name, aliases, definition, page, section_id,"
                             " source, score, hash, evidence) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                             (cid, document_id, slug, c["name"], json.dumps(c["aliases"]), c["definition"], c["page"],
                              c["section_id"], source, float(len(extracted["concepts"]) - rank), sha(body),
                              c.get("evidence", "")))
                conn.execute("INSERT INTO kg_concepts_fts(name, aliases, definition, concept_id, document_id) VALUES (?,?,?,?,?)",
                             (c["name"], " ".join(c["aliases"]), c["definition"], cid, document_id))
                texts_to_embed[sha(body)] = body
            find = build_matcher([c for _, c in kept])
            for n, (chunk_id, chunk) in enumerate(rows):
                if n % 200 == 0:
                    time.sleep(0.001)  # let the event loop and request threads run
                for start, end, i in find(chunk.text):
                    a, b = max(0, start - 80), min(len(chunk.text), end + 120)
                    conn.execute("INSERT INTO kg_mentions VALUES (?,?,?,?,?,?)",
                                 (kept[i][0], chunk_id, document_id, chunk.page, chunk.section_id, chunk.text[a:b]))
            n_rel = 0
            for r in extracted["relations"]:
                s, t = ids.get(slugify(r["source"])), ids.get(slugify(r["target"]))
                if not s or not t or s == t:
                    continue
                rid = "r_" + sha(s, t, r["type"])[:12]
                cur = conn.execute("INSERT OR IGNORE INTO kg_relations VALUES (?,?,?,?,?,?,?,?)",
                                   (rid, document_id, s, t, r["type"], r["evidence"], r["page"], r["section_id"]))
                n_rel += cur.rowcount
            for c in chunks:
                texts_to_embed[sha(c.text)] = c.text
            embedded = self._embed_missing(conn, texts_to_embed)
            n_concepts = len({v for k, v in ids.items()})
            conn.execute("INSERT INTO kg_docs VALUES (?,?,?,?,?,?,?,?)",
                         (document_id, self._content_hash(chunks), source + ("+" + self.embedder.name if self.embedder else ""), len(chunks), n_concepts, n_rel,
                          self.embedder.name if self.embedder else None, datetime.now(timezone.utc).isoformat()))
        return {"document_id": document_id, "status": "indexed", "chunks": len(chunks), "concepts": n_concepts,
                "relations": n_rel, "extractor": source, "embedded_new": embedded, "mode": self.mode}

    def _embed_missing(self, conn, texts):
        if not self.embedder or not texts:
            return 0
        have = {r["hash"] for r in conn.execute("SELECT hash FROM kg_vectors WHERE model=?", (self.embedder.name,))}
        todo = {h: t for h, t in texts.items() if h not in have}
        if not todo:
            log.info("embeddings cache hit for all %d texts", len(texts))
            return 0
        try:
            vecs = self.embedder.embed(list(todo.values()))
        except Exception as exc:
            log.warning("embedding failed (%s); document stays keyword-searchable", type(exc).__name__)
            return 0
        for h, v in zip(todo, vecs):
            conn.execute("INSERT OR REPLACE INTO kg_vectors(hash, model, dim, vec) VALUES (?,?,?,?)",
                         (h, self.embedder.name, len(v), pack(v)))
        log.info("embeddings new=%d cached=%d chars=%d model=%s", len(todo), len(texts) - len(todo),
                 sum(len(t) for t in todo.values()), self.embedder.name)
        return len(todo)

    async def ensure_indexed(self, document_id=None):
        """Index (incrementally) the document, or every document when None. Never raises."""
        ids = [document_id] if document_id else await asyncio.to_thread(self.all_document_ids)
        for did in ids:
            try:
                await self.index_document(did)
            except Exception as exc:
                log.warning("ensure_indexed failed document=%s error=%s", did, type(exc).__name__)

    # ----- queries (sync; call from a worker thread)
    def search(self, query, document_id=None, type="chunk", k=8):
        fn = search_mod.search_concepts if type == "concept" else search_mod.search_chunks
        with connect(self.engine) as conn:
            return fn(conn, query, document_id, k, self.embedder)

    def list_concepts(self, document_id=None, section_id=None):
        with connect(self.engine) as conn:
            clauses, args = [], []
            if document_id:
                clauses.append("c.document_id=?")
                args.append(document_id)
            if section_id:  # concept is defined in, or mentioned in, this section
                clauses.append("(c.section_id=? OR EXISTS (SELECT 1 FROM kg_mentions m2 WHERE m2.concept_id=c.id AND m2.section_id=?))")
                args += [section_id, section_id]
            where = " WHERE " + " AND ".join(clauses) if clauses else ""
            rows = conn.execute(
                "SELECT c.*, (SELECT COUNT(*) FROM kg_mentions m WHERE m.concept_id=c.id) AS mentions,"
                " (SELECT COUNT(*) FROM kg_relations r WHERE r.source_id=c.id OR r.target_id=c.id) AS relations"
                f" FROM kg_concepts c{where} ORDER BY c.score DESC, c.name", args).fetchall()
            return [{"id": r["id"], "document_id": r["document_id"], "name": r["name"], "aliases": json.loads(r["aliases"]),
                     "definition": r["definition"], "page": r["page"], "section_id": r["section_id"],
                     "mention_count": r["mentions"], "relation_count": r["relations"]} for r in rows]

    def concept(self, cid):
        with connect(self.engine) as conn:
            c = conn.execute("SELECT * FROM kg_concepts WHERE id=?", (cid,)).fetchone()
            if c is None:
                return None
            occ = conn.execute("SELECT page, section_id, chunk_id, snippet FROM kg_mentions WHERE concept_id=? ORDER BY page, section_id",
                               (cid,)).fetchall()
            rels = conn.execute(
                "SELECT r.*, s.name AS sname, t.name AS tname FROM kg_relations r "
                "JOIN kg_concepts s ON s.id=r.source_id JOIN kg_concepts t ON t.id=r.target_id "
                "WHERE r.source_id=? OR r.target_id=? ORDER BY r.type, r.page", (cid, cid)).fetchall()
            relations = []
            for r in rels:
                out = r["source_id"] == cid
                other = (r["target_id"], r["tname"]) if out else (r["source_id"], r["sname"])
                relations.append({"id": r["id"], "type": r["type"], "view": _view_type(r["type"], out),
                                  "direction": "out" if out else "in", "target_id": other[0], "target_name": other[1],
                                  "concept": {"id": other[0], "name": other[1]}, "evidence": r["evidence"],
                                  "page": r["page"], "section_id": r["section_id"]})
            try:
                chapters = self._chapters_for(conn, c)
            except Exception as exc:
                log.warning("chapter lookup failed: %s", type(exc).__name__)
                chapters = []
            seen, appearances = set(), []
            for o in occ:
                if (o["page"], o["section_id"]) not in seen:
                    seen.add((o["page"], o["section_id"]))
                    appearances.append({"document_id": c["document_id"], "section_id": o["section_id"], "page": o["page"]})
            return {"appearances": appearances,
                    "id": c["id"], "document_id": c["document_id"], "name": c["name"], "aliases": json.loads(c["aliases"]),
                    "definition": c["definition"], "evidence": c["evidence"], "page": c["page"], "section_id": c["section_id"], "source": c["source"],
                    "occurrences": [dict(o) for o in occ], "relations": relations, "chapters": chapters}

    @staticmethod
    def _chapters_for(conn, c):
        """Comics (chapters) of the same document whose concepts match this concept by name/alias."""
        forms = {f.casefold() for f in [c["name"], *json.loads(c["aliases"])]}
        out = []
        for row in conn.execute("SELECT id, genre, difficulty, concepts FROM chapters WHERE document_id=? ORDER BY created_at",
                                (c["document_id"],)):
            concepts = row["concepts"]
            concepts = json.loads(concepts) if isinstance(concepts, str) else concepts
            for cc in concepts or []:
                name = (cc.get("name") or "").casefold() if isinstance(cc, dict) else str(cc).casefold()
                if name in forms or any(f in name for f in forms if len(f) > 3):
                    out.append({"chapter_id": row["id"], "genre": row["genre"], "difficulty": row["difficulty"],
                                "concept_id": cc.get("id") if isinstance(cc, dict) else None})
                    break
        return out

    def graph(self, document_id):
        with connect(self.engine) as conn:
            nodes = conn.execute(
                "SELECT c.id, c.name, c.page, c.section_id, c.definition,"
                " (SELECT COUNT(*) FROM kg_relations r WHERE r.source_id=c.id OR r.target_id=c.id) AS degree,"
                " (SELECT COUNT(*) FROM kg_mentions m WHERE m.concept_id=c.id) AS mentions"
                " FROM kg_concepts c WHERE c.document_id=? ORDER BY c.score DESC", (document_id,)).fetchall()
            edges = conn.execute("SELECT * FROM kg_relations WHERE document_id=? ORDER BY type, id", (document_id,)).fetchall()
            return {"document_id": document_id,
                    "nodes": [{"id": n["id"], "name": n["name"], "page": n["page"], "section_id": n["section_id"],
                               "definition": n["definition"], "degree": n["degree"], "mention_count": n["mentions"],
                               "weight": n["degree"] + n["mentions"] + 1} for n in nodes],
                    "edges": [{"id": e["id"], "source": e["source_id"], "target": e["target_id"], "type": e["type"],
                               "evidence": e["evidence"], "page": e["page"], "section_id": e["section_id"]} for e in edges]}

    def retrieve(self, query, document_id=None, k=8):
        """RAG context for generation agents: the k best chunks (hybrid). Sync."""
        return self.search(query, document_id, "chunk", k)

    def prerequisites(self, cid, depth=2):
        """Concepts that must be understood before `cid` (transitive up to `depth`), nearest first."""
        seen, frontier, out = {cid}, [cid], []
        with connect(self.engine) as conn:
            for _ in range(depth):
                nxt = []
                for node in frontier:
                    for r in conn.execute(
                            "SELECT c.id, c.name, c.definition, c.page, c.section_id, r.evidence FROM kg_relations r "
                            "JOIN kg_concepts c ON c.id=r.source_id WHERE r.target_id=? AND r.type='prerequisite_of'", (node,)):
                        if r["id"] not in seen:
                            seen.add(r["id"])
                            nxt.append(r["id"])
                            out.append(dict(r))
                frontier = nxt
        return out


_VIEW = {  # stored (source -> target) type -> label from the page of (target, source)
    "prerequisite_of": ("unlocks", "prerequisite"),  # source page: it unlocks target; target page: source is a prerequisite
    "part_of": ("belongs_to", "has_part"),
    "example_of": ("exemplifies", "has_example"),
}


def _view_type(rel_type, is_source):
    """Relation label as seen from the concept's own page; the UI groups by this string."""
    if rel_type in _VIEW:
        return _VIEW[rel_type][0 if is_source else 1]
    return rel_type


def retrieve(query, document_id=None, k=8):
    """Hybrid (BM25 + embeddings, RRF) retrieval over indexed chunks, for the generation agents.

    Returns up to k dicts: {id, document_id, page, section_id, text, snippet, highlights, score,
    concepts:[{id,name}]}. Synchronous; from async code use `await aretrieve(...)`.
    """
    return get_default().retrieve(query, document_id, k)


async def aretrieve(query, document_id=None, k=8):
    kg = get_default()
    await kg.ensure_indexed(document_id)
    return await asyncio.to_thread(kg.retrieve, query, document_id, k)
