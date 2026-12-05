"""Async image engine. No database or FastAPI dependency required."""
import asyncio
import base64
import hashlib
import json
import logging
import os
from pathlib import Path
from .prompts import panel_prompt
from .storage import DEFAULT_MEDIA_ROOT, DEMO_ROOT, atomic_write, identifier, optimize, placeholder

log = logging.getLogger(__name__)

async def render_panels(draft, chapter_id, *, client=None, media_root=None):
    """Render a dict/Pydantic chapter; return panel URLs and truthful provenance.

    VISUAL_MODE=auto uses live generation when a key exists; demo never calls API.
    API client injection allows offline tests. Failures never cache placeholders as art.
    """
    if hasattr(draft, 'model_dump'):
        draft = draft.model_dump(mode='json')
    chapter_id = identifier(chapter_id)
    panels = draft.get('panels', [])
    if not isinstance(panels, list) or not 1 <= len(panels) <= 6:
        raise ValueError('A chapter must contain 1-6 panels')
    ids = [identifier(p['id']) for p in panels]
    if len(set(ids)) != len(ids):
        raise ValueError('Panel IDs must be unique')
    prompts = [panel_prompt(draft, p) for p in panels]
    mode = os.getenv('VISUAL_MODE', 'auto')
    if mode not in ('auto', 'live', 'demo'):
        raise ValueError('VISUAL_MODE must be auto, live or demo')
    model = os.getenv('OPENAI_IMAGE_MODEL', 'gpt-image-2')
    timeout = float(os.getenv('VISUAL_TIMEOUT_SECONDS', '90'))
    if timeout <= 0:
        raise ValueError('VISUAL_TIMEOUT_SECONDS must be positive')
    root = Path(media_root or os.getenv('VISUAL_MEDIA_ROOT', str(DEFAULT_MEDIA_ROOT))).resolve()
    folder = root / chapter_id
    owned_client = False
    if client is None and mode != 'demo' and os.getenv('OPENAI_API_KEY'):
        from openai import AsyncOpenAI
        client = AsyncOpenAI(timeout=timeout, max_retries=0)
        owned_client = True
    demo = json.loads((DEMO_ROOT / 'chapter.json').read_text()) if (DEMO_ROOT / 'chapter.json').exists() else {}
    demo_matches = all(draft.get(k) == demo.get(k) for k in ('characters', 'panels', 'visual_style'))
    images, statuses, errors = {}, {}, {}
    reference = None
    try:
        for panel, prompt in zip(panels, prompts):
            pid = panel['id']
            digest = hashlib.sha256((model + '\n' + prompt).encode()).hexdigest()
            cache = root / '_cache' / (digest + '.webp')
            target = folder / (pid + '.webp')
            data = None
            status = 'placeholder'
            if cache.exists():
                try:
                    data = optimize(cache.read_bytes())
                    status = 'cached'
                except (OSError, ValueError):
                    log.warning('Unreadable visual cache: %s', digest)
            if data is None and client is not None and mode != 'demo':
                try:
                    log.info('Generating panel %s/%s', chapter_id, pid)
                    args = dict(model=model, prompt=prompt, size='1024x1024', quality='low', output_format='webp')
                    if reference is None:
                        request = client.images.generate(**args)
                    else:
                        request = client.images.edit(image=('reference.webp', reference, 'image/webp'), **args)
                    response = await asyncio.wait_for(request, timeout=timeout)
                    # Paid response is preserved privately before parsing, outside /media.
                    raw_root = root.parent / 'visual_raw'
                    atomic_write(raw_root / (digest + '.json'), response.model_dump_json().encode())
                    data = optimize(base64.b64decode(response.data[0].b64_json, validate=True))
                    atomic_write(cache, data)
                    status = 'live'
                except Exception as exc:
                    # Avoid leaking prompts, user text, keys or provider error bodies.
                    errors[pid] = type(exc).__name__
                    log.warning('Panel %s failed: %s', pid, type(exc).__name__)
            if data is None and demo_matches:
                asset = DEMO_ROOT / (pid + '.webp')
                if asset.exists():
                    data = optimize(asset.read_bytes())
                    status = 'cached'
            if data is None:
                data = placeholder(pid)
            elif status in ('live', 'cached') and reference is None:
                reference = data
            atomic_write(target, data)
            images[pid] = '/media/' + chapter_id + '/' + pid + '.webp'
            statuses[pid] = status
    finally:
        if owned_client:
            await client.close()
    modes = set(statuses.values())
    return {'images': images, 'visual_mode': next(iter(modes)) if len(modes) == 1 else 'mixed',
            'panel_modes': statuses, 'errors': errors}
