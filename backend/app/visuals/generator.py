"""Async image engine. No database or FastAPI dependency required."""
import asyncio
import base64
import hashlib
import json
import logging
import os
import time
from pathlib import Path
from .prompts import cast_panel_prompt, panel_prompt
from .providers import image_model, make_client, panel_size, provider_configured
from .sketch import render_panel_svg
from .storage import DEFAULT_MEDIA_ROOT, DEMO_ROOT, atomic_write, identifier, optimize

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
    if not isinstance(panels, list) or not 1 <= len(panels) <= 16:
        raise ValueError('A chapter must contain 1-16 panels')
    ids = [identifier(p['id']) for p in panels]
    if len(set(ids)) != len(ids):
        raise ValueError('Panel IDs must be unique')
    cast = draft.get('cast') or None
    refs = [[] for _ in panels]  # per panel: [(character_id, webp_bytes)] attached as reference images
    if cast:
        from .cast import GENRES
        mood = GENRES.get(cast.get('genre'), {}).get('mood', '')
        built = [cast_panel_prompt(draft, p, cast, mood) for p in panels]
        prompts = [b[0] for b in built]
        for i, (_, present) in enumerate(built):
            for c in present:
                try:
                    if Path(c['ref_path']).suffix.lower() == '.svg':  # sketch portraits are not photographic references
                        continue
                    refs[i].append((c['id'], Path(c['ref_path']).read_bytes()))
                except (KeyError, TypeError, OSError):
                    log.info('Cast reference missing for %s/%s', chapter_id, c.get('id'))
    else:
        prompts = [panel_prompt(draft, p) for p in panels]
    mode = os.getenv('VISUAL_MODE', 'auto')
    if mode not in ('auto', 'live', 'demo'):
        raise ValueError('VISUAL_MODE must be auto, live or demo')
    model = image_model()
    size = panel_size()
    timeout = float(os.getenv('VISUAL_TIMEOUT_SECONDS', '90'))
    if timeout <= 0:
        raise ValueError('VISUAL_TIMEOUT_SECONDS must be positive')
    root = Path(media_root or os.getenv('VISUAL_MEDIA_ROOT', str(DEFAULT_MEDIA_ROOT))).resolve()
    folder = root / chapter_id
    owned_client = False
    if client is None and mode != 'demo' and provider_configured():
        client = make_client(timeout)
        owned_client = True
    demo = json.loads((DEMO_ROOT / 'chapter.json').read_text()) if (DEMO_ROOT / 'chapter.json').exists() else {}
    demo_matches = all(draft.get(k) == demo.get(k) for k in ('characters', 'panels', 'visual_style'))
    images, statuses, errors = {}, {}, {}
    reference = None
    try:
        async def one(index, panel, prompt, panel_refs):
            nonlocal reference
            pid = panel['id']
            ref_key = ','.join(hashlib.sha256(b).hexdigest() for _, b in panel_refs)
            # Cache key = model + prompt + hashes of the reference images (unchanged when no cast).
            digest = hashlib.sha256((model + '\n' + size + '\n' + prompt + ('\n' + ref_key if ref_key else '')).encode()).hexdigest()
            cache = root / '_cache' / (digest + '.webp')
            ext = '.webp'
            data = None
            status = 'placeholder'
            if cache.exists():
                try:
                    data = optimize(cache.read_bytes())
                    status = 'cached'
                    log.info('Panel %s/%s cache hit key=%s refs=%d', chapter_id, pid, digest[:12], len(panel_refs))
                except (OSError, ValueError):
                    log.warning('Unreadable visual cache: %s', digest)
            if data is None and client is not None and mode != 'demo':
                try:
                    log.info('Generating panel %s/%s refs=%d size=%s', chapter_id, pid, len(panel_refs), size)
                    args = dict(model=model, prompt=prompt, size=size, quality='low', output_format='webp')
                    started = time.monotonic()
                    if panel_refs:
                        files = [(cid + '.webp', data_, 'image/webp') for cid, data_ in panel_refs]
                        request = client.images.edit(image=files, **args)
                    elif cast or reference is None:  # with a cast, a panel without characters is plain text-to-image
                        request = client.images.generate(**args)
                    else:
                        request = client.images.edit(image=('reference.webp', reference, 'image/webp'), **args)
                    response = await asyncio.wait_for(request, timeout=timeout)
                    usage = getattr(response, 'usage', None)
                    log.info('Panel %s/%s live ms=%d model=%s refs=%d usage=%s', chapter_id, pid,
                             (time.monotonic() - started) * 1000, model, len(panel_refs),
                             usage.model_dump() if hasattr(usage, 'model_dump') else usage)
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
                # No real art: a deterministic hand-drawn SVG sketch of this very panel (text stays in the SVG).
                sketch_style = (cast or {}).get('style') or draft.get('visual_style', 'manhwa')
                data = render_panel_svg(panel, cast or draft, sketch_style, index=index).encode('utf-8')
                ext = '.svg'
                log.info('Panel %s/%s placeholder sketch bytes=%d', chapter_id, pid, len(data))
            elif status in ('live', 'cached') and reference is None:
                reference = data
            atomic_write(folder / (pid + ext), data)
            for other in ('.webp', '.svg'):  # a stale file of the other kind would shadow this one
                if other != ext:
                    (folder / (pid + other)).unlink(missing_ok=True)
            images[pid] = '/media/' + chapter_id + '/' + pid + ext
            statuses[pid] = status

        # Panels are drawn in order (strip 1 first). With a cast every panel stands alone, so PANEL_CONCURRENCY
        # may overlap requests; without one each panel is edited against the first rendered panel.
        limit = max(1, int(os.getenv('PANEL_CONCURRENCY', '1'))) if cast else 1
        gate = asyncio.Semaphore(limit)

        async def gated(*args):
            async with gate:
                await one(*args)

        started_all = time.monotonic()
        await asyncio.gather(*(gated(i, p, q, r) for i, (p, q, r) in enumerate(zip(panels, prompts, refs))))
        log.info('Chapter %s rendered panels=%d concurrency=%d ms=%d modes=%s', chapter_id, len(panels), limit,
                 (time.monotonic() - started_all) * 1000, sorted(set(statuses.values())))
    finally:
        if owned_client:
            await client.close()
    modes = set(statuses.values())
    return {'images': images, 'visual_mode': next(iter(modes)) if len(modes) == 1 else 'mixed',
            'panel_modes': statuses, 'errors': errors}
