"""Render sample sketch panels and cast portraits plus an index.html overview.

Run from the repository root: python -m backend.app.visuals.sketch_samples [output_dir]  (default /tmp/zs-svg-samples)
"""
import html
import sys
from pathlib import Path
from .cast import default_characters
from .sketch import render_character_svg, render_panel_svg

CAST = {'style': 'manhwa', 'characters': default_characters('adventure')}
SAMPLES = [  # (file, style, panel)
    ('strip-1-ki', 'manhwa', {'id': 'p1', 'beat': 'ki', 'scene': 'Rin and Kai find a sunlit pond with a tall tree and a green frog in the meadow.',
                              'dialogue': [{'speaker': 'Rin', 'text': 'Look at that frog by the pond!'}], 'emphasis': ['food chain']}),
    ('strip-2-sho', 'manhwa', {'id': 'p2', 'beat': 'sho', 'scene': 'Kai points at a grasshopper chewing a blade of grass beside the water.',
                               'dialogue': [{'speaker': 'Kai', 'text': 'The grasshopper eats the grass. It is a consumer: it gets energy by eating.'}]}),
    ('strip-3-ten', 'manhwa', {'id': 'p3', 'beat': 'ten', 'scene': 'Suddenly the frog leaps and catches the grasshopper near the pond!',
                               'dialogue': [{'speaker': 'Rin', 'text': 'Whoa! The frog just ate the grasshopper!'}, {'speaker': 'Kai', 'text': 'Energy moves up the chain.'}],
                               'emphasis': ['energy']}),
    ('strip-4-ketsu', 'manhwa', {'id': 'p4', 'beat': 'ketsu', 'scene': 'Kai smiles, holding a notebook.',
                                 'dialogue': [{'speaker': 'Rin', 'text': 'So who eats the frog?'}, {'speaker': 'Kai', 'text': 'Actually, the numbers say a bird, <and> & friends!'}],
                                 'emphasis': ['energy transfer']}),
    ('manga-lab', 'manga', {'id': 'm1', 'beat': 'ten', 'scene': 'Mei and Jo mix a glowing liquid in the lab with a microscope nearby.',
                            'dialogue': [{'speaker': 'Mei', 'text': 'Something does not add up.'}, {'speaker': 'Jo', 'text': 'Wait, let me note that!'}]}),
    ('comic-night', 'comic', {'id': 'c1', 'beat': 'sho', 'scene': 'Nova and ALLY look at the moon and stars from the tower.',
                              'dialogue': [{'speaker': 'Nova', 'text': 'Engaging!'}, {'speaker': 'ALLY', 'text': 'Calculating the distance to the moon.'}]}),
]
CASTS = {'manga-lab': ('mystery', 'manga'), 'comic-night': ('scifi', 'comic')}


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    cells = []
    for name, style, panel in SAMPLES:
        genre = CASTS.get(name, ('adventure',))[0]
        cast = {'style': style, 'characters': default_characters(genre)}
        (out / f'{name}.svg').write_text(render_panel_svg(panel, cast, style), encoding='utf-8')
        cells.append((name, style, panel))
    portraits = []
    for genre, style in (('adventure', 'manhwa'), ('mystery', 'manga'), ('scifi', 'comic')):
        for c in default_characters(genre)[:3]:
            fname = f'portrait-{genre}-{c["id"]}'
            (out / f'{fname}.svg').write_text(render_character_svg(c, style=style), encoding='utf-8')
            portraits.append((fname, c['name'], style))
    strip = ''.join(f'<img src="{n}.svg" alt="{html.escape(p["scene"])}">' for n, _, p in cells[:4])
    more = ''.join(f'<figure><img src="{n}.svg" alt="{html.escape(p["scene"])}"><figcaption>{n} ({s})</figcaption></figure>' for n, s, p in cells[4:])
    ports = ''.join(f'<figure><img src="{n}.svg" alt="Sketch of {html.escape(c)}"><figcaption>{html.escape(c)} ({s})</figcaption></figure>' for n, c, s in portraits)
    (out / 'index.html').write_text(f'''<!doctype html><meta charset="utf-8"><title>ZoomerSpan sketch placeholders</title>
<style>body{{font:16px system-ui;margin:24px;background:#eee}}h2{{margin-top:32px}}.strip{{display:flex;flex-direction:column;gap:6px;width:560px}}
.strip img,figure img{{width:100%;display:block;background:#fff}}.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:16px}}
.ports{{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px}}figure{{margin:0}}</style>
<h1>Hand-drawn SVG placeholders</h1><h2>Four-cell strip (ki / sho / ten / ketsu), manhwa</h2><div class="strip">{strip}</div>
<h2>Manga (tone) and comic (halftone)</h2><div class="grid">{more}</div><h2>Cast portraits</h2><div class="ports">{ports}</div>''', encoding='utf-8')
    print('wrote', len(cells), 'panels and', len(portraits), 'portraits to', out)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '/tmp/zs-svg-samples')
