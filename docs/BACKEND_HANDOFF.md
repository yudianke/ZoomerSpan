# Backend integration handoff

Task 1 owns `main.py`, `schemas.py`, `db.py`, `config.py`, `services/`, backend tests and core dependency/configuration files. Task 2 owns `agents/`; Task 3 owns `visuals/` and `assets/demo/`; Task 4 owns `frontend/`. No placeholder modules are created in teammate directories. See [API contract](API_CONTRACT.md).

## Task 2: AI agents

Export these **async** functions. Inputs and outputs are JSON-compatible dicts/lists, not ORM objects or Pydantic instances:

```python
from app.agents.knowledge import extract_knowledge
from app.agents.story import generate_chapter
from app.agents.validation import validate_chapter

async def extract_knowledge(pages): ...
async def generate_chapter(concepts, genre, difficulty, previous_chapter=None, feedback=None): ...
async def validate_chapter(pages, concepts, draft): ...
```

- `pages = [{"page":1,"text":"..."}, ...]` contains only processed pages, at most five; blank pages retain their original number.
- Extraction returns a nonempty list of `{id,name,explanation,source_page,source_excerpt}`. IDs must be unique. An excerpt must occur on the specified processed page (whitespace normalized). Do not use printed textbook page numbers in place of actual PDF page numbers.
- Story returns `{title,characters,panels,quiz}`; optional `visual_style` defaults to `manhwa`. Each character has `{id,name,description}`. Each panel has `{id,scene,dialogue:[{speaker,text}],image_prompt,alt_text,concept_ids}`. Quiz has `{id,concept_id,question,options,correct_index,explanation}` with a strict zero-based integer private answer. See `services/demo.py` for executable examples and `schemas.py` for checks.
- Prefer 4–6 initial panels. All concept references must exist. Preserve every previous character's exact ID/name/description; new characters may be added. For continuations, concepts are reused from the saved chapter rather than re-extracted, preserving IDs.
- `previous_chapter` is the **private draft** of the last saved chapter, including its characters, panels and quiz. It is `None` for an initial chapter. Metadata is passed separately as `genre` and `difficulty`.
- Validation returns `{"status":"passed"|"failed","notes":[...]}`; check claims, formulas, answer correctness, context assumptions and coverage. `not_run` is forbidden for live content. Structural checks alone are not academic validation.

Task 2 and Task 3 were integrated upstream during implementation and are included unchanged via `origin/main` (`49c0297`, team PR #6). Current Task 2 exports a concept list and a validation report containing `status`/`notes` plus private diagnostic fields, matching v1. The adapter also supports its earlier exports: `{learning_objectives, concepts}` is unwrapped; `{passed, issues, uncovered_concept_ids, answer_correct, correction_instructions}` becomes v1 `{status, notes}`. For that legacy report, an incorrect answer, uncovered concepts or error issue prevents `passed` even if the boolean is inconsistent. Extra extraction metadata is not exposed in the v1 concept model. The current extractor caps processed text at 60,000 characters; keep live lessons short.

### Google text-provider adapter

The backend now supports `TEXT_PROVIDER=gemini` with `GEMINI_API_KEY` and the legacy shared `OPENAI_TEXT_MODEL=gemini-3.1-flash-lite`. `services/gemini.py` supplies an injected `client=` to the existing Task 2 functions; keep this optional argument on all three async functions. It translates their Responses-shaped requests to Google's [OpenAI-compatible Chat Completions endpoint](https://aistudio.google.com/docs/openai), including JSON schema output. This is why replacing only an OpenAI key/base URL would not work. Agent prompts, structural checks, one malformed-output retry and raw-response-before-parsing storage remain unchanged. The bridge closes its async SDK client and disables transport retries.

Backend cache keys include provider and model as well as the namespace/inputs. Task 2's separate raw cache already includes `OPENAI_TEXT_MODEL`; do not introduce a second model variable that disagrees with it. Gemini 429 becomes an explicit HTTP 429; auth/project setup errors become sanitized 503, timeout 504. The same one academic correction and answer-durability rules apply.

Gemini's profile is deliberately text-only: `VisualGateway` never invokes the panel renderer, cast service receives offline settings (editing and placeholder portraits still work), and knowledge autoindex/search uses heuristic extraction plus keywords without an embedding client. This also prevents accidental paid OpenAI calls when unrelated keys exist in the server environment. Public provenance remains `live` for validated Gemini text and `placeholder` for art. No Gemini image integration is included. Google Free Tier availability still depends on the project, model and quota; the code does not make a paid Google project free.

### Feedback payloads (all text providers)

1. Initial generation: `feedback=None`.
2. Academic correction after a failed validation:

```json
{
  "kind": "validation_correction",
  "notes": ["Include the constant power and no losses assumptions."],
  "draft_to_revise": {"title":"...","characters":[],"panels":[],"quiz":{}},
  "learning_feedback": null
}
```

The abbreviated `draft_to_revise` above is the full failed private draft in actual calls. Correct it using notes. `previous_chapter` still refers to the prior **saved** chapter (or `None`), not the failed draft. For a continuation, `learning_feedback` contains the original remediation/advancement payload below, so correction retains the learning direction. The backend permits exactly one correction and then one revalidation.

3. Incorrect learner answer:

```json
{
  "kind": "remediation", "concept_id": "concept_1", "quiz_id": "q1",
  "selected_index": 0, "correct": false,
  "explanation": "Energy = power x time. At constant power with no losses, 200 W x 4 h = 800 Wh.",
  "mastery": {"concept_1": 0}
}
```

4. Correct learner answer: same fields with `kind="advancement"`, `correct=true`, the submitted index and latest document-scoped mastery. For this fixture the initial correct index is 1. Request harder application or story progress, keeping the concept identity. `mastery` is a last-result flag, not a psychometric score.

### Timeouts, cache and logs

`GENERATION_TIMEOUT_SECONDS` applies to each external text step (not the whole request). Use async SDK clients and propagate cancellation. Never log source text, prompts, keys or provider exception bodies. The backend logs step names, document/chapter IDs, output states and sanitized exception types.

`services/adapters.py` caches the unvalidated JSON-compatible **module result** before normalization/backend schema parsing in private `AGENT_CACHE_DIR`; cache keys include provider, model, step, full inputs and namespace. Task 2's current `llm.py` additionally saves raw paid SDK responses **before parsing**, and keeps its own provider cache in `agents/.raw/` (gitignored). Raw responses must remain outside `/media`; keys come from server environment. `AGENT_RAW_DIR` can override that provider storage (prefer an absolute path). Disable the backend result cache with `AGENT_CACHE_ENABLED=false`, or invalidate it by changing `AGENT_CACHE_NAMESPACE`; this does not disable Task 2's separate provider cache. An unchanged corrected draft can reuse its prior failed validation, which correctly prevents publication. No paid API is called by Task 1 tests.

Task 2 may retry malformed structured output once internally, within the backend's per-step timeout. This is separate from the backend's **one academic correction** rule. Task 2's README suggests demo fallback on `AgentError`; the HTTP adapter deliberately follows the v1 requirement instead: return a sanitized live error, never substitute unrelated demo content. Its `personalize()` helper and `public_chapter()` are not used: Task 1 grades in SQLite, passes explicit feedback to story generation, validates every continuation, and constructs the full UUID-based public Chapter itself.

## Task 3: visual generation

Export `async render_panels(draft, chapter_id)` from `app.visuals.generator`. `chapter_id` is a UUID string. Input includes the private draft plus concepts, genre and difficulty. Only academically validated live text reaches this call.

Return `{"images":{"p1":"/media/<chapter_uuid>/p1.webp","p2":null},"visual_mode":"live"|"cached"|"placeholder"}`. Save under the dedicated configured `MEDIA_DIR/<chapter_uuid>/`. URLs must match actual local image files (`.webp`, `.png`, `.jpg`, `.jpeg`); missing/out-of-directory references become null and downgrade provenance. Save raw provider responses **outside** this directory.

The existing `feature/visual-engine` implementation was inspected. It accepts optional `media_root`; the adapter detects and passes this argument, so `MEDIA_DIR` is authoritative even though Task 3 also defines `VISUAL_MEDIA_ROOT`. If replacing it with the minimal two-argument interface, read the same configured `MEDIA_DIR` in your module. Existing extra `panel_modes` and `errors` fields are internal. `mixed` is mapped conservatively: any placeholder → `placeholder`; otherwise any live → `live`; all cached → `cached`.

Task 3's food-chain example and pre-rendered assets remain independent. They do not match the energy demo, so Task 1 does not reuse them for that story. Demo mode never invokes the renderer, including when an API key is present. Live mode catches missing visual dependencies/errors/timeouts and retains validated text with placeholders. Task 3 is now present from the upstream team integration; the merged `backend/requirements.txt` includes its dependencies. Its files were not rewritten by Task 1.

## Task 4: frontend

1. Run the backend using the repository README. No API key needed for default demo. Start Next.js on `http://localhost:3000`.
2. Upload `backend/tests/fixtures/renewable_energy.txt` via `FormData`, key `file`. Let the browser set the multipart boundary.
3. POST returned `document_id`, `genre="fantasy"`, `difficulty="beginner"` to `/api/generate`; render the entire Chapter. A ready-to-use public JSON example is in `backend/app/services/fixtures/chapter.public.json`.
4. POST `chapter_id`, its `quiz.id`, and numeric `selected_index` to `/api/answer`. Render `correct`, `feedback`, latest-result `mastery`, and replace/append the complete `next_chapter`.
5. Always use the returned next chapter's ID/quiz/options for the next answer; `q1` is chapter-local and can have a different answer in continuations.
6. Display demo/validation/visual provenance honestly. If `truncated`, tell the user only the first five pages were used. Treat null images as text panels. Resolve `/media/...` using backend origin. Catch string `detail` errors; on saved-answer continuation failures offer retry without implying the answer disappeared.

No poll endpoint, login, task queue, or SSE is provided. Requests can take multiple model calls in live mode; allow sufficient client wait time (up to five text-step timeouts plus the visual timeout for an initial corrected chapter).

## Implemented versus remaining

Real functionality: multipart parsing, PDF/TXT validation, SQLite persistence, server grading, per-document latest-answer history, CORS, safe static media, explicit public/private DTOs, orchestration, one correction limit, timeouts, cached agent results and integration adapters.

Demo: original lesson and four-panel initial/remedial/advanced fixtures, null images, `generation_mode=demo`, `validation.status=not_run`. Demo verifies fixture identity, not real academic correctness through an agent.

Task 2, Task 3 and Task 4 are now present from the team's upstream integration (synced through `a2702fd` for Gemini integration). Live text/images still require provider environment configuration (or a matching cache). Task 3's original renderer at `924feab` was also tested from an isolated temporary snapshot: four energy-placeholder WebP images were served successfully, and its own food-chain fixture returned four cached images. Frontend files remain outside this task. The no-key demo is runnable; there is no claim of end-to-end paid-provider validation.

## Verification performed

- Latest combined command (Gemini integration, December 5, 2026): `python -m pytest backend/tests backend/app/agents/test_agents.py backend/app/visuals/test_visuals.py -q` — **96 passed in 22.14s**, without warnings, including newly merged knowledge, progress and cast tests.
- Eight Gemini tests cover real Task 2 agents with fake Google completions, cached generation, remedial continuation, private-field filtering, original raw response files, missing configuration, sanitized quota/access errors, provider/model cache isolation, and no paid renderer/cast/embedding calls even when unrelated OpenAI credentials exist. No real Gemini request was made; account quota and live output quality remain unverified.
- Offline backend tests cover the full demo, both answer branches, restart persistence, actual generated PDF page numbers/truncation, bad input, private DTO filtering, bounded validation, answer durability, timeouts, cache replay, media isolation and Task 3 status adaptation.
- Actual Task 2 functions are exercised through the HTTP pipeline with fake provider responses, including validation correction and remediation; raw response files are verified. Its own existing offline tests are also run.
- Real Uvicorn on localhost:8000 was tested with the README PowerShell commands: upload, generate, wrong-answer remediation and correct-answer advancement all succeeded.
- No paid API calls were made. Before the integrated OpenAI dependency installed httpx2, Starlette emitted a non-failing warning for its older httpx TestClient transport.

Database schema uses `documents`, `chapters`, `attempts`, with JSON for pages/concepts/private drafts. Attempts commit before continuation awaits. The backend holds no SQLite session/transaction while awaiting agents or images. Schema is created on startup; this new MVP has no migration framework. Runtime DB, caches and media are ignored by Git and survive restart.
