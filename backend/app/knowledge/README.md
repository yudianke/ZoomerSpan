# Knowledge layer

Concept wiki + relation graph + hybrid retrieval over indexed chunks (`chunk = doc_id, section_id, page, text`).

- Indexing is lazy and incremental: the first `/api/search`, `/api/concepts` or graph request for a document indexes it; a content hash (chunks + mode) skips unchanged documents, and embeddings are cached by text hash. Force/trigger explicitly with `POST /api/knowledge/index/{document_id}`.
- Input adapter: `chunking.chunks_from_pages` (current `documents.pages`). Pass `Knowledge(chunk_source=fn)` with `fn(database, document_id) -> list[Chunk]` to use real sections from PDF extraction.
- Demo mode / no key: heuristic extractor + SQLite FTS5 BM25. Live + `OPENAI_API_KEY`: LLM extraction through `agents.llm.ask` and OpenAI embeddings (`OPENAI_EMBEDDING_MODEL`, default `text-embedding-3-small`); raw embedding responses go to `backend/data/kg_raw/`.
- `from app.knowledge import retrieve; retrieve(query, document_id=None, k=8)` for generation agents (`aretrieve` from async code).
- Vectors live in SQLite blobs with numpy cosine; fusion is RRF (k=60). Graph is for prerequisites and wiki navigation, not primary retrieval.

## API contract notes
- `relations[].type` is one of `prerequisite_of | part_of | example_of | contrasts_with | related_to`, stored as `source -> target`: `A prerequisite_of B` means learn A before B; `A part_of B` = A is a component of B; `A example_of B` = A is an example of B. On a concept page, `direction` is `out` when this concept is the source (A) and `in` when it is the target (B); `target_id`/`target_name` always name the *other* concept. `view` is a UI-friendly label from this page's side (`prerequisite`, `unlocks`, `has_part`, `belongs_to`, `has_example`, `exemplifies`, `contrasts_with`, `related_to`). Prerequisites of X = relations with `type=prerequisite_of, direction=in`. Graph `edges` are always `source -> target` canonical.
- `/api/concepts?document_id=&section_id=` filters to concepts defined or mentioned in that section.
- `snippet_html` contains HTML-escaped text plus `<mark>` tags only.
- Embeddings: `EMBEDDING_BASE_URL` (+ `EMBEDDING_MODEL`, optional `EMBEDDING_API_KEY`) points at any OpenAI-compatible server (Ollama `http://localhost:11434/v1`, LM Studio `http://localhost:1234/v1`, llama.cpp); unset falls back to OpenAI in live mode, else BM25 only.

## Definitions, garbled text and limits
- A concept's `definition` is a real definition sentence ("X is a ...", "X means ...", "called X") or `""`; `evidence` is the verbatim source sentence. Clients should hide an empty definition.
- Live mode (`APP_MODE=live` + `LLM_API_KEY`/`OPENAI_API_KEY`; `LLM_API_STYLE=chat` supported through `agents.llm.ask`): phase 1 (heuristic concepts, BM25, embeddings) finishes before requests are served; phase 2 runs in the background, one LLM batch per section (up to 4 in parallel), and replaces the concepts when done. A definition is kept only if its evidence sentence appears verbatim in the section text; relations need verbatim evidence too. LLM failure keeps the heuristic index.
- Text is NFKC-normalised (ligatures), pages with `text_quality < 0.6` and chunks with a high share of corrupted tokens (digit/Latin-Extended substitutions such as `8nterdependence`) are skipped; corrupted tokens never become concept names.
- Per document the index keeps at most 600k characters / 1500 chunks (logged when truncated).
