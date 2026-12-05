# ZoomerSpan architecture

Next.js App Router serves the reader and studio. FastAPI owns extraction, generation, validation, and learning records. This prototype runs locally with a single Uvicorn worker, SQLite and private disk storage.

## Repository

- `frontend/` contains the Next.js application and reader.
- `backend/` contains HTTP routes, Pydantic contracts, extraction, and a provider adapter.
- `data/` holds runtime assets and the SQLite database.
- `sample/` contains original educational material.

## Database

| Table | Fields |
| --- | --- |
| documents | ID, original display name, source digest, indexed pages and chapters |
| episodes | ID, document and chapter, predecessor, settings, cache key, phase, progress, error, chapter payload |
| learning | Episode ID, current and furthest panel, bookmarked panel, quiz attempts and latest score |

Chapter payloads contain knowledge units with page citations, a world profile, a structured storyboard, validation results, and assessment items. Image files use server-generated paths. The text provider and illustration provider are accessed through a replaceable adapter.

## HTTP contract

| Route | Contract |
| --- | --- |
| POST /documents | Multipart authorized PDF or supported notes, returns document and chapter choices |
| POST /sample | Registers the original sample document |
| GET /documents | Library documents and chapter choices |
| POST /episodes | Document ID, chapter index, preferences and optional predecessor. Returns a job or cached episode |
| GET /episodes | Story library with status and learner progress |
| GET /episodes/{id} | Reader payload and progress |
| GET /episodes/{id}/events | SSE status snapshots until a terminal phase |
| PATCH /episodes/{id}/learning | Reading position and bookmark updates |
| POST /episodes/{id}/quiz | Selected answer indices, returns feedback and persists results |
| GET /episodes/{id}/assets/{name} | Generated episode art |

## Implementation stages

1. Extract page-indexed material and expose chapter selection.
2. Extract structured knowledge, plan the opening, stakes, world rules, concept-driven decisions and payoff, then construct panel and assessment contracts. Verify page citations and objective coverage locally. Run a source-grounded audit with one revision pass.
3. Generate a character sheet and bounded parallel panel edits. Complete the job only once validated JSON and all images exist. Cache by source, preferences, predecessor, model selection and pipeline version.
4. Connect generation, reader, quiz, library and analytics. Verify compilation, extraction, API behavior and live generation when project access permits.

SQLite and in-process jobs fit the local single-user prototype. Multi-user deployment needs authentication, tenant-scoped records, durable worker jobs and private object storage. Scanned documents require a separate OCR stage.
