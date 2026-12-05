"""One reference portrait per character: generated once, then attached to every panel request."""
import asyncio
import base64
import io
import logging
import os
import time
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageDraw

from .cast import ref_is_fresh, spec_hash
from .prompts import reference_prompt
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


def _color(word, fallback):
    try:
        from PIL import ImageColor
        return ImageColor.getrgb(word.strip().lower().replace(' ', ''))
    except ValueError:
        return fallback


def placeholder_portrait(character):
    """Offline stand-in drawn from the character's palette. Never counts as live art."""
    words = [w for w in character.get('palette', '').replace(';', ',').split(',') if w.strip()]
    base = _color(words[0], (110, 120, 160)) if words else (110, 120, 160)
    accent = _color(words[1], (240, 200, 90)) if len(words) > 1 else (240, 200, 90)
    image = Image.new('RGB', (768, 768), '#eef0f7')
    d = ImageDraw.Draw(image)
    d.ellipse((284, 120, 484, 320), fill=(244, 214, 188), outline='#31394f', width=5)
    d.rounded_rectangle((234, 330, 534, 650), radius=60, fill=base, outline='#31394f', width=5)
    d.rectangle((234, 470, 534, 500), fill=accent)
    d.text((384, 700), character.get('name', ''), fill='#31394f', font_size=36, anchor='mm')
    d.text((384, 40), 'Placeholder reference', fill='#6b7390', font_size=22, anchor='mm')
    out = io.BytesIO()
    image.save(out, 'WEBP', quality=82)
    return out.getvalue()


def live_available(settings, client):
    """Paid calls need APP_MODE=live, VISUAL_MODE != demo and a client (injected or from OPENAI_API_KEY)."""
    if getattr(settings, 'app_mode', 'demo') != 'live' or os.getenv('VISUAL_MODE', 'auto') == 'demo':
        return False
    return client is not None or bool(os.getenv('OPENAI_API_KEY'))


async def make_ref(settings, document_id, cast, character, store, *, client=None, force=False):
    """Create the character's reference if missing, stale or a placeholder under live mode.

    Returns 'live', 'placeholder' or 'kept'. Failures fall back to a labeled placeholder.
    """
    live = live_available(settings, client)
    fresh = ref_is_fresh(cast, character)
    if fresh and not force and (character.get('ref_mode') == 'live' or not live):
        return 'kept'
    async with _lock((document_id, character['id'])):
        data, mode = None, 'placeholder'
        if live:
            timeout = float(os.getenv('VISUAL_TIMEOUT_SECONDS', '90'))
            model = os.getenv('OPENAI_IMAGE_MODEL', 'gpt-image-2')
            owned = client is None
            if owned:
                from openai import AsyncOpenAI
                client = AsyncOpenAI(timeout=timeout, max_retries=0)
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
            data = placeholder_portrait(character)
            log.info('cast ref placeholder document=%s character=%s', document_id, character['id'])
        name = f"{character['id']}-{uuid4().hex[:8]}.webp"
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
