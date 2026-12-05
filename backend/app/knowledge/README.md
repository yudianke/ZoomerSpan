# Knowledge layer

Concept wiki + relation graph + hybrid retrieval over indexed chunks (`chunk = doc_id, section_id, page, text`).

- Indexing is lazy and incremental: the first `/api/search`, `/api/concepts` or graph request for a document indexes it; a content hash (chunks + mode) skips unchanged documents, and embeddings are cached by text hash. Force/trigger explicitly with `POST /api/knowledge/index/{document_id}`.
- Input adapter: `chunking.chunks_from_pages` (current `documents.pages`). Pass `Knowledge(chunk_source=fn)` with `fn(database, document_id) -> list[Chunk]` to use real sections from PDF extraction.
- Demo mode / no key: heuristic extractor + SQLite FTS5 BM25. Live + `OPENAI_API_KEY`: LLM extraction through `agents.llm.ask` and OpenAI embeddings (`OPENAI_EMBEDDING_MODEL`, default `text-embedding-3-small`); raw embedding responses go to `backend/data/kg_raw/`.
- `from app.knowledge import retrieve; retrieve(query, document_id=None, k=8)` for generation agents (`aretrieve` from async code).
- Vectors live in SQLite blobs with numpy cosine; fusion is RRF (k=60). Graph is for prerequisites and wiki navigation, not primary retrieval.
