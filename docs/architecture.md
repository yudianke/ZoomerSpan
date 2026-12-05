# Architecture

How ZoomerSpan is put together, who owns which part and where the code lives. Statuses (Shipped, In progress, Planned) are defined in the [product guide](product.md). Verified against `main` at commit `4afaf05`.

## 1. System overview

```mermaid
flowchart LR
  subgraph Browser["Browser: Next.js app (frontend/)"]
    Shelf["Bookshelf + upload"]
    Series["Series page: Module / Lesson, mode, progress"]
    Reader["Immersive comic reader + quiz + audio player"]
    Orig["Original reader (PageReader, CitationPeek)"]
    KUI["Search, concept wiki, concept graph"]
    Set["Settings (planned)"]
  end

  subgraph API["FastAPI backend (backend/app/)"]
    Lib["Library: upload, extract, sections, pages (services/)"]
    Jobs["Background jobs: queue, SSE (jobs/)"]
    Pipe["Pipeline (services/pipeline.py)"]
    Agents["AI agents: extract, story, validate (agents/)"]
    Vis["Visual engine + cast (visuals/)"]
    KG["Knowledge: wiki, graph, BM25 + embeddings (knowledge/)"]
    Prog["Progress: XP, levels, streaks, badges, unlock (progress/)"]
    Quiz["Quiz service (quiz/, in progress)"]
    Prov["Provider config (planned)"]
    DB[("SQLite: data/zoomerspan.db")]
    FS[("Files: media/, data/assets/, data/agent_cache/, raw responses")]
  end

  subgraph Ext["Model providers"]
    LLM["LLM: OpenAI / gateway / local OpenAI-compatible"]
    Emb["Embeddings"]
    Img["Images: OpenAI / ComfyUI"]
  end

  Shelf --> Lib
  Series --> Prog
  Reader --> Jobs
  Reader --> Prog
  Reader --> Quiz
  Orig --> Lib
  KUI --> KG
  Set --> Prov
  Jobs --> Pipe
  Lib --> Pipe
  Pipe --> Agents
  Pipe --> Vis
  Pipe -. "retrieved prerequisites (in progress)" .-> KG
  Agents --> LLM
  KG --> Emb
  Vis --> Img
  Prov -. configures .-> Agents
  Prov -. configures .-> Vis
  Prov -. configures .-> KG
  Lib --> DB
  Prog --> DB
  KG --> DB
  Jobs --> DB
  Pipe --> DB
  Agents --> FS
  Vis --> FS
  Lib --> FS
```

Everything runs in one FastAPI process (one SQLite file, one in-process asyncio job worker). There is no Redis, queue server or separate worker. This is deliberate: the product must be deployable on a laptop.

## 2. Data flow: from PDF to a scored lesson

```mermaid
sequenceDiagram
  participant U as Learner (browser)
  participant L as Library (services/)
  participant J as Jobs
  participant P as Pipeline
  participant K as Knowledge
  participant A as Agents (LLM)
  participant V as Visuals
  participant G as Progress

  U->>L: POST /api/documents (PDF)
  L->>L: extract text, figures, outline, page images
  L-->>U: document with Modules / Lessons (sections)
  L->>K: index chunks (lazy, content-hashed)
  U->>J: POST /api/jobs/generate (document, genre, difficulty)
  J-->>U: job_id
  J->>P: run generate_chapter
  P->>A: extract concepts (quoted from page text)
  P->>A: write story (cast, verbatim sources per panel)
  P->>A: validate against source (one correction allowed)
  P->>V: draw panels (reference portraits of the cast)
  V-->>P: image URLs, per-panel mode
  P-->>J: public chapter (no answer, no explanation)
  J-->>U: SSE progress, panels as they finish, final chapter
  U->>L: GET page (CitationPeek) / GET figure
  U->>P: POST /api/answer (index)
  P-->>U: graded, feedback, next chapter (remediation or advancement)
  U->>G: POST /sections/{id}/progress (read_pct, quiz_score)
  G-->>U: unlocked lessons, xp_breakdown, badges, module_result
```

Key rules in this flow:

- **Grading is server-side.** `quiz.correct_index` and `quiz.explanation` are never part of a public chapter. The explanation comes back only as `feedback` after an answer.
- **Answers are committed before the follow-up chapter is generated.** If generation fails, the answer is still saved and the error says so.
- **Live text failures never fall back to demo content.** A visual failure only downgrades the panels to labeled placeholders.
- **Citations are verified in code.** The story agent returns verbatim quotes; code checks that each quote occurs on the cited page and repairs or drops it.
- **Section generation** (`POST /api/documents/{id}/sections/{sid}/generate`) caches one chapter per (document, section, genre, difficulty). The jobs endpoint `POST /api/jobs/generate` currently takes a whole document, not a section (see [known gaps](#known-gaps)).

## 3. Modules, owners and code paths

| Module | Responsibility | Code path | Owner | Status |
|---|---|---|---|---|
| API core | App factory, upload, `/api/generate`, `/api/answer`, errors, CORS, media mount, SQLite schema | `backend/app/main.py`, `schemas.py`, `db.py`, `config.py` | `feature/backend-core` | Shipped |
| Library and extraction | PDF/TXT parsing, outline into Modules/Lessons, figures and captions, references, page images, per-section generation and cache | `backend/app/services/` (`pdf_extract.py`, `sections.py`, `assets.py`, `library.py`, `documents.py`) | `zs-pdf-extract` | Shipped (PR #17) |
| Pipeline and agent adapter | Orchestrates extract, story, validate, visuals; validates agent output; caches agent results | `backend/app/services/pipeline.py`, `adapters.py` | `feature/backend-core` | Shipped |
| AI agents | Concept extraction, story with source grounding, academic validation, personalization | `backend/app/agents/` | `zs-story` (story, grounding), `feature/ai-agents` | Shipped |
| Visual engine | Panel rendering, caching, labeled placeholders, media storage | `backend/app/visuals/` (`generator.py`, `storage.py`) | `feature/visual-engine` | Shipped |
| Cast | Fixed characters, art style and genre per document, reference portraits | `backend/app/visuals/cast*.py`, `frontend/src/components/cast/` | `zs-cast` | Shipped |
| Image provider (ComfyUI) | Render panels and portraits through a ComfyUI server on the LAN GPU machine | planned under `backend/app/visuals/` | `zs-n8-image` | In progress |
| Background jobs | In-process worker, retries with backoff, SSE, cancel, restart resume | `backend/app/jobs/` | `zs-jobs` | Shipped |
| Knowledge | Concept wiki, relations, hybrid retrieval, graph, embeddings | `backend/app/knowledge/` | `zs-knowledge` | Shipped |
| Knowledge UI | Search page, wiki page, concept map, `ConceptChips` | `frontend/src/components/knowledge/`, `frontend/src/app/{search,wiki,graph}` | `zs-knowledge-ui` | Shipped |
| Progress and gamification | Mode, unlocking, XP, levels, streaks with freezes, mastery, badges, module results | `backend/app/progress/` | `zs-progress` | Shipped |
| Quiz | Adaptive multi-question quiz, inline practice questions, grading | `backend/app/quiz/` (branch `feature/zs-quiz`, endpoints `/api/quiz/*`) | `zs-quiz` | In progress |
| Reader app | Bookshelf, series page, comic reader, quiz UI, original reader | `frontend/src/components/{library,work,comic,doc,reader}/`, `frontend/src/app/{(site),doc}` | `zs-reader` | Shipped (core), gamification UI Planned |
| Page reader | Page image with text layer, zoom, thumbnails, search, figure hotspots, `CitationPeek` | `frontend/src/components/page-reader/` | `zs-page-reader` | Shipped |
| LLM gateway and local providers | Pluggable OpenAI-compatible base URL and model names, settings, test connection | `backend/app/` (not yet created) | `zs-llmgw`, `zs-local` | In progress |
| Settings page | Provider selection, connection test | `frontend/` (not yet created) | none yet | Planned |
| Audio player | Background music or playlist (Spotify Embed, YouTube), self-hosted narration files | `frontend/` (not yet created) | `zs-rs-spotify` (research) | Planned |
| CI | Reporting-only checks | `.github/` (not yet on `main`) | `zs-ci` | In progress |
| Demo safety | Keeps the no-key demo path working | `backend/app/services/demo.py`, `backend/tests/` | `zs-demo-guard` | In progress |

## 4. Storage

| What | Where | Notes |
|---|---|---|
| Documents, pages, chapters, attempts | SQLite `data/zoomerspan.db` (tables `documents`, `document_pages`, `chapters`, `attempts`) | Path anchored to `backend/`. SQLite only |
| Progress | `progress_learner`, `progress_doc`, `progress_section`, `progress_concept`, `progress_module`, `progress_badge`, `progress_xp_event`, `progress_config` | Learner is identified by `X-Learner-Id`; `user_id` is reserved |
| Knowledge | `kg_docs`, `kg_chunks` (+ FTS5), `kg_concepts` (+ FTS5), `kg_mentions`, `kg_relations`, `kg_vectors` in the same SQLite file | Content-hash makes re-indexing idempotent |
| Jobs | `job_tasks`, `job_events` | Running jobs become `interrupted` on restart and requeue when `JOBS_AUTO_RESUME=true` |
| Cast | `cast_documents`, `cast_characters` | Portraits under `media/cast/{document_id}/` |
| Public images | `MEDIA_DIR` (default `media/`), served at `/media/{chapter_id}/{file}` | The only directory mounted as static files. Must be dedicated, never a source or data root |
| Uploaded PDFs, extraction cache, page and figure renders | `ASSETS_DIR` (default `data/assets/`) | Private. Served only through `/api/documents/.../pages/{n}/image` and `/api/figures/{id}` |
| Narration audio | Self-hosted files (path to be decided with the audio player) | Planned |

## 5. Raw responses and caches

Paid responses are written to disk **before** parsing, so a parsing bug never wastes a call.

| Layer | Raw response | Parsed or replay cache | Controlled by |
|---|---|---|---|
| Text agents | `backend/app/agents/.raw/{step}-{key}-{attempt}.raw.json` (or `AGENT_RAW_DIR`) | `{step}-{key}.cache.json` in the same directory | `AGENT_TIMEOUT_SECONDS`; key is a hash of model, instructions, input and schema |
| Pipeline adapter | None | `data/agent_cache/` (private, unvalidated) replayed for identical calls; validation must still be `passed` | `AGENT_CACHE_DIR`, `AGENT_CACHE_ENABLED`, `AGENT_CACHE_NAMESPACE` (default `v2-story`) |
| Panel images | `visual_raw/` next to `media/` (never in the public mount) | Web-sized images in `media/` keyed by model, style, cast and prompts | `VISUAL_MODE`, `VISUAL_TIMEOUT_SECONDS`, `OPENAI_IMAGE_MODEL`, `CAST_REF_QUALITY` |
| Cast portraits | `visual_raw/castref-...json` | Portrait files; a portrait is `ref_stale` when the character's look changed | `CAST_ENABLED` |
| Embeddings | `data/kg_raw/embeddings-{key}.raw.json` (or `KG_RAW_DIR`) | Vectors stored by text hash in SQLite | `EMBEDDING_*` |
| Section chapters | Not applicable | One chapter per (document, section, genre, difficulty); `regenerate: true` bypasses | Library |

Change `AGENT_CACHE_NAMESPACE` whenever prompts or models change. Keep `data/`, `media/` and `visual_raw/` out of git. The demo can run fully offline from these caches.

## 6. Provider configuration

Today the code reads the following variables. A profile is a set of them. The **gateway** and **local** profiles are being implemented (`zs-llmgw`, `zs-local`, `zs-n8-image`); until then only the variables marked "Shipped" take effect.

| Profile | `APP_MODE` | LLM | Embeddings | Images | Status |
|---|---|---|---|---|---|
| `demo` | `demo` | None. Bundled fixture chapter for the energy lesson with `genre=fantasy`, `difficulty=beginner` | None (BM25 keyword search) | Bundled placeholders | Shipped |
| `cloud` | `live` | `OPENAI_API_KEY`, `OPENAI_TEXT_MODEL` | `OPENAI_EMBEDDING_MODEL` (default `text-embedding-3-small`) | `OPENAI_IMAGE_MODEL` (default `gpt-image-2`) | Shipped (live generation is untested at scale) |
| `gateway` | `live` | OpenAI-compatible base URL and key for the project gateway at `llm.lishuyu.app`, DeepSeek models in the test stage | Same gateway or `EMBEDDING_BASE_URL` | `cloud`, or ComfyUI | In progress (`zs-llmgw`) |
| `local` | `live` | Local OpenAI-compatible server (Ollama, LM Studio, llama.cpp) | `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`, `EMBEDDING_API_KEY` (**Shipped**) | ComfyUI on the LAN GPU machine | In progress (`zs-local`, `zs-n8-image`) |

Rules for the provider layer (for whoever implements it):

1. One abstraction per capability (text, embeddings, image). Every call site takes the client from it; no module reads `OPENAI_*` directly any more.
2. Keys live in `backend/.env` or the environment and are never returned by any endpoint. The Settings page shows only "configured / not configured".
3. Test connection issues one cheap request per capability and returns latency and a sanitized error. It never echoes provider response bodies.
4. A provider failure keeps the existing behavior: text failure is an error (502/503/504); an image failure downgrades to placeholders.
5. Raw responses are saved before parsing for every provider, local ones included.

## 7. Frontend structure

Next.js 16 App Router, React 19, Tailwind 4, Source Sans 3. Pages:

| Route | Purpose | Status |
|---|---|---|
| `/` and `/library` | Bookshelf and upload | Shipped |
| `/doc/[id]` | Series page: Modules, Lessons, mode, XP, streak, continue card | Shipped |
| `/doc/[id]/section/[sid]` | Immersive comic reader and lesson quiz | Shipped |
| `/doc/[id]/read?page=N` | Original text reader | Shipped |
| `/search`, `/wiki/[conceptId]`, `/graph/[documentId]` | Search, wiki, concept map | Shipped |
| `/dev/page-reader` | PageReader demo | Shipped (dev only) |
| Mode chooser, Module clear, Settings | See [mockups](design/index.html) | Planned |

The document API client (`lib/docs-api.ts`) probes `GET /api/documents` once. If the backend lacks it, it switches to an in-browser mock (the "Demo data" badge). Force with `NEXT_PUBLIC_MOCK_BACKEND=on|off`. Knowledge calls fall back to sample data with `NEXT_PUBLIC_KNOWLEDGE_MOCK=1|0`.

## 8. Known gaps

Mismatches found while writing these documents. Each is grouped by owning module so it can be routed. They are also listed in the hand-off report.

| Module | Gap |
|---|---|
| Repository (`main`) | `backend/app/config.py` and `CHANGELOG.md` contain unresolved merge-conflict markers on `main` at `4afaf05`; the backend cannot be imported until fixed |
| Progress API | Mode value is `mandatory`; the product name is Challenge. Frontend `LearnMode` also uses `mandatory`. Decide on a rename or accept an alias |
| Progress API and Library | Lessons have no learning goals or estimated minutes (the series page mockup shows both); no leaderboard endpoint |
| Jobs | `POST /api/jobs/generate` takes `document_id`, `genre`, `difficulty` and has no `section_id`, but generation is section-scoped everywhere else. Job results are not saved under the section cache |
| Library | The document list does not expose per-document cover images, progress or `last_opened`, which the bookshelf mockup needs |
| Knowledge | Retrieval is not passed into story generation (`retrieve=None` in `agents/story.py`; the pipeline never provides it), so the prerequisite recap and cross-lesson coherence in the product guide are not live |
| Quiz | `/api/quiz/*` exists only on `feature/zs-quiz`. The lesson quiz in the reader still uses the single-question `/api/answer`; progress `quiz_kind: "practice"` has no producer |
| Providers | Text agents, embeddings and visuals read `OPENAI_*` directly; no settings endpoint, no profile selector, no connection test. Reference portraits and panels need a ComfyUI path |
| Frontend | No Settings page, no audio player, no mode chooser or Module clear screen, no XP toast |
| Demo mode | The fixture chapter is the energy lesson only; all other documents return 422 on generation in `APP_MODE=demo` |
| Naming | Docs and code mix `section`, `lesson` and `chapter`; in the product a Lesson is a section and its generated comic is a Chapter. Public schema keeps `chapter_id` |
| CI | No `.github/workflows` on `main` yet |
