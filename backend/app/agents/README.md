# AI agents (Task 2)

From the repository root (Python 3.10+):

```sh
uv venv && source .venv/bin/activate
uv pip install -r backend/app/agents/requirements.txt
python -m backend.app.agents.demo            # offline: prints the sample output shape
python -m backend.app.agents.demo --live     # paid: needs OPENAI_API_KEY (or LLM_API_KEY, below) exported
python -m unittest backend.app.agents.test_agents -v
```

## Backend integration

```python
from app.agents import (AgentError, extract_knowledge, generate_chapter,
                        validate_chapter, personalize, public_chapter)

knowledge = await extract_knowledge(pages)   # ["text", ...] or [{"page": 1, "text": ...}]
draft = await generate_chapter(knowledge, "adventure", "beginner")
report = await validate_chapter(pages, knowledge, draft)
if report["status"] == "failed":                     # regenerate once, then validate again
    draft = await generate_chapter(knowledge, "adventure", "beginner",
                                   feedback=report["correction_instructions"])
response = public_chapter(draft)             # strips the answer key
result = await personalize(draft, selected_index)  # keep draft server-side
```

- `knowledge` is a list of concepts, each with a `learning_objective`.
- The backend calls these agents when `APP_MODE=live` (see `docs/BACKEND_HANDOFF.md`).
- `draft` has the fields of `assets/demo/chapter.json` and can go to `render_panels`.
- `AgentError` means no live result: serve the demo chapter. `ValueError` means bad input.
- Settings are in `.env.example`; this module does not load dotenv.
- Raw responses and the cache live in `.raw/` (gitignored). Identical inputs reuse the cache.
- Gateway / DeepSeek: set `LLM_API_KEY`, `LLM_BASE_URL=https://api.lishuyu.app/llm/v1`, `LLM_TEXT_MODEL=deepseek/deepseek-flash`, `LLM_API_STYLE=chat`; they override `OPENAI_*`. `LLM_API_STYLE=responses` (default) uses the OpenAI Responses API; `chat` uses `/chat/completions` with `json_schema` (or `json_object` via `LLM_RESPONSE_FORMAT`) and one retry on invalid output. See the root README.

## Story grounding (learning-science fields)

`generate_chapter(..., pages=[{page, text, section_id?}])` cites the source. Additive panel fields:
`source`/`sources` (`{page, section_id, paragraph_id, quote, verified}`; the quote is a verbatim
15-40 word stretch of the cited page, repaired in code, `verified=false` means it was replaced),
`emphasis` (terms found verbatim in the dialogue), `role` (`pretraining|teach|summary`),
chapter `segments` and `story_summary`. At most 2 concepts, 4 lines and 80 words per panel.
`validate_chapter` re-checks every quote against its page (error) and emphasis terms (warning).
Helpers live in `grounding.py`. Changing the story prompt or schema: bump `AGENT_CACHE_NAMESPACE` (now `v5-story-en`: `LANGUAGE_RULES` is always appended).
The product language is English: `generate_chapter(..., output_language='en', keep_terms_in_source_language=True)` writes dialogue, captions and quiz in English whatever the source language; `source.quote` stays verbatim in the source language.


Context and fact check: `context.py` retrieves earlier-section passages and prerequisite concepts
(`app.knowledge`, optional; failures are logged and ignored) and `generate_chapter(..., earlier_story=[{section_id,
title, summary}])` carries the story so far. `validate_chapter` returns reviewer `panel_checks`
(`supported|partial|unsupported`, `decorative`): unsupported is an error, partial or decorative a warning.

Story arcs: `bible.py` plans the whole work once per document (`make_bible(title, sections, characters)`: logline,
main conflict, per-module arc, character arcs, foreshadowing) and keeps a code-maintained `progress`
(`update_bible`). `generate_chapter(..., story_bible=bible_view(...))` writes each lesson in `arc_beat`s ki, sho, ten,
ketsu with a chapter `arc` {module_arc_title, beat_summary, hook, planted/resolved_foreshadowing, character_growth}.
`services/story_bible.py` stores the bible (table `story_bibles`); `STORY_BIBLE_ENABLED=false` turns it off.
Character arcs live in the bible (`character_arcs`), not in the cast tables.

Yonkoma format: a lesson is `strip_count` (2-4, by concept count) strips of exactly 4 panels. `build_strips` (grounding.py)
assigns `strip_id`, `beat` and `arc_beat` (ki, sho, ten, ketsu) by position and `segments` mirrors `strips`.
Each panel has at most 2 bubbles of about 15 words. Public panel limit is 16.

Graceful validation: `revise_panels(concepts, draft, panel_ids, notes)` rewrites only the strips that contain the failing panels. The pipeline publishes after one correction round: `validation.status` is `warnings` if checks still fail, panels carry `issues`, and panels whose facts failed two rounds show only the source quote (`quote_only`, speaker "Textbook").

Staged story: `generate_opening` (title, characters, strip s1; cache step `story_open`) then `generate_chapter_rest(..., opening)` (strips 2-N, `story_summary`, `arc`, quiz; step `story_rest`) return the same chapter as `generate_chapter`. The pipeline reports the opening panels as soon as the first call returns and falls back to the single call on failure.
