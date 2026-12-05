"""One reference portrait per character: generated once, then attached to every panel request."""
import asyncio
import base64
import logging
import os
import time
from pathlib import Path
from uuid import uuid4

from .cast import ref_is_fresh, spec_hash
from .prompts import reference_prompt
from .providers import image_model, make_client, provider_configured
from .sketch import render_character_svg
from .storage import atomic_write, optimize

log = logging.getLogger(__name__)
_locks = {}


def _lock(key):
    return _locks.setdefault(key, asyncio.Lock())


def ref_dir(media_root, document_id):
    return Path(media_root) / 'cast' / document_id


def ref_path(media_root, document_id, character):
    return ref_dir(media_root, document_id) / character['ref_file'] if character.get('ref_file') else None


def ref_url(document_id, character):
    return f"/media/cast/{document_id}/{character['ref_file']}" if character.get('ref_file') else None


def placeholder_portrait(character, style='manhwa'):
    """Offline stand-in: a hand-drawn SVG sketch built from the character's appearance. Never counts as live art."""
    return render_character_svg(character, style=style).encode('utf-8')


def live_available(settings, client):
    """Paid calls need APP_MODE=live, VISUAL_MODE != demo and a client (injected, or OPENAI_API_KEY / COMFYUI_URL per IMAGE_PROVIDER)."""
    if getattr(settings, 'app_mode', 'demo') != 'live' or os.getenv('VISUAL_MODE', 'auto') == 'demo':
        return False
    return client is not None or provider_configured()


async def make_ref(settings, document_id, cast, character, store, *, client=None, force=False):
    """Create the character's reference if missing, stale or a placeholder under live mode.

    Returns 'live', 'placeholder' or 'kept'. Failures fall back to a labeled placeholder.
    """
    live = live_available(settings, client)
    fresh = ref_is_fresh(cast, character)
    legacy = character.get('ref_mode') == 'placeholder' and str(character.get('ref_file', '')).endswith('.webp')  # old flat-color stand-in
    if fresh and not force and not legacy and (character.get('ref_mode') == 'live' or not live):
        return 'kept'
    async with _lock((document_id, character['id'])):
        data, mode = None, 'placeholder'
        if live:
            timeout = float(os.getenv('VISUAL_TIMEOUT_SECONDS', '90'))
            model = image_model()
            owned = client is None
            if owned:
                client = make_client(timeout)
            try:
                started = time.monotonic()
                log.info('cast ref generating document=%s character=%s model=%s', document_id, character['id'], model)
                response = await asyncio.wait_for(client.images.generate(
                    model=model, prompt=reference_prompt(cast['style'], character), size='1024x1024',
                    quality=os.getenv('CAST_REF_QUALITY', 'medium'), output_format='webp'), timeout)
                # Raw paid response goes to disk (outside /media) before parsing.
                raw = Path(settings.media_dir).parent / 'visual_raw' / f'castref-{document_id}-{character["id"]}-{uuid4().hex[:8]}.json'
                atomic_write(raw, response.model_dump_json().encode())
                data = optimize(base64.b64decode(response.data[0].b64_json, validate=True))
                mode = 'live'
                usage = getattr(response, 'usage', None)
                log.info('cast ref live document=%s character=%s ms=%d usage=%s', document_id, character['id'],
                         (time.monotonic() - started) * 1000, usage.model_dump() if hasattr(usage, 'model_dump') else usage)
            except Exception as exc:
                log.warning('cast ref failed document=%s character=%s error_type=%s', document_id, character['id'], type(exc).__name__)
            finally:
                if owned:
                    await client.close()
        if data is None:
            data = placeholder_portrait(character, cast['style'])
            log.info('cast ref placeholder document=%s character=%s', document_id, character['id'])
        name = f"{character['id']}-{uuid4().hex[:8]}." + ('webp' if mode == 'live' else 'svg')
        atomic_write(ref_dir(settings.media_dir, document_id) / name, data)
        old = ref_path(settings.media_dir, document_id, character)
        store.set_ref(document_id, character['id'], name, spec_hash(cast['style'], character), mode)
        if old is not None:
            old.unlink(missing_ok=True)  # our own superseded artifact
        character.update(ref_file=name, ref_spec=spec_hash(cast['style'], character), ref_mode=mode)
        return mode


async def ensure_refs(settings, cast, store, *, client=None, only=None, force=False):
    """Make references for every character (or `only` ids) concurrently; mutates `cast` in place."""
    targets = [c for c in cast['characters'] if only is None or c['id'] in only]
    results = await asyncio.gather(*(make_ref(settings, cast['document_id'], cast, c, store, client=client, force=force)
                                     for c in targets))
    log.info('cast refs document=%s results=%s', cast['document_id'], dict(zip([c['id'] for c in targets], results)))
    return dict(zip([c['id'] for c in targets], results))
