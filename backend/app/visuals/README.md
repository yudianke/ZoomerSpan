# Visual engine (Task 3)

Run commands from the repository root. Requires Python 3.10+.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r backend/app/visuals/requirements.txt
python -m backend.app.visuals.demo
python -m unittest backend.app.visuals.test_visuals -v
```

The default demo runs offline using four original generated illustrations.
For paid live rendering, export `OPENAI_API_KEY` locally, then run:

```sh
python -m backend.app.visuals.demo --live
```

Configuration is in `.env.example` alongside this file. Environment variables
must be exported or loaded by the backend; this module does not load dotenv.
`VISUAL_MODE=auto` calls the provider only when a key exists. `demo` disables
provider calls. `OPENAI_IMAGE_MODEL` defaults to `gpt-image-2` and is configurable.

## Local ComfyUI provider (free)

`IMAGE_PROVIDER=comfyui` with `COMFYUI_URL=http://<host>:8188` (and `APP_MODE=live` for cast portraits)
renders every panel and cast portrait on a ComfyUI server running Qwen-Image-2.1 Turbo instead of the
paid OpenAI API. `comfyui.py` mimics the `images.generate` / `images.edit` calls of the OpenAI client,
so the cache, raw-response storage, cast references and placeholder fallback work unchanged. Reference
images are attached natively through the model's edit conditioning (`TextEncodeQwenImage21`).
Unreachable server, rejected workflow, execution error or timeout (`VISUAL_TIMEOUT_SECONDS`) fall back
to the labeled placeholder and log the error type. Cache keys include the model name, so switching
provider never reuses the other provider's art. Default `IMAGE_PROVIDER=openai` is unchanged.
Tuning env vars (`COMFYUI_UNET`, `COMFYUI_STEPS`, `COMFYUI_REF_RESOLUTION`, ...) are in `.env.example`.

## Backend integration

```python
from app.visuals import render_panels
from app.visuals.storage import DEFAULT_MEDIA_ROOT
from fastapi.staticfiles import StaticFiles

DEFAULT_MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
app.mount('/media', StaticFiles(directory=DEFAULT_MEDIA_ROOT), name='media')
result = await render_panels(draft, chapter_id)
for panel in draft['panels']:
    panel['image_url'] = result['images'][panel['id']]
draft['visual_mode'] = result['visual_mode']
```

When setting `VISUAL_MEDIA_ROOT`, mount that same directory instead. Raw paid
responses are stored in its sibling `visual_raw/`, never in the public mount.
Keep both directories out of git. For frontend on a separate origin, prepend
the backend origin to relative `/media/...` URLs.

Input: dict or Pydantic model with `characters` (id, name, description),
`visual_style` (`manhwa` or `manga`, defaults to manhwa), and 1–6 `panels`
(id, scene, image_prompt). All IDs are validated before filesystem access.
Dialogue and alt text stay in the draft and are rendered separately by the UI.

Output preserves the required `images` mapping and adds `panel_modes` and
sanitized `errors`. `visual_mode` is `live`, `cached`, `placeholder`, or `mixed`.
Show the overall mode and each panel's mode in the UI; do not present fallback
art as live. Character consistency is guided by identical character prompts
and by editing against the first successfully rendered panel; it is not guaranteed.
Cache keys include model, style, characters and scene prompts. Cached successful
images can be used without an API key. Placeholders are never cached as art.

The demo art is reused only when the input cast, panels and style match the
bundled chapter exactly. Unrelated chapters get clearly labeled placeholders
if generation fails. This avoids displaying water art for another subject.
Each request has a configurable timeout (90s default), no automatic paid
retries, and sequential generation. Provider failures are logged by exception
type without keys, source text or raw error messages. Local storage failures
propagate so the backend can report an infrastructure error.

## Panel format

Panels are landscape yonkoma frames (about 3:2 on OpenAI, 4:3 on ComfyUI). Override with `PANEL_WIDTH` and
`PANEL_HEIGHT`; the size is part of the cache key. A panel with a `beat` (or `arc_beat`) of `ki`, `sho`, `ten`
or `ketsu` gets a composition hint (`ten` asks for a more dramatic angle); panels without one get none.

## Speed (ComfyUI, measured on n8)

Each panel carries only the portraits of characters named in its scene, image prompt, alt text or (failing that)
dialogue speakers, at most `CAST_MAX_REFS` (3); a panel with nobody in it is plain text-to-image. Measured per
four-panel strip: 25 s with `COMFYUI_REF_RESOLUTION=768`, 19 s at 512, 17 s at 512 with `COMFYUI_STEPS=6`
(new defaults; quality was comparable, samples in `/tmp/zs-cast-ref-compare/`). `PANEL_CONCURRENCY=2` was slower
(33 s) on the single GPU, so panels render in order (strip 1 first) with the default of 1. Steps and reference
resolution are part of the cache key.

## Cast (fixed characters and art style per document)

Each document has one cast of 2-4 characters (name, appearance, colors, personality, catchphrase), an art
style (`manga` B&W Japanese, `manhwa` color webtoon, `comic` American) and a genre (`adventure`, `mystery`,
`school`, `scifi`, `fantasy`), stored in the `cast_documents` and `cast_characters` SQLite tables.

- `GET/PUT /api/documents/{id}/cast`: GET creates a default cast on first use; PUT replaces `style`, `genre`
  and/or `characters` (omitted fields are kept; editing a character's look marks its portrait `ref_stale`).
- `POST /api/documents/{id}/cast/regenerate`: body `{"character_id": "..."}` redraws that portrait;
  empty body draws every missing or stale one.
- Each character gets one reference portrait (`media/cast/{document_id}/`), made through `images.generate`
  with `OPENAI_IMAGE_MODEL` (`CAST_REF_QUALITY`, default `medium`). Every panel then calls `images.edit`
  with the portraits of the characters named in that panel as the `image` list (gpt-image-2 accepts several
  input images on the edit endpoint). Panel cache key = model + prompt + hashes of the reference images.
- Offline (`APP_MODE=demo`, `VISUAL_MODE=demo`, or no key) portraits are palette-colored placeholders and
  no paid call is made. The pipeline uses a document's cast once it exists (opening or editing it creates
  it); set `CAST_ENABLED=false` to ignore casts. Per-image time and token usage are logged.

## Hand-drawn SVG placeholders (`sketch.py`)

Whenever real art is unavailable (`APP_MODE=demo`, no image provider, a failed or timed-out provider call, a cast
portrait that cannot be drawn live) the app draws a **sketchy SVG** instead of a flat block. It is generated in
pure Python (no new dependency) from the panel itself:

- `render_panel_svg(panel, cast, style, seed=None, index=None)`: an 800x600 cell (4:3, one cell of a four-cell strip) with
  wobbly double-line strokes plus an `feTurbulence`/`feDisplacementMap` filter, stick-figure characters (hair, hair colour,
  skin, outfit, glasses, goggles, scarf, backpack, hair clip, robot/fox/dragon shapes read from the cast's `appearance`
  and `palette`), speech bubbles with the real dialogue (word wrap, `emphasis` terms in bold red, at most 2 bubbles per
  cell, tail to the speaker), props from scene keywords (sun, moon, cloud, rain, tree, plant, water, fish, frog, bird,
  insect, animal, flask, microscope, book, mountain, tower, bridge, lightbulb, clock, house, planet, board, apple, heart),
  speed lines and a key-term ribbon. The strip beat (`panel['beat']` or `arc_beat`, else `index % 4`, else the number in a
  `p<N>` id; `ki/sho/ten/ketsu`) shapes the picture: `ten` gets focus lines, an impact burst and a "!" mark, `ketsu`
  a face close-up of the last speaker.
- `render_character_svg(character, seed=None, style=None)`: a square full-body reference sketch (cast portrait placeholder).
- Style follows the cast: `manga` is black and white with screentone fills, `manhwa` and `comic` use flat colour
  (`comic` adds halftone dots and bolder lines). Unknown styles fall back to `manhwa`.
- Deterministic: the same panel id (plus optional `seed`) always gives the same bytes; a character's look depends only on
  its own id/name/appearance/palette, so it is identical in every panel and in its portrait.
- Safe and accessible: all text is XML-escaped and stripped of control characters; the output never contains script,
  links, images or `foreignObject`. The root has `role="img"`, a `<title>` (the panel `alt_text`) and a `<desc>` with scene
  and the full dialogue. Missing or malformed panel/cast fields fall back to defaults instead of raising.

Placeholder paths: `render_panels` (provider failure, demo mode without a bundled asset, no provider; writes
`/media/<chapter>/<panel>.svg` and removes a stale `.webp`), `VisualGateway` in `services/adapters.py` (renderer crash or
unusable image; the pipeline's demo mode also calls `VisualGateway.sketch`), and `cast_refs.placeholder_portrait`
(`/media/cast/<doc>/<id>-<hash>.svg`; sketch portraits are never attached as reference images). StaticFiles serves them as
`image/svg+xml`; the frontend shows them in a plain `<img>`. `visual_mode` stays `placeholder`: sketches are never
presented as live art. Preview: `python -m backend.app.visuals.sketch_samples [dir]` writes sample panels, portraits and an
`index.html` (default `/tmp/zs-svg-samples`).

## References

[OpenAI Images API](https://developers.openai.com/api/docs/guides/image-generation)

`assets/demo/chapter.json` includes an internal quiz answer for testing. The
backend must strip `correct_index` and `explanation` from public chapter responses.
