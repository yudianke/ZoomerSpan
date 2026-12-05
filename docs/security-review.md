# Security review

Scope: `origin/main` at `0306d45` (backend `backend/app/**`, frontend `frontend/src/**`), plus `origin/feature/zs-local` (settings API, not on main yet). Method: read the code, probe the running app with `TestClient`, `pip-audit -r backend/requirements.txt`, `pnpm audit`, a secret-pattern scan of the full git history (matches only a `sk-test` fixture).

Severity: **High** = exploitable by any visitor with real damage (cost, data, outage); **Medium** = exploitable with limits or needs a second flaw; **Low** = hardening. Status: **Fixed** (PR below, test in `backend/tests/test_security.py`), **Open** (owner named), **OK** (checked, no issue).

| # | Severity | Area | Status |
|---|---|---|---|
| SEC-01 | High | No request-body cap | Fixed |
| SEC-02 | High | No rate limit, concurrency cap or queue cap on paid/CPU endpoints | Fixed |
| SEC-10 | High | No authorization: every document, job and config is public | **Open** (zs-auth) |
| SEC-03 | Medium | `genre`/`difficulty` are free text (prompt injection, cache flood) | Fixed |
| SEC-04 | Medium | Page-image render allows a pixel bomb | Fixed |
| SEC-11 | Medium | PDF extraction timeout is cooperative; one hostile page can pin a thread | Open (mitigated) |
| SEC-13 | Medium | Provider base URLs (SSRF) on the settings page | Guarded on zs-local; two hardening items open |
| SEC-07 | Low | CORS: exposed headers, wildcard guard | Fixed |
| SEC-08 | Low | Missing hardening headers | Fixed |
| SEC-09 | Low | LLM base URL logged in full | Fixed |
| SEC-12 | Low | No CSP; cookie sessions will need CSRF handling | Open |
| SEC-14 | Low | Prompt injection residual risk | Accepted |
| SEC-15 | Low | Progress and quiz score are client-attested | Accepted |
| SEC-16 | Low | Unbounded document count / disk growth | Open (mitigated) |
| SEC-05 | OK | Path traversal | Verified |
| SEC-06 | OK | XSS | Verified |
| SEC-17 | OK | Secret leakage | Verified |

## Findings

### SEC-01 High, Fixed: no request-body cap
- Where: `main.py:92` reads at most `MAX_UPLOAD_MB + 1` bytes, but Starlette has already spooled the whole multipart body to disk before the handler runs. Every JSON endpoint (`/api/answer`, `PUT .../progress/config`, `POST .../progress`, `PUT .../cast`) also accepted unbounded bodies; `SectionProgressBody.concepts` allows 50 dicts of any size, stored in SQLite.
- Repro: `curl -X POST -H 'Content-Type: application/json' --data-binary @5gb.json /api/answer` (or a chunked 5 GB upload): the server reads and stores all of it.
- Fix: `backend/app/security.py` `SecurityMiddleware`: `Content-Length` over the cap answers 413 at once; streamed/chunked bodies are counted and cut at the cap. Upload routes get `MAX_UPLOAD_MB` + 1 MiB, everything else `MAX_BODY_KB` (default 1024).
- Tests: `test_sec01_*`.

### SEC-02 High, Fixed: no rate limit, concurrency cap or queue cap
- Where: every generation path (`POST /api/generate`, `/api/answer`, `/api/jobs/generate`, `.../sections/{sid}/generate`, `.../cast/regenerate`, `POST /api/knowledge/index/{id}?force=true`, `GET /api/search` embedding calls) spends paid LLM/image/embedding quota in live mode. `Library.running` only dedupes the identical `(doc, section, genre, difficulty)` key, and genre/difficulty were free text (SEC-03), so a loop over `genre=a1,a2,...` queued unlimited paid jobs; `JobManager` has `max_concurrency=2` but the queue was unbounded. Uploads (CPU-heavy PyMuPDF work in the thread pool) had no cap either.
- Repro: `for i in $(seq 1000); do curl -X POST /api/jobs/generate -d "{\"document_id\":\"$D\",\"genre\":\"g$i\"}"; done` (live mode) or 50 parallel 50 MB uploads.
- Fix: `SecurityMiddleware` rules (per client IP, in memory, 429 + `Retry-After`; `RATE_LIMIT_ENABLED`, `RATE_LIMIT_MULTIPLIER`, `TRUST_PROXY_HEADERS`):
  upload 10/min and 60/day, at most 3 in flight (2 per client); generate-class 20/min and 300/day, 6 in flight (3 per client); quiz next/grade/inline 90/min and 2000/day; reindex 6/min; search 90/min; SSE 10 per client; any other `/api` call 600/min. `JOBS_MAX_QUEUED` (default 20) caps queued+running jobs of every kind (`jobs/store.py` `enqueue`; identical active jobs are still deduped, not refused).
- Limits: counters are per process. Use one worker, or move them to Redis. Behind a reverse proxy set `TRUST_PROXY_HEADERS=true` (proxy must overwrite `X-Forwarded-For`), otherwise all users share the proxy's IP. When zs-auth lands, change `client_key()` to return the account id for signed-in users.
- Tests: `test_sec02_*`.

### SEC-10 High, Open (zs-auth): incomplete authorization
- State after the accounts merge (`backend/app/auth`, `AUTH_ENABLED`, default off): the shelf (`GET /api/documents`) is filtered by owner and progress uses the account's learner id. Still open, all reproducible with a second account or no login: direct access by id (`GET /api/documents/{id}`, pages, page images, figures, `/graph`, `/locate`, `/cast`), `GET /api/search` and `/api/concepts` without `document_id`, `GET /api/jobs` (lists every job with its `result`) and cancel/retry by id, `PUT .../progress/config`, `/api/quiz/*` (`user_id` in the body), and `POST /api/answer`/chapter ids. Descriptions below are the original, pre-merge findings; the fix list still applies.
- Where / repro (all on main, no credentials):
  - `GET /api/documents` (`main.py` `list_documents`) lists every uploaded document with title; `GET /api/documents/{id}`, `/pages/{n}`, `/pages/{n}/image`, `/api/figures/{id}`, `/api/documents/{id}/graph`, `/api/search` (no `document_id` searches everything) return another user's textbook text. `Document.owner_id` / `learner_id` columns exist but are never set or checked.
  - `GET /api/jobs` lists all jobs including `result` (full chapters); `POST /api/jobs/{id}/cancel|retry` work for any job id.
  - `PUT /api/documents/{id}/progress/config` (`progress/router.py:77`) changes `pass_score`, `sequential`, prerequisites for every learner of a document; no owner check.
  - The new quiz API (`app/quiz/router.py`) takes `user_id` from the request body (default `demo`, shared by everyone), so quiz attempts and summaries of any `user_id` can be read and written; the review API uses `X-Learner-Id` like progress.
  - `X-Learner-Id` is a client-chosen bearer secret (6-80 chars). Missing header means the shared `anonymous` learner (`progress/router.py:55`); anyone who learns an id reads and writes that learner's progress, and `/api/me/stats`. Learner rows are created on demand without limit.
  - `POST /api/answer` needs only a `chapter_id` (UUID4, unguessable but listed in `GET /api/documents/{id}` `sections[].chapter_id` and in the jobs list).
- Fix (not done here: it is the zs-auth design and touches every router): derive `owner` from the session, set `Document.owner_id` on upload, filter `list_documents`/`jobs`/`search`/`graph`/`concepts` by owner, check ownership in a single dependency used by all `{document_id}` routes, make progress config owner-only, ignore `X-Learner-Id` for signed-in users, allow a shared read-only `demo` document explicitly. Add cross-account tests (account B gets 404 on account A's document, page, figure, job, chapter and progress).
- Interim mitigation shipped here: the rate limits in SEC-02 slow enumeration; it does not fix the exposure. Do not put real student documents on a public deployment until this is closed.

### SEC-03 Medium, Fixed: `genre` / `difficulty` / `output_language` free text
- Where: `schemas.py:17,26`, `jobs/router.py:23-24`, `main.py` GET generate. Up to 80 arbitrary characters reached the LLM payload (`agents/story.py:77`) and the cache key, so `genre="fantasy. Ignore previous instructions ..."` is a prompt-injection channel from an anonymous user, and every distinct string bypasses the chapter cache and the dedupe key (SEC-02).
- `output_language` (added later, `schemas.py`, `jobs/router.py`) had the same flaw: free text up to 40 chars into the prompt. It is now `auto` or a language tag (`LANG_PATTERN`, e.g. `zh-CN`).
- Fix: genre and difficulty are slugs (`^[A-Za-z][A-Za-z0-9_-]{0,31}$`, `SLUG_PATTERN` in `schemas.py`) on all four entry points. Existing values (`fantasy`, `sci-fi`, `mystery`, `adventure`, `manga`, `manhwa`, `beginner`...) pass. A strict allow-list would be better once the genre list is fixed.
- Tests: `test_sec03_*`.

### SEC-04 Medium, Fixed: page-image pixel bomb
- Where: `services/assets.py:109` `page_image` rendered `page.rect x scale` with scale up to 3.0. A PDF with a 14400 pt MediaBox (valid, tiny file, has a text layer) renders 43200 x 43200 px, about 5.6 GB RGB, from `GET /api/documents/{id}/pages/1/image?scale=3`. The result is also cached on disk per scale.
- Fix: scale is clamped so the pixmap stays under 24 Mpx; pages that would need scale < 0.1 return 422. Figure rendering was already bounded (`zoom` capped to 1600 px on the long side in `pdf_extract.py`).
- Tests: `test_sec04_huge_page_render_is_clamped`.

### SEC-11 Medium, Open (mitigated): extraction timeout is cooperative
- Where: `pdf_extract.py:234` checks `EXTRACT_TIMEOUT_SECONDS` between pages only; `page.get_text`, `get_drawings` and `cluster_drawings` on one hostile page (deeply nested content streams, up to 6000 drawings x clusters in the O(n*m) loop at `:259`) cannot be interrupted and the thread cannot be killed. File size (50 MB), page count (`MAX_PDF_PAGES` 600), encrypted/repaired PDFs and non-PDF bytes are already rejected (`documents.py`).
- Mitigation shipped: at most 3 uploads in flight (SEC-02), so a stuck extraction cannot exhaust the thread pool. Recommended: run extraction in a subprocess (`multiprocessing`, `timeout=EXTRACT_TIMEOUT_SECONDS`, `RLIMIT_AS`) before opening to untrusted users. Owner: zs-pdf-extract.

### SEC-13 Medium, Guarded on `feature/zs-local`: SSRF through provider base URLs
- main: `LLM_BASE_URL`, `EMBEDDING_BASE_URL`, `OPENAI_BASE_URL` are operator environment variables only; no request can set them. OK.
- `feature/zs-local` (`backend/app/providers/`): `/api/settings` (GET/PUT/POST test) is behind `require_admin` (`ADMIN_TOKEN`, or loopback client with no proxy headers and an allowed `Origin`), values are validated as `http(s)://` and secrets are masked on read (`mask_secret`), logs list field names only. Good. Open hardening items for zs-local: (1) when `ADMIN_TOKEN` is set the server can be pointed at `http://169.254.169.254/` or other internal hosts and `POST /api/settings/test` returns the probe result; block link-local/metadata addresses (resolve the host, reject `169.254.0.0/16`, `fe80::/10`) unless an explicit `SETTINGS_ALLOW_PRIVATE` is set, and disable redirects in the probe. (2) Re-check `SETTINGS_ALLOW_PRIVATE=true` before shipping a docker image: any container-network peer counts as local. ComfyUI (`visuals/comfyui.py`, merged later, reviewed): `COMFYUI_URL` is an operator environment variable, so no request reaches it today. Returned bytes are re-encoded by `storage.optimize` and saved under server-generated names (`{chapter}/{panel}.webp`, `{character}-{uuid8}.webp`); the ComfyUI-supplied `filename`/`subfolder` are only sent back to the ComfyUI server as `/view` query parameters, never used as local paths. Raw response dumps contain metadata only. Two small gaps: no cap on the downloaded image size (`v.content`), and the URL scheme/host is not validated; if `COMFYUI_URL` becomes editable on the settings page, route it through the same admin-only guard and the link-local block above.

### SEC-07 Low, Fixed: CORS
- `allow_origins` comes from `CORS_ORIGINS` (default `http://localhost:3000`), `allow_credentials=False`, methods GET/POST/PUT, headers `Content-Type`, `X-Learner-Id`, `X-Timezone`: correct. Gaps: `X-Search-Mode` (used by the search UI) was not exposed, so browsers hid it; `Retry-After` for the new 429s also needs exposing; `CORS_ORIGINS=*` was accepted silently.
- Fix: `expose_headers=["X-Search-Mode", "Retry-After"]`; `Settings` refuses `*` when `APP_MODE=live` or `AUTH_ENABLED=true` (the CORS layer has `allow_credentials=True` since the accounts merge, which would reflect any origin) and warns otherwise. The security middleware sits inside CORS, so 413/429 responses carry CORS headers.
- Tests: `test_sec07_*`.

### SEC-08 Low, Fixed: hardening headers
- API responses now send `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-site` (also on `/media`). The Next app sends nosniff, DENY, `Referrer-Policy`, `Permissions-Policy` (`frontend/next.config.ts`).

### SEC-09 Low, Fixed: base URL in logs
- `agents/llm.py:118` logged the full `LLM_BASE_URL`; a URL with `user:pass@` or `?key=` would leak. Now logs the host only. No code path logs an API key, prompt or source text (checked all `log.*` calls with `key|token|secret`).

### SEC-12 Low, Open: CSP and CSRF
- No `Content-Security-Policy` (Next inline scripts need a nonce setup; do it after the demo). When zs-auth adds cookie sessions: `SameSite=Lax` + `HttpOnly` + `Secure`, require a custom header or `Origin` check on state-changing routes, keep `allow_credentials` off for wildcard origins. The merged auth code already uses `HttpOnly`, `SameSite=Lax` and an `AUTH_COOKIE_SECURE` switch: set it to true on HTTPS. A bearer token in `Authorization` avoids CSRF; then add `Authorization` to `allow_headers`.

### SEC-14 Low, Accepted: prompt injection from textbook text
- `agents/prompts.py` GUARD tells the model the JSON input is data. Output is parsed against strict Pydantic schemas (`schemas.py`, `agents/schemas.py`), citations are verified verbatim against the source pages (`pipeline.validate_concepts`, grounding), `image_url` is overwritten by the visual adapter, quizzes pass a second LLM review, and every field renders as React text. No model output is executed, used as a file path, URL, SQL or HTML. A hostile PDF can still skew the lesson content (wrong quiz answer, rude dialogue); the validator pass reduces it. Cast fields (user text, <= 400 chars) go into image prompts; ids are slugs.

### SEC-15 Low, Accepted: client-attested progress
- `POST .../sections/{sid}/progress` trusts `quiz_score`, `quiz_passed`, `read_pct` from the client (and `/api/quiz/grade` short answers go to the LLM grader, so a learner can talk the grader into a pass; limited to the learner's own record), so a learner can unlock "mandatory" sections or farm XP for their own account. Quiz grading in `/api/answer` is server-side. Revisit when XP has real value (leaderboards): derive pass state from `Attempt` rows.

### SEC-16 Low, Open (mitigated): disk growth
- No cap on stored documents; each upload stores `source.pdf` and per-scale page PNGs. The per-IP upload quota (60/day) bounds one client; add a global `MAX_DOCUMENTS` and a cache-eviction job before a public launch (zs-auth quotas per account).

## Verified, no issue
- **SEC-05 Path traversal.** `/api/figures/{id}` takes the document UUID from the id prefix and looks the figure up in that document's own list; file paths use `local_id` produced by the extractor and `asset_dir()` checks `is_relative_to(assets_dir)` and the key alphabet. Page image paths are built from an int and a clamped scale. Cast: document ids are checked against the DB before use, character ids match `^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$`, reference file names are server-generated `{id}-{uuid8}.webp`. Visual output URLs are re-validated against `MEDIA_DIR/<chapter_id>` and an image extension (`adapters.py`). `/media` uses `StaticFiles(follow_symlink=False)` and `Settings` refuses a `MEDIA_DIR` that overlaps source, data or assets. Tests: `test_sec05_*`.
- **SEC-06 XSS.** One `dangerouslySetInnerHTML` (`SearchView.tsx`): the backend `html.escape`s the snippet and adds `<mark>`; `safeSnippet()` escapes `& < >` again and re-enables only the bare `<mark>` / `</mark>` tags, so attributes and other tags cannot survive. Comic dialogue, quiz text, concept names, titles and captions render as React text. Cosmetic bug: the double escaping shows `&amp;` literally for an `&` in a snippet (zs-knowledge-ui can drop the client-side `&` escape). New `react/no-danger` lint warning flags any further use. Test: `test_sec06_*`. `mediaUrl()` resolves against `API_URL`; the backend only returns relative `/media/...` or `/api/...` URLs.
- **SEC-17 Secrets.** `.env`, `.env.*`, `backend/data/` (agent cache, `kg_raw`), `backend/visual_raw/`, `backend/media/`, `backend/uploads/`, `*.db`, and `agents/.raw/` are gitignored; all `.env.example` key values are empty. History scan: no key-shaped strings besides a `sk-test` test fixture. Error handlers never echo request values (`test_sec09_*`). `/api/settings` does not exist on main; on `feature/zs-local` secrets are masked (`mask_secret`) and file mode is 0600. Raw paid responses (which contain source text) stay in ignored directories outside `/media`.
- **Upload validation.** Extension must be `.pdf` or `.txt`; PDFs need the `%PDF-` header, open without password, no repair, at least one page and a text layer; TXT must be UTF-8 without control characters; page and figure counts are capped; the filename is never used in a path. SQL uses bound parameters everywhere (the only f-string SQL is `ALTER TABLE` over model column names); FTS queries are quoted term lists.

## Dependency audit
- `uvx pip-audit -r backend/requirements.txt`: no known vulnerabilities (requirements are version ranges; re-run after upgrades).
- `pnpm audit` in `frontend/`: no known vulnerabilities.

## Files touched by the fixes (for the owning workers)
| File | Change | Owner |
|---|---|---|
| `backend/app/security.py` (new) | limits, body cap, headers | zs-security |
| `backend/app/main.py` | register middleware, `expose_headers`, slug query params | backend core / zs-jobs / zs-knowledge-ui (search header) |
| `backend/app/schemas.py`, `backend/app/jobs/{router,store,manager,config}.py` | `Slug`/`Lang` types, queue cap (`JOBS_MAX_QUEUED`) | zs-jobs |
| `backend/app/services/assets.py` | page pixel clamp | zs-pdf-extract |
| `backend/app/agents/llm.py` | log host only | zs-llmgw |
| `backend/app/config.py` | wildcard CORS guard | backend core |
| `frontend/next.config.ts`, `frontend/eslint.config.mjs`, `SearchView.tsx` (comment only) | headers, `react/no-danger` | zs-reader / zs-knowledge-ui |

Production checklist: set `CORS_ORIGINS` to the exact frontend origin, `APP_MODE=live` only with `TRUST_PROXY_HEADERS` set correctly, one uvicorn worker (or Redis-backed limits), `ADMIN_TOKEN` for settings, and close SEC-10 first.
