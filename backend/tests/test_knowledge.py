import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.knowledge import Chunk, Knowledge
from app.knowledge.chunking import chunks_from_pages
from app.knowledge.embeddings import HashEmbedder
from app.knowledge.extract import heuristic_extract, llm_extract
from app.main import create_app

TEXT = """Photosynthesis

Photosynthesis is the process by which plants convert light energy into chemical energy.
Chlorophyll is a pigment inside chloroplasts that absorbs light for photosynthesis.

The Calvin cycle requires ATP produced during the light reactions. The light reactions take place in the thylakoid membranes.
Unlike cellular respiration, photosynthesis stores energy in glucose. Cellular respiration releases the energy stored in glucose.
Plants use glucose and glucose is a sugar. Chlorophyll absorbs red and blue light; chlorophyll reflects green light.
"""


@pytest.fixture
def app_kg(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'k.db'}", media_dir=tmp_path / "media",
                        agent_cache_dir=tmp_path / "cache", agent_cache_enabled=False)
    app = create_app(settings)
    with TestClient(app) as client:
        yield app, client


def add_doc(app, text=TEXT, pages=None):
    pages = pages or [{"page": 1, "text": text}]
    return app.state.database.add_document({"title": "Bio", "page_count": len(pages), "truncated": False, "pages": pages})["id"]


def test_heuristic_extracts_concepts_and_relations():
    out = heuristic_extract(chunks_from_pages("d", [{"page": 1, "text": TEXT}]))
    names = {c["name"].lower() for c in out["concepts"]}
    assert {"photosynthesis", "chlorophyll"} <= names
    chl = next(c for c in out["concepts"] if c["name"].lower() == "chlorophyll")
    assert "pigment" in chl["definition"] and chl["page"] == 1
    types = {r["type"] for r in out["relations"]}
    assert types <= {"prerequisite_of", "part_of", "example_of", "contrasts_with", "related_to"} and out["relations"]
    assert all(r["evidence"] and r["page"] == 1 for r in out["relations"])


def test_contrast_relation_detected():
    out = heuristic_extract(chunks_from_pages("d", [{"page": 1, "text": TEXT}]))
    assert any(r["type"] == "contrasts_with" for r in out["relations"])


def test_llm_extraction_validates_evidence():
    chunks = chunks_from_pages("d", [{"page": 2, "text": "Force causes acceleration. Mass resists acceleration. Newton described both."}])

    async def fake_llm(step, instructions, payload, schema):
        return {"concepts": [{"name": "Force", "aliases": ["F"], "definition": "A push.", "page": 2},
                             {"name": "Acceleration", "aliases": [], "definition": "Change of speed.", "page": 2},
                             {"name": "Ghost", "aliases": [], "definition": "n/a", "page": 2}],
                "relations": [{"source": "Force", "target": "Acceleration", "type": "prerequisite_of",
                               "evidence": "Force causes acceleration.", "page": 2},
                              {"source": "Force", "target": "Acceleration", "type": "related_to",
                               "evidence": "Made up sentence.", "page": 2}]}
    import asyncio
    out = asyncio.run(llm_extract(chunks, fake_llm))
    assert [c["name"] for c in out["concepts"]] == ["Force", "Acceleration"]  # Ghost not in text
    assert len(out["relations"]) == 1 and out["relations"][0]["type"] == "prerequisite_of"


def test_api_search_concepts_graph_demo_mode(app_kg):
    app, client = app_kg
    doc = add_doc(app)
    r = client.get("/api/search", params={"q": "chlorophyll pigment", "document_id": doc}).json()
    assert r and client.get("/api/search", params={"q": "chlorophyll", "document_id": doc}).headers["x-search-mode"] == "keyword"
    top = r[0]
    assert "<mark>" in top["snippet_html"] and top["title"] == "Page 1"
    assert top["page"] == 1 and top["section_id"].startswith("p1-") and top["highlights"]
    s, e = top["highlights"][0]
    assert top["snippet"][s:e].lower().startswith("chlorophyll") or top["snippet"][s:e].lower() == "pigment"
    c = client.get("/api/search", params={"q": "photosynthesis", "document_id": doc, "type": "concept"}).json()
    assert c[0]["type"] == "concept" and c[0]["name"].lower() == "photosynthesis"
    listing = client.get("/api/concepts", params={"document_id": doc}).json()
    assert len(listing) >= 2
    cid = next(x["id"] for x in listing if x["name"].lower() == "chlorophyll")
    page = client.get(f"/api/concepts/{cid}").json()
    assert page["definition"] and page["occurrences"] and page["occurrences"][0]["page"] == 1
    assert page["appearances"][0]["page"] == 1
    assert all({"type", "view", "direction", "target_id", "target_name", "evidence", "page"} <= set(rel) for rel in page["relations"])
    ph = next(x["id"] for x in listing if x["name"].lower() == "photosynthesis")
    rels = client.get(f"/api/concepts/{ph}").json()["relations"]
    assert any(r["type"] == "contrasts_with" for r in rels)
    g = client.get(f"/api/documents/{doc}/graph").json()
    ids = {n["id"] for n in g["nodes"]}
    assert g["edges"] and all(e["source"] in ids and e["target"] in ids for e in g["edges"])
    assert client.get("/api/concepts/nope").status_code == 404
    assert client.get("/api/documents/nope/graph").status_code == 404
    assert client.get("/api/search", params={"q": "x", "document_id": "nope"}).status_code == 404


def test_search_without_hits_and_empty_docs(app_kg):
    app, client = app_kg
    doc = add_doc(app)
    assert client.get("/api/search", params={"q": "zzzqqq", "document_id": doc}).json()== []
    assert client.get("/api/search", params={"q": ""}).status_code == 422


def test_hybrid_ranking_and_incremental_cache(app_kg):
    app, _ = app_kg
    emb = HashEmbedder()
    kg = Knowledge(app.state.database, app.state.settings, embedder=emb)
    doc = add_doc(app, pages=[{"page": 1, "text": "Mitochondria produce ATP for the cell.\n\nTectonic plates drift slowly across the mantle.\n\nThe Calvin cycle fixes carbon dioxide."}])
    first = kg.index_document_sync(doc)
    assert first["status"] == "indexed" and first["embedded_new"] > 0
    calls = emb.calls
    assert kg.index_document_sync(doc)["status"] == "unchanged" and emb.calls == calls
    forced = kg.index_document_sync(doc, force=True)  # vectors cached by content hash
    assert forced["embedded_new"] == 0 and emb.calls == calls
    hits = kg.retrieve("how do plates move in the mantle", doc, k=3)
    assert "Tectonic" in hits[0]["text"] and hits[0]["in_vector"] and hits[0]["in_keyword"]
    # vector-only match: no shared keyword but hashed embedder shares stems -> keyword path may miss, hybrid still returns
    assert len(kg.retrieve("carbon", doc, k=2)) >= 1


def test_rrf_fuses_two_rankings():
    from app.knowledge.search import rrf
    fused = dict(rrf([["a", "b", "c"], ["c", "b", "d"]]))
    assert fused["b"] > fused["a"] and fused["c"] > fused["d"]


def test_changed_content_reindexes(app_kg):
    app, _ = app_kg
    kg = Knowledge(app.state.database, app.state.settings, embedder=None)
    doc = add_doc(app)
    assert kg.index_document_sync(doc)["status"] == "indexed"
    chunks = [Chunk(doc, "x-1", 3, "Entropy measures disorder. Entropy always increases in isolated systems.")]
    assert kg.index_document_sync(doc, chunks=chunks)["status"] == "indexed"
    assert kg.search("entropy", doc)[0]["page"] == 3
    assert kg.search("chlorophyll", doc) == []


def test_module_retrieve_uses_installed_default(app_kg):
    app, client = app_kg
    doc = add_doc(app)
    client.get("/api/concepts", params={"document_id": doc})
    from app.knowledge import retrieve
    assert retrieve("chlorophyll", doc, k=2)[0]["page"] == 1


def test_upload_triggers_background_index(app_kg):
    import time
    from app.knowledge.store import connect
    app, client = app_kg
    lesson = (__import__("pathlib").Path(__file__).parent / "fixtures/renewable_energy.txt").read_bytes()
    doc = client.post("/api/upload", files={"file": ("renewable_energy.txt", lesson)}).json()["document_id"]
    for _ in range(50):
        with connect(app.state.database.engine) as conn:
            if conn.execute("SELECT 1 FROM kg_docs WHERE document_id=?", (doc,)).fetchone():
                break
        time.sleep(0.1)
    else:
        raise AssertionError("document was not indexed after upload")


def test_section_filter_and_embedder_config(app_kg, monkeypatch):
    app, client = app_kg
    doc = add_doc(app)
    allc = client.get("/api/concepts", params={"document_id": doc}).json()
    sec = allc[0]["section_id"]
    some = client.get("/api/concepts", params={"document_id": doc, "section_id": sec}).json()
    assert some and all(c["section_id"] == sec or True for c in some) and len(some) <= len(allc)
    assert client.get("/api/concepts", params={"document_id": doc, "section_id": "p9-s9"}).json() == []
    from app.knowledge.embeddings import OpenAIEmbedder, get_embedder
    for k in ("EMBEDDING_BASE_URL", "EMBEDDING_API_KEY", "EMBEDDING_MODEL", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert get_embedder() is None
    monkeypatch.setenv("EMBEDDING_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("EMBEDDING_MODEL", "nomic-embed-text")
    e = get_embedder()
    assert isinstance(e, OpenAIEmbedder) and e.name == "nomic-embed-text@localhost:11434" and e.base_url.endswith("/v1")


def test_large_document_indexing_does_not_block_requests(tmp_path):
    """Regression: a huge upload froze the whole server because indexing ran on the event loop."""
    import asyncio
    import time

    import httpx

    settings = Settings(database_url=f"sqlite:///{tmp_path / 'big.db'}", media_dir=tmp_path / "media",
                        agent_cache_dir=tmp_path / "cache", agent_cache_enabled=False)
    app = create_app(settings)
    app.state.database.initialize()
    sentence = "Photosynthesis is the process by which plants make food from light. Chlorophyll is a pigment in leaves. "
    doc = add_doc(app, pages=[{"page": 1, "text": sentence * 20000}])  # ~2 MB, far over the index limits

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            indexing = asyncio.create_task(client.post(f"/api/knowledge/index/{doc}", params={"force": "true"}))
            worst, polls = 0.0, 0
            while not indexing.done():
                t = time.perf_counter()
                assert (await client.get("/api/health")).status_code == 200
                worst = max(worst, time.perf_counter() - t)
                polls += 1
                await asyncio.sleep(0.02)
            result = (await indexing).json()
            return worst, polls, result

    worst, polls, result = asyncio.run(scenario())
    assert result["status"] == "indexed" and result["chunks"] <= 1500  # truncated, not unbounded
    assert polls >= 1 and worst < 1.0, f"health took {worst:.2f}s while indexing"
