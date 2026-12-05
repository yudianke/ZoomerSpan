# Architecture

How ZoomerSpan is put together, who owns which part and where the code lives. Statuses (Shipped, In progress, Planned) are defined in the [product guide](product.md). Verified against `main` at commit `527412d`.

## 1. System overview

```mermaid
flowchart LR
  subgraph Browser["Browser: Next.js app (frontend/)"]
    Shelf["Bookshelf + upload"]
    Series["Series page: Module / Lesson, mode, progress"]
    Reader["Immersive comic reader + quiz + audio player"]
    Orig["Original reader (PageReader, CitationPeek)"]
    KUI["Search, concept wiki, concept graph"]
    Set["Settings page (planned)"]
    Rvw["Review session"]
  end

  subgraph API["FastAPI backend (backend/app/)"]
    Lib["Library: upload, extract, sections, pages (services/)"]
    Jobs["Background jobs: queue, SSE (jobs/)"]
    Pipe["Pipeline (services/pipeline.py)"]
    Agents["AI agents: extract, story, validate (agents/)"]
    Vis["Visual engine + cast (visuals/)"]
    KG["Knowledge: wiki, graph, BM25 + embeddings (knowledge/)"]
    Prog["Progress: XP, levels, streaks, badges, unlock (progress/)"]
    Quiz["Quiz: five question types, adaptive (quiz/)"]
    Rev["Spaced review: FSRS cards (review/)"]
    Auth["Optional accounts (auth/)"]
    OCR["OCR for scanned pages (services/ocr.py)"]
    Prov["Provider config (env today, settings API planned)"]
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
  Rvw --> Rev
  Rev --> Prog
  Quiz --> Prog
  Lib --> OCR
  Auth -. identifies learner .-> Prog
  Auth -. identifies learner .-> Rev
  Orig --> Lib
  KUI --> KG
  Set --> Prov
  Jobs --> Pipe
  Quiz --> DB
  Rev --> DB
  Auth --> DB
  Lib --> Pipe
  Pipe --> Agents
  Pipe --> Vis
  KG -- "retrieved context" --> Pipe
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
  U->>J: POST .../sections/{sid}/generate (queues a generate_section job)
  J-->>U: job_id (or the cached chapter at once)
  J->>P: run generate_chapter
  K-->>P: retrieved context (earlier sections, prerequisites)
  P->>A: extract concepts (quoted from page text)
  P->>A: write story (cast, verbatim sources per panel)
  P->>A: validate against source (one correction allowed)
  P->>V: draw panels (reference portraits of the cast)
  V-->>P: image URLs, per-panel mode
  P-->>J: public chapter (no answer, no explanation)
  J-->>U: SSE progress, panels as they finish, final chapter
  U->>L: GET page (CitationPeek) / GET figure
  U->>P: POST /api/quiz/next and /api/quiz/grade (server-graded)
  P-->>U: question, graded result, source excerpt
  U->>G: POST /sections/{id}/progress (read_pct, quiz_score)
  G-->>U: unlocked lessons, xp_breakdown, badges, module_result
```

Key rules in this flow:

- **Grading is server-side.** `quiz.correct_index` and `quiz.explanation` are never part of a public chapter. The explanation comes back only as `feedback` after an answer.
- **Answers are committed before the follow-up chapter is generated.** If generation fails, the answer is still saved and the error says so.
- **Live text failures never fall back to demo content.** A visual failure only downgrades the panels to labeled placeholders.
- **Citations are verified in code.** The story agent returns verbatim quotes; code checks that each quote occurs on the cited page and repairs or drops it.
- **Section generation** (`POST /api/documents/{id}/sections/{sid}/generate`) answers with the cached chapter, or queues a `generate_section` job and returns its `job_id`. Chapters are cached per (document, section, genre, difficulty, output language). `?wait=true` generates inline for scripts and tests.
- **Retrieval feeds generation.** Before the story step, `agents/context.py` gathers earlier sections, prerequisite concepts and story summaries so the lesson can open with a recap and stay continuous.

## 3. Modules, owners and code paths

| Module | Responsibility | Code path | Owner | Status |
|---|---|---|---|---|
| API core | App factory, upload, `/api/generate`, `/api/answer`, errors, CORS, media mount, SQLite schema | `backend/app/main.py`, `schemas.py`, `db.py`, `config.py` | `feature/backend-core` | Shipped |
| Library and extraction | PDF/TXT parsing, outline into Modules/Lessons, figures and captions, references, page images, per-section generation and cache | `backend/app/services/` (`pdf_extract.py`, `sections.py`, `assets.py`, `library.py`, `documents.py`) | `zs-pdf-extract` | Shipped (PR #17) |
| Pipeline and agent adapter | Orchestrates extract, story, validate, visuals; validates agent output; caches agent results | `backend/app/services/pipeline.py`, `adapters.py` | `feature/backend-core` | Shipped |
| AI agents | Concept extraction, story with source grounding and retrieval context, academic validation, quiz items, personalization; text provider switch (`LLM_*`) | `backend/app/agents/` | `zs-story`, `zs-llmgw`, `feature/ai-agents` | Shipped |
| Visual engine | Panel rendering, caching, labeled placeholders, media storage | `backend/app/visuals/` (`generator.py`, `storage.py`) | `feature/visual-engine` | Shipped |
| Cast | Fixed characters, art style and genre per document, reference portraits | `backend/app/visuals/cast*.py`, `frontend/src/components/cast/` | `zs-cast` | Shipped |
| Image provider (ComfyUI) | Render panels and portraits through a ComfyUI server on the LAN GPU machine (`IMAGE_PROVIDER=comfyui`) | `backend/app/visuals/` | `zs-n8-image` | Shipped |
| OCR | Read scanned and garbled-font pages (`OCR_PROVIDER`), cached per file hash and page | `backend/app/services/ocr.py` | `zs-ocr` | Shipped |
| Background jobs | In-process worker, retries with backoff, SSE, cancel, restart resume | `backend/app/jobs/` | `zs-jobs` | Shipped |
| Knowledge | Concept wiki, relations, hybrid retrieval, graph, embeddings | `backend/app/knowledge/` | `zs-knowledge` | Shipped |
| Knowledge UI | Search page, wiki page, concept map, `ConceptChips` | `frontend/src/components/knowledge/`, `frontend/src/app/{search,wiki,graph}` | `zs-knowledge-ui` | Shipped |
| Progress and gamification | Mode, unlocking, XP, levels, streaks with freezes, mastery, badges, module results | `backend/app/progress/` | `zs-progress` | Shipped |
| Quiz | Five question types, adaptive difficulty, fresh variants on retry, inline practice, server grading, short-answer grader (keyword or LLM) | `backend/app/quiz/`, `frontend/src/components/quiz/` | `zs-quiz` | Shipped |
| Spaced review | FSRS-6 scheduler, daily queue, stats; feeds mastery, XP and streak | `backend/app/review/`, `frontend/src/components/review/` | `zs-review` | Shipped |
| Accounts | Optional email and password (`AUTH_ENABLED`), session cookie, merge of anonymous data at login | `backend/app/auth/` | no named worker | Shipped backend; no login UI yet |
| Reading accessibility | Text mode, reading settings, fonts, read-aloud | `frontend/src/components/a11y/` | no named worker | Shipped |
| Reader app | Bookshelf, series page, comic reader, quiz UI, original reader | `frontend/src/components/{library,work,comic,doc,reader}/`, `frontend/src/app/{(site),doc}` | `zs-reader` | Shipped |
| Progress UI kit | `ModeSelector`, `SectionStatusBadge`, `XpToast`, `LevelUp`, `UnlockAnimation`, `ModuleResult`, `StreakBadge`, `ContinueLearning`, `RewardLayer` | `frontend/src/components/progress/` (preview `/dev/progress`) | `zs-rs-gamify` | Built; not mounted in the series page or reader yet |
| Page reader | Page image with text layer, zoom, thumbnails, search, figure hotspots, `CitationPeek` | `frontend/src/components/page-reader/` | `zs-page-reader` | Shipped |
| LLM gateway and local providers | OpenAI-compatible base URL, key, model and API style (`LLM_*`) for text; `EMBEDDING_*` for embeddings; DeepSeek through the team gateway in the test stage | `backend/app/agents/llm.py`, `knowledge/embeddings.py` | `zs-llmgw`, `zs-local` | Shipped (environment variables). Settings API and test-connection: Planned |
| Settings page | Provider selection, connection test | `frontend/` (not yet created) | none yet | Planned |
| Audio player | `MiniPlayer` for Spotify Embed, YouTube or mp3; `useAudio()` narration channel with ducking | `frontend/src/components/audio/` (preview `/dev/audio`) | `zs-rs-spotify` | Shipped. Self-hosted narration files: Planned |
| CI | Reporting-only checks: sanity, backend tests, frontend lint and build, advisory Playwright smoke test and Docker build | `.github/workflows/ci.yml`, `e2e/` | `zs-ci` | Shipped |
| Demo safety | Keeps the no-key demo path working (templated placeholder chapters for any document) | `backend/app/services/demo.py`, `backend/tests/` | `zs-demo-guard` | Shipped |

## 4. Storage

| What | Where | Notes |
|---|---|---|
| Documents, pages, chapters, attempts | SQLite `data/zoomerspan.db` (tables `documents`, `document_pages`, `chapters`, `attempts`) | Path anchored to `backend/`. SQLite only |
| Progress | `progress_learner`, `progress_doc`, `progress_section`, `progress_concept`, `progress_module`, `progress_badge`, `progress_xp_event`, `progress_config` | Learner is identified by `X-Learner-Id`, or by the session cookie when `AUTH_ENABLED=true` |
| Knowledge | `kg_docs`, `kg_chunks` (+ FTS5), `kg_concepts` (+ FTS5), `kg_mentions`, `kg_relations`, `kg_vectors` in the same SQLite file | Content-hash makes re-indexing idempotent |
| Jobs | `job_tasks`, `job_events` | Running jobs become `interrupted` on restart and requeue when `JOBS_AUTO_RESUME=true` |
| Cast | `cast_documents`, `cast_characters` | Portraits under `media/cast/{document_id}/` |
| Quiz | `quiz_questions` (question bank per chapter), `quiz_attempts` | Retries extend the bank with fresh variants |
| Review | `review_card` (FSRS state in the same row), `review_log` | |
| Accounts | `auth_user`, `auth_session` | Argon2 password hashes; httpOnly SameSite=Lax cookie |
| Scanned pages | OCR results cached under `ASSETS_DIR` by file hash and page | |
| Public images | `MEDIA_DIR` (default `media/`), served at `/media/{chapter_id}/{file}` | The only directory mounted as static files. Must be dedicated, never a source or data root |
| Uploaded PDFs, extraction cache, page and figure renders | `ASSETS_DIR` (default `data/assets/`) | Private. Served only through `/api/documents/.../pages/{n}/image` and `/api/figures/{id}` |
| Narration audio | Self-hosted files (path to be decided with the audio player) | Planned |

## 5. Raw responses and caches

Paid responses are written to disk **before** parsing, so a parsing bug never wastes a call.

| Layer | Raw response | Parsed or replay cache | Controlled by |
|---|---|---|---|
| Text agents | `backend/app/agents/.raw/{step}-{key}-{attempt}.raw.json` (or `AGENT_RAW_DIR`) | `{step}-{key}.cache.json` in the same directory | `AGENT_TIMEOUT_SECONDS`; key is a hash of model, instructions, input and schema |
| Pipeline adapter | None | `data/agent_cache/` (private, unvalidated) replayed for identical calls; validation must still be `passed` | `AGENT_CACHE_DIR`, `AGENT_CACHE_ENABLED`, `AGENT_CACHE_NAMESPACE` (default `v3-story-lang`) |
| Panel images | `visual_raw/` next to `media/` (never in the public mount) | Web-sized images in `media/` keyed by provider, model, style, cast and prompts | `IMAGE_PROVIDER`, `VISUAL_MODE`, `VISUAL_TIMEOUT_SECONDS`, `OPENAI_IMAGE_MODEL`, `COMFYUI_URL`, `CAST_REF_QUALITY` |
| Cast portraits | `visual_raw/castref-...json` | Portrait files; a portrait is `ref_stale` when the character's look changed | `CAST_ENABLED` |
| OCR | Raw LLM responses saved to disk (see `services/ocr.py`) | Results cached per file hash and page | `OCR_PROVIDER`, `OCR_MODEL`, `OCR_MAX_PAGES` |
| Embeddings | `data/kg_raw/embeddings-{key}.raw.json` (or `KG_RAW_DIR`) | Vectors stored by text hash in SQLite | `EMBEDDING_*` |
| Section chapters | Not applicable | One chapter per (document, section, genre, difficulty, output language); `regenerate: true` bypasses | Library |

Change `AGENT_CACHE_NAMESPACE` whenever prompts or models change. Keep `data/`, `media/` and `visual_raw/` out of git. The demo can run fully offline from these caches.

## 6. Provider configuration

Providers are chosen with environment variables in `backend/.env`; there is no settings endpoint or page yet. A profile is a set of them.

| Profile | `APP_MODE` | LLM | Embeddings | Images | Status |
|---|---|---|---|---|---|
| `demo` | `demo` | None. Templated placeholder chapters for any document; `genre=fantasy`, `difficulty=beginner` | None (BM25 keyword search) | Bundled placeholders | Shipped |
| `cloud` | `live` | `OPENAI_API_KEY`, `OPENAI_TEXT_MODEL` (Responses API) | `OPENAI_EMBEDDING_MODEL` (default `text-embedding-3-small`) | `IMAGE_PROVIDER=openai`, `OPENAI_IMAGE_MODEL` (default `gpt-image-2`) | Shipped (live generation is untested at scale) |
| `gateway` | `live` | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_TEXT_MODEL`, `LLM_API_STYLE=chat` (chat completions plus `json_schema` or `json_object`), for the team's LLM gateway with DeepSeek models in the test stage. Text agents read `LLM_*` first and fall back to `OPENAI_*` | `EMBEDDING_BASE_URL` (the same URL), `EMBEDDING_MODEL`, `EMBEDDING_API_KEY` | `cloud`, or ComfyUI | Shipped |
| `local` | `live` | A local OpenAI-compatible server (Ollama `http://localhost:11434/v1`, LM Studio, llama.cpp) through the same `LLM_*` variables | `EMBEDDING_BASE_URL` pointing at the local server | `IMAGE_PROVIDER=comfyui`, `COMFYUI_URL` (ComfyUI on the LAN GPU machine) | Shipped. `zs-local` owns end-to-end verification with a local text model |

Rules for the settings layer (for whoever builds it):

1. Add one abstraction per capability (text, embeddings, image) so call sites take the client from it instead of reading environment variables.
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
| `/review` | Spaced-review session (flip cards, four self-grades, end settlement) and a Header link with a due-count dot | Shipped |
| `/dev/page-reader`, `/dev/audio`, `/dev/progress` | Component playgrounds (PageReader, MiniPlayer, progress UI kit) | Shipped (dev only) |
| Mode chooser, Module clear and reward layer mounted in the real flow | The components exist in `components/progress/`; see [mockups](design/index.html) | In progress |
| Login and account pages, Settings (providers) | See [mockups](design/index.html) for Settings | Planned |

The document API client (`lib/docs-api.ts`) probes `GET /api/documents` once. If the backend lacks it, it switches to an in-browser mock (the "Demo data" badge). Force with `NEXT_PUBLIC_MOCK_BACKEND=on|off`. Knowledge calls fall back to sample data with `NEXT_PUBLIC_KNOWLEDGE_MOCK=1|0`.

## 8. Known gaps

Mismatches found while writing these documents, grouped by owning module so they can be routed. The same list goes into the hand-off report.

| Module | Gap |
|---|---|
| Repository (`main`) | `backend/app/config.py` contains unresolved merge-conflict markers on `main` (two places), so the backend cannot be imported. CI's conflict-marker scan will flag it |
| Progress API | The Challenge mode value is `mandatory` in the API and in the frontend `LearnMode`; the product name is Challenge. Decide on a rename or accept an alias |
| Progress API and Library | Lessons have no learning goals or estimated minutes (the series page mockup shows both); no leaderboard endpoint |
| Library | `GET /api/documents` does not return cover images, progress or last-opened time, which the bookshelf mockup needs |
| Progress UI | `components/progress/` (`ModeSelector`, `XpToast`, `RewardLayer`, `ModuleResult`, `SectionStatusBadge`) is only mounted in `/dev/progress`; `WorkPage` still uses its own `ProgressBar` and the comic reader does not show the XP toast or the Module clear screen |
| Quiz and progress | `InlineCheck` grades with `POST /api/quiz/grade` (`practice: true`) but nothing posts `quiz_kind: "practice"` to the progress API, so `practice_attempts` stays 0. `QUIZ_PASS_THRESHOLD` (0.7) and `pass_score` (70) are two settings for one rule, kept in sync only by the default |
| Quiz | The legacy `POST /api/answer` and the new `/api/quiz/*` coexist with separate mastery stores (`attempts` vs `quiz_attempts`) |
| Providers | No settings endpoint, profile selector or connection test; the Settings page does not exist. Text agents read `LLM_*` then `OPENAI_*`, embeddings read `EMBEDDING_*`, images read `IMAGE_PROVIDER` and `COMFYUI_URL`; image generation does not fall back to the gateway key |
| Accounts | `/api/auth/*` exists but the frontend has no login or sign-up UI; the quiz API takes a free-form `user_id` (default `demo`) instead of the resolved learner |
| Audio | Narration from self-hosted audio files has no storage or endpoint yet; read-aloud uses the browser speech engine |
| Jobs | `POST /api/jobs/generate` (whole document, legacy) and the section endpoint (`generate_section` job) are two entry points to the same work |
| Naming | Docs and code mix `section`, `lesson` and `chapter`; in the product a Lesson is a section and its generated comic is a Chapter. The public schema keeps `chapter_id` |
