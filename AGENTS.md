# AGENTS.md

Instructions for every coding agent and teammate working on ZoomerSpan. See `README.md` for the idea.

## Deadline

Hackathon submission **and presentation: 3:30 PM Eastern**. Check the clock (`date`) before starting a task. A working demo beats a complete product.

| By | Goal |
|---|---|
| 2:45 PM | Feature freeze: the demo path works end to end |
| 3:00 PM | Only demo-breaking fixes; slides done; backup screenshots or recording saved |
| 3:15 PM | Rehearsed, everything pushed, submission ready |

## Tasks and branches

| Issue | Area | Branch | Owns |
|---|---|---|---|
| #1 | Backend, database, integration | `feature/backend-core` | `backend/app/` (except below), shared schemas |
| #2 | AI agents | `feature/ai-agents` | `backend/app/agents/` |
| #3 | Visual engine | `feature/visual-engine` | `backend/app/visuals/`, `assets/demo/` |
| #4 | Frontend | `feature/frontend` | `frontend/` |

Read your issue (`gh issue view <n>`) before starting. P0 first; skip P1 until the whole demo path works.

**The API contract comes first.** `backend/app/schemas.py` and one sample chapter JSON unblock all four tasks: land them on `main` early, and announce any later change.

## Always commit and push

Unpushed work does not exist for the team.

- Work on your task's branch: `git switch feature/<name>` (add `-c` to create it).
- **Commit and push after every small working change**, without asking. Aim for at least every 15 minutes.
- First push: `git push -u origin HEAD`.
- Sync often: `git fetch && git merge origin/main`.
- **Merge into `main` early and often** through a PR (`gh pr create --fill`, then `gh pr merge --merge`) as soon as a piece works. Do not wait for review or for the whole task. Merged branches are deleted (`gh pr merge --merge --delete-branch`; the repo's auto-delete setting also needs an owner to enable it). To keep working, branch from the latest `main` or push the same branch name again.
- First integration of all four parts into `main` by **2:30 PM**.
- Stage only the files you changed (`git add <paths>`).
- Commit message: `<type>: <description>` (`feat`, `fix`, `docs`, `chore`, `refactor`).

## Do not break each other

- **CI only advises; it never blocks a push or merge.** After you merge, check the result (`gh run list --branch main`); whoever broke a test fixes it. Workflow: `.github/workflows/ci.yml`; the e2e smoke test is `e2e/` (`cd e2e && pnpm install && pnpm test`).
- `main` must always run. If unfinished work would break it, hide it behind a flag or keep it out of the demo path.
- Stay inside the paths your task owns; ask the owner before editing anything else.
- Resolve conflicts by keeping both people's intent. Ask the author if unsure.
- **Never** force push, `git reset --hard` shared history, or discard changes you did not make.

## Secrets

The repo is **public**. API keys live in `.env` (gitignored) and are read from environment variables. Never commit, log or paste a key. List required variable names in `.env.example`.

## Local live LLM tests

Live tests use our gateway with DeepSeek, not paid OpenAI: in `backend/.env` set `LLM_API_KEY` (your own key), `LLM_BASE_URL=https://api.lishuyu.app/llm/v1`, `LLM_TEXT_MODEL=deepseek/deepseek-flash`, `LLM_API_STYLE=chat`, `APP_MODE=live`. Embeddings: `EMBEDDING_BASE_URL` (same URL), `EMBEDDING_MODEL=openai/text-embedding-3-small`, `EMBEDDING_API_KEY` (same key). Request a key from the gateway admin or create one at `https://llm.lishuyu.app/keys`; details in the README section "Live LLM through the gateway". Never commit or paste a key.

## Build rules

- Scope: one chapter in, a few comic pages and a short quiz out. Anything else waits.
- Use the simplest stack that demos; no new infrastructure after the first hour.
- Log each pipeline step (input, model call, output, errors) so failures can be debugged fast.
- Save raw paid API responses to disk before parsing, and cache them so the demo can run offline.
- Keep one pre-generated example chapter in the repo as the fallback if live generation fails.
- Only use source text we are allowed to publish.
- Add a one-line entry to `CHANGELOG.md` (Keep a Changelog format) for each user-visible change.
- Document how to install and run in `README.md` as soon as there is code.

## Commands

Run from the repository root. Python 3.12+. README.md has the Windows PowerShell equivalents.

```sh
uv venv backend/.venv && source backend/.venv/bin/activate
uv pip install -r backend/requirements.txt     # covers backend, agents and visuals
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

python -m pytest backend/tests -q                                          # backend
python -m unittest backend.app.agents.test_agents backend.app.visuals.test_visuals   # agents, visuals
python -m pytest backend/tests/test_api.py::test_health_and_cors -q        # one backend test
python -m unittest backend.app.visuals.test_visuals.VisualTests.test_pydantic_input  # one module test

python -m backend.app.agents.demo      # offline; --live is paid
python -m backend.app.visuals.demo     # offline; --live is paid
```

Python tests run offline with fake clients. No Python linter or formatter is configured.

Frontend (Node 20.9+, pnpm; run in `frontend/`, with the backend already started):

```sh
pnpm install
pnpm dev          # http://localhost:3000
pnpm lint
pnpm build        # the only type check; there are no frontend tests
```

Read `frontend/AGENTS.md` before editing the frontend: this Next.js version differs from older ones.

## Architecture

FastAPI + SQLite backend in `backend/app/`. HTTP contract: `docs/API_CONTRACT.md`; module interfaces and feedback payloads: `docs/BACKEND_HANDOFF.md`.

Flow: `/api/upload` (parse TXT/PDF, first 5 pages) → `/api/generate` → `/api/answer` (grade, commit the attempt, then generate a remedial or advanced next chapter). `services/pipeline.py` runs: extract concepts → write story → validate → at most one correction → render images. `main.py` saves the chapter.

- **Two modes** (`APP_MODE`). `demo` (default) needs no key, never imports `agents/` or `visuals/`, and only accepts `backend/tests/fixtures/renewable_energy.txt` with `fantasy` / `beginner`. `live` never falls back to demo text; image failures alone fall back to placeholders.
- **Adapters** (`services/adapters.py`) are the only link to `agents/` and `visuals/`: lazy imports, async functions, timeouts, JSON-compatible dicts.
- **Private vs public data.** `Draft` holds `image_prompt`, `correct_index` and `explanation`. Responses go through the allowlist `schemas.public_chapter`; a new public field must be added there. `agents/` has its own `schemas.py` and `public_chapter`, which the backend does not use.
- **Constraints are enforced twice** and must stay compatible: `agents/story.py::structure_errors` (4–6 panels with ids `p1…`, 3–4 quiz options) and `backend/app/schemas.py` plus `pipeline.validate_*` (verbatim source excerpt, known concept ids, characters unchanged across chapters).
- **Two caches replay live results:** `backend/data/agent_cache/` (backend; bump `AGENT_CACHE_NAMESPACE` after prompt or model changes) and `backend/app/agents/.raw/` (agents; raw responses and cache keyed by model, prompt, input and schema).
- **Imports differ by context:** the server imports `app.…`; module tests and demos import `backend.app.…`. Use relative imports inside `agents/` and `visuals/`.
- Only the server loads `backend/.env`; module demos need variables exported. Only `MEDIA_DIR` is served, at `/media`.
- `assets/demo/chapter.json` (visual fixture, food chain) is separate from the backend's energy demo and is not a public API chapter.
- **Frontend** is a multi-route app (`frontend/src/app/`). Backend calls go through `src/lib/` (`api.ts`, `api/`, `docs-api.ts`, `progress-api.ts`). `src/lib/types.ts` mirrors the API contract by hand, so change it together with `schemas.py`. `NEXT_PUBLIC_API_URL` and the backend's `CORS_ORIGINS` default to ports 8000 and 3000.
- **Mock fallback:** `src/lib/mode.ts` switches to mock data when `GET /api/documents` fails (`NEXT_PUBLIC_MOCK_BACKEND=off` forces the real backend). Confirm the mode before trusting or presenting what the UI shows.
- **Add-on modules** in `backend/app/`: `jobs/` (background generation with SSE), `knowledge/` (concept wiki, graph, search), `progress/`, `visuals/cast*` (character picker). `jobs/` and `knowledge/` have their own READMEs.
- **Demo path:** upload the sample lesson from the library page, then generate, read and answer.
