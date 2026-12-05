# ZoomerSpan HTTP API v1

Backend: `http://localhost:8000`. Interactive OpenAPI: `/docs`. Frontend development origin: `http://localhost:3000`.
JSON is used except for upload. No authentication: this MVP has one local demonstration learner. Run on localhost.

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

- Maximum **5 MiB (5,242,880 bytes)** per file. Only `.pdf` and `.txt` are accepted, case-insensitively.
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

`TEXT_PROVIDER=gemini` uses the same live Chapter contract. Text extraction/story/validation go to Gemini; panels have null images and `visual_mode=placeholder`. Cast portraits and knowledge graph/search use offline implementations. No frontend key or request-schema change is required. See the README for Free Tier account/model setup; provider selection does not grant free quota.

Every HTTP error has a string detail: `{"detail":"A clear error message."}`. Validation errors do not return FastAPI's default array. Errors do not echo keys, stack traces, full source documents or provider exception bodies.

| Status | Cases |
| --- | --- |
| 400 | Malformed multipart/HTTP request |
| 404 | Document/chapter missing, quiz not in chapter, media missing |
| 413 | File exceeds 5 MiB |
| 415 | Unsupported file extension/type |
| 422 | Invalid/empty/textless PDF or TXT, bad UUID/request fields/index, unsupported demo lesson/style |
| 429 | Gemini project/model quota or rate limit reached |
| 500 | Unexpected internal/storage failure (sanitized) |
| 502 | Agent failure/invalid output, source mismatch, changed characters, persistent academic validation failure |
| 503 | Required live text module unavailable/not async, missing Gemini key/model, Gemini access/verification/billing configuration failure |
| 504 | External text generation step timed out |

## Compatibility notes

This is the first backend public API on `feature/backend-core`; it preserves the team's requested v1 structure. Task 3's existing `mixed` image status is normalized in the service adapter, without expanding the public enum. Its food-chain demo JSON has a non-UUID ID and different source-page conventions, and is a visual input fixture, **not** a public API Chapter or the energy lesson. No teammate files are rewritten.

Current Task 2 exports the expected concept list and `status`/`notes`, with extra private diagnostics. The adapter also accepts its earlier `{learning_objectives, concepts}` and `{passed, issues, uncovered_concept_ids, answer_correct, correction_instructions}` envelopes and normalizes them to v1. These differences do not change the HTTP response. Its current live extractor accepts at most 60,000 processed text characters; use short chapters. The backend does not use Task 2's demo fallback or its partial public-chapter helper.
