# ZoomerSpan HTTP API v1

Backend: `http://localhost:8000`. Interactive OpenAPI: `/docs`. Frontend development origin: `http://localhost:3000`.
JSON is used except for upload. Authentication is optional (`AUTH_ENABLED=false` by default): without it this MVP has one local demonstration learner and anonymous `X-Learner-Id` progress. With `AUTH_ENABLED=true`, `POST /api/auth/register|login|logout` and `GET /api/auth/me` (always 200: `{auth_enabled, user, learner_id}`) manage an httpOnly `zs_session` cookie; per-learner routes use the account when a session exists, else `X-Learner-Id`. Run on localhost.

## Endpoints

| Method | Path | Request | Successful response |
| --- | --- | --- | --- |
| GET | `/api/health` | None | `200 {"status":"ok"}` |
| POST | `/api/upload` | Multipart file field **`file`** | Upload metadata below |
| POST | `/api/generate` | `document_id`, `genre`, `difficulty` | Complete public Chapter |
| POST | `/api/answer` | `chapter_id`, `quiz_id`, `selected_index` | Grading result and complete public `next_chapter` |
| GET | `/media/{chapter_id}/{filename}` | None | Image from the dedicated media directory, or 404 |

### Upload

```json
{"document_id":"11111111-1111-4111-8111-111111111111","title":"Renewable Energy","page_count":2,"truncated":false}
```

- Maximum **50 MiB** per file by default (`MAX_UPLOAD_MB`; a 232-page textbook is 32 MB); larger files get `413 {"detail":"File exceeds the 50 MiB limit."}`. Only `.pdf` and `.txt` are accepted, case-insensitively.
- Content is parsed and validated: PDF signature and PyMuPDF parsing; strict UTF-8 TXT decoding (BOM allowed), with binary/control characters rejected. MIME headers are not trusted.
- Damaged, encrypted, empty, unsupported or textless documents are rejected. No OCR.
- PDF `page_count` is the **total original page count**, even when only the first five pages are processed. TXT `page_count` is 1.
- PDF files with more than five pages return `truncated: true`. Tell the learner: **Only the first five pages will be used.** Text beyond page five is never sent to AI.
- Stored pages are `[{"page":1,"text":"..."}, ...]`; actual PDF numbering starts at 1 and includes blank processed pages, so later references are not renumbered. A PDF with no extractable text in its first five pages is rejected even if later pages contain text.
- The title is the first nonempty extracted line, limited to 120 characters. Original upload bytes are not retained; parsed pages persist privately in SQLite.

### Generate

```json
{"document_id":"11111111-1111-4111-8111-111111111111","genre":"fantasy","difficulty":"beginner"}
```

`genre` and `difficulty` default to `fantasy` and `beginner`. Demo accepts only this pair. Live forwards nonempty strings to Task 2; its minimum integration target is this same pair. Unknown request fields are rejected. Generation is synchronous from the HTTP caller's perspective; wait for the final result. There is no queue or SSE.

### Public Chapter

The complete four-panel example is in [`backend/app/services/fixtures/chapter.public.json`](../backend/app/services/fixtures/chapter.public.json). `/docs` is the generated field/type reference from explicit Pydantic response models.

```json
{
  "chapter_id": "22222222-2222-4222-8222-222222222222",
  "document_id": "11111111-1111-4111-8111-111111111111",
  "title": "The Last Light",
  "concepts": [{
    "id": "concept_1", "name": "Energy and power",
    "explanation": "For constant power and no losses, energy equals power multiplied by time: E = P x t.",
    "source_page": 1,
    "source_excerpt": "For constant power and no losses, energy equals power multiplied by time: E = P x t."
  }],
  "characters": [{"id":"nova","name":"Nova","description":"Short dark hair, green jacket, silver compass."}],
  "panels": [{
    "id":"p1", "scene":"Nova approaches a lantern bridge.",
    "dialogue":[{"speaker":"Nova","text":"Let's calculate the energy!"}],
    "image_url":null, "alt_text":"Nova points toward the unlit bridge.",
    "concept_ids":["concept_1"]
  }],
  "quiz": {
    "id":"q1", "concept_id":"concept_1",
    "question":"Assuming constant power and no losses, 200 W for 4 hours produces how much energy?",
    "options":["50 Wh","800 Wh","200 Wh"]
  },
  "validation":{"status":"not_run","notes":["Demo fixture; live academic validation was not run."]},
  "generation_mode":"demo",
  "visual_mode":"placeholder"
}
```

The abbreviated example above illustrates one panel; the bundled demo has four. Chapter panel count is 1–6; quiz options 2–10. Document/chapter IDs are UUIDs. Local IDs such as `p1`, `q1`, `nova`, `concept_1` use letters, numbers, underscores and hyphens (1–96 characters, starting alphanumeric). Panel/quiz IDs are scoped to a chapter. Concept IDs are stable across one document's continuation chain. Original characters and their descriptions persist.

| Field | Allowed values | Meaning |
| --- | --- | --- |
| `validation.status` | `passed`, `failed`, `not_run` | Live validator result, or honest demo status |
| `generation_mode` | `live`, `demo` | Agent-generated text (including replayed private cache), or bundled fixture |
| `visual_mode` | `live`, `cached`, `placeholder` | Image provenance; partial missing art is conservatively `placeholder` |

`image_prompt`, `quiz.correct_index`, and `quiz.explanation` are **private**, absent from every public Chapter including `next_chapter`. The public concept `explanation` is educational content and is intentionally included. Quiz options may of course contain the correct answer, but never a marker identifying it. `/api/answer` may return the quiz explanation as `feedback` after grading.

### Answer and continuation

```json
{"chapter_id":"22222222-2222-4222-8222-222222222222","quiz_id":"q1","selected_index":0}
```

`selected_index` must be a JSON integer, zero-based and in range. Booleans, strings, fractions and `null` are rejected. The quiz must belong to that chapter. The server grades using its private stored answer, ignoring client claims.

Response is `{"correct":false,"feedback":"...","mastery":{"concept_1":0},"next_chapter":<complete Chapter>}`. `next_chapter` is always complete on success, never `{}`. Wrong answers request remediation; correct answers request advancement. Genre, difficulty, characters and stable concept IDs carry forward. Continuations use the same validation rule as initial live chapters.

Mastery is **only the latest answer result for each concept in this document**: 0 = wrong, 1 = correct. It is not a validated learning ability score. Results from different documents do not collide. Retrying an answer can append another attempt and create another continuation, but never accumulates points. There is no request deduplication in v1.

The answer commits **before** continuation generation. If generation fails, the error detail starts with `Your answer was saved, but continuation generation failed.` The learner may retry. The failed response has no partial Chapter. Attempts are ordered by database insertion ID to define the latest submission under concurrency.

### Media URLs

Only `MEDIA_DIR` is mounted; never the project root, upload directory or private cache. A missing image can be `null`. Frontend must resolve relative URLs against the **backend origin**, e.g. `new URL(panel.image_url, 'http://localhost:8000').href`, not the Next.js origin. Render dialogue and alt text even when no image is available. Uploaded documents and private answers are not exposed through this mount.

### Demo versus live

- Default `APP_MODE=demo`: no keys, no external calls, four original energy-story panels with placeholder images. Upload the exact bundled `backend/tests/fixtures/renewable_energy.txt` (whitespace differences are allowed). Other lessons receive 422 on generation, not unrelated content. Validation is `not_run`.
- `APP_MODE=live`: extract concepts → generate → validate → at most one correction and revalidation → render → save. A second validation failure is an error; failed live content is not published. Missing Task 2 modules return 503. Text failures never silently substitute demo content.
- Visual failures alone retain validated text and downgrade to placeholders. Compatible previously validated agent results can be replayed from private cache; their origin remains `live` and validation must still be `passed`. Change `AGENT_CACHE_NAMESPACE` when prompts/models change.

## Errors

Every HTTP error has a string detail: `{"detail":"A clear error message."}`. Validation errors do not return FastAPI's default array. Errors do not echo keys, stack traces, full source documents or provider exception bodies.

| Status | Cases |
| --- | --- |
| 400 | Malformed multipart/HTTP request |
| 404 | Document/chapter missing, quiz not in chapter, media missing |
| 413 | File exceeds the upload limit (`MAX_UPLOAD_MB`, default 50 MiB) |
| 415 | Unsupported file extension/type |
| 422 | Invalid/empty/textless PDF or TXT, bad UUID/request fields/index, unsupported demo lesson/style |
| 500 | Unexpected internal/storage failure (sanitized) |
| 502 | Agent failure/invalid output, source mismatch, changed characters, persistent academic validation failure |
| 503 | Required live text module unavailable or not async |
| 504 | External text generation step timed out |

## Compatibility notes

This is the first backend public API on `feature/backend-core`; it preserves the team's requested v1 structure. Task 3's existing `mixed` image status is normalized in the service adapter, without expanding the public enum. Its food-chain demo JSON has a non-UUID ID and different source-page conventions, and is a visual input fixture, **not** a public API Chapter or the energy lesson. No teammate files are rewritten.

Current Task 2 exports the expected concept list and `status`/`notes`, with extra private diagnostics. The adapter also accepts its earlier `{learning_objectives, concepts}` and `{passed, issues, uncovered_concept_ids, answer_correct, correction_instructions}` envelopes and normalizes them to v1. These differences do not change the HTTP response. Its current live extractor accepts at most 60,000 processed text characters; use short chapters. The backend does not use Task 2's demo fallback or its partial public-chapter helper.

## Section quiz (`/api/quiz/*`)

Stateless-ish: the server keeps the question bank per chapter (`quiz_questions`) and every first answer per `session_id` (`quiz_attempts`). Answers are never sent to the client before grading.

- `POST /api/quiz/next` `{chapter_id, session_id?, user_id="demo", max_questions=5, pass_threshold?, retry=false, review_chapter_ids=[]}` returns `{done, item, progress, summary, session_id}`. `item.type` is `single | truefalse | ordering | matching | short`; every item carries `concept_id`, `concept_name`, `difficulty` (1-3), `source_page`, `section_id`, `variant_of`. Difficulty rises after 2 correct in a row; a miss serves a variant of the same concept next. `summary` (when `done`) has `score` (0-1), `passed` (score >= pass_threshold, default 0.7 or env `QUIZ_PASS_THRESHOLD`), `attempts`, `points`, `best_combo`, per-concept results. `retry=true` prefers questions not seen in earlier sessions; `review_chapter_ids` mixes in up to 2 questions from earlier sections (ids start with `r_`).
- `POST /api/quiz/grade` `{chapter_id, question_id, session_id?, user_id?, practice=false, selected_index | selected_bool | order[] | pairs{} | text}` returns `{correct, score, grader (exact|keyword|llm), feedback, explanation, correct_answer, source{page, section_id, excerpt, panel_id}, progress, points_earned}`. Short answers: LLM rubric in live mode, keyword-group fallback otherwise.
- `POST /api/quiz/inline` `{chapter_id, concept_id?, limit=2}` returns easy single/true-false items for embedded checks; grade them with `practice=true` (not scored).
- `POST /api/answer` is unchanged for old clients; its response additionally has optional `concept_id, explanation, source_page, section_id, source_excerpt, panel_id`, and the request accepts optional `user_id`. Attempts from all paths are logged in `quiz_attempts` via `record_attempt(user_id, concept, correct, question_id)`.

## Spaced review (`backend/app/review/`)

Learner = `X-Learner-Id` header (same as progress); `X-Timezone` sets the "today" boundary. Scheduling is FSRS-6 (`fsrs` package, MIT), daily intervals, target retention 0.9. Cards are created lazily from what the learner has learned: concept definitions (knowledge layer or chapter concepts), a variant of a quiz question from `quiz_attempts` (picked with the quiz service's own selector), and the best comic panel per concept.

- `GET /api/review/queue?document_id=&limit=50` returns `{due_count, new_count, tomorrow_count, cards[]}`; card = `{id, kind: concept|quiz|panel, document_id, concept, is_new, reps, lapses, due, retrievability, front: {text, options?, image_url?}, back: {text, explanation?, source?}}`. Overdue cards first, then at most 15 new cards per day.
- `POST /api/review/{card_id}/answer` `{grade: again|hard|good|easy | 1-4}` returns `{correct, next_due, interval_days, remaining, tomorrow_count, xp_gained, xp, level, level_up, streak_days, badges, concept: {name, level, previous_level}}`. 409 when the card is not due. XP (hard 2, good 4, easy 5, again 0), concept mastery and the study streak are written through the progress service.
- `GET /api/review/stats?document_id=` returns `{due_count, tomorrow_count, forecast_7d[], total_cards, by_kind, reviewed_today, retention_7d, xp, level, streak_days, algorithm}`.
- Quiz identity: the quiz API defaults `user_id` to `demo`; the review service reads `quiz_attempts` for the learner id and falls back to `demo` rows. Clients should send `user_id` = X-Learner-Id to `/api/quiz/*`.

## Document library (`/api/documents`)

Extraction results are available as soon as the upload returns. bbox values are fractions (0..1) of the page, origin top-left, `[x0, y0, x1, y1]`; `width`/`height` are page size in PDF points. Image URLs are relative to the API origin.

| Method | Path | Response |
| --- | --- | --- |
| POST | `/api/documents` | multipart `file` -> Document (below). Limits: `MAX_UPLOAD_MB` (50), `MAX_PDF_PAGES` (600); damaged-but-readable PDFs are accepted with a `warnings` entry |
| GET | `/api/documents` | `[{id, title, page_count, created_at, section_count, cover_url, cover_color, archived_at}]`, newest first, without archived documents; `?archived=1` lists only the archived ones. `cover_url` null = no real cover (keep the generated one); `cover_color` is `#rrggbb` or null until the cover was first rendered |
| DELETE | `/api/documents/{id}` | Remove from the shelf: soft delete that sets `archived_at` and returns the summary. Nothing else is touched (pages, files, chapters, progress and review cards stay), the document stays readable by id, and the call is idempotent |
| POST | `/api/documents/{id}/restore` | Undo the archive (`archived_at` back to null); everything is there again |
| PATCH | `/api/documents/{id}` | body `{title}` (1-200 chars, whitespace collapsed) -> summary. 422 on an empty title |
| GET | `/api/documents/{id}` | Document (also `cover_url`, `cover_color`) |
| GET | `/api/documents/{id}/cover` | WebP cover thumbnail (~480 px wide, cached by file hash, `Cache-Control: private, max-age=86400`), chosen from the first 3 pages or the largest picture on page 1; lazily generated for older documents; 404 when the document has no cover, 504 past `COVER_TIMEOUT_SECONDS`. Backfill: `python -m app.backfill_covers` |
| GET | `/api/documents/{id}/pages/{n}` | `{page, width, height, image_url, text_quality, blocks:[{type: heading|paragraph|caption, text, bbox, level?, figure_id?}], figures:[Figure], references:[{text, label, target_figure_id, context}]}` |
| GET | `/api/documents/{id}/pages/{n}/image?scale=1.5` | PNG of the page (scale 0.5-3, cached) |
| GET | `/api/figures/{figure_id}` | figure image (WebP for photos, PNG for vector figures/tables), rendered lazily and cached |
| GET | `/api/documents/{id}/locate?quote=&page=&section_id=` | `{page, method: exact|normalized|windows|block|fuzzy, width, height, bboxes, bboxes_pt}`; 404 if the quote is not found. Without `page`, searches the section's pages (or the whole document) |
| POST | `/api/documents/{id}/sections/{sid}/generate` | body `{genre?, difficulty?, regenerate?, output_language?, keep_terms_in_source_language?}` (`output_language` defaults to and only supports `"en"`; other values are treated as `en` and logged). Cached -> `{status:"ready", chapter}`; else queues a `generate_section` job -> `{status, job_id}` (poll `/api/jobs/{job_id}`; `result` is the Chapter). `?wait=true` returns the Chapter inline |
| GET | `/api/documents/{id}/sections/{sid}/generate` | latest cached Chapter (optionally filtered by `genre`, `difficulty`, `output_language`), else 404 |

```json
{"id": "…", "document_id": "…", "title": "Grade 5A English Learners", "page_count": 232, "processed_page_count": 232,
 "truncated": false, "status": "ready", "warnings": [], "outline_source": "outline",
 "sections": [{"id": "s4", "title": "Many different plants and animals", "level": 2, "outline_level": 4, "kind": "lesson",
   "parent_id": "s3", "module_id": "s3", "order": 3, "part": 1, "parts": 1, "page_start": 16, "page_end": 28, "word_count": 1998,
   "figure_ids": ["<doc>-fig_p17_1"], "generation": "none", "chapter_id": null, "job_id": null}],
 "figures": [{"id": "<doc>-fig_p17_1", "page": 17, "type": "figure", "kind": "raster", "label": "Figure 1.1",
   "caption": "Figure 1.1: …", "bbox": [0.1, 0.2, 0.6, 0.5], "width": 480, "height": 320, "url": "/api/figures/<doc>-fig_p17_1"}]}
```

Sections: level 1 = Module, level 2 = Lesson (`parent_id` is the enclosing module); long sections are split into `part i/parts`. `generation` is `none|generating|ready|error`. Chapters gained `section_id`, `source_pages`, `figures` (the figures their concepts cite) and per-concept `figure_ids`. `kind: "caption_only"` figures (a captioned table without a drawable region) have `url: null`.
