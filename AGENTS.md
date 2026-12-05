# AGENTS.md

Instructions for every coding agent and teammate working on ZoomerSpan. See `README.md` for the idea.

## Deadline

Hackathon submission **and presentation: 3:30 PM Eastern**. Check the clock (`date`) before starting a task. A working demo beats a complete product.

| By | Goal |
|---|---|
| 2:45 PM | Feature freeze: the demo path works end to end |
| 3:00 PM | Only demo-breaking fixes; slides done; backup screenshots or recording saved |
| 3:15 PM | Rehearsed, everything pushed, submission ready |

## Always commit and push

Several people and agents push to `main` at the same time. Unpushed work does not exist for the team.

- **Pull before you start:** `git pull --rebase`.
- **Commit and push after every small working change**, without asking. Aim for at least every 15 minutes.
- Push straight to `main`: `git pull --rebase && git push`. No PRs.
- If the push is rejected, pull with rebase again and retry.
- Stage only the files you changed (`git add <paths>`); commit before pulling if your tree is dirty.
- Commit message: `<type>: <description>` (`feat`, `fix`, `docs`, `chore`, `refactor`).

## Do not break each other

- `main` must always run. If unfinished work would break it, hide it behind a flag or keep it out of the demo path.
- Say which files or feature you are taking before you start; keep files small and one owner at a time.
- Resolve conflicts by keeping both people's intent. Ask the author if unsure.
- **Never** force push, `git reset --hard` shared history, or discard changes you did not make.

## Secrets

The repo is **public**. API keys live in `.env` (gitignored) and are read from environment variables. Never commit, log or paste a key. List required variable names in `.env.example`.

## Build rules

- Scope: one chapter in, a few comic pages and a short quiz out. Anything else waits.
- Use the simplest stack that demos; no new infrastructure after the first hour.
- Log each pipeline step (input, model call, output, errors) so failures can be debugged fast.
- Save raw paid API responses to disk before parsing, and cache them so the demo can run offline.
- Keep one pre-generated example chapter in the repo as the fallback if live generation fails.
- Only use source text we are allowed to publish.
- Add a one-line entry to `CHANGELOG.md` (Keep a Changelog format) for each user-visible change.
- Document how to install and run in `README.md` as soon as there is code.
