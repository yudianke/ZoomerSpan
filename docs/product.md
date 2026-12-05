# ZoomerSpan product guide

The shared reference for everyone building ZoomerSpan: what the product is, how a learner uses it, and which rules the game and the learning design follow. Companion documents: [architecture](architecture.md), [API reference](api.md), [design system and mockups](design/design-system.md).

Every feature carries a status so that nobody builds against something that does not exist yet:

| Status | Meaning |
|---|---|
| **Shipped** | On `main` and verified against the source code |
| **In progress** | A worker owns it; code is on a feature branch or only partly wired. The owner is named |
| **Planned** | Decided, not started. The owner is named when known |

## 1. What it is

ZoomerSpan turns a textbook PDF into a **comic-reader app** with a quiz after every lesson. A learner uploads a PDF and gets a bookshelf entry. Every uploaded document is one **series** (a "work"). The series is split into **Modules** and **Lessons** the way a Coursera course is. Each lesson is a short manga or webtoon episode whose story carries the textbook concepts, followed by a quiz. Every panel can be traced back to the exact sentence in the original page.

```
Bookshelf  ->  Series page  ->  Lesson (episode) list  ->  Immersive reading  ->  Quiz  ->  Module clear
 (documents)   (Module/Lesson,    (status, lock,            (panels, citations,    (scored,    (XP, badge,
               progress, mode)     "Continue")               audio)                 retry)      summary)
```

The product is built around three promises:

1. **Faithful.** A comic never replaces the textbook. Each panel cites the page and quotes the sentence it dramatizes, and the learner can open the original page next to the panel in one tap.
2. **Learnable.** Retrieval practice comes right after a concept is taught. Fun plot details never end up in a quiz. See [learning-science principles](#6-learning-science-principles).
3. **Playable, never punishing.** XP, levels, streaks, badges and a Module clear screen reward progress. There are no lives or hearts, no shaming copy, and the leaderboard (if any) is optional.

### Target users

| Who | Need | What ZoomerSpan gives them |
|---|---|---|
| University students facing a dense textbook chapter | Get through reading they would otherwise postpone, and remember it | Short episodes, scored quizzes, spaced concept review, instant link back to the source page |
| Self-learners and people who find text-heavy material hard (attention, dyslexia) | A format that holds attention without lowering the content | Comic format, optional narration, adjustable reading view |
| Instructors and TAs (secondary) | Trustworthy adaptations of their own material | Source citations on every panel, validation status on every chapter, deployment on local models for private material |

## 2. Core user path

| # | Step | What the learner does | What the system does | Status |
|---|---|---|---|---|
| 1 | **Upload** | Drops a textbook PDF (or TXT) on the bookshelf | Extracts ordered text, figures, captions and references; stores page images; builds an outline | Shipped (`zs-pdf-extract`, PR #17). Up to 50 MB and 600 pages by default |
| 2 | **Table of contents** | Opens the series page and sees Modules and Lessons with estimated minutes, learning goals and a progress bar | Level 1 (PDF outline, else detected headings, else word-balanced splits) becomes Modules, level 2 Lessons. Scanned or garbled pages are read with OCR when enabled | Shipped for structure, progress and OCR (`zs-pdf-extract`, `zs-ocr`). Learning goals and time estimates are **Planned** (`zs-story`, `zs-reader`) |
| 3 | **Choose a mode** | Picks Free or Challenge mode for the series (changeable later) | Stores the mode and recomputes which lessons are open | Shipped in the progress API. The `ModeSelector` component is built (`zs-rs-gamify`, preview at `/dev/progress`) but the series page still uses its own mode toggle; mounting the first-run chooser is **In progress** (`zs-reader`) |
| 4 | **Generate a lesson** | Taps a lesson. Genre and difficulty default to `fantasy` / `beginner`; output language defaults to the document's language | Runs a `generate_section` background job (extract, story with retrieval context, validate, draw panels) with visible progress and panels appearing as they finish. A cached chapter returns at once | Shipped (`zs-jobs`, `zs-pdf-extract`, `zs-story`). Cast and art style via `zs-cast`; local ComfyUI rendering via `zs-n8-image` |
| 5 | **Read the comic** | Scrolls or pages through panels, with a mini audio player docked on the lesson page | Resumes at the exact panel; reports reading progress | Shipped (`zs-reader`). `MiniPlayer` (Spotify, YouTube or an mp3 source, remembers the last source, ducks under narration) is shipped (`zs-rs-spotify`). Text version of every comic, read-aloud with the browser speech engine and dyslexia-friendly fonts are shipped (`a11y`). Self-hosted narration audio files are **Planned** |
| 6 | **Check the source** | Taps the page tag on a panel | Opens a side drawer (bottom sheet on mobile) with the PDF page and the cited sentence highlighted | Shipped (`zs-page-reader`: `CitationPeek`) |
| 7 | **Practice in the lesson** | Answers a small unscored question embedded after a concept is taught | `POST /api/quiz/inline` serves 1 to 2 easy checks; answers graded with `practice: true` are recorded as `quiz_kind: "practice"` and never change score or XP | Shipped (`zs-quiz`: `InlineCheck`) |
| 8 | **Take the lesson quiz** | Answers the end-of-lesson quiz (5 questions by default). Can retry | Five question types (single choice, true/false, ordering, matching, short answer), adaptive difficulty, fresh variants on retry, 1 to 2 spaced-review items mixed in. Grades on the server, updates concept mastery, awards XP once per milestone | Shipped (`zs-quiz`: `SectionQuiz`, `/api/quiz/*`). The older single-question `/api/answer` still serves the legacy reader |
| 9 | **Unlock or settle** | Continues to the next lesson, or sees the Module clear screen after the last lesson | Challenge mode opens the next lesson after a pass. Finishing a Module records a result with stars, concept levels and XP | Shipped in the progress API (`zs-progress`). The comic reader mounts `RewardLayer` (XP toast, level-up, unlock banner) and `ModuleResult` (Module clear screen) from the server response (`zs-rs-gamify`, `zs-reader`), so this step is Shipped; the restyle in the [mockup](design/screens/07-module-clear.html) is **Planned** |
| 10 | **Review later** | Opens `/review` and flips daily cards, self-grading Again, Hard, Good or Easy | FSRS schedules cards made from concept definitions, attempted quiz questions and key panels; answers update mastery, XP and the streak | Shipped (`zs-review`: `/api/review/*`, `ReviewPage`) |

## 3. Two modes

A mode is stored per learner and per document and can be switched at any time. Completed lessons stay completed across a switch.

| Rule | Free mode (`free`) | Challenge mode (`mandatory` in the API) |
|---|---|---|
| Lesson order | Any lesson can be opened at any time. Learners may skip around | A lesson opens only when every earlier lesson in its Module is completed, and the previous Module is fully completed |
| Lock state shown | Never | Locked lessons show the unlock condition, for example "Finish "Power and watts" and pass its quiz first." |
| Quiz required to complete a lesson | No. Finishing the reading (at least 90% read) completes the lesson | Yes. The learner must also pass the lesson quiz (70% by default, `QUIZ_PASS_THRESHOLD`). Lessons without a quiz only need the reading |
| Quiz retry | Unlimited | Unlimited. Only the first pass pays XP |
| XP and badges | Same as Challenge | Same as Free |
| Streak | A finished lesson keeps it alive | Same |
| Best for | Revision, browsing, "I only need chapter 3" | Studying a course from the start, accountability |

The API field is `mode: "free" | "mandatory"`. The product name for the second mode is **Challenge**. The UI always says Challenge; the code keeps `mandatory` until the API is renamed (see [open inconsistencies](architecture.md#8-known-gaps)).

Per-document tunables (`PUT /api/documents/{id}/progress/config`): `sequential` (default true), `module_prereqs` (custom Module dependencies), `read_threshold` (90), `pass_score` (70, follows `QUIZ_PASS_THRESHOLD`), `deadline` (a reminder only, never a penalty), `deadline_reminders`, `daily_goal_sections` (1).

## 4. Gamification rules

All values below are read from `backend/app/progress/rules.py` and `service.py`. If the code changes, this table changes in the same pull request.

### 4.1 XP

| Event | XP | Notes |
|---|---|---|
| Finish reading a lesson (`read_pct >= read_threshold`, default 90) | **10** | Once per lesson |
| Pass the lesson quiz (formal, `quiz_kind: "final"`) | **20** | Once per lesson. Retries after a pass pay nothing |
| First perfect score (100) on a lesson quiz | **15** | Once per lesson |
| Combo bonus: *n*-th passed quiz in a row (*n* >= 2) | **5 x min(n-1, 5)**, so 5, 10, 15, 20, then 25 | Reward for correctness, never for click counts. A failed formal quiz resets the combo to 0 |
| Clear a Module (all lessons completed) | **30** | Once per Module |
| Practice question (`quiz_kind: "practice"`) | **0** | Recorded, never scored |

The progress API reports each award in `xp_breakdown`, so the UI can show them one by one in the XP toast.

### 4.2 Levels

`XP needed to reach level L = 50 x L x (L - 1)`.

| Level | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| Total XP | 0 | 100 | 300 | 600 | 1,000 | 1,500 | 2,100 | 2,800 | 3,600 | 4,500 |

### 4.3 Streak and freezes

- A **streak day** is a day on which the learner finishes at least one lesson (not merely opens one). The learner's local day comes from the `X-Timezone` header.
- A learner starts with **1 freeze** and receives **1 more each ISO week, up to 2**. Freezes are spent automatically to cover missed days: if you miss 1 day and own a freeze, the streak continues and the freeze is consumed.
- If more days were missed than freezes owned, the streak restarts at 1 on the next finished lesson.
- The streak view has four states: `new`, `active` (done today), `at_risk` (one lesson today keeps it), `freeze_ready` (a freeze will cover the gap), `restart`. Copy for every state is encouraging and neutral ("One lesson today keeps your 5-day streak", "A freeze covered yesterday").
- The **daily goal** (default 1 lesson) is separate from the streak and only drives a progress ring.

### 4.4 Concept mastery (goes up and down)

Mastery is tracked per concept from the last 5 formal quiz results:

| Level | Rule |
|---|---|
| `attempted` | Seen, nothing correct yet |
| `familiar` | At least 1 correct |
| `proficient` | At least 2 correct and at least 66% correct (needs 2 or more results) |
| `mastered` | 4 or more results and at least 80% correct |

Mastery is a learning signal, not a grade. It feeds the Module clear screen and later review.

### 4.5 Badges

Badges are given for mastery and persistence, never for speed. The list is data-driven (`BADGES` in `rules.py`).

| Badge | Title | Condition |
|---|---|---|
| `first_lesson` | First Steps | Finish 1 lesson |
| `five_lessons` | On a Roll | Finish 5 lessons |
| `first_module` | Module Cleared | Clear 1 Module |
| `sharp_mind` | Sharp Mind | Score 100 on a quiz |
| `combo_3` | Combo x3 | Pass 3 quizzes in a row |
| `streak_3` | 3-Day Streak | Longest streak reaches 3 |
| `streak_7` | Week Warrior | Longest streak reaches 7 |
| `proficient_3` | Getting It | 3 concepts reach Proficient |
| `mastered_1` | Concept Master | 1 concept reaches Mastered |
| `xp_500` | 500 XP | Earn 500 XP |

### 4.6 Module clear screen

Triggered by the lesson that finishes a Module. The result is stored and available again at `GET /api/documents/{id}/modules/{module_id}/result`:

- **Stars**: from the average of the lessons' best quiz scores: 3 stars at 90 or above (also when no lesson had a scored quiz), 2 stars at 70 or above, otherwise 1.
- Per-concept mastery levels, count of proficient concepts, lessons cleared, time spent, XP gained.
- New badges and the next Module as the primary action.

### 4.7 Tone rules

- No hearts, lives or energy. A wrong answer costs nothing and the learner may retry immediately.
- Wrong answers are never shown in red. The retry colour is warm amber; copy says "Not quite yet. Here is the idea again", never "Wrong".
- Locks explain how to open them. Streak loss is phrased as a fresh start.
- A **leaderboard is optional** and **Planned** (no owner). If built, it is opt-in, shows only the learner's friends or class, and ranks weekly mastery gains rather than raw XP.

Status: XP, levels, streaks, mastery, badges, unlocking and module results are **Shipped** in the backend (`zs-progress`). The frontend syncs lesson progress, quiz results and mode with this API (header `X-Learner-Id`, or the session cookie when accounts are on) when the document API is real, and falls back to local storage otherwise (`zs-reader`, Shipped). The presentation kit (`components/progress`) is mounted in the comic reader (`RewardLayer`, `ModuleResult`); the series page takes XP, level, streak, badges and lock state from the API but still uses its own `ProgressBar` and mode toggle instead of the kit's `ModeSelector`, `SectionStatusBadge` and `ContinueLearning`, which is **In progress**.

Spaced review (`zs-review`, Shipped) uses its own scheduler: cards are due by FSRS-6 with 90% desired retention, new cards per day are capped, and a review answer also counts toward concept mastery, XP and the study streak.

## 5. Reading experience

- **Shipped** (`zs-reader`): vertical scroll or paged view, tap zones with a first-use guide, resume at the exact panel, end-of-lesson page with quiz, result and next lesson, original-text reader with contents, zoom and keyboard paging.
- **Panel citations** (`zs-story` backend, `zs-page-reader` frontend): every panel carries `source` and `sources` (`page`, `section_id`, verbatim `quote`, `verified`). The page tag opens `CitationPeek` and highlights the sentence. Quotes are verified in code against the cited page and the validator re-checks them.
- **Concepts**: `ConceptChips` on the lesson end page link to the concept wiki. See section 7.
- **Cast** (`zs-cast`, Shipped): each document has a fixed cast of 2 to 4 characters with reference portraits attached to every panel render, so characters look the same in every lesson. Art style (`manga`, `manhwa`, `comic`) and genre (`adventure`, `mystery`, `school`, `scifi`, `fantasy`) are chosen per document and editable.
- **Audio player** (Shipped, `zs-rs-spotify`): a collapsible `MiniPlayer` capsule on lesson pages. Background music or a study playlist from **Spotify Embed**, **YouTube** or a direct mp3; a `useAudio()` narration channel ducks the music while narration plays. Narration from **self-hosted audio files** is **Planned**; today read-aloud uses the browser speech engine. Embeds are opt-in and always pausable; narration never autoplays.
- **Accessibility** (Shipped): every panel has `alt_text` and its dialogue as real text, never baked into the image. A Comic/Text switch shows a text version of every lesson; reading settings cover text size, line spacing, Atkinson Hyperlegible and OpenDyslexic fonts, high contrast and reduced motion (saved locally, applied app-wide). See the [design system](design/design-system.md#5-motion).

## 6. Learning-science principles

| Principle | How the product applies it | Where |
|---|---|---|
| **Retrieval practice** (testing effect) | A small unscored question appears right after a concept has been taught, not before. The lesson ends with a scored quiz | `zs-quiz`; panel `role: "teach"` precedes the question |
| **Pre-training** (Mayer) | With 3 or more concepts, the first panel may name the first key terms in plain words before they are taught (`role: "pretraining"`) | Story agent prompt (`zs-story`), Shipped |
| **Coherence / seductive details** | Plot jokes and decorative detail stay out of the quiz. A quiz item is built only from the verified source quote and the concept explanation, never from the story. Panels carry 1 or 2 concepts at most | Story and quiz agents |
| **Signaling** | `emphasis` lists the key terms to highlight inside dialogue. The source highlight uses one colour only | Story agent, reader |
| **Spatial and temporal contiguity** | Text and picture belong together: dialogue is rendered as text next to the art, and the citation sits on the same panel it explains | Reader |
| **Segmenting** | One lesson is one short episode; each lesson is split into `segments` of concepts and panels | Story agent (`segments`) |
| **Modality** | Optional narration alongside the comic | Audio player (Planned) |
| **Personalization** | Remediation after a wrong answer, advancement after a correct one. Characters speak conversationally | `/api/answer`, Story agent |
| **Prerequisite recap and continuity** | Retrieval results (earlier sections, prerequisite concepts from the knowledge module, story summaries of earlier sections) are fed into generation so a lesson opens with a short recap and the story stays coherent from one lesson to the next | Shipped (`agents/context.py`, `zs-story`, `zs-knowledge`) |
| **Spaced repetition** | Daily review cards scheduled by FSRS-6 (90% desired retention) from concepts, attempted quiz questions and key panels | Shipped (`zs-review`) |
| **Accuracy first** | Live chapters are validated against the source (`passed` / `failed`). A chapter that fails validation after one correction is never published | Validator agent, Shipped |

## 7. Knowledge layer

Shipped (`zs-knowledge`, `zs-knowledge-ui`):

- **Concept wiki**: one page per concept with definition, aliases, where it appears, and relation list with the sentence that is the evidence for each relation.
- **Concept graph**: relation types are `prerequisite_of`, `part_of`, `example_of`, `contrasts_with`, `related_to`. The graph is for navigation and prerequisites, not primary retrieval.
- **Hybrid search**: BM25 (SQLite FTS5) plus embeddings merged with reciprocal rank fusion. Without an embedding provider it runs keyword-only and says so (`X-Search-Mode: keyword`).
- **Feedback into generation**: Shipped. The story agent receives retrieved context and the validator fact-checks every panel against its source (see section 6).

## 8. Providers and deployment

ZoomerSpan runs fully on hosted APIs, behind an OpenAI-compatible gateway, or entirely on a local machine.

| Provider profile | LLM | Embeddings | Images | Use |
|---|---|---|---|---|
| `demo` | None (bundled fixtures) | Off (keyword search only) | Bundled placeholder art | No-key trial and tests. **Shipped** (`APP_MODE=demo`) |
| `cloud` | OpenAI Responses API | OpenAI embeddings | OpenAI image API | Default live mode. **Shipped** (`OPENAI_*` variables) |
| `gateway` | Any OpenAI-compatible gateway. The test stage uses the team's own LLM gateway with DeepSeek models (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_TEXT_MODEL`, `LLM_API_STYLE=chat`) | Same gateway via `EMBEDDING_BASE_URL` | `cloud`, or ComfyUI | **Shipped** (`zs-llmgw`), configured by environment variables |
| `local` | Local OpenAI-compatible server (Ollama, LM Studio, llama.cpp) through the same `LLM_*` variables | Same, via `EMBEDDING_BASE_URL` | **ComfyUI** on a LAN GPU box (`IMAGE_PROVIDER=comfyui`, `COMFYUI_URL`). The test stage uses the LAN GPU machine | Embeddings and ComfyUI **Shipped** (`zs-n8-image`); a local text model works through `LLM_*` (`zs-local` verifies it) |

Today a profile is chosen by environment variables in `backend/.env`. The learner-facing **Settings** page with profile cards and a test-connection button is **Planned** ([mockup](design/screens/10-settings.html)); there is no settings endpoint yet. Keys stay on the server and are never shown after saving.

Optional **OCR** (`OCR_PROVIDER=llm|tesseract|off`, default off) reads scanned or garbled-font PDF pages with a vision model through the same gateway or a local tesseract binary.

## 9. Delivery rules

- CI only **reports**; it never blocks a merge. Failing checks are a signal to fix soon, not a gate. `.github/workflows/ci.yml` runs repo sanity (merge-conflict markers, compile), backend tests, frontend lint and build, an advisory Playwright smoke test and an advisory Docker build (`zs-ci`, Shipped).
- Documentation-only pull requests are merged directly.
- `main` must always start. See [AGENTS.md](../AGENTS.md).

## 10. What is out of scope for now

Hosted multi-user deployment concerns (optional email-and-password accounts exist with `/login` and `/signup` pages, `AUTH_ENABLED`, default off; anonymous learners use a `X-Learner-Id` header), payments, instructor dashboards, sharing of generated comics, and exact reproduction of any existing manga or webtoon. Other products inspired the mechanics only; no character, logo or artwork is copied.
