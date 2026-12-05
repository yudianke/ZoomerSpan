"""Consistency check: 2 reference portraits + 2 panels with the same cast. Run from backend/:

    OPENAI_API_KEY=... APP_MODE=live python -m app.visuals.cast_live_sample [out_dir]

Costs 4 image calls. Without a key it writes placeholders only (no paid call). Output: out_dir (default
/tmp/zs-cast-samples) holds the reference portraits and panels; compare the characters by eye.
"""
import asyncio
import logging
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from ..db import Database
from .cast import CastStore, default_characters
from .cast_refs import ensure_refs, ref_path
from .generator import render_panels

logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s %(message)s')


async def main(out):
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='zs-cast-'))
    db = Database(f'sqlite:///{tmp / "s.db"}')
    db.initialize()
    doc = db.add_document({'title': 'sample', 'page_count': 1, 'truncated': False, 'pages': []})['id']
    store = CastStore(db.engine)
    style = os.getenv('CAST_SAMPLE_STYLE', 'manhwa')
    store.save(doc, style, 'adventure', default_characters('adventure')[:2])
    cast = store.load(doc)
    settings = SimpleNamespace(app_mode=os.getenv('APP_MODE', 'demo'), media_dir=tmp / 'media')
    await ensure_refs(settings, cast, store)
    chars = [{**c, 'ref_path': str(ref_path(settings.media_dir, doc, c))} for c in cast['characters']]
    names = [c['name'] for c in chars]
    draft = {'visual_style': style, 'characters': [{'id': c['id'], 'name': c['name'], 'description': c['appearance']} for c in chars],
             'cast': {'style': style, 'genre': 'adventure', 'characters': chars},
             'panels': [
                 {'id': 'p1', 'scene': f'{names[0]} and {names[1]} cross a rope bridge over a canyon.',
                  'image_prompt': f'{names[0]} and {names[1]} walking on a rope bridge, wide shot'},
                 {'id': 'p2', 'scene': f'{names[1]} points at a glowing map; {names[0]} leans in, surprised.',
                  'image_prompt': f'close-up of {names[1]} and {names[0]} around a glowing map in a cave'}]}
    result = await render_panels(draft, 'sample', media_root=settings.media_dir)
    for c in chars:
        (out / f"ref-{c['id']}.webp").write_bytes(Path(c['ref_path']).read_bytes())
    for pid, url in result['images'].items():
        (out / f'{pid}.webp').write_bytes((settings.media_dir / url.removeprefix('/media/')).read_bytes())
    print({'mode': result['visual_mode'], 'panel_modes': result['panel_modes'], 'errors': result['errors'], 'out': str(out)})


if __name__ == '__main__':
    asyncio.run(main(Path(sys.argv[1] if len(sys.argv) > 1 else '/tmp/zs-cast-samples')))
