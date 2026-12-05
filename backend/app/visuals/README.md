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

## References

[OpenAI Images API](https://developers.openai.com/api/docs/guides/image-generation)

`assets/demo/chapter.json` includes an internal quiz answer for testing. The
backend must strip `correct_index` and `explanation` from public chapter responses.
