![ZoomerSpan: the comic reader with a source page open beside a panel, on desktop and phone](./docs/design/hero.jpg)

# ZoomerSpan

[![CI](https://github.com/yudianke/ZoomerSpan/actions/workflows/ci.yml/badge.svg)](https://github.com/yudianke/ZoomerSpan/actions/workflows/ci.yml)

## Hackathon 2026.12.5 aff with openai nyu

**Turn textbooks into adventures.**

**Docs:** [Product guide](docs/product.md) · [Architecture](docs/architecture.md) · [API reference](docs/api.md) · [Design system](docs/design/design-system.md) · [Screen mockups](docs/design/index.html) (open in a browser)

An AI-powered platform that transforms textbook chapters and lecture material into manga / manhwa-style stories, built for [UN SDG 4: Quality Education](https://sdgs.un.org/goals/goal4).

> **Status:** backend, AI agents and visual engine are merged. The backend runs in no-key demo mode; the web frontend is in [`frontend/`](frontend/README.md); live generation is untested.

## Run the web app

Start the backend (below), then `cd frontend && pnpm install && pnpm dev` and open <http://localhost:3000>.

Frontend pages: `/` bookshelf + upload, `/doc/[id]` series page (modules, lessons, mode, progress), `/doc/[id]/read?page=N` original text reader, `/doc/[id]/section/[sid]` immersive comic reader with end-of-lesson quiz. `/review` spaced-review cards (FSRS, due count badge in the header). Document endpoints (`/api/documents...`) can run on an in-browser mock (badge "Demo data"); choose with `NEXT_PUBLIC_MOCK_BACKEND=on|off` (default `off`, the real API).

## Self-hosting

Run the whole product on your own machine. Every AI dependency (text, search embeddings, images) can be a local or self-hosted server, and you can pick and test them on the **Settings** page (<http://localhost:3000/settings>) without editing files.

### One command

| How | Command | Then open |
|---|---|---|
| Docker | `cp .env.example .env && docker compose up --build` | web <http://localhost:3000>, API <http://localhost:8000/docs> |
| No Docker | `./scripts/dev.sh` (needs Python 3.12+ or `uv`, Node 20+, pnpm; installs dependencies on first run) | same |
| Docker + local models | `docker compose --env-file deploy/ollama.env --profile ollama up --build` | same; first start downloads about 6 GB of models (`docker compose logs -f ollama-pull`) |

With no configuration the stack starts in **demo mode**: no models, no keys, the fixed sample story and placeholder art. Data lives in the `zs-data` volume (SQLite, caches, `settings.json`) and `zs-media` (images); `docker compose down -v` deletes them. Ports bind to `127.0.0.1` only (`BIND_ADDRESS`). Without Docker, data is in `backend/data/` and `backend/media/`. In development the API accepts a frontend on any `localhost` port; with `ENV=production` only `CORS_ORIGINS` is allowed.

### Same-origin deployment (behind a reverse proxy)

To serve the web app and the API from one origin, put a proxy in front that sends `/api` and `/media` to the backend (port 8000) and everything else to the frontend (port 3000), then build the frontend with an empty `NEXT_PUBLIC_API_URL=` (docker: `PUBLIC_API_URL=` is not enough on its own because compose falls back to the localhost default, so set `build.args.NEXT_PUBLIC_API_URL` to an empty string). All requests then use relative paths and media URLs resolve against `window.location.origin`. `CORS_ORIGINS` is not needed for a single origin.

### Presets

Pick one on the Settings page or with `PROVIDER_PRESET`. Any single item can be overridden afterwards (base URL, model, key).

| Preset | Text (LLM) | Embeddings | Images | Needs |
|---|---|---|---|---|
| `demo` (default) | none | BM25 keyword search | placeholders | nothing |
| `local` | OpenAI-compatible server on your machine, `chat` style (Ollama, LM Studio, llama.cpp server, vLLM) | BM25, or a local embedding model | ComfyUI; scanned pages by tesseract | a local server, a GPU for images, `tesseract` for OCR |
| `cloud` | OpenAI, `responses` style | OpenAI embeddings | OpenAI images | `LLM_API_KEY` |
| `gateway` | any OpenAI-compatible gateway, `chat` style | same gateway | same gateway | `LLM_BASE_URL`, `LLM_API_KEY` |

Settings are resolved per item: **environment variable > `data/settings.json` (written by the Settings page) > preset default**. An item set by an environment variable is shown as locked on the page. Hosted presets reuse the LLM endpoint and key for embeddings and OpenAI-style images unless you set them separately.

### Configuration variables

| Variable | Default | Provider | Purpose |
|---|---|---|---|
| `PROVIDER_PRESET` | `demo` (`cloud` if only `APP_MODE=live` is set) | all | `demo`, `local`, `cloud`, `gateway` |
| `APP_MODE` | from preset: `demo` for the demo preset, `live` otherwise | all | force `demo` or `live` |
| `LLM_BASE_URL` | cloud `https://api.openai.com/v1`; local `http://localhost:11434/v1`; gateway empty | LLM | OpenAI-compatible base URL (older name `OPENAI_BASE_URL` still works) |
| `LLM_API_KEY` | local placeholder `local`; others empty | LLM | key; shown as configured plus last 4 characters, never returned (older name `OPENAI_API_KEY`) |
| `LLM_TEXT_MODEL` | `gpt-6.2-sol`; local `qwen3:8b` | LLM | model name (older name `OPENAI_TEXT_MODEL`) |
| `LLM_API_STYLE` | `responses`; gateway and local `chat` | LLM | `responses` or `chat` |
| `LLM_RESPONSE_FORMAT` | `json_schema` | LLM | `json_object` for servers that reject `json_schema` |
| `EMBEDDING_BASE_URL` | hosted presets: the LLM URL; local and demo: empty (BM25) | embedding | any OpenAI-compatible `/embeddings` server |
| `EMBEDDING_API_KEY` | hosted presets: the LLM key | embedding | key |
| `EMBEDDING_MODEL` | `text-embedding-3-small`; local `qwen3-embedding:0.6b` | embedding | model name |
| `IMAGE_PROVIDER` | `openai`; local `comfyui` | image | `openai` or `comfyui` |
| `COMFYUI_URL` | local `http://127.0.0.1:8188` | image | ComfyUI server; more tuning variables (`COMFYUI_UNET`, `COMFYUI_STEPS`, ...) in [visual-engine setup](backend/app/visuals/README.md) |
| `OPENAI_IMAGE_MODEL` | `gpt-image-2` | image | model for `IMAGE_PROVIDER=openai`, which uses the LLM endpoint and key (or `OPENAI_API_KEY` / `OPENAI_BASE_URL` if you set those yourself) |
| `OCR_PROVIDER` | `off`; local `tesseract` | OCR | `off`, `tesseract` (local binary, fast, accurate boxes; installed in the Docker image) or `llm` (vision model on the LLM endpoint: good text, vertical positions off by about 30%) |
| `OCR_MODEL`, `OCR_LANG`, `OCR_MAX_PAGES`, `OCR_DPI`, `OCR_TIMEOUT_SECONDS`, `OCR_WORKERS`, `OCR_MIN_TEXT_QUALITY` | `-`, `eng`, per engine (600 tesseract, 20 llm), `150`, `90`, `3`, `0.9` | OCR | vision model for `llm`; tesseract language codes (each needs its pack: `tesseract-ocr-<code>`); limits and the text-quality threshold below which a page is re-read |
| `ADMIN_TOKEN` | empty | access | see below |
| `SETTINGS_FILE` | `backend/data/settings.json` | access | where the Settings page saves |
| `BIND_ADDRESS`, `BACKEND_PORT`, `FRONTEND_PORT`, `PUBLIC_API_URL` | `127.0.0.1`, `8000`, `3000`, `http://localhost:8000` | Docker | published ports; the URL the browser uses for the API |

The complete list with comments is in [`.env.example`](.env.example) (Docker) and [`backend/.env.example`](backend/.env.example) (no Docker).

### Settings API and access

`GET /api/settings` returns the effective configuration with the source of each item (keys appear only as `configured` and `last4`). `PUT /api/settings` saves a preset and per-provider overrides (`null` removes an override). `POST /api/settings/test` probes each provider and reports status and latency: `GET /models` for the LLM, a real `/embeddings` call, ComfyUI `/system_stats`, and for OCR whether the `tesseract` command exists and which language packs are installed. All three accept requests only from this machine (no reverse-proxy headers, and a browser origin must be an allowed frontend). To use them remotely set `ADMIN_TOKEN` and send `Authorization: Bearer <token>`; the Settings page asks for it. Keys are stored in `settings.json` (mode 0600, git-ignored).

### Local models (checked against the [Ollama library](https://ollama.com/library) at the time of writing)

Quantised models take roughly 0.6 GB of memory per billion parameters plus room for the context, so these sizes are approximate.

| Machine | Text model | Embedding model |
|---|---|---|
| 8 GB RAM or VRAM | `qwen3:4b` or `gemma4:e4b` | `qwen3-embedding:0.6b` or `nomic-embed-text` |
| 16 GB (default) | `qwen3:8b`, `qwen3.5:9b` | `qwen3-embedding:0.6b` |
| 24 GB or more, or Apple silicon with 32 GB+ | `gpt-oss:20b`, `qwen3.6:27b` | `qwen3-embedding:4b` |

Structured output matters here: ZoomerSpan asks for strict JSON, which Ollama, LM Studio, llama.cpp and vLLM enforce with `json_schema`. Small models still produce weaker stories and quizzes than hosted ones; use the largest that fits. Images: the ComfyUI provider drives a Qwen-Image-2.1 Turbo workflow and needs a GPU (see [visual-engine setup](backend/app/visuals/README.md) for the model files); without one (or when ComfyUI is unreachable) panels fall back to clearly labelled placeholders, or set `IMAGE_PROVIDER=openai` with your own `OPENAI_API_KEY` to draw with OpenAI while the text stays local.

### Preset examples

Ollama on the host, ComfyUI on the host (`backend/.env`, or just use the Settings page):

```sh
PROVIDER_PRESET=local
# ollama pull qwen3:8b && ollama pull qwen3-embedding:0.6b
EMBEDDING_BASE_URL=http://localhost:11434/v1   # omit to use BM25 search
```

LM Studio (start its local server, load a model): `LLM_BASE_URL=http://localhost:1234/v1`, `LLM_TEXT_MODEL=<model id shown in LM Studio>`. llama.cpp server: `llama-server -m model.gguf --port 8080`, then `LLM_BASE_URL=http://localhost:8080/v1`. vLLM: `vllm serve <model> --port 8001`, then `LLM_BASE_URL=http://localhost:8001/v1` (vLLM's default port 8000 is the ZoomerSpan API).

Inside Docker, `localhost` is the container. Reach a server on your machine with `host.docker.internal`, for example `LLM_BASE_URL=http://host.docker.internal:11434/v1` and `COMFYUI_URL=http://host.docker.internal:8188`; the bundled Ollama profile uses `http://ollama:11434/v1`. Bind servers on the host to an address Docker can reach (Ollama: `OLLAMA_HOST=0.0.0.0`).

Gateway:

```sh
PROVIDER_PRESET=gateway
LLM_BASE_URL=https://your-gateway.example/v1
LLM_API_KEY=...            # set it on the Settings page instead if you prefer
LLM_TEXT_MODEL=<model id from the gateway>
```

OpenAI: `PROVIDER_PRESET=cloud` and `LLM_API_KEY=...`.

## Run the visual engine

See [visual-engine setup and integration](backend/app/visuals/README.md).

## The problem

Traditional learning material often struggles to hold attention, especially for people who find text-heavy formats hard going. Yet the same person can read 300 chapters of a manga in a few days, pulled along by story, visuals and curiosity.

**What if learning worked the same way?** The goal is to make people curious enough to learn voluntarily rather than forcing them to study.

## How it works

1. **Upload** a textbook chapter or lecture material.
2. **Extract** the key concepts, definitions and the order they depend on each other.
3. **Script** a story: recurring characters, meaningful dialogue, real-world examples, with the concepts driving the plot.
4. **Draw** it as manga pages or a vertical-scroll manhwa.
5. **Check** understanding with interactive questions along the way.

## Planned features

- **Recurring characters** that carry across chapters
- **Genres by interest:** pick the kind of story you want to learn through
- **Personalized storylines** that adapt to the learner
- **Interactive questions** woven into the narrative
- **Study audio:** a mini player for Spotify, YouTube or mp3 background music that ducks under read-aloud narration

## First milestone (proposed)

One chapter in, one short comic out:

- [ ] Upload a single chapter (PDF or text)
- [ ] Produce a concept list the user can review
- [ ] Generate a script and a few pages with two consistent characters
- [ ] End with a short quiz
- [ ] Compare comprehension and one-week recall against reading the original text

## What we hope to improve

Engagement, accessibility, comprehension and long-term retention. These are hypotheses to test with real learners, not proven results.

## Open questions

| Area | Question |
|---|---|
| Accuracy | How do we catch facts the model distorts or invents for the sake of the story? Can every concept be traced back to its source page? |
| Learning value | Does the story aid learning, or distract from it? How much narrative is too much? |
| Consistency | How do characters and art style stay stable across many panels and chapters? |
| Copyright | What may users upload, and can generated adaptations be shared? |
| Accessibility | Comics are visual: how do we serve screen-reader, low-vision and dyslexic users? |
| Cost and speed | Image generation per chapter is expensive and slow. What can be cached, reused or generated on demand? |
| Privacy and safety | If minors use it, what data do we keep and how is content moderated? |

## Backend quick start (Windows PowerShell)

Requires Python 3.12+ (tested with 3.12). From the repository root:

```powershell
py -3.12 -m venv backend/.venv
& ./backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
Copy-Item backend/.env.example backend/.env
& ./backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

If `backend/.env` already exists, keep it and edit it instead of overwriting. No virtual-environment activation or PowerShell execution-policy change is necessary. On macOS/Linux, use `python3 -m venv backend/.venv` and `backend/.venv/bin/python` for the equivalent commands.

Backend: <http://localhost:8000>. API docs: <http://localhost:8000/docs>. Health: <http://localhost:8000/api/health>. Default frontend origin: <http://localhost:3000>. The server loads `backend/.env`; existing shell environment variables take precedence.

Default `APP_MODE=demo` requires **no API key** and never calls the AI or visual modules. Runtime paths resolve relative to `backend/`, regardless of the working directory: database `data/zoomerspan.db`, media `media/`, private agent cache `data/agent_cache/`. SQLite and media survive restart. Do not commit these directories or real `.env` files.

| Configuration | Default | Purpose |
| --- | --- | --- |
| `APP_MODE` | `demo` | `demo` or `live` |
| `DATABASE_URL` | `sqlite:///data/zoomerspan.db` | SQLite location; relative path anchored to backend |
| `MEDIA_DIR` | `media` | Dedicated image directory, never the project/upload/private-cache root |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated frontend origins; add `http://127.0.0.1:3000` if needed |
| `GENERATION_TIMEOUT_SECONDS` | `90` | Timeout per external text call |
| `VISUAL_TIMEOUT_SECONDS` | `120` | Timeout for the whole renderer call |
| `AGENT_CACHE_DIR` | `data/agent_cache` | Private unvalidated agent-result cache |
| `AGENT_CACHE_ENABLED` | `true` | Enable replay for identical calls |
| `AGENT_CACHE_NAMESPACE` | `v5-story-en` | Bump after any agent prompt/schema/model change (story prompt v5: all learner text in English, quotes verbatim; v4: story arc, bible, arc_beat; v3: output_language rules; v2: source quotes, emphasis, segments; also after changing the quiz prompts in `agents/quiz.py`) |
| `QUIZ_PASS_THRESHOLD` | `0.7` | Section quiz pass mark (0-1); progress uses the same value (x100) unless a document overrides `pass_score` |

## Complete no-key demo

Use the original lesson at [`backend/tests/fixtures/renewable_energy.txt`](backend/tests/fixtures/renewable_energy.txt). Fixed demo stories only support this lesson, `fantasy` and `beginner`; other documents can be uploaded but receive a clear error on demo generation. This avoids presenting unrelated fixed content as an adaptation of the learner's upload.

With the server running, open another PowerShell window at the repository root:

```powershell
# curl.exe works in Windows PowerShell 5.1 and PowerShell 7; the file field must be named file.
$document = curl.exe -sS -F "file=@backend/tests/fixtures/renewable_energy.txt" http://localhost:8000/api/upload | ConvertFrom-Json
$generateBody = @{ document_id = $document.document_id; genre = 'fantasy'; difficulty = 'beginner' } | ConvertTo-Json
$chapter = Invoke-RestMethod http://localhost:8000/api/generate -Method Post -ContentType 'application/json' -Body $generateBody
$chapter | ConvertTo-Json -Depth 20

# Wrong answer (0): receive "One Hour at a Time", a remedial four-panel chapter.
$wrongBody = @{ chapter_id = $chapter.chapter_id; quiz_id = $chapter.quiz.id; selected_index = 0 } | ConvertTo-Json
$wrong = Invoke-RestMethod http://localhost:8000/api/answer -Method Post -ContentType 'application/json' -Body $wrongBody
$wrong | ConvertTo-Json -Depth 20

# Correct answer to the ORIGINAL chapter (1): receive "Beyond the Lantern Bridge".
$rightBody = @{ chapter_id = $chapter.chapter_id; quiz_id = $chapter.quiz.id; selected_index = 1 } | ConvertTo-Json
$right = Invoke-RestMethod http://localhost:8000/api/answer -Method Post -ContentType 'application/json' -Body $rightBody
$right | ConvertTo-Json -Depth 20
```

Both responses contain a complete `next_chapter`; use its own ID and quiz for further answers. `mastery` is only the latest 0/1 answer result per document/concept, not a validated ability score. The demo's images are `null`, visual mode is `placeholder`, and academic validation is honestly `not_run`. Render text/dialogue/alt text without images. A public sample for frontend development is [`chapter.public.json`](backend/app/services/fixtures/chapter.public.json).

Uploads accept UTF-8 TXT or a text-based PDF up to **50 MiB** (`MAX_UPLOAD_MB`) and **600 pages** (`MAX_PDF_PAGES`); a whole textbook is extracted at upload (about 2 s for 232 pages) into pages, Module/Lesson sections, figures with captions and figure references. `page_count` is the original total and `truncated` flags a page or time limit. Scanned PDFs (no text layer) are rejected and garbled pages carry a low `text_quality`; there is no OCR. Generation is per section. This local single-learner MVP does not implement authentication.

## Accounts (optional)

Off by default: `AUTH_ENABLED=false` keeps the anonymous `X-Learner-Id` flow exactly as before, so local and personal use need nothing. Set `AUTH_ENABLED=true` in `backend/.env` to let learners sign up at `/signup` and log in at `/login` (email + password, Argon2 hashes, httpOnly `SameSite=Lax` session cookie, failed-login rate limit). Their shelf, progress and XP then follow the account across devices, and whatever the browser did anonymously is merged into the account at login (idempotent). Behind HTTPS also set `AUTH_COOKIE_SECURE=true`. Routes: `POST /api/auth/register|login|logout`, `GET /api/auth/me`.

## Backend tests

```powershell
& ./backend/.venv/Scripts/python.exe -m pytest backend/tests -q
```

Tests use temporary SQLite databases, locally created PDFs and fake async agents/renderers. No paid calls or keys are used. They exercise upload → generation → both answer branches, private-field filtering, restart persistence, PDF page numbering/truncation, invalid requests, validation correction limits, saved answers after continuation failure, timeouts and fallback behavior.

## Live integration

See [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md) for the HTTP contract and [`docs/BACKEND_HANDOFF.md`](docs/BACKEND_HANDOFF.md) for precise teammate interfaces and feedback payloads. Task 2 and Task 3 have now been synchronized from main; backend requirements include their dependencies. The services adapter accepts both current and earlier Task 2 return shapes. Configure keys only in server environment and then set `APP_MODE=live`:

```powershell
& ./backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
# Edit backend/.env: APP_MODE=live, OPENAI_API_KEY=<your private key>.
& ./backend/.venv/Scripts/python.exe -m pytest backend/tests backend/app/agents/test_agents.py backend/app/visuals/test_visuals.py -q
```

Missing text modules produce a clear 503; image failures preserve validated text with placeholders. Live text failures never silently switch to the demo. Each failed academic check permits one correction; a second failure publishes no chapter. The current Task 2 extractor limits processed text to 60,000 characters; use short lessons. Provider generation was tested only with fake responses, without paid API calls.

Only the dedicated media directory is served at `/media`. Frontend must resolve relative image URLs against `http://localhost:8000`, not its own Next.js origin. Task 3's existing food-chain fixture remains separate from the energy demo. No frontend files, AI agent files or visual engine files are owned or replaced by Task 1.

## Live LLM through the gateway (DeepSeek)

For local live tests, text generation goes through our own LLM gateway (`llm.lishuyu.app`, OpenAI-compatible, base `https://api.lishuyu.app/llm/v1`) with DeepSeek, not paid OpenAI. The gateway has no `/responses` for DeepSeek, so use the chat style; strict `json_schema` output works there.

```sh
# backend/.env (gitignored). Use your own key, never commit it.
LLM_API_KEY=<your gateway key>
LLM_BASE_URL=https://api.lishuyu.app/llm/v1
LLM_TEXT_MODEL=deepseek/deepseek-flash
LLM_API_STYLE=chat
APP_MODE=live
```

- `LLM_*` override `OPENAI_*` for text agents only; images keep using `OPENAI_API_KEY`/`OPENAI_IMAGE_MODEL` (no key means placeholder images). Without `LLM_*` the default stays OpenAI Responses.
- Models available to a key: `GET /llm/v1/models` with the key. DeepSeek: `deepseek/deepseek-flash` (cheap, used for tests), `deepseek/deepseek-v4-pro`. `LLM_RESPONSE_FORMAT=json_object` is the fallback if a provider rejects `json_schema`.
- Embeddings (knowledge layer) work through the same key: `EMBEDDING_BASE_URL=https://api.lishuyu.app/llm/v1`, `EMBEDDING_MODEL=openai/text-embedding-3-small` (1536-d), `EMBEDDING_API_KEY=<same key>`. DeepSeek has no embeddings endpoint.
- Cache keys include style, base URL, model and prompt, so switching provider never reuses another model's answers. Raw responses are saved under `AGENT_RAW_DIR` (`backend/app/agents/.raw/` by default) before parsing.
- One full chapter (extract, story, validate) takes about 30 s and costs about $0.01 on `deepseek-flash`; keep `GENERATION_TIMEOUT_SECONDS` at 90 or more.
- Get a key: ask the gateway admin, or create one at `https://llm.lishuyu.app/keys` (New). Set the model whitelist to `deepseek/*` plus `openai/text-embedding-3-small` and a small daily limit, for example $3. Check it with `curl -H "Authorization: Bearer $LLM_API_KEY" https://api.lishuyu.app/llm/api/me`.

## AI agents

Setup and integration: [backend/app/agents](backend/app/agents/README.md).
