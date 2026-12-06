# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Quiz question bank is generated and stored right after a section is saved (background in live mode, failures fall back to lazy), concurrent first requests share one build, and the quiz start button shows progress with a 30 s timeout and a Try again button.
- Bookshelf management: `DELETE /api/documents/{id}` archives (soft delete), `POST .../restore` undoes it, `PATCH` renames, `GET /api/documents?archived=1` lists archived ones; shelf cards get a "⋯" menu (Rename, Remove from library) with an 8-second "Removed · Undo" toast, an "Archived (n)" section restores, the series page can rename; only the owner (or the same anonymous learner) may change a document, unowned samples answer 403.
- Panels the backend reduced to a textbook quote (`quote_only`) show as a "Textbook excerpt" card with the page and open the source peek; panel issues show as a corner flag only with `?debug=1`, and a `warnings` fact check adds "Some panels were simplified to stay true to the textbook." on the last page.
- Reviewer tuning: character catchphrases are voice, not claims; only false, contradicted or invented specifics count as unsupported; uncovered concepts are warnings instead of errors.
- Document titles come from the metadata, then the largest text on the detected cover page, then the outline root (unless it reads like a chapter or the first section), then the file name.
- `OCR_MAX_PAGES` defaults per engine (600 for tesseract, 20 for the paid llm engine; an explicit value wins), and the upload warning says "OCR processed only M of N page(s) that need it".
- PDF covers: `GET /api/documents/{id}/cover` (WebP, picked from the first 3 pages or the largest picture on page 1), `cover_url`/`cover_color` on the document endpoints, `python -m app.backfill_covers`; the bookshelf and series page show the real cover over its main colour and fall back to the generated one.

### Fixed

- CI runs on pushes to `main` and on pull requests only: a feature-branch `push` run duplicated the PR run on the same SHA and went red (`fatal: couldn't find remote ref <branch>` in the paths-filter step) whenever the PR was merged seconds after the push and its branch auto-deleted.
- The Module cleared screen appears only after the lesson quiz is passed (in free mode the backend completes a module when its last lesson is read; that result now waits for the quiz), and it can be closed with a Close button or Esc, with focus returning to the quiz.
- Series page and reader crashed with "This page couldn't load" when `NEXT_PUBLIC_API_URL` was empty (same-origin deployment): media URLs now resolve through one helper that falls back to `window.location.origin`; series, reader and lesson pages also got a local error boundary ("This section couldn't load") so one broken block no longer takes down the page.
- A slow panel no longer discards the whole chapter's art: timeouts are per panel, drawn panels are kept, only missing ones get SVG sketches; chapters report `visual_mode: partial` and every panel carries its own `visual_mode`.
- Quiz calls send the learner id (shared with progress and review) instead of the default `demo` user; reopening a lesson loads the latest generated chapter instead of 404ing on a different genre; generation labels (Story/Art/Fact check) only show with `?debug=1`; the audio capsule shrinks to an icon on phones.
- Page reader: server locate is only disabled on network/5xx errors (404 falls back to fuzzy match per quote), search hits highlight the whole text block instead of drifting character boxes, and the thumbnail strip stays windowed (about 3 pages beyond the viewport) even in an unbounded parent.

### Changed

- Faster ComfyUI panels (about 17 s per four-panel strip, was about 25 s): references only for characters in the panel, 512 px reference resolution, 6 steps; panels without characters skip references.
- Panels render as landscape yonkoma frames (`PANEL_WIDTH`/`PANEL_HEIGHT`, size in the cache key) with a per-beat composition hint.
- A chapter's genre is the request's genre (the cast genre is only the default), and it is stored as used.
- Cast art-style and genre labels are English (Manga (B&W), Manhwa / Webtoon (color), Western comic; Adventure, Mystery, School, Sci-fi, Fantasy).

### Added

- PDF extraction runs in a killable child process with a hard timeout, process cap and memory limit (SEC-11).
- Faster first read: live story generation is written in two calls, the opening strip first (readable as `draft_panels` partial after one short call) and strips 2-N, summary, arc and quiz second; `strip_plan` assigns concepts to strips; `STORY_STAGED=false` restores the single call.
- A lesson is never lost to a failed check: the correction round rewrites only the failing strips, and anything still failing is published with `validation.status: "warnings"`, per-panel `issues`, and `quote_only` panels (dialogue replaced by the textbook quote) when facts failed two rounds; an unavailable reviewer publishes `not_run`.
- Retrieval for story context skips documents that are not indexed yet and is capped at 3 seconds.
- Garbled-font pages and scanned pages now get separate extraction warnings; with OCR off, garbled pages keep their original text layer.
- Self-hosting: provider presets (`demo`, `local`, `cloud`, `gateway`), a `/settings` page and `GET/PUT /api/settings` + `POST /api/settings/test` to choose and test LLM, embedding and image servers (Ollama, LM Studio, llama.cpp, vLLM, ComfyUI), Dockerfiles with `docker-compose.yml` (optional `ollama` profile), `scripts/dev.sh`, and a README Self-hosting guide; development CORS accepts any localhost port; the connection test refuses link-local and cloud-metadata addresses (checked on the resolved IP), pins the checked address and never follows redirects.
- Hand-drawn SVG placeholders (`backend/app/visuals/sketch.py`): demo mode, failed or missing image providers and cast portraits draw deterministic sketchy comic cells (characters from the cast, real dialogue in bubbles, scene props, tone or halftone, ki/sho/ten/ketsu beats) instead of flat colour blocks.
- While a lesson is being drawn, the generating page shows the text panels in 4-koma strips as soon as the story is written (pictures replace the scene text in place), an elapsed timer and a "2 to 3 minutes" note; the finished comic opens from a button instead of replacing the page mid-read. Key terms in speech bubbles are highlighted; module-clear and tap-guide dialogs trap focus and the reader moves focus to the new strip when a page turns.
- Four-panel (yonkoma) lessons: every lesson is 2-4 strips of exactly 4 panels in ki-sho-ten-ketsu order with at most 2 short speech bubbles per panel; panels gain `strip_id` and `beat`, chapters gain `strips` (`segments` mirrors it), and the bundled and placeholder demo chapters follow the same format.
- Document access control when `AUTH_ENABLED=true`: documents, pages, figures, jobs, chapters, search and the quiz API answer 404 to anyone but the owner (unowned samples stay public); mastery and quiz attempts are recorded per learner (`attempts.learner_id`), and the quiz API ignores the body `user_id`.
- Live generation is about 4x faster: DeepSeek thinking is switched off per step (`LLM_THINKING`, `LLM_THINKING_<STEP>`), concept extraction runs beside cast portraits, panels are drawn while the draft is validated, the job `partial` carries `draft_panels` text as soon as the story is written, the reviewer only fails a chapter on factual errors, and every step logs elapsed time and token usage.
- Series page shows the story synopsis and each module's arc title, the Continue learning card, the shared mode selector and status badges; the library has a Continue learning card and server-side progress per document; the last page of a lesson shows "Next episode: <hook>".
- 404 page with a link back to the library; the header Upload button is an icon on phones; the concept graph legend names the same relations as the wiki (Unlocks, Has parts, Examples).
- Comic reader uses a four-panel (4-koma) strip layout: equal 4:3 cells with speech bubbles and a source tag per cell, paper background with ink borders and hard shadow, one strip per page in paged mode, practice checks and concept chips per strip; the text version groups panels by strip. Uses `chapter.strips` when the backend sends them, else cuts panels into groups of four.
- Concept wiki hides an empty definition and shows the evidence sentence with its page link.
- Live mode extracts concepts, definitions (with a verbatim evidence sentence and page) and relations with the LLM, one batch per section in a background task; the fast heuristic index serves requests meanwhile.
- Comic reader: quick-check practice questions between panels (reported as practice), spaced-review questions from earlier lessons in the section quiz, source badges and concept sources open the source peek with the passage highlighted from `/locate` (fuzzy match as fallback), an end-of-lesson "up next" block that says why the next lesson is locked or not drawn yet, and the tap guide shows only once.
- Security review (`docs/security-review.md`) and fixes: request-body caps, per-IP rate and in-flight limits with 429, job queue cap, slug-only genre/difficulty, page-render pixel clamp, hardening headers, CORS `expose_headers` and wildcard guard, `react/no-danger` lint.
- Knowledge indexing is bounded (600k chars / 1500 chunks per document, logged) and no longer starves the server on huge uploads; concept definitions come only from definition sentences (never padded), and garbled PDF text (broken font encodings) is skipped.
- Series page and comic reader take XP, level, streak, badges, lock state and module results from the progress API (reading progress, quiz results and every quiz attempt are reported; XP toasts, unlock banner and module-clear screen come from the server); the local XP model is now only an offline fallback.
- Story arcs: a per-document story bible (main plot, module arcs, character arcs, foreshadowing) planned once and stored, every lesson told in ki-sho-ten-ketsu beats (`arc_beat`) with a concept-driven twist and a hook to the next lesson (`arc`), the bible updated after each lesson, and `GET /api/documents/{id}/story` for the series page.
- Titles skip garbled font text and fall back to the file name; upload limit documented as `MAX_UPLOAD_MB` (default 50 MiB).
- Product guide, architecture, API reference and design system in `docs/`, plus ten high-fidelity static screen mockups (desktop and mobile), a component sheet and a new README hero in `docs/design/`.
- `/review` page: flip cards, four self-grades (Again, Hard, Good, Easy; keys 1-4), end-of-session settlement with "N more tomorrow", and a Header "Review" link with a red due-count dot.
- OCR for scanned and garbled-font PDF pages (`OCR_PROVIDER=llm|tesseract|off`, `OCR_MODEL`, `OCR_MAX_PAGES`): pages with no text layer or low `text_quality` get bbox text blocks that flow into sections, references, page highlights and citation lookup; results are cached per file hash and page, raw LLM responses are saved to disk.
- Quiz retries always serve fresh questions (reshuffled options, new numbers, moved cloze blanks, rephrased short answers) and log when they fall back to repeats; quiz and progress now share one pass mark, `QUIZ_PASS_THRESHOLD` (default 70%).
- Accessibility: text version of every comic (scene, dialogue, source page per panel) with a Comic/Text switch, reading settings (text size, line spacing, Atkinson Hyperlegible / OpenDyslexic fonts, high contrast, reduced motion; saved locally, applied app-wide), read-aloud with the browser speech engine (per-panel highlight, speed and voice), skip link, landmarks, live-region announcements, and axe fixes on the main pages.
- Optional accounts (`AUTH_ENABLED=true`): email + password sign-up/login (`/api/auth/*`, Argon2, httpOnly SameSite=Lax session cookie, login rate limit); shelf, progress and XP follow the account and anonymous `X-Learner-Id` data is merged at login. Default off, behavior unchanged.
- `/login` and `/signup` pages plus an account menu in the Header (shown only when the backend has accounts on); the web app now sends the session cookie with API calls.
- Knowledge layer indexes real document sections; README, AGENTS.md and API contract describe the document library API.
- Advisory CI (`.github/workflows/ci.yml`): repo sanity, backend tests, frontend lint/build, Playwright smoke test of the main path (`e2e/`) and a Docker build once Dockerfiles exist; never blocks merges.
- Story generation uses retrieval context (earlier sections and prerequisite concepts from the knowledge module, plus story summaries of earlier sections) for pretraining recaps and cross-section continuity; the validator fact-checks every panel against its source and rejects unsupported claims or plots that overshadow the concepts.
- Spaced review API (`GET /api/review/queue`, `POST /api/review/{card_id}/answer`, `GET /api/review/stats`): FSRS-scheduled daily cards from concept definitions, variants of attempted quiz questions and key comic panels; answers update concept mastery, XP and the study streak through the progress service.
- Sections are normalised to Module (level 1) and Lesson (level 2), split by word count when unstructured; page `text_quality`, ligature fixes, better titles, repaired PDFs accepted with a warning, per-language chapter cache, and 10x faster image scanning (232-page book uploads in about 2 s).
- Local image provider: `IMAGE_PROVIDER=comfyui` + `COMFYUI_URL` renders panels and cast portraits on a ComfyUI server (Qwen-Image-2.1 Turbo) instead of the paid OpenAI API, with reference-image editing and placeholder fallback; default stays OpenAI.
- Generating lessons resume their job progress after a reload (section `job_id` from the document API).
- Lesson pages mount the audio MiniPlayer; quiz "back to source" opens the original page beside the comic.
- Knowledge UI now talks to the real knowledge API (sample data only with `NEXT_PUBLIC_KNOWLEDGE_MOCK=1`): relation views and prerequisite chain follow the API contract, `ConceptChips` uses the section filter, search shows keyword/hybrid mode, and the concept map fits the view.
- Section generation runs as a `generate_section` background job (cached chapters return at once), demo mode builds templated placeholder chapters for any document, and `GET /api/documents/{id}/locate` finds a quote's bounding boxes on the page.
- Each comic panel has a source badge (p.N) that opens the original page beside the comic (CitationPeek) with the quoted passage highlighted.
- Section quiz: five question types (single, true/false, ordering, matching, short answer), concept and source-page bound items, adaptive difficulty with same-concept variants after a miss, configurable pass verdict (default 70%), retries with fresh variants, spaced-review mixing, inline practice checks, combo and points, wrong-answer links back to the source page and comic panel, and `quiz_attempts` logging via `record_attempt`.
- Study audio `MiniPlayer` (Spotify, YouTube or mp3 source, collapsible capsule, remembers last source) and `useAudio()` narration channel that ducks the background music; try it at `/dev/audio`.
- Lesson generation shows job progress (steps, panels drawn so far) with cancel and retry, polling `/api/jobs/{id}`.
- Progress UI kit (`components/progress`: progress bars, status badges, mode selector, XP toast, level-up, unlock animation, module result, streak badge, continue card), `useProgress` hook and `/dev/progress` preview.
- LLM gateway support for live text agents: `LLM_API_STYLE=chat` (chat completions + json_schema, for DeepSeek) with `LLM_API_KEY`/`LLM_BASE_URL`/`LLM_TEXT_MODEL`; cache keys now include provider and model.
- Story agent grounds every panel in the textbook: verbatim `source`/`sources` quotes (page, section_id) that are verified and repaired in code, `emphasis` key terms, `role`, concept `segments`, 1-2 concepts per panel and `story_summary`; the validator re-checks quotes on the cited page. Public API fields are additive; `AGENT_CACHE_NAMESPACE` default is now `v2-story`.
- Library API: whole-textbook PDF extraction (ordered text, figures, captions, references), Module/Lesson sections, page images and on-demand per-section generation with caching.
- Frontend now mounts the PageReader for original text, the ConceptChips on lesson end pages, and syncs lesson progress, quiz results and mode with the progress API (X-Learner-Id) when the document API is real, falling back to local progress.
- CitationPeek drawer and citation highlights (bbox, backend /locate or fuzzy quote match, fade-out) for jumping from a comic panel to its source page.
- Background jobs (`/api/jobs`): generate a chapter in the background with step progress, panels as they finish, polling and SSE, cancel, retry with backoff and restart resume.
- Knowledge API: canonical relation types with direction, `/api/concepts?section_id=` filter, and local-deployable embeddings via `EMBEDDING_BASE_URL` / `EMBEDDING_MODEL` / `EMBEDDING_API_KEY` (Ollama, LM Studio, llama.cpp).
- Per-document cast: fixed 2-4 characters with a reference portrait per character attached to every panel render, art-style (B&W manga, color manhwa, American comic) and genre presets, `GET/PUT /api/documents/{id}/cast`, `POST .../cast/regenerate`, and a `CastPicker` component.
- Bookshelf home with generated covers, series page (Module > Lesson list with lock/status, free vs challenge mode, XP, streak, continue card), immersive comic reader (vertical scroll or paged, tap zones with guide, per-panel source links, resume at the exact panel, end page with quiz, results and next lesson) and original-text reader with virtualized contents/page list, zoom, keyboard paging and clickable figure references.
- Document API client with an in-browser mock (`NEXT_PUBLIC_MOCK_BACKEND=auto|on|off`) for `/api/documents...` until the backend lands.
- Knowledge layer (`backend/app/knowledge/`): concept wiki + relation graph with evidence sentences, hybrid BM25 + embedding retrieval (RRF), and `/api/search`, `/api/concepts`, `/api/concepts/{id}`, `/api/documents/{id}/graph`; works offline in demo mode.
- Progress API (`/api/documents/{id}/progress`, mode switch, per-lesson progress, `/api/me/stats`): free vs mandatory unlocking, XP, levels, streaks with freezes, concept mastery, badges and module results.
- Multi-page PageReader (page image + selectable text layer, zoom, thumbnails, search, figure hotspots, citation highlight) with a mock pages API and a `/dev/page-reader` demo.
- Knowledge search (`/search`), concept wiki (`/wiki/[conceptId]`) and zoomable concept map (`/graph/[documentId]`), plus `ConceptLink` / `ConceptChips` for the reader; runs on mock data until the knowledge API lands (`NEXT_PUBLIC_KNOWLEDGE_MOCK=0` switches to the real API).
- Knowledge search (`/search`), concept wiki (`/wiki/[conceptId]`) and zoomable concept map (`/graph/[documentId]`), plus `ConceptLink` / `ConceptChips` for the reader; uses the real knowledge API and falls back to sample data when it is unavailable (`NEXT_PUBLIC_KNOWLEDGE_MOCK=1/0` forces mock/real).
- Visual engine with character references, web-sized panel storage, caching, labeled fallbacks, and four demo illustrations.

- Initial README describing the ZoomerSpan idea, with hero banner.
- AGENTS.md and CLAUDE.md with team commit-and-push rules and hackathon timeline.
- Task ownership and feature-branch workflow in AGENTS.md, matching issues #1–#4.
- Task 1 backend: persistent uploads, safe public chapter API, no-key energy demo, server-graded adaptive continuations, and live agent/visual adapters with bounded validation and timeouts.
- AI agents for knowledge extraction, story generation, academic validation and personalized follow-ups.
- Backend services accept Task 2's shipped knowledge/validation envelopes while preserving the public v1 API and honest live failure behavior.
- Integrated backend, AI agents and visual engine: matched agent return shapes to the backend contract and added their dependencies.
- Web frontend: landing page, drag-and-drop upload, vertical-scroll manhwa reader, graded quiz with adaptive next chapter, mastery progress and an offline sample.
- Restyled the web frontend as a clean learning-platform layout: sticky header, hero, feature panel, FAQ and course-style reader.
