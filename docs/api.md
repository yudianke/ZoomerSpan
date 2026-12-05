# API reference

Every endpoint of the backend on `main`, checked against the generated `/openapi.json` (FastAPI app version `1.0.0`) and by calling the endpoints on a local demo-mode server. The generated, always-current field reference is `http://localhost:8000/docs`. This page adds what OpenAPI does not say: behavior, rules, examples and what is still missing.

- Base URL: `http://localhost:8000`. JSON everywhere except uploads (multipart) and job events (SSE).
- Accounts are optional (`AUTH_ENABLED=true`, default off). Without them, learners are anonymous and told apart by the `X-Learner-Id` header. With them, the session cookie identifies the learner and anonymous data is merged at login.
- IDs: documents and chapters are UUIDs. Section, panel, quiz, concept and character IDs are short strings (letters, digits, `_`, `-`).
- Demo mode (`APP_MODE=demo`, the default) needs no keys. Generation builds templated placeholder chapters from the uploaded text, with `genre=fantasy`, `difficulty=beginner`; the bundled `backend/tests/fixtures/renewable_energy.txt` has a hand-written story.

## Conventions

### Headers

| Header | Used by | Meaning |
|---|---|---|
| `X-Learner-Id` | Progress, review, auth, document upload | 6 to 80 characters of letters, digits, `_`, `-`. Missing means `anonymous`. Anything else is 422. Ignored when a valid session cookie is present |
| `X-Timezone` | Progress and review endpoints | IANA zone, for the streak day boundary |
| `X-Search-Mode` (response) | `GET /api/search` | `hybrid` when embeddings are configured, else `keyword` |

CORS allows `GET`, `POST`, `PUT` and the request headers `Content-Type`, `X-Learner-Id` and `X-Timezone` from `CORS_ORIGINS` (default `http://localhost:3000`). Cookies are sent only when accounts are on.

### Errors

Every error is `{"detail": "<message>"}` with a string. Validation errors never echo the request.

| Status | Meaning |
|---|---|
| 400 | Malformed multipart or HTTP request |
| 404 | Document, section, chapter, concept, job, figure or media not found |
| 401 | Incorrect email or password |
| 409 | Job cannot be retried in its current state, or the account email already exists |
| 429 | Too many login attempts (`Retry-After` header) |
| 413 | Upload exceeds the size limit (`MAX_UPLOAD_MB`, default 50) |
| 415 | Unsupported file type (only `.pdf` and `.txt`) |
| 422 | Invalid input, or demo mode asked for something it does not have |
| 500 | Unexpected failure (sanitized) |
| 502 / 503 / 504 | Agent output invalid or failed validation / live module unavailable / external step timed out |

### Status of endpoints

Shipped means on `main`. In progress and Planned name the owner.

## Health

### `GET /api/health`

`200 {"status":"ok"}`

## Documents and library (`zs-pdf-extract`, Shipped)

### `POST /api/documents` (multipart field `file`)

Uploads a PDF or TXT, extracts it and returns the full document. Limits: 50 MB, 600 pages, 600 figures (see `backend/.env.example`). Scanned or garbled pages are read with OCR when `OCR_PROVIDER` is set.

```json
{
  "id": "4f131b5e-12fb-4f78-afba-fb616d71615d",
  "document_id": "4f131b5e-12fb-4f78-afba-fb616d71615d",
  "title": "Chapter 1 Energy",
  "page_count": 4, "processed_page_count": 4, "truncated": false,
  "status": "ready", "warnings": [], "outline_source": "outline",
  "created_at": "2026-12-05T19:52:32.378853",
  "sections": [{
    "id": "s1", "title": "Chapter 1 Energy", "level": 1,
    "page_start": 1, "page_end": 4, "word_count": 462,
    "figure_ids": ["4f131b5e-...-fig_p1_1"],
    "part": 1, "parts": 1, "order": 0, "outline_level": 1, "parent_id": null, "module_id": "s1",
    "kind": "lesson", "generation": "none", "chapter_id": null, "job_id": null
  }],
  "figures": [{
    "id": "4f131b5e-...-fig_p1_1", "page": 1, "type": "figure", "kind": "raster",
    "label": "Figure 1.1", "caption": "Figure 1.1: Energy flow through a solar panel.",
    "bbox": [0.2521, 0.2732, 0.6555, 0.4632], "width": 240, "height": 160,
    "url": "/api/figures/4f131b5e-...-fig_p1_1"
  }]
}
```

- `sections`: `level` is normalised to 1 (Module) or 2 (Lesson); `outline_level` keeps the original PDF level. `parent_id`, `module_id`, `kind`. `generation` is `none | generating | ready | error`; `chapter_id` is set when `ready` and `job_id` is the newest `generate_section` job, so a reload can resume progress. Long sections are split into `part` / `parts` (`MAX_SECTION_WORDS`).
- `bbox` values are fractions (0 to 1) of the page, origin top-left.
- `outline_source` says where the structure came from (for example the PDF outline).

### `GET /api/documents`

```json
[{"id":"4f131b5e-...","title":"Chapter 1 Energy","page_count":4,"created_at":"2026-12-05T19:52:32.378853","section_count":1,"cover_url":"/api/documents/4f131b5e-.../cover","cover_color":"#faa61a"}]
```

`cover_url` and `cover_color` (also on `GET /api/documents/{id}` and the upload response) describe the PDF's own cover. `cover_url` is null when the document has none (TXT, or no cover-like page or picture): keep the generated cover. `cover_color` is the main colour `#rrggbb` for a placeholder or card background; it is null until the cover has been rendered once (documents stored before covers existed render lazily on the first `/cover` request).

### `GET /api/documents/{document_id}`

The same object as the upload response. 404 `Document not found.`

### `GET /api/documents/{document_id}/pages/{number}`

```json
{
  "page": 1, "width": 595.0, "height": 842.0,
  "image_url": "/api/documents/4f131b5e-.../pages/1/image",
  "blocks": [
    {"type": "heading", "text": "1.1 Power and energy", "bbox": [0.121, 0.1366, 0.3802, 0.1612], "level": 2, "figure_id": null},
    {"type": "paragraph", "text": "Energy is the capacity to do work ...", "bbox": [0.121, 0.1781, 0.8733, 0.254], "level": null, "figure_id": null}
  ],
  "figures": [],
  "references": [{"text": "Figure 1.1", "label": "Figure 1.1", "target_figure_id": "4f131b5e-...-fig_p1_1", "context": "As shown in Figure 1.1, sunlight becomes current."}]
}
```

`blocks[].type` is `heading | paragraph | caption`. `image_url` is null when the document has no page images (TXT). Page numbers are real PDF page numbers, starting at 1.

### `GET /api/documents/{document_id}/pages/{number}/image?scale=1.5`

PNG of the page. `scale` from 0.5 to 3.0. Cached privately for a day.

### `GET /api/documents/{document_id}/cover`

WebP thumbnail (about 480 px wide, portrait) of the cover. Cached privately for a day and on disk by file hash. Generated on the first request for older documents. 404 `This document has no cover.` when none was found; 504 when rendering exceeds `COVER_TIMEOUT_SECONDS` (20). Looked up by document id only.

Selection: page 1 if it looks like a cover (large picture, large title, little text; blank, copyright and contents pages do not qualify); else the best of pages 2 to 3; else the largest embedded picture on page 1; else none. Backfill all stored documents at once: `python -m app.backfill_covers` from `backend/` (`--force` re-selects).

### `GET /api/figures/{figure_id}`

Image of a figure or table. IDs are `<document uuid>-<local id>`. Caption-only entries have `url: null` and 404 here.

### `POST /api/upload` (legacy, multipart `file`)

Kept for the first frontend. Returns `{"document_id","title","page_count","truncated"}`. Prefer `POST /api/documents`.

### `GET /api/documents/{document_id}/locate?quote=&page=&section_id=`

Finds a quoted sentence on the page and returns its bounding boxes, for the citation highlight.

```json
{"page": 1, "method": "exact", "width": 595.0, "height": 842.0,
 "bboxes": [[0.6317, 0.1781, 0.8433, 0.1961], [0.121, 0.1974, 0.2905, 0.2154]],
 "bboxes_pt": [[375.85, 150.0, 501.79, 165.11], [72.0, 166.25, 172.87, 181.36]]}
```

`bboxes` are page fractions (origin top-left), `bboxes_pt` PDF points. `method` says how the quote matched (for example `exact`). Without `page` the whole document is searched.

## Chapters (comics)

### Public chapter object

```json
{
  "chapter_id": "557b0b7f-8823-4ec6-95b3-9c05c1ceb7eb",
  "document_id": "3141570a-e2ff-4876-8aad-448662235072",
  "title": "The Last Light",
  "concepts": [{
    "id": "concept_1", "name": "Energy and power",
    "explanation": "For constant power and no losses, energy equals power multiplied by time: E = P x t.",
    "source_page": 1,
    "source_excerpt": "For constant power and no losses, energy equals power multiplied by time: E = P x t.",
    "figure_ids": []
  }],
  "characters": [{"id": "nova", "name": "Nova", "description": "Short dark hair, green jacket, silver compass."}],
  "panels": [{
    "id": "p1",
    "scene": "Nova and Pip reach an unlit lantern bridge at sunset.",
    "dialogue": [{"speaker": "Nova", "text": "We need energy to light the bridge. Our solar crystal can help!"}],
    "image_url": null,
    "alt_text": "Nova and Pip reach an unlit lantern bridge at sunset.",
    "concept_ids": ["concept_1"],
    "source": {"page": 1, "section_id": "s1", "quote": "Power is measured in watts (W).", "paragraph_id": "", "verified": true},
    "sources": [],
    "emphasis": ["watts"],
    "role": "teach"
  }],
  "quiz": {"id": "q1", "concept_id": "concept_1", "question": "...", "options": ["50 Wh", "800 Wh", "200 Wh"]},
  "segments": [{"id": "seg1", "title": "", "concept_ids": ["concept_1"], "panel_ids": ["p1", "p2"]}],
  "story_summary": null,
  "validation": {"status": "not_run", "notes": ["Demo fixture; live academic validation was not run."]},
  "generation_mode": "demo",
  "visual_mode": "placeholder",
  "section_id": "s1", "source_pages": [1], "figures": []
}
```

The `source`, `emphasis`, `role` and `segments` values above illustrate what the live story agent returns; the demo fixture leaves them empty. All of these fields are optional so older chapters keep working.

| Field | Values and rules |
|---|---|
| `panels[].image_url` | Relative `/media/{chapter_id}/{file}` or `null`. Resolve it against the **backend origin**, not the Next.js origin. Always render `dialogue` and `alt_text` |
| `panels[].source` / `sources` | Verbatim textbook quote with real PDF `page`. `verified` is false when the quote could not be matched |
| `panels[].role` | `pretraining`, `teach`, `summary` or null |
| `validation.status` | `passed`, `failed`, `not_run`. Demo is always `not_run` |
| `generation_mode` | `live` (including replayed cache) or `demo` |
| `visual_mode` | `live`, `cached`, `placeholder` |
| Private, never sent | `quiz.correct_index`, `quiz.explanation`, `image_prompt` |

Panel count is 1 to 6; quiz options 2 to 10.

### `POST /api/documents/{document_id}/sections/{section_id}/generate`

Body (optional): `{"genre": "fantasy", "difficulty": "beginner", "regenerate": false, "output_language": "auto", "keep_terms_in_source_language": true}`. The response is a `SectionGenerateResponse`:

```json
{"status": "ready", "job_id": null, "chapter": { "...": "public chapter" }}
{"status": "queued", "job_id": "533ad1c7-010f-4036-abf8-a82cff3e05f1", "chapter": null}
```

A cached chapter returns at once with `status: "ready"`. Otherwise a `generate_section` background job is queued; poll `GET /api/jobs/{job_id}` or stream its events, and read the chapter from `result` when the job succeeds. `regenerate: true` ignores the cache. `?wait=true` generates inline and returns the bare chapter (for scripts and tests). Chapters are cached per (document, section, genre, difficulty, output language).

### `GET /api/documents/{document_id}/sections/{section_id}/generate?genre=&difficulty=&output_language=&keep_terms_in_source_language=`

Returns the cached chapter or 404 `This section has not been generated for these preferences.`

### `POST /api/generate` (legacy)

`{"document_id": "...", "genre": "fantasy", "difficulty": "beginner", "section_id": null}` (plus the two language fields). Always generates. `section_id` defaults to the first section.

### `POST /api/answer` (legacy single-question quiz)

```json
{"chapter_id": "557b0b7f-...", "quiz_id": "q1", "selected_index": 1}
```

`selected_index` must be a JSON integer (booleans, strings and null are rejected). Graded on the server. Wrong answers produce a remediation chapter, right answers an advancement chapter.

```json
{"correct": true, "feedback": "Energy = power x time ...", "mastery": {"concept_1": 1}, "next_chapter": { "...": "public chapter" }}
```

`mastery` is only the latest result per concept (0 or 1). The answer is committed before the follow-up is generated; if generation fails the error starts with `Your answer was saved, but continuation generation failed.`

## Background jobs (`zs-jobs`, Shipped)

Slow generation runs in an in-process worker. Kinds: `generate_section` (queued by the section endpoint) and `generate_chapter` (whole document or one section). Statuses: `queued`, `running`, `retrying`, `interrupted`, `succeeded`, `failed`, `cancelled`. Steps: `extract`, `story`, `validate`, `visuals`, `save`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/jobs/generate` | Body `{"document_id": "<uuid>", "section_id": null, "genre": "fantasy", "difficulty": "beginner", "output_language": "auto", "keep_terms_in_source_language": true}`. Returns `{"job_id", "status", "deduped"}`. An active identical job returns the same id |
| GET | `/api/jobs?status=&kind=&limit=` | `{"jobs": [...]}`, newest first, limit 1 to 200 (default 50) |
| GET | `/api/jobs/{job_id}` | Job view |
| POST | `/api/jobs/{job_id}/cancel` | Idempotent. Returns the job |
| POST | `/api/jobs/{job_id}/retry` | Only `failed`, `cancelled`, `interrupted`; else 409 |
| GET | `/api/jobs/{job_id}/events?after=` | Server-sent events |

```json
{"id": "820481ef-...", "kind": "generate_chapter", "status": "running", "attempts": 1, "max_attempts": 3,
 "progress": {"step": "visuals", "current": 2, "total": 5, "message": "Panel 2/5", "percent": 74},
 "partial": {"panels": {"p1": "/media/<chapter>/p1.webp"}},
 "result": null, "result_ref": null, "error": null, "cancel_requested": false,
 "dedupe_key": "generate_chapter:<document>:fantasy:beginner",
 "created_at": "...", "updated_at": "...", "started_at": "...", "finished_at": null, "next_run_at": null}
```

On success `result` is the public chapter and `result_ref` is `{"type": "chapter", "id": "<chapter_id>"}`.

```
id: 3
event: progress
data: {"job_id": "820481ef-...", "step": "extract", "message": "Using the bundled demo lesson", "percent": 0, "at": "2026-12-05T19:48:33.428Z"}

event: end
data: {"job_id": "820481ef-...", "status": "succeeded"}
```

Events replay from `after` (or `Last-Event-ID`), heartbeat every 15 s, and finish with `event: end`; close the `EventSource` on it.

## Cast (`zs-cast`, Shipped)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/documents/{document_id}/cast` | Returns the cast. Creates a default cast of 2 to 4 characters on first use |
| PUT | `/api/documents/{document_id}/cast` | Replaces `style`, `genre` and/or `characters`; omitted fields are kept. Editing a character's look marks its portrait `ref_stale`. Unknown style or genre is 422 |
| POST | `/api/documents/{document_id}/cast/regenerate` | Body `{"character_id": "..."}` redraws one portrait; empty body draws every missing or stale one |

```json
{"document_id": "3141570a-...", "style": "manhwa", "genre": "adventure",
 "characters": [{"id": "rin", "name": "Rin", "appearance": "Girl, short messy black hair ...", "palette": "red, brown, cream",
                 "personality": "Bold, curious, leaps before looking.", "catchphrase": "Let's go find out!",
                 "ref_url": null, "ref_mode": null, "ref_stale": false}],
 "live_refs": false, "enabled": true,
 "styles": [{"id": "manga", "label": "..."}], "genres": [{"id": "adventure", "label": "..."}]}
```

`style` is `manga`, `manhwa` or `comic`; `genre` is `adventure`, `mystery`, `school`, `scifi` or `fantasy`.

## Progress and gamification (`zs-progress`, Shipped)

Rules are in the [product guide](product.md#4-gamification-rules). All of these identify the learner with `X-Learner-Id` and use `X-Timezone`, except where noted.

### `GET /api/documents/{document_id}/progress`

```json
{
  "mode": "free", "mode_chosen": false,
  "xp": 0, "level": 1, "xp_into_level": 0, "xp_for_next": 100,
  "streak_days": 0,
  "streak": {"streak_days": 0, "status": "new", "freezes": 1},
  "daily_goal": {"target": 1, "done": 0},
  "modules": [{"id": "m1", "title": "Renewable Energy", "total": 1, "completed": 0}],
  "sections": {"s1": {"status": "available", "read_pct": 0, "quiz_passed": false, "best_score": null,
                      "attempts": 0, "practice_attempts": 0, "unlock_hint": null}},
  "badges": [], "overall": {"completed": 0, "total": 1, "percent": 0},
  "current_section_id": "s1", "concepts": [], "deadline": null,
  "config": {"sequential": true, "read_threshold": 90, "pass_score": 60}
}
```

Section `status` is `locked | available | in_progress | completed`. `unlock_hint` is a human sentence when locked. `current_section_id` powers "Continue learning". `streak.status` is `new | active | at_risk | freeze_ready | restart`.

### `PUT /api/documents/{document_id}/progress/mode`

`{"mode": "free" | "mandatory"}` returns the updated progress view. `mandatory` is the Challenge mode.

### `GET` and `PUT /api/documents/{document_id}/progress/config`

Body fields, all optional: `sequential`, `module_prereqs` (`{module_id: [module_id]}`), `read_threshold` (0 to 100), `pass_score` (0 to 100, default 70), `deadline` (`YYYY-MM-DD`, reminder only), `deadline_reminders`, `daily_goal_sections` (1 to 50). Unknown fields are rejected. Not scoped to a learner.

### `POST /api/documents/{document_id}/sections/{section_id}/progress`

```json
{"read_pct": 100, "quiz_score": 100, "quiz_passed": true, "quiz_kind": "final",
 "has_quiz": true, "attempts": 1, "time_spent_sec": 240,
 "concepts": [{"id": "concept_1", "correct": true}]}
```

All fields optional. `quiz_kind` is `final` (scored) or `practice` (recorded, never scored, 0 XP). `concepts` entries are strings or `{id|concept, correct}`. Response:

```json
{"section": {"id": "s1", "status": "completed", "read_pct": 100.0, "quiz_passed": true, "best_score": 100.0,
             "attempts": 1, "practice_attempts": 0, "unlock_hint": null, "completed": true},
 "unlocked": [],
 "xp_gained": 75,
 "xp_breakdown": [{"kind": "quiz_passed", "xp": 20}, {"kind": "first_perfect", "xp": 15}, {"kind": "read", "xp": 10}, {"kind": "module", "xp": 30}],
 "level_up": false, "level": 1, "xp": 75,
 "badges": [{"id": "first_lesson", "title": "First Steps", "description": "Finish your first lesson.", "icon": "seedling", "awarded_at": "..."}],
 "streak_days": 1, "freeze_used": 0,
 "module_result": {"module_id": "m1", "title": "Renewable Energy", "score": 100, "stars": 3, "time_spent_sec": 0,
                   "concepts": [{"concept": "concept_1", "level": "familiar"}], "concepts_proficient": 0, "concepts_total": 1,
                   "xp_gained": 75, "lessons": 1, "completed_at": "..."}}
```

`unlocked` lists section IDs that this call opened (Challenge mode). `badges` lists only badges earned by this call. `module_result` is non-null only when this call cleared a Module. `xp_breakdown[].kind` is one of `read`, `quiz_passed`, `combo`, `first_perfect`, `module`.

### `GET /api/documents/{document_id}/modules/{module_id}/result`

The stored `module_result` for a cleared Module (same shape as above). The `X-Learner-Id` header is required to find the learner's result.

### `GET /api/me/stats`

```json
{"learner_id": "learner-demo-01", "xp": 75, "level": 1, "xp_into_level": 75, "xp_for_next": 100,
 "streak_days": 1, "streak": {"streak_days": 1, "status": "active", "freezes": 1}, "longest_streak": 1,
 "badges": [{"id": "first_lesson", "title": "First Steps", "description": "...", "icon": "seedling", "awarded_at": "..."}],
 "badge_catalog": [{"id": "five_lessons", "title": "On a Roll", "description": "Finish 5 lessons.", "icon": "rocket", "earned": false}],
 "totals": {"sections_completed": 1, "modules_completed": 1, "quizzes_passed": 1, "perfect_quizzes": 1, "documents": 1}}
```

`badge_catalog` lists every badge with `earned`, so the badge wall can show locked ones.

## Section quiz (`zs-quiz`, Shipped)

Questions are built from the chapter's concepts and bound to a source page. Types: `single`, `truefalse`, `ordering`, `matching`, `short`. Difficulty adapts (up after 2 correct in a row; a same-concept variant follows a miss). `user_id` is a free-form string (default `demo`); `practice: true` answers are never scored.

### `POST /api/quiz/next`

`{"chapter_id": "<uuid>", "session_id": null, "user_id": "learner-demo-01", "max_questions": 5, "pass_threshold": null, "retry": false, "review_chapter_ids": []}`

```json
{"done": false,
 "item": {"id": "concept_1-short1", "type": "short", "prompt": "In your own words, what is \"Energy\"?",
          "options": [], "items": [], "left": [], "right": [], "concept_id": "concept_1", "concept_name": "Energy",
          "difficulty": 1, "source_page": 1, "section_id": null, "variant_of": null, "points": 100},
 "progress": {"answered": 0, "correct": 0, "total": 5, "level": 1, "streak": 0, "combo": 0, "score": 0.0, "points": 0},
 "summary": null, "session_id": "s1c79f6d46676"}
```

When `done` is true, `item` is null and `summary` holds `{score, passed, pass_threshold, attempts, points, best_combo, concepts, weak_concepts}`. The pass mark defaults to `QUIZ_PASS_THRESHOLD` (0.7). `retry: true` serves fresh questions (reshuffled options, new numbers, rephrased answers). `review_chapter_ids` mixes up to 2 earlier questions into the session.

### `POST /api/quiz/grade`

`{"chapter_id": "...", "question_id": "...", "session_id": "...", "user_id": "...", "selected_index": 1, "selected_bool": null, "order": null, "pairs": null, "text": null, "practice": false}`: fill the field that matches the question type. A missing answer is 422.

```json
{"correct": true, "score": 1.0, "grader": "exact", "feedback": "...", "explanation": "...", "correct_answer": "800 Wh",
 "concept_id": "concept_1", "concept_name": "Energy", "source": {"page": 1, "section_id": null, "excerpt": "...", "panel_id": null},
 "progress": {"answered": 1, "correct": 1, "total": 5, "level": 1, "streak": 1, "combo": 1, "score": 1.0, "points": 100},
 "points_earned": 100, "session_id": "s1c79f6d46676"}
```

`grader` is `exact`, `keyword` or `llm` (short answers). `points_earned` is `100 x difficulty + 25 x min(combo, 4)` for a first correct answer.

### `POST /api/quiz/inline`

`{"chapter_id": "...", "concept_id": null, "limit": 2}` returns `{"items": [QuizItem]}`: easy single-choice or true/false checks for between panels. Grade them with `practice: true`.

## Spaced review (`zs-review`, Shipped)

FSRS-6 scheduling, 90% desired retention. Cards are made from concept definitions, attempted quiz questions and key comic panels. Header: `X-Learner-Id` or the session cookie, plus `X-Timezone`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/review/queue?document_id=&limit=` | Today's cards: `{"document_id", "due_count", "new_count", "tomorrow_count", "cards": [...]}`. Each card has `id`, `kind` (`concept`, `quiz`, `panel`), `front`, `back` (text, optional options, image, explanation, source) |
| POST | `/api/review/{card_id}/answer` | `{"grade": 1..4}` or `"again" | "hard" | "good" | "easy"`. Reschedules the card and updates mastery, XP and the study streak |
| GET | `/api/review/stats?document_id=` | `{"due_count", "due_later_today", "tomorrow_count", "forecast_7d": [..7], "total_cards", "by_kind", "new_cards", "mature_cards", "reviewed_today", "retention_7d", "reviews_7d", "xp", "level", "streak", "algorithm": "FSRS-6", "desired_retention": 0.9}` |

## Accounts (Shipped, optional)

Off by default. With `AUTH_ENABLED=true`: email and password (Argon2), an httpOnly `SameSite=Lax` session cookie (`AUTH_SESSION_DAYS`, `AUTH_COOKIE_SECURE`), a login rate limit (`AUTH_LOGIN_MAX_ATTEMPTS` per `AUTH_RATE_WINDOW_SECONDS`). Anonymous `X-Learner-Id` data is merged into the account at login.

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/api/auth/register` | `{"email", "password"}` | 201 and the session cookie. 404 `Accounts are disabled on this server.` when off. 409 when the email exists, 422 for a bad email or password length, 429 when rate limited |
| POST | `/api/auth/login` | `{"email", "password"}` | Session cookie |
| POST | `/api/auth/logout` | none | Clears the cookie |
| GET | `/api/auth/me` | none | `{"auth_enabled": false, "user": null, "learner_id": "learner-demo-01"}` |

## Knowledge (`zs-knowledge`, Shipped)

Indexing is lazy: the first search, concept or graph request for a document indexes it. A content hash skips unchanged documents.

### `GET /api/search?q=&document_id=&type=chunk|concept&k=10`

`q` is 1 to 300 characters; `k` 1 to 50. Hybrid BM25 + embedding fusion (RRF); keyword-only without embeddings (see `X-Search-Mode`).

```json
[{"type": "chunk", "id": "k_44d3b0f0d307fd", "document_id": "3141570a-...", "page": 1, "section_id": "p1-s2",
  "score": 0.016393, "title": "Page 1",
  "text": "Power describes how quickly energy is transferred. ...",
  "snippet": "Power describes how quickly energy ...",
  "snippet_html": "<mark>Power</mark> describes how quickly <mark>energy</mark> ...",
  "highlights": [[0, 5], [28, 34]], "in_keyword": true, "in_vector": false,
  "concepts": [{"id": "c_bb84eedd04b7", "name": "Power"}]}]
```

`snippet_html` is HTML-escaped text with `<mark>` tags only. For `type=concept`, results have `name` and `definition`.

### `GET /api/concepts?document_id=&section_id=`

Concept list: `id, document_id, name, aliases, definition, page, section_id, mention_count, relation_count`. `section_id` filters to concepts defined or mentioned in that lesson.

### `GET /api/concepts/{concept_id}`

Wiki page: `definition`, `aliases`, `appearances`, `occurrences` (with snippets), and `relations`:

```json
{"id": "r_98247fcd3919", "type": "related_to", "view": "related_to", "direction": "out",
 "target_id": "c_ef0fd5374e1a", "target_name": "Energy", "evidence": "Power describes how quickly energy is transferred.",
 "page": 1, "section_id": "p1-s2"}
```

`type` is `prerequisite_of | part_of | example_of | contrasts_with | related_to`, stored `source -> target`. `direction` is `out` when this concept is the source. The prerequisites of X are the relations with `type=prerequisite_of` and `direction=in`.

### `GET /api/documents/{document_id}/graph`

`{"document_id", "nodes": [{"id","name","page","section_id","definition","degree","mention_count","weight"}], "edges": [...]}`. Edges are canonical `source -> target`.

### `POST /api/knowledge/index/{document_id}?force=false`

Hook for the extraction step. Returns `{"document_id", "status": "unchanged" | ..., "chunks": 2}`.

## Media

`GET /media/{chapter_id}/{filename}` serves generated panel images (the only static mount). Cast portraits are under `/media/cast/{document_id}/`.

## Planned and in-progress endpoints

| Endpoint | Purpose | Owner | Status |
|---|---|---|---|
| `GET/PUT /api/settings/providers`, `POST /api/settings/providers/test` | Provider selection, key status, connection test (names provisional) | `zs-llmgw`, `zs-local` | Planned. Providers are env-only today |
| `GET /api/leaderboard` | Optional ranking | none | Planned |
| `GET /api/documents` with cover and progress fields | Bookshelf data in one call | `zs-pdf-extract`, `zs-progress` | Missing |
| Lesson `goals` and `minutes` on sections | Syllabus metadata for the series page | `zs-story`, `zs-pdf-extract` | Missing |
| Narration audio files | Self-hosted audio for lessons | none | Planned |
