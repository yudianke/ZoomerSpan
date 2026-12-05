"""Hand-drawn placeholder art: panels and cast portraits drawn as sketchy SVG, in pure Python.

Used whenever real art is unavailable (demo mode, no image provider, a failed provider call). The picture is
composed from the panel itself: stick-figure characters (look derived from the cast), speech bubbles with the real
dialogue, a few props picked from scene keywords, halftone/screentone shading and speed lines.

Properties:
- Deterministic: the same panel id (and seed) always yields the same bytes; a character always looks the same.
- Safe: every piece of text is XML-escaped and stripped of control characters; no script, link, image or
  foreignObject is ever emitted, so the file is inert even when opened directly.
- Accessible: the SVG has role="img", a <title> (alt text) and a <desc> carrying scene and full dialogue.
- Lenient: any missing or malformed panel/cast field falls back to a default instead of raising.
"""
import hashlib
import logging
import math
import random
import re
from xml.sax.saxutils import escape, quoteattr

log = logging.getLogger(__name__)

W, H = 800, 600  # panel canvas: 4:3 banner, one cell of a four-cell strip
PORTRAIT = 768  # cast portraits are square
BEATS = ('ki', 'sho', 'ten', 'ketsu')
STYLES = ('manhwa', 'manga', 'comic')
FONT = "'Comic Sans MS','Chalkboard SE','Marker Felt','Segoe Print',sans-serif"
_BAD_XML = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]')

THEMES = {
    'manhwa': dict(ink='#2b2a3a', w=3.0, sky='#cfe8ff', ground='#bfe3b0', wall='#fde7c8', floor='#e4c9a0',
                   paper='#fffaf0', night='#3b4a7a', dots=False),
    'comic': dict(ink='#141414', w=4.6, sky='#7fd0ff', ground='#8fd96b', wall='#ffd56b', floor='#c98b5a',
                  paper='#fff6dd', night='#27306b', dots=True),
    'manga': dict(ink='#111111', w=3.2, sky='#d8d8d8', ground='#b8b8b8', wall='#f0f0f0', floor='#888888',
                  paper='#ffffff', night='#303030', dots=False),
}

COLORS = {
    'red': '#d9453d', 'orange': '#f08a24', 'yellow': '#f5c542', 'green': '#4caf6a', 'teal': '#2aa5a0',
    'cyan': '#3cc6e0', 'blue': '#3f72d9', 'navy': '#27396b', 'purple': '#8e4a8f', 'plum': '#8a4a7a',
    'pink': '#f08fb0', 'brown': '#8b5a36', 'chestnut': '#7b4a2d', 'tan': '#c9a27a', 'cream': '#f6ecd2',
    'white': '#fafafa', 'grey': '#b5bac4', 'gray': '#b5bac4', 'silver': '#c4c9d2', 'black': '#25252e',
    'charcoal': '#3a3a44', 'gold': '#d9a520', 'khaki': '#b9a96b', 'mint': '#9fe0c0', 'amber': '#e5a823',
    'dark': '#2a2a33', 'lavender': '#b7a4e0', 'blonde': '#e8c860', 'blond': '#e8c860', 'ginger': '#c8602a',
}
FALLBACK_OUTFITS = ['#d9453d', '#3f72d9', '#4caf6a', '#8e4a8f', '#f08a24', '#2aa5a0']
FALLBACK_HAIR = ['#25252e', '#8b5a36', '#7b4a2d', '#c8602a', '#e8c860', '#3a3a44']
HAIR_STYLES = ['short', 'bob', 'spiky', 'curly', 'long', 'ponytail', 'bun']

PROPS = [  # (name, regex); order only breaks ties
    ('sun', r'\b(sun|sunny|sunlight|sunshine|sunset|sunrise|solar|daylight|noon)'),
    ('moon', r'\b(moon|night|stars?|midnight|evening|dusk|nighttime)\b'),
    ('rain', r'\b(rain|snow|storm|drizzle|evaporat|condens|precipit|water cycle)'),
    ('cloud', r'\b(cloud|sky|weather|fog)'),
    ('tree', r'\b(tree|forest|woods?|oak|jungle|orchard|branch)'),
    ('plant', r'\b(grass|plants?|flowers?|leaf|leaves|seeds?|sprout|garden|meadow|crops?|photosynth|moss|algae|bloom|weeds?|field|farm)'),
    ('water', r'\b(water|pond|river|lake|sea|ocean|stream|puddle|waves?|swamp|lagoon|creek|beach)'),
    ('fish', r'\b(fish|trout|shark|whale|salmon|minnow|tadpoles?|plankton)'),
    ('frog', r'\b(frogs?|toads?|amphibian|lily)'),
    ('bird', r'\b(birds?|eagle|owl|hawk|duck|sparrow|crow|parrot|feathers?|nest)'),
    ('bug', r'\b(grasshoppers?|insects?|bugs?|ants?|bees?|beetles?|butterfl|caterpillar|spider|cricket|worms?|ladybug|mosquito|larva)'),
    ('animal', r'\b(fox|rabbit|cat|dog|wolf|deer|mouse|mice|animals?|cow|horse|lion|bear|squirrel|snake|predator|prey|herbivore|carnivore)'),
    ('flask', r'\b(lab|laborator|experiment|chemical|chemistry|beaker|flask|test tube|reaction|science|acid|liquid|solution|react)'),
    ('microscope', r'\b(microscope|cells?|bacteria|specimen|germs?|microb|organism|lens|dna)'),
    ('book', r'\b(books?|read|reads|reading|pages?|library|chapter|study|homework|notes|notebook|story|lesson|textbook|learn|research|paper)'),
    ('mountain', r'\b(mountains?|hills?|cliff|volcano|rocks?|cave|canyon|peak|valley|earthquake|tectonic)'),
    ('tower', r'\b(tower|castle|gate|lighthouse|fort|temple|palace)'),
    ('bridge', r'\b(bridge|road|path|crossing)'),
    ('bolt', r'\b(energy|power|electric|battery|crystal|lamp|light|lantern|watts?|circuit|current|voltage|bulb|spark|charge|engine|force)'),
    ('clock', r'\b(time|clock|hours?|minutes?|seconds?|schedule|deadline|speed|history|ancient|years)'),
    ('house', r'\b(house|home|school|classroom|village|building|town|city|room|kitchen|class)'),
    ('planet', r'\b(planet|earth|space|rocket|orbit|galaxy|universe|satellite|astronaut|solar system|gravity|mars)'),
    ('board', r'\b(math|calculat|numbers?|equation|formula|multiply|multiplied|divide|sum|graph|chalk|board|measure|ratio|percent|count|total)'),
    ('apple', r'\b(food|apple|eat|eats|eating|meal|fruit|nutrients?|lunch|diet|hungry|feed|ate|cook)'),
    ('heart', r'\b(heart|blood|body|health|brain|muscle|bone|lungs?|breath)'),
]
_PROP_RE = [(n, re.compile(p, re.I)) for n, p in PROPS]
SKY_PROPS = {'sun', 'moon', 'cloud', 'rain', 'planet'}
BACK_PROPS = {'tree', 'mountain', 'tower', 'bridge', 'house'}
INDOOR = re.compile(r'\b(lab|laborator|classroom|room|library|kitchen|inside|indoors?|school|desk|office|workshop|hall|cabin|spaceship|ship)\b', re.I)
NIGHT = re.compile(r'\b(night|midnight|moon|stars?|dusk|nighttime)\b', re.I)
NARRATORS = {'narrator', 'narration', 'caption', 'text', 'voiceover'}


# --------------------------------------------------------------------------------------------- text and data helpers
def clean(value, limit=400):
    """Plain text safe for XML: control chars removed, whitespace collapsed, length capped."""
    if value is None:
        return ''
    text = _BAD_XML.sub('', str(value))
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def _d(obj):
    """dict view of a dict / pydantic model / object; never raises."""
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, 'model_dump'):
        try:
            return obj.model_dump(mode='json')
        except Exception:  # noqa: BLE001
            return {}
    return {k: getattr(obj, k) for k in dir(obj) if not k.startswith('_') and not callable(getattr(obj, k, None))} if obj is not None else {}


def _slug(text):
    return re.sub(r'[^a-z0-9]+', '-', str(text).lower()).strip('-') or 'c'


def _rng(*parts):
    digest = hashlib.sha256('|'.join(str(p) for p in parts).encode('utf-8', 'replace')).hexdigest()
    return random.Random(int(digest[:16], 16)), digest


def _hex(color):
    return color if isinstance(color, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', color) else '#888888'


def _lum(color):
    c = _hex(color)
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b


def _mix(color, other, t):
    a, b = _hex(color), _hex(other)
    return '#' + ''.join(f'{round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t):02x}' for i in (1, 3, 5))


def _cw(ch):
    if ord(ch) > 0x2E7F:
        return 1.0
    if ch in "il.,;:!'|1`":
        return 0.3
    if ch in 'frtjI()[]-/ "':
        return 0.4
    if ch in 'mwMW@%':
        return 0.85
    if ch.isupper() or ch.isdigit():
        return 0.62
    return 0.52


def _tw(text, fs):
    return sum(_cw(c) for c in text) * fs


def _wrap(text, marks, fs, width):
    """Greedy word wrap. Returns lines of [(token, bold)]; marks is a per-character bold flag list."""
    tokens = []
    for m in re.finditer(r'\S+', text):
        word, start = m.group(), m.start()
        while _tw(word, fs) > width and len(word) > 1:  # break words wider than a whole line
            cut = max(1, int(len(word) * width / _tw(word, fs)))
            tokens.append((word[:cut], any(marks[start:start + cut])))
            word, start = word[cut:], start + cut
        tokens.append((word, any(marks[start:start + len(word)])))
    lines, cur, cur_w = [], [], 0.0
    for tok, bold in tokens:
        w = _tw(tok, fs)
        add = w + (_cw(' ') * fs if cur else 0)
        if cur and cur_w + add > width:
            lines.append(cur)
            cur, cur_w, add = [], 0.0, w
        cur.append((tok, bold))
        cur_w += add
    if cur:
        lines.append(cur)
    return lines


def _num(v):
    return f'{v:.1f}'.rstrip('0').rstrip('.') if abs(v) < 1e6 else '0'


# ------------------------------------------------------------------------------------------------------- drawing pen
class Pen:
    """Collects hand-drawn looking SVG shapes: jittered vertices, wobbly edges, double outlines."""

    def __init__(self, rng, style, uid):
        self.rng, self.style, self.uid = rng, style, uid
        self.t = THEMES[style]
        self.out = []

    # colours -----------------------------------------------------------------
    def fill(self, color):
        """Flat colour; in manga, colours become white / screentone / black."""
        if color is None or color == 'none':
            return 'none'
        if self.style != 'manga':
            return _hex(color)
        lum = _lum(color)
        if lum > 0.9:
            return '#ffffff'
        if lum > 0.66:
            return f'url(#tl{self.uid})'
        if lum > 0.38:
            return f'url(#tm{self.uid})'
        return self.t['ink']

    # geometry -----------------------------------------------------------------
    def j(self, a):
        return self.rng.uniform(-a, a)

    def _wobble(self, pts, closed, amp, step=46.0):
        out = []
        n = len(pts)
        for i in range(n if closed else n - 1):
            (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
            dist = math.hypot(x2 - x1, y2 - y1) or 1.0
            out.append((x1 + self.j(amp), y1 + self.j(amp)))
            k = int(dist // step)
            nx, ny = -(y2 - y1) / dist, (x2 - x1) / dist
            for s in range(1, k + 1):
                t = s / (k + 1)
                o = self.j(amp * 0.9)
                out.append((x1 + (x2 - x1) * t + nx * o, y1 + (y2 - y1) * t + ny * o))
        if not closed:
            out.append((pts[-1][0] + self.j(amp * 0.6), pts[-1][1] + self.j(amp * 0.6)))
        return out

    @staticmethod
    def _smooth(pts, closed):
        n = len(pts)
        if n < 3:
            return 'M' + ' L'.join(f'{_num(x)} {_num(y)}' for x, y in pts)
        if closed:
            sx, sy = (pts[-1][0] + pts[0][0]) / 2, (pts[-1][1] + pts[0][1]) / 2
            d = [f'M{_num(sx)} {_num(sy)}']
            for i in range(n):
                p, q = pts[i], pts[(i + 1) % n]
                d.append(f'Q{_num(p[0])} {_num(p[1])} {_num((p[0] + q[0]) / 2)} {_num((p[1] + q[1]) / 2)}')
            return ''.join(d) + 'Z'
        d = [f'M{_num(pts[0][0])} {_num(pts[0][1])}']
        for i in range(1, n - 1):
            p, q = pts[i], pts[i + 1]
            d.append(f'Q{_num(p[0])} {_num(p[1])} {_num((p[0] + q[0]) / 2)} {_num((p[1] + q[1]) / 2)}')
        d.append(f'L{_num(pts[-1][0])} {_num(pts[-1][1])}')
        return ''.join(d)

    @staticmethod
    def _poly(pts, closed):
        return 'M' + ' L'.join(f'{_num(x)} {_num(y)}' for x, y in pts) + ('Z' if closed else '')

    def _path(self, pts, closed, smooth, amp):
        w = self._wobble(pts, closed, amp, 38.0 if smooth else 46.0)
        return self._smooth(w, closed) if smooth else self._poly(w, closed)

    def shape(self, pts, fill=None, closed=True, smooth=False, w=None, amp=None, color=None, double=True, op=None, stroke=True):
        """Draw a polyline/polygon. Fill + outline in one path, a second thinner outline for the sketchy double line."""
        w = w if w is not None else self.t['w']
        amp = amp if amp is not None else 1.6
        color = color or self.t['ink']
        fa = f' fill="{self.fill(fill)}"' if fill is not None else ' fill="none"'
        oa = f' opacity="{op}"' if op else ''
        if stroke:
            self.out.append(f'<path d="{self._path(pts, closed, smooth, amp)}"{fa} stroke="{color}" stroke-width="{_num(w)}" '
                            f'stroke-linecap="round" stroke-linejoin="round"{oa}/>')
            if double:
                self.out.append(f'<path d="{self._path(pts, closed, smooth, amp * 1.2)}" fill="none" stroke="{color}" '
                                f'stroke-width="{_num(w * 0.5)}" stroke-linecap="round" stroke-linejoin="round" opacity="0.7"/>')
        else:
            self.out.append(f'<path d="{self._path(pts, closed, smooth, amp)}"{fa}{oa}/>')

    def line(self, x1, y1, x2, y2, w=None, color=None, amp=None, double=True):
        self.shape([(x1, y1), (x2, y2)], closed=False, smooth=True, w=w, color=color, amp=amp if amp is not None else 1.4, double=double)

    def poly(self, pts, fill=None, **kw):
        self.shape(pts, fill=fill, closed=True, smooth=False, **kw)

    def curve(self, pts, **kw):
        self.shape(pts, fill=kw.pop('fill', None), closed=False, smooth=True, **kw)

    def blob(self, cx, cy, rx, ry, fill=None, n=None, **kw):
        n = n or max(8, min(16, int(max(rx, ry) / 5) + 7))
        rot = self.rng.uniform(0, math.tau)
        pts = []
        for i in range(n):
            a = rot + math.tau * i / n
            k = 1 + self.j(0.045)
            pts.append((cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)))
        self.shape(pts, fill=fill, closed=True, smooth=True, amp=kw.pop('amp', 1.0), **kw)

    def rect(self, x, y, bw, bh, fill=None, **kw):
        self.poly([(x, y), (x + bw, y), (x + bw, y + bh), (x, y + bh)], fill=fill, **kw)

    def limb(self, pts, width, color, ink_extra=3.2):
        """Thick rounded stroke (arm/leg) with an ink outline."""
        d = self._path(pts, False, True, 1.2)
        ink = self.t['ink']
        self.out.append(f'<path d="{d}" fill="none" stroke="{ink}" stroke-width="{_num(width + ink_extra)}" stroke-linecap="round" stroke-linejoin="round"/>')
        c = self.fill(color)
        self.out.append(f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{_num(width)}" stroke-linecap="round" stroke-linejoin="round"/>')

    def dots(self, pts, color=None):
        """Plain filled polygon without outline (shading)."""
        self.shape(pts, fill=color, stroke=False, smooth=False, amp=1.0)

    def hatch(self, x, y, w, h, n=5, color=None, width=1.6):
        for i in range(n):
            t = (i + 0.5) / n
            self.line(x + w * t - h * 0.25, y + h, x + w * t + h * 0.25, y, w=width, color=color, amp=1.0, double=False)


# ----------------------------------------------------------------------------------------------------- character look
def _first_color(words, table=COLORS):
    for word in words:
        if word in table:
            return word
    return None


def look_for(character, style='manhwa'):
    """Stable visual identity of a character: depends only on its own fields, never on the panel."""
    ch = _d(character)
    name = clean(ch.get('name') or ch.get('id') or 'Character', 60)
    cid = clean(ch.get('id') or _slug(name), 96)
    appearance = clean(ch.get('appearance') or ch.get('description') or '', 400).lower()
    palette = clean(ch.get('palette') or '', 200).lower()
    rng, digest = _rng('look', cid, name)
    text = appearance + ' ' + palette
    clauses = re.split(r'[.,;]', appearance)

    def color_in(clause_filter, default):
        for clause in clauses:
            if re.search(clause_filter, clause):
                word = _first_color(re.findall(r'[a-z]+', clause))
                if word:
                    return COLORS[word]
        return default

    hair = color_in(r'hair|bob|braid|curl|buzz|mohawk|ponytail', FALLBACK_HAIR[int(digest[0], 16) % len(FALLBACK_HAIR)])
    items = [i.strip() for i in re.split(r'[,;]', palette) if i.strip()]
    pal = []
    for item in items:
        word = _first_color(reversed(re.findall(r'[a-z]+', item)))
        if word and COLORS[word] not in pal:
            pal.append(COLORS[word])
    garment = r'jacket|coat|vest|blazer|hoodie|blouse|suit|cloak|cardigan|overalls|shirt|dress|uniform|raincoat|flight suit'
    outfit = color_in(garment, pal[0] if pal else FALLBACK_OUTFITS[int(digest[1], 16) % len(FALLBACK_OUTFITS)])
    accent = next((c for c in pal if c != outfit), _mix(outfit, '#ffffff', 0.55))
    pants = pal[2] if len(pal) > 2 and pal[2] != outfit else _mix(outfit, '#2a2a44', 0.6)
    scarf_color = color_in(r'scarf', accent)
    pack_color = color_in(r'backpack|satchel|bag|rucksack', accent if accent != outfit else '#8b5a36')
    if 'dark skin' in text or 'dark-skinned' in text:
        skin = '#8d5a3b'
    elif 'brown skin' in text:
        skin = '#b57a50'
    elif 'tan ' in text or 'tan,' in text or 'tanned' in text:
        skin = '#d9a577'
    elif 'pale' in text:
        skin = '#fbe3d0'
    else:
        skin = ['#f6d3b3', '#f1c9a5', '#fadfc6'][int(digest[2], 16) % 3]
    hair_style = None
    for key, val in (('spiky', 'spiky'), ('curl', 'curly'), ('braid', 'braid'), ('bob', 'bob'), ('ponytail', 'ponytail'),
                     ('tied-back', 'ponytail'), ('tied back', 'ponytail'), ('bun', 'bun'), ('buzz', 'buzz'),
                     ('long', 'long'), ('mohawk', 'spiky'), ('shoulder-length', 'bob'), ('messy', 'spiky')):
        if key in appearance:
            hair_style = val
            break
    hair_style = hair_style or HAIR_STYLES[int(digest[3], 16) % len(HAIR_STYLES)]
    kind = 'human'
    if re.search(r'robot|android|droid|machine', text):
        kind = 'robot'
    elif 'dragon' in text:
        kind = 'dragon'
    elif re.search(r'\bfox\b|\bcat\b|\bdog\b|\brabbit\b|\bwolf\b|spirit|creature|animal|\bbear\b|\bmouse\b', text):
        kind = 'animal'
    return dict(id=cid, name=name, kind=kind, hair=hair, hair_style=hair_style, skin=skin, outfit=outfit, accent=accent,
                pants=pants, scarf_color=scarf_color, pack_color=pack_color, backpack=bool(re.search(r'backpack|satchel|rucksack|tote bag', text)),
                glasses='glasses' in text, goggles='goggles' in text, scarf='scarf' in text,
                clip='clip' in text, small=bool(re.search(r'\bsmall\b|\btiny\b|size of a cat', text)), style=style)


# ---------------------------------------------------------------------------------------------------- figure drawing
def draw_character(pen, look, cx, base, s, speaking=False, mood='calm', gaze=0):
    """Draw one character standing at (cx, base). Returns head-top center for the speech bubble tail."""
    if look['kind'] != 'human':
        return _draw_creature(pen, look, cx, base, s, speaking, mood)
    r = 42 * s
    leg, torso = 78 * s, 104 * s
    hip = base - leg
    sh = hip - torso
    hy = sh - 6 * s - r
    ink = pen.t['ink']
    # soft ground shadow
    pen.blob(cx, base + 4 * s, 52 * s, 9 * s, fill='#9a9a9a', stroke=False, op=0.28)
    # back hair
    hs = look['hair_style']
    if hs == 'long':
        pen.poly([(cx - r - 6 * s, hy - 8 * s), (cx - r - 14 * s, hy + 2.1 * r), (cx + r + 14 * s, hy + 2.1 * r), (cx + r + 6 * s, hy - 8 * s)], fill=look['hair'])
    elif hs == 'ponytail':
        pen.blob(cx + r + 16 * s, hy + 0.5 * r, 0.36 * r, 0.9 * r, fill=look['hair'])
    elif hs == 'braid':
        for k in range(5):
            pen.blob(cx - r * 0.95, hy + r * 0.55 + k * 0.42 * r, 0.22 * r, 0.26 * r, fill=look['hair'], n=8)
    # legs
    for side in (-1, 1):
        x0 = cx + side * 15 * s
        pen.rect(x0 - 9 * s, hip - 4 * s, 18 * s, leg + 4 * s - 6 * s, fill=look['pants'])
        pen.blob(x0 + side * 4 * s, base - 4 * s, 15 * s, 7 * s, fill=ink, n=8, stroke=False)
    if look['backpack']:
        pen.rect(cx - 36 * s, sh + 6 * s, 72 * s, 78 * s, fill=look['pack_color'])
        pen.rect(cx - 36 * s, sh + 36 * s, 72 * s, 22 * s, fill=_mix(look['pack_color'], '#000000', 0.15), w=2.0, double=False)
    # arms behind torso
    hand = look['skin']
    pen.limb([(cx - 29 * s, sh + 8 * s), (cx - 42 * s, sh + 50 * s), (cx - 38 * s, sh + 88 * s)], 15 * s, look['outfit'])
    pen.blob(cx - 38 * s, sh + 94 * s, 8.5 * s, 8.5 * s, fill=hand, n=8, w=2.2)
    # torso
    pen.poly([(cx - 31 * s, sh), (cx + 31 * s, sh), (cx + 27 * s, hip + 4 * s), (cx - 27 * s, hip + 4 * s)], fill=look['outfit'])
    pen.poly([(cx - 29 * s, sh + torso * 0.58), (cx + 29 * s, sh + torso * 0.58), (cx + 28 * s, sh + torso * 0.58 + 13 * s),
              (cx - 28 * s, sh + torso * 0.58 + 13 * s)], fill=look['accent'], w=2.0, double=False)
    if look['scarf']:
        pen.poly([(cx - 24 * s, sh - 7 * s), (cx + 24 * s, sh - 7 * s), (cx + 26 * s, sh + 11 * s), (cx - 26 * s, sh + 11 * s)], fill=look['scarf_color'])
        pen.poly([(cx + 8 * s, sh + 8 * s), (cx + 26 * s, sh + 8 * s), (cx + 30 * s, sh + 62 * s), (cx + 12 * s, sh + 58 * s)], fill=look['scarf_color'])
    # speaking arm raised
    if speaking:
        pts = [(cx + 29 * s, sh + 8 * s), (cx + 64 * s, sh + 22 * s), (cx + 76 * s, sh - 22 * s)]
        end = (cx + 77 * s, sh - 30 * s)
    else:
        pts = [(cx + 29 * s, sh + 8 * s), (cx + 42 * s, sh + 50 * s), (cx + 38 * s, sh + 88 * s)]
        end = (cx + 38 * s, sh + 94 * s)
    pen.limb(pts, 15 * s, look['outfit'])
    pen.blob(end[0], end[1], 8.5 * s, 8.5 * s, fill=hand, n=8, w=2.2)
    # head
    pen.rect(cx - 7 * s, hy + r - 6 * s, 14 * s, 14 * s, fill=look['skin'], w=2.0, double=False)
    pen.blob(cx, hy, r * 0.97, r, fill=look['skin'], n=14)
    _draw_hair_front(pen, look, cx, hy, r)
    _draw_face(pen, look, cx, hy, r, speaking, mood, gaze)
    return cx, hy - r - (8 * s if hs in ('spiky', 'bun') else 2 * s)


def _draw_hair_front(pen, look, cx, hy, r):
    hs, hair = look['hair_style'], look['hair']
    top = [(cx + r * 1.08 * math.cos(t), hy + r * 1.06 * math.sin(t)) for t in [math.pi + i * math.pi / 8 for i in range(9)]]
    fringe = [(cx + r * 0.95, hy - r * 0.05), (cx + r * 0.62, hy - r * 0.5), (cx + r * 0.3, hy - r * 0.22),
              (cx - r * 0.12, hy - r * 0.55), (cx - r * 0.5, hy - r * 0.25), (cx - r * 0.98, hy - r * 0.05)]
    if hs == 'spiky':
        pts = []
        for i in range(8):
            t = math.pi + i * math.pi / 7
            pts.append((cx + r * 1.0 * math.cos(t), hy + r * 1.0 * math.sin(t)))
            if i < 7:
                t2 = t + math.pi / 14
                pts.append((cx + r * 1.6 * math.cos(t2), hy + r * 1.55 * math.sin(t2)))
        pen.poly(pts + fringe[1:-1], fill=hair)
        _draw_goggles(pen, look, cx, hy, r)
        return
    if hs == 'buzz':
        pen.poly(top + [(cx + r * 0.9, hy - r * 0.45), (cx - r * 0.9, hy - r * 0.45)], fill=hair)
        return
    if hs == 'bun':
        pen.blob(cx, hy - r * 1.25, r * 0.32, r * 0.3, fill=hair, n=9)
    if hs == 'curly':
        for k in range(7):
            t = math.pi + k * math.pi / 6
            pen.blob(cx + r * 1.0 * math.cos(t), hy + r * 1.02 * math.sin(t), r * 0.3, r * 0.3, fill=hair, n=8, w=2.4)
    pen.poly(top + fringe[1:], fill=hair)
    if hs == 'bob':
        pen.poly([(cx - r * 1.08, hy - r * 0.1), (cx - r * 1.12, hy + r * 1.0), (cx - r * 0.7, hy + r * 1.0), (cx - r * 0.6, hy - r * 0.1)], fill=hair)
        pen.poly([(cx + r * 1.08, hy - r * 0.1), (cx + r * 1.12, hy + r * 1.0), (cx + r * 0.7, hy + r * 1.0), (cx + r * 0.6, hy - r * 0.1)], fill=hair)
    if look['clip']:
        pen.rect(cx + r * 0.6, hy - r * 0.55, r * 0.34, r * 0.14, fill=look['accent'], w=2.0, double=False)
    _draw_goggles(pen, look, cx, hy, r)


def _draw_goggles(pen, look, cx, hy, r):
    if look['goggles']:
        pen.curve([(cx - r * 0.98, hy - r * 0.55), (cx, hy - r * 0.7), (cx + r * 0.98, hy - r * 0.55)], w=4.0, color='#555566', double=False)
        for side in (-1, 1):
            pen.blob(cx + side * r * 0.36, hy - r * 0.72, r * 0.24, r * 0.2, fill='#7fd6e6', n=8, w=2.4)


def _draw_face(pen, look, cx, hy, r, speaking, mood, gaze):
    ink = pen.t['ink']
    ey = hy + r * 0.1
    big = mood == 'surprised'
    for side in (-1, 1):
        ex = cx + side * r * 0.4 + gaze * r * 0.05
        pen.blob(ex, ey, r * (0.1 if not big else 0.13), r * (0.15 if not big else 0.19), fill=ink, n=8, stroke=False)
        pen.blob(ex + r * 0.025, ey - r * 0.05, r * 0.03, r * 0.03, fill='#ffffff', n=6, stroke=False)
        pen.line(ex - r * 0.17, ey - r * (0.3 if not big else 0.4), ex + r * 0.17, ey - r * (0.34 if mood != 'worried' else 0.26), w=2.2, double=False, amp=0.6)
        if look['glasses']:
            pen.blob(ex, ey, r * 0.27, r * 0.25, fill=None, n=10, w=2.4, double=False)
    if look['glasses']:
        pen.line(cx - r * 0.13, ey, cx + r * 0.13, ey, w=2.2, double=False, amp=0.4)
    my = hy + r * 0.56
    if speaking or big:
        pen.blob(cx, my, r * (0.14 if not big else 0.12), r * (0.12 if not big else 0.17), fill='#7a2f3b', n=8, w=2.2, double=False)
    elif mood == 'worried':
        pen.curve([(cx - r * 0.15, my + r * 0.05), (cx, my - r * 0.03), (cx + r * 0.15, my + r * 0.05)], w=2.4, double=False, amp=0.5)
    else:
        pen.curve([(cx - r * 0.17, my - r * 0.02), (cx, my + r * 0.09), (cx + r * 0.17, my - r * 0.02)], w=2.4, double=False, amp=0.5)
    if pen.style != 'manga':
        for side in (-1, 1):
            pen.blob(cx + side * r * 0.62, hy + r * 0.42, r * 0.14, r * 0.08, fill='#f7a8a8', n=6, stroke=False, op=0.7)


def _draw_creature(pen, look, cx, base, s, speaking, mood):
    ink = pen.t['ink']
    body, acc = look['outfit'], look['accent']
    k = s * (0.8 if look['small'] else 1.0)
    float_up = 40 * k if look['kind'] == 'robot' else 0
    b = base - float_up
    pen.blob(cx, base + 3 * s, 48 * k, 8 * k, fill='#9a9a9a', stroke=False, op=0.28)
    if look['kind'] == 'dragon':
        pen.poly([(cx - 40 * k, b - 90 * k), (cx - 105 * k, b - 150 * k), (cx - 70 * k, b - 60 * k)], fill=acc)
        pen.poly([(cx + 40 * k, b - 90 * k), (cx + 105 * k, b - 150 * k), (cx + 70 * k, b - 60 * k)], fill=acc)
        pen.curve([(cx + 40 * k, b - 20 * k), (cx + 95 * k, b - 10 * k), (cx + 110 * k, b - 50 * k)], w=7 * k, color=body)
    elif look['kind'] == 'animal':
        pen.blob(cx + 62 * k, b - 55 * k, 26 * k, 54 * k, fill=acc, n=10)
    if look['kind'] == 'robot':
        pen.blob(cx, b - 62 * k, 50 * k, 50 * k, fill=body)
        pen.rect(cx - 34 * k, b - 150 * k, 68 * k, 54 * k, fill=_mix(body, '#ffffff', 0.25))
        pen.line(cx, b - 150 * k, cx, b - 178 * k, w=3)
        pen.blob(cx, b - 183 * k, 7 * k, 7 * k, fill=acc, n=8, w=2.2)
        pen.rect(cx - 26 * k, b - 142 * k, 52 * k, 38 * k, fill='#7fd6e6' if pen.style != 'manga' else '#cccccc', w=2.2, double=False)
        head_y, face_r = b - 123 * k, 14 * k
        top = b - 183 * k
    else:
        pen.blob(cx - 22 * k, b - 6 * k, 15 * k, 10 * k, fill=body, n=8)
        pen.blob(cx + 22 * k, b - 6 * k, 15 * k, 10 * k, fill=body, n=8)
        pen.blob(cx, b - 58 * k, 50 * k, 52 * k, fill=body)
        pen.blob(cx, b - 52 * k, 28 * k, 32 * k, fill=_mix(body, '#ffffff', 0.55), n=10, stroke=False)
        head_y = b - 140 * k
        pen.blob(cx, head_y, 42 * k, 38 * k, fill=body)
        if look['kind'] == 'dragon':
            for side in (-1, 1):
                pen.poly([(cx + side * 26 * k, head_y - 30 * k), (cx + side * 40 * k, head_y - 66 * k), (cx + side * 12 * k, head_y - 38 * k)], fill=acc)
        else:
            for side in (-1, 1):
                pen.poly([(cx + side * 38 * k, head_y - 18 * k), (cx + side * 34 * k, head_y - 74 * k), (cx + side * 10 * k, head_y - 34 * k)], fill=body)
                pen.poly([(cx + side * 33 * k, head_y - 26 * k), (cx + side * 31 * k, head_y - 56 * k), (cx + side * 18 * k, head_y - 34 * k)], fill=acc, stroke=False)
        face_r = 14 * k
        top = head_y - (74 if look['kind'] != 'dragon' else 66) * k
    for side in (-1, 1):
        pen.blob(cx + side * 17 * k, head_y - 2 * k, 5.2 * k, 7 * k, fill=ink, n=8, stroke=False)
        pen.blob(cx + side * 17 * k + 1.5 * k, head_y - 5 * k, 1.8 * k, 1.8 * k, fill='#ffffff', n=6, stroke=False)
    if speaking or mood == 'surprised':
        pen.blob(cx, head_y + 18 * k, 8 * k, 7 * k, fill='#7a2f3b', n=8, w=2.0, double=False)
    else:
        pen.curve([(cx - 9 * k, head_y + 14 * k), (cx, head_y + 21 * k), (cx + 9 * k, head_y + 14 * k)], w=2.2, double=False, amp=0.4)
    return cx, top - 2


# --------------------------------------------------------------------------------------------------------- props
def _col(pen, color):
    return color


def draw_prop(pen, name, x, y, s):
    """Props are anchored with (x, y) at the bottom center and s ~ their height."""
    g = {'green': '#4caf6a', 'dgreen': '#2f8a4d', 'brown': '#8b5a36', 'blue': '#5aa9e6', 'yellow': '#f5c542', 'white': '#ffffff',
         'red': '#d9453d', 'grey': '#b5bac4', 'orange': '#f08a24', 'pink': '#f08fb0', 'cyan': '#7fd6e6'}
    fn = _PROP_FUNCS.get(name)
    if fn:
        fn(pen, x, y, s, g)


def _tree(p, x, y, s, g):
    p.poly([(x - s * 0.06, y), (x - s * 0.04, y - s * 0.45), (x + s * 0.05, y - s * 0.45), (x + s * 0.08, y)], fill=g['brown'])
    for dx, dy, r in ((-0.18, -0.58, 0.24), (0.17, -0.6, 0.24), (0.0, -0.78, 0.27)):
        p.blob(x + dx * s, y + dy * s, r * s, r * s * 0.92, fill=g['green'])
    p.hatch(x - s * 0.1, y - s * 0.4, s * 0.12, s * 0.35, n=3, width=1.2)


def _sun(p, x, y, s, g):
    cy = y - s * 0.5
    for i in range(10):
        a = math.tau * i / 10 + 0.2
        p.line(x + math.cos(a) * s * 0.34, cy + math.sin(a) * s * 0.34, x + math.cos(a) * s * 0.5, cy + math.sin(a) * s * 0.5, w=3.2)
    p.blob(x, cy, s * 0.26, s * 0.26, fill=g['yellow'])


def _moon(p, x, y, s, g):
    cy = y - s * 0.5
    p.blob(x, cy, s * 0.3, s * 0.3, fill='#fdf3b8')
    p.blob(x + s * 0.13, cy - s * 0.05, s * 0.26, s * 0.26, fill=p.t['night'], stroke=False)
    for dx, dy in ((-0.5, -0.1), (0.5, 0.2), (0.4, -0.45), (-0.35, 0.35)):
        px, py, r = x + dx * s, cy + dy * s, s * 0.05
        p.poly([(px, py - r * 1.6), (px + r * 0.5, py - r * 0.5), (px + r * 1.6, py), (px + r * 0.5, py + r * 0.5), (px, py + r * 1.6),
                (px - r * 0.5, py + r * 0.5), (px - r * 1.6, py), (px - r * 0.5, py - r * 0.5)], fill='#fdf3b8', w=1.6, double=False)


def _cloud(p, x, y, s, g):
    cy = y - s * 0.4
    for dx, dy, r in ((-0.22, 0.04, 0.17), (0.0, -0.08, 0.22), (0.24, 0.02, 0.18), (0.05, 0.08, 0.15)):
        p.blob(x + dx * s, cy + dy * s, r * s, r * s * 0.85, fill=g['white'], n=9, stroke=False)
    p.curve([(x - s * 0.4, cy + s * 0.14), (x - s * 0.3, cy - s * 0.04), (x - s * 0.12, cy - s * 0.2), (x + s * 0.12, cy - s * 0.2),
             (x + s * 0.34, cy - s * 0.02), (x + s * 0.42, cy + s * 0.14), (x + s * 0.1, cy + s * 0.2), (x - s * 0.25, cy + s * 0.2)], w=3)


def _rain(p, x, y, s, g):
    _cloud(p, x, y - s * 0.12, s, g)
    for i in range(6):
        dx = (i - 2.5) * s * 0.13
        p.line(x + dx, y - s * 0.12, x + dx - s * 0.06, y + s * 0.04, w=3, color='#3f72d9', double=False)


def _plant(p, x, y, s, g):
    for dx, h in ((-0.18, 0.5), (0.0, 0.8), (0.17, 0.62)):
        p.curve([(x + dx * s, y), (x + dx * s * 0.8, y - h * s * 0.5), (x + dx * s * 1.4, y - h * s)], w=3.6, color=g['dgreen'], double=False)
    for dx, dy, side in ((-0.22, 0.4, -1), (0.2, 0.34, 1), (0.02, 0.58, -1)):
        px, py = x + dx * s, y - dy * s
        p.poly([(px, py), (px + side * s * 0.22, py - s * 0.1), (px + side * s * 0.05, py + s * 0.06)], fill=g['green'], w=2.4, double=False)
    p.blob(x + s * 0.02, y - s * 0.84, s * 0.1, s * 0.1, fill=g['pink'], n=9, w=2.4)
    p.blob(x + s * 0.02, y - s * 0.84, s * 0.035, s * 0.035, fill=g['yellow'], n=6, w=1.6, double=False)
    p.hatch(x - s * 0.3, y - s * 0.03, s * 0.6, s * 0.06, n=5, width=1.4)


def _water(p, x, y, s, g):
    p.blob(x, y, s, s * 0.19, fill=g['blue'], n=14)
    for k in range(5):
        wx = x + (k - 2) * s * 0.34 + p.j(s * 0.04)
        wy = y + (k % 2 - 0.5) * s * 0.12
        p.curve([(wx - s * 0.1, wy), (wx - s * 0.05, wy - s * 0.03), (wx, wy), (wx + s * 0.05, wy - s * 0.03), (wx + s * 0.1, wy)], w=2.2, double=False, color='#ffffff' if p.style != 'manga' else p.t['ink'])


def _fish(p, x, y, s, g):
    cy = y - s * 0.3
    p.poly([(x + s * 0.28, cy), (x + s * 0.5, cy - s * 0.2), (x + s * 0.5, cy + s * 0.2)], fill=g['orange'])
    p.blob(x, cy, s * 0.34, s * 0.2, fill=g['orange'])
    p.blob(x - s * 0.17, cy - s * 0.04, s * 0.04, s * 0.04, fill=p.t['ink'], n=6, stroke=False)
    p.curve([(x - s * 0.05, cy - s * 0.12), (x + s * 0.02, cy), (x - s * 0.05, cy + s * 0.12)], w=2, double=False)


def _frog(p, x, y, s, g):
    p.blob(x, y - s * 0.28, s * 0.4, s * 0.28, fill=g['green'])
    for side in (-1, 1):
        p.blob(x + side * s * 0.2, y - s * 0.55, s * 0.12, s * 0.12, fill=g['white'], n=9, w=2.4)
        p.blob(x + side * s * 0.2, y - s * 0.55, s * 0.045, s * 0.045, fill=p.t['ink'], n=6, stroke=False)
        p.blob(x + side * s * 0.38, y - s * 0.05, s * 0.16, s * 0.06, fill=g['green'], n=8, w=2.4)
    p.curve([(x - s * 0.2, y - s * 0.34), (x, y - s * 0.26), (x + s * 0.2, y - s * 0.34)], w=2.2, double=False)


def _bird(p, x, y, s, g):
    cy = y - s * 0.42
    p.line(x - s * 0.05, cy + s * 0.25, x - s * 0.05, y, w=3, double=False)
    p.line(x + s * 0.08, cy + s * 0.25, x + s * 0.08, y, w=3, double=False)
    p.poly([(x - s * 0.36, cy + s * 0.06), (x - s * 0.62, cy + s * 0.24), (x - s * 0.34, cy + s * 0.18)], fill=g['blue'])
    p.blob(x, cy, s * 0.38, s * 0.27, fill=g['blue'])
    p.blob(x + s * 0.3, cy - s * 0.24, s * 0.17, s * 0.17, fill=g['blue'], n=9)
    p.poly([(x + s * 0.44, cy - s * 0.28), (x + s * 0.62, cy - s * 0.22), (x + s * 0.44, cy - s * 0.16)], fill=g['yellow'], w=2.2, double=False)
    p.blob(x + s * 0.34, cy - s * 0.27, s * 0.03, s * 0.03, fill=p.t['ink'], n=6, stroke=False)
    p.curve([(x - s * 0.15, cy - s * 0.02), (x + s * 0.05, cy + s * 0.12), (x + s * 0.2, cy - s * 0.05)], w=2.2, double=False)


def _bug(p, x, y, s, g):
    cy = y - s * 0.28
    for k in range(3):
        lx = x - s * 0.2 + k * s * 0.2
        p.line(lx, cy + s * 0.05, lx - s * 0.1, y, w=2.4, double=False)
        p.line(lx, cy + s * 0.05, lx + s * 0.1, y, w=2.4, double=False)
    p.blob(x - s * 0.12, cy - s * 0.02, s * 0.34, s * 0.14, fill=g['green'])
    p.blob(x + s * 0.3, cy - s * 0.05, s * 0.13, s * 0.11, fill=g['green'], n=9)
    p.blob(x + s * 0.34, cy - s * 0.08, s * 0.025, s * 0.025, fill=p.t['ink'], n=6, stroke=False)
    p.curve([(x + s * 0.36, cy - s * 0.14), (x + s * 0.5, cy - s * 0.34), (x + s * 0.6, cy - s * 0.36)], w=2, double=False)
    p.curve([(x - s * 0.4, cy - s * 0.04), (x - s * 0.58, cy - s * 0.2), (x - s * 0.7, cy - s * 0.02)], w=2.6, double=False)


def _animal(p, x, y, s, g):
    cy = y - s * 0.34
    p.blob(x - s * 0.5, cy - s * 0.1, s * 0.12, s * 0.28, fill=g['orange'], n=9)
    for dx in (-0.28, 0.2):
        p.rect(x + dx * s, cy + s * 0.08, s * 0.1, s * 0.26, fill=g['orange'], w=2.6, double=False)
    p.blob(x - s * 0.05, cy, s * 0.42, s * 0.24, fill=g['orange'])
    p.blob(x + s * 0.4, cy - s * 0.2, s * 0.19, s * 0.17, fill=g['orange'], n=9)
    for dx in (0.3, 0.46):
        p.poly([(x + dx * s - s * 0.05, cy - s * 0.32), (x + dx * s, cy - s * 0.52), (x + dx * s + s * 0.07, cy - s * 0.32)], fill=g['orange'], w=2.4, double=False)
    p.blob(x + s * 0.46, cy - s * 0.22, s * 0.025, s * 0.025, fill=p.t['ink'], n=6, stroke=False)
    p.blob(x + s * 0.57, cy - s * 0.15, s * 0.03, s * 0.025, fill=p.t['ink'], n=6, stroke=False)


def _flask(p, x, y, s, g):
    p.poly([(x - s * 0.1, y - s), (x + s * 0.1, y - s), (x + s * 0.1, y - s * 0.62), (x + s * 0.36, y - s * 0.06), (x + s * 0.32, y), (x - s * 0.32, y),
            (x - s * 0.36, y - s * 0.06), (x - s * 0.1, y - s * 0.62)], fill=g['white'])
    p.poly([(x - s * 0.24, y - s * 0.3), (x + s * 0.24, y - s * 0.3), (x + s * 0.33, y - s * 0.07), (x + s * 0.3, y - s * 0.02), (x - s * 0.3, y - s * 0.02),
            (x - s * 0.33, y - s * 0.07)], fill=g['green'], w=2.2, double=False)
    p.line(x - s * 0.13, y - s, x + s * 0.13, y - s, w=4.5, double=False)
    for dx, dy, r in ((-0.05, 0.5, 0.05), (0.07, 0.68, 0.04), (0.0, 0.84, 0.035)):
        p.blob(x + dx * s, y - dy * s, r * s, r * s, fill=g['white'], n=7, w=2, double=False)


def _microscope(p, x, y, s, g):
    p.blob(x, y - s * 0.04, s * 0.32, s * 0.05, fill=g['grey'], n=9)
    p.curve([(x - s * 0.1, y - s * 0.08), (x + s * 0.3, y - s * 0.3), (x + s * 0.3, y - s * 0.62), (x + s * 0.1, y - s * 0.86)], w=s * 0.1, color=g['grey'], double=False)
    p.poly([(x - s * 0.18, y - s * 0.62), (x - s * 0.04, y - s * 0.96), (x + s * 0.12, y - s * 0.9), (x - s * 0.02, y - s * 0.56)], fill=g['grey'])
    p.rect(x - s * 0.3, y - s * 0.2, s * 0.34, s * 0.05, fill=g['white'], w=2.4, double=False)
    p.line(x - s * 0.1, y - s * 0.56, x - s * 0.1, y - s * 0.28, w=3, double=False)


def _book(p, x, y, s, g):
    top = y - s * 0.34
    p.poly([(x, top + s * 0.04), (x - s * 0.5, top - s * 0.06), (x - s * 0.52, y - s * 0.04), (x, y + s * 0.06)], fill=g['white'])
    p.poly([(x, top + s * 0.04), (x + s * 0.5, top - s * 0.06), (x + s * 0.52, y - s * 0.04), (x, y + s * 0.06)], fill=g['white'])
    for k in range(3):
        o = (k + 1) * s * 0.07
        p.line(x - s * 0.42, top + o, x - s * 0.06, top + o + s * 0.07, w=1.8, double=False, amp=0.8)
        p.line(x + s * 0.06, top + o + s * 0.07, x + s * 0.42, top + o, w=1.8, double=False, amp=0.8)
    p.line(x, top + s * 0.04, x, y + s * 0.06, w=3, double=False)


def _mountain(p, x, y, s, g):
    p.poly([(x - s * 0.7, y), (x - s * 0.1, y - s * 0.78), (x + s * 0.2, y)], fill=g['grey'])
    p.poly([(x - s * 0.1, y), (x + s * 0.34, y - s * 0.95), (x + s * 0.8, y)], fill=_mix(g['grey'], '#6a7080', 0.3))
    p.poly([(x + s * 0.22, y - s * 0.74), (x + s * 0.34, y - s * 0.95), (x + s * 0.46, y - s * 0.74), (x + s * 0.36, y - s * 0.7), (x + s * 0.3, y - s * 0.76)], fill=g['white'], w=2.4, double=False)
    p.hatch(x + s * 0.4, y - s * 0.5, s * 0.3, s * 0.5, n=5, width=1.4)


def _tower(p, x, y, s, g):
    stone = '#c9c2b4'
    p.rect(x - s * 0.18, y - s * 0.8, s * 0.36, s * 0.8, fill=stone)
    for k in range(3):
        p.rect(x - s * 0.2 + k * s * 0.15, y - s * 0.9, s * 0.1, s * 0.1, fill=stone, w=2.4, double=False)
    p.poly([(x - s * 0.08, y), (x - s * 0.08, y - s * 0.2), (x, y - s * 0.28), (x + s * 0.08, y - s * 0.2), (x + s * 0.08, y)], fill=g['brown'], w=2.4, double=False)
    p.rect(x - s * 0.04, y - s * 0.6, s * 0.08, s * 0.14, fill=g['yellow'], w=2.2, double=False)
    p.line(x, y - s * 0.9, x, y - s * 1.1, w=2.6, double=False)
    p.poly([(x, y - s * 1.1), (x + s * 0.18, y - s * 1.04), (x, y - s * 0.98)], fill=g['red'], w=2, double=False)


def _bridge(p, x, y, s, g):
    p.curve([(x - s * 0.6, y - s * 0.12), (x - s * 0.3, y - s * 0.36), (x + s * 0.3, y - s * 0.36), (x + s * 0.6, y - s * 0.12)], w=s * 0.12, color=g['brown'], double=False)
    p.curve([(x - s * 0.6, y - s * 0.12), (x - s * 0.3, y - s * 0.36), (x + s * 0.3, y - s * 0.36), (x + s * 0.6, y - s * 0.12)], w=2.6, color=p.t['ink'], double=False)
    for dx in (-0.4, -0.2, 0.0, 0.2, 0.4):
        p.line(x + dx * s, y - s * 0.3 + abs(dx) * s * 0.3, x + dx * s, y - s * 0.05, w=2.4, double=False)
    for dx in (-0.6, 0.6):
        p.rect(x + dx * s - s * 0.04, y - s * 0.3, s * 0.08, s * 0.3, fill='#c9c2b4', w=2.4, double=False)


def _bolt(p, x, y, s, g):
    cy = y - s * 0.58
    for i in range(7):
        a = math.pi + i * math.pi / 6
        p.line(x + math.cos(a) * s * 0.4, cy + math.sin(a) * s * 0.4, x + math.cos(a) * s * 0.52, cy + math.sin(a) * s * 0.52, w=2.6, double=False)
    p.blob(x, cy, s * 0.3, s * 0.3, fill=g['yellow'])
    p.rect(x - s * 0.13, cy + s * 0.27, s * 0.26, s * 0.16, fill=g['grey'], w=2.6, double=False)
    p.poly([(x + s * 0.04, cy - s * 0.2), (x - s * 0.1, cy + s * 0.02), (x + s * 0.02, cy + s * 0.02), (x - s * 0.04, cy + s * 0.2),
            (x + s * 0.12, cy - s * 0.04), (x, cy - s * 0.04)], fill=g['white'], w=2, double=False)


def _clock(p, x, y, s, g):
    cy = y - s * 0.5
    p.blob(x, cy, s * 0.4, s * 0.4, fill=g['white'])
    for i in range(12):
        a = math.tau * i / 12
        p.line(x + math.cos(a) * s * 0.32, cy + math.sin(a) * s * 0.32, x + math.cos(a) * s * 0.37, cy + math.sin(a) * s * 0.37, w=2, double=False, amp=0.3)
    p.line(x, cy, x + s * 0.02, cy - s * 0.25, w=3.4, double=False)
    p.line(x, cy, x + s * 0.17, cy + s * 0.05, w=3.4, double=False)


def _house(p, x, y, s, g):
    p.rect(x - s * 0.38, y - s * 0.42, s * 0.76, s * 0.42, fill='#f3d9a8')
    p.poly([(x - s * 0.46, y - s * 0.42), (x, y - s * 0.82), (x + s * 0.46, y - s * 0.42)], fill=g['red'])
    p.rect(x - s * 0.08, y - s * 0.24, s * 0.16, s * 0.24, fill=g['brown'], w=2.4, double=False)
    p.rect(x + s * 0.17, y - s * 0.34, s * 0.14, s * 0.14, fill=g['cyan'], w=2.4, double=False)
    p.rect(x - s * 0.31, y - s * 0.34, s * 0.14, s * 0.14, fill=g['cyan'], w=2.4, double=False)


def _planet(p, x, y, s, g):
    cy = y - s * 0.5
    p.blob(x, cy, s * 0.27, s * 0.27, fill=g['orange'])
    p.curve([(x - s * 0.5, cy + s * 0.12), (x - s * 0.2, cy + s * 0.2), (x + s * 0.2, cy + s * 0.12), (x + s * 0.5, cy - s * 0.1)], w=3.2, double=False)
    p.hatch(x - s * 0.1, cy - s * 0.15, s * 0.3, s * 0.3, n=4, width=1.4)
    for dx, dy in ((-0.5, -0.3), (0.45, -0.35), (0.5, 0.25)):
        p.blob(x + dx * s, cy + dy * s, s * 0.03, s * 0.03, fill=g['yellow'], n=6, w=1.6, double=False)


def _board(p, x, y, s, g):
    p.line(x - s * 0.4, y, x - s * 0.34, y - s * 0.3, w=3, double=False)
    p.line(x + s * 0.4, y, x + s * 0.34, y - s * 0.3, w=3, double=False)
    p.rect(x - s * 0.5, y - s * 0.82, s * 1.0, s * 0.55, fill='#3d6b5a' if p.style != 'manga' else '#555555')
    for k in range(3):
        p.line(x - s * 0.4, y - s * 0.68 + k * s * 0.13, x - s * 0.4 + s * (0.5 - k * 0.1), y - s * 0.68 + k * s * 0.13, w=2.6, color='#ffffff', double=False, amp=0.8)
    p.line(x + s * 0.18, y - s * 0.6, x + s * 0.36, y - s * 0.6, w=2.8, color='#ffffff', double=False, amp=0.4)
    p.line(x + s * 0.18, y - s * 0.5, x + s * 0.36, y - s * 0.5, w=2.8, color='#ffffff', double=False, amp=0.4)


def _apple(p, x, y, s, g):
    cy = y - s * 0.35
    p.blob(x - s * 0.1, cy, s * 0.22, s * 0.25, fill=g['red'], n=10)
    p.blob(x + s * 0.1, cy, s * 0.22, s * 0.25, fill=g['red'], n=10, stroke=True)
    p.line(x, cy - s * 0.2, x + s * 0.04, cy - s * 0.42, w=3, double=False)
    p.poly([(x + s * 0.04, cy - s * 0.36), (x + s * 0.26, cy - s * 0.46), (x + s * 0.16, cy - s * 0.28)], fill=g['green'], w=2.2, double=False)


def _heart(p, x, y, s, g):
    cy = y - s * 0.5
    pts = []
    for i in range(24):
        t = math.tau * i / 24
        hx = 16 * math.sin(t) ** 3
        hy = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((x + hx * s / 38, cy + hy * s / 38))
    p.shape(pts, fill=g['red'], closed=True, smooth=True, amp=0.8)


_PROP_FUNCS = {'tree': _tree, 'sun': _sun, 'moon': _moon, 'cloud': _cloud, 'rain': _rain, 'plant': _plant, 'water': _water,
               'fish': _fish, 'frog': _frog, 'bird': _bird, 'bug': _bug, 'animal': _animal, 'flask': _flask,
               'microscope': _microscope, 'book': _book, 'mountain': _mountain, 'tower': _tower, 'bridge': _bridge,
               'bolt': _bolt, 'clock': _clock, 'house': _house, 'planet': _planet, 'board': _board, 'apple': _apple,
               'heart': _heart}


def pick_props(primary, secondary, rng, limit=4):
    """Prop names ordered by where their keyword first appears (scene text before dialogue)."""
    found = {}
    for name, rx in _PROP_RE:
        m = rx.search(primary)
        if m:
            found[name] = m.start()
    for name, rx in _PROP_RE:
        if name not in found:
            m = rx.search(secondary)
            if m:
                found[name] = 5000 + m.start()
    names = [n for n, _ in sorted(found.items(), key=lambda kv: kv[1])]
    if 'water' in names and 'rain' in names and 'cloud' in names:
        names.remove('cloud')
    if not names:
        names = [rng.choice(['book', 'bolt', 'plant', 'clock'])]
    return names[:limit]


# ----------------------------------------------------------------------------------------------------- composition
def _defs(pen, uid, style, seed_int, w=W, h=H):
    ink = pen.t['ink']
    parts = [
        f'<filter id="rg{uid}" x="-2%" y="-2%" width="104%" height="104%"><feTurbulence type="fractalNoise" baseFrequency="0.035" '
        f'numOctaves="2" seed="{seed_int % 997}" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="3.2" '
        f'xChannelSelector="R" yChannelSelector="G"/></filter>',
        f'<clipPath id="cp{uid}"><rect x="14" y="14" width="{w - 28}" height="{h - 28}"/></clipPath>',
    ]
    if style == 'manga':
        parts.append(f'<pattern id="tl{uid}" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(30)">'
                     f'<rect width="7" height="7" fill="#fff"/><circle cx="3.5" cy="3.5" r="0.95" fill="{ink}"/></pattern>')
        parts.append(f'<pattern id="tm{uid}" width="5.5" height="5.5" patternUnits="userSpaceOnUse" patternTransform="rotate(30)">'
                     f'<rect width="5.5" height="5.5" fill="#fff"/><circle cx="2.75" cy="2.75" r="1.45" fill="{ink}"/></pattern>')
    else:
        color = '#e8590c' if style == 'comic' else '#8aa2d0'
        parts.append(f'<pattern id="ht{uid}" width="9" height="9" patternUnits="userSpaceOnUse" patternTransform="rotate(25)">'
                     f'<circle cx="4.5" cy="4.5" r="1.9" fill="{color}"/></pattern>')
    return '<defs>' + ''.join(parts) + '</defs>'


def _background(pen, uid, scene_text, night):
    t = pen.t
    hz = HORIZON
    indoor = bool(INDOOR.search(scene_text))
    if night:
        pen.rect(0, 0, W, H, fill=t['night'], stroke=False)
    elif indoor:
        pen.rect(0, 0, W, H, fill=t['wall'], stroke=False)
        pen.poly([(0, hz + 10), (W, hz + 10), (W, H), (0, H)], fill=t['floor'], double=False)
        pen.rect(70, 100, 130, 120, fill='#bfe3f7' if pen.style != 'manga' else '#ffffff', w=t['w'])
        pen.line(135, 100, 135, 220, w=2.4, double=False)
        pen.line(70, 160, 200, 160, w=2.4, double=False)
    else:
        pen.rect(0, 0, W, H, fill=t['sky'], stroke=False)
        pts = [(-10, hz)]
        for k in range(1, 8):
            pts.append((k * W / 7, hz + pen.j(12)))
        pts += [(W + 10, hz), (W + 10, H + 10), (-10, H + 10)]
        pen.shape(pts, fill=t['ground'], closed=True, smooth=False, double=False, amp=3.0)
    # shading: halftone dots (colour styles) or screentone (manga), as a rough band under the horizon
    band = [(0, hz), (W, hz), (W, hz + 90), (0, hz + 120)]
    if pen.style == 'manga':
        pen.shape([(0, 0), (240, 0), (0, 220)], fill='#999999', closed=True, stroke=False, amp=2)
    elif t['dots']:
        pen.out.append(f'<path d="{pen._poly(band, True)}" fill="url(#ht{uid})" opacity="0.5"/>')
        pen.out.append(f'<path d="{pen._poly([(0, 0), (280, 0), (0, 240)], True)}" fill="url(#ht{uid})" opacity="0.45"/>')
    else:
        pen.out.append(f'<path d="{pen._poly([(0, 0), (220, 0), (0, 190)], True)}" fill="url(#ht{uid})" opacity="0.28"/>')
    return indoor


def _speed_lines(pen, cx, cy, heavy, inner=300):
    n = 40 if heavy else 22
    for i in range(n):
        a = math.tau * i / n + pen.j(0.05)
        r0 = pen.rng.uniform(inner, inner + 60)
        r1 = r0 + pen.rng.uniform(70, 160)
        wd = pen.rng.uniform(1.5, 4.5) * (1.4 if pen.style == 'manga' else 1)
        nx, ny = -math.sin(a), math.cos(a)
        tip = (cx + math.cos(a) * r0, cy + math.sin(a) * r0)
        b1 = (cx + math.cos(a) * r1 + nx * wd, cy + math.sin(a) * r1 + ny * wd)
        b2 = (cx + math.cos(a) * r1 - nx * wd, cy + math.sin(a) * r1 - ny * wd)
        pen.out.append(f'<path d="M{_num(tip[0])} {_num(tip[1])} L{_num(b1[0])} {_num(b1[1])} L{_num(b2[0])} {_num(b2[1])}Z" '
                       f'fill="{pen.t["ink"]}" opacity="{0.55 if pen.style != "manga" else 0.9}"/>')


HORIZON = 372


def _text_el(x, y, tokens, fs, anchor='middle', fill='#1a1a24'):
    spans = []
    for i, (tok, bold) in enumerate(tokens):
        text = escape(tok + (' ' if i < len(tokens) - 1 else ''))
        spans.append(f'<tspan font-weight="700" fill="#b3261e">{text}</tspan>' if bold else f'<tspan>{text}</tspan>')
    return (f'<text x="{_num(x)}" y="{_num(y)}" font-size="{_num(fs)}" text-anchor="{anchor}" xml:space="preserve" '
            f'fill="{fill}">{"".join(spans)}</text>')


def _layout_bubbles(dialogue, emph, anchors):
    """Choose a font size that fits all bubbles into the top band; return placed bubbles with wrapped lines."""
    shown = dialogue[:2]  # at most two bubbles per cell
    maxw = 690 if len(shown) == 1 else 560
    for fs in (24, 22, 20, 18, 16, 15):
        gap, h_total, boxes = 10, 0, []
        for d in shown:
            text = clean(d['text'], 240)
            marks = [False] * len(text)
            low = text.lower()
            for term in emph:
                for m in re.finditer(re.escape(term.lower()), low):
                    for k in range(m.start(), m.end()):
                        marks[k] = True
            lines = _wrap(text, marks, fs, maxw - 36)
            w = min(maxw, max(_tw(' '.join(t for t, _ in ln), fs) for ln in lines) + 40) if lines else 80
            h = len(lines) * fs * 1.28 + 26
            boxes.append((d, lines, w, h))
            h_total += h + gap
        if h_total - gap <= 190 or fs == 15:
            return boxes, fs
    return [], 15


def _speaker_key(name):
    return clean(name, 60).lower()


def _normalize_dialogue(raw):
    out = []
    if isinstance(raw, (str, bytes)):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return out
    for item in raw:
        if isinstance(item, str):
            speaker, text = '', item
        else:
            d = _d(item)
            speaker, text = d.get('speaker') or d.get('name') or '', d.get('text') or d.get('line') or ''
        text = clean(text, 600)
        if text:
            out.append({'speaker': clean(speaker, 40), 'text': text})
    return out


def _cast_characters(cast):
    if isinstance(cast, (list, tuple)):
        items = cast
    else:
        items = _d(cast).get('characters') or []
    chars = []
    for item in items if isinstance(items, (list, tuple)) else []:
        d = _d(item)
        if d.get('name') or d.get('id'):
            chars.append(d)
    return chars


def _cast_style(cast, style):
    if style in STYLES:
        return style
    c = _d(cast) if not isinstance(cast, (list, tuple)) else {}
    for key in ('style', 'visual_style'):
        if c.get(key) in STYLES:
            return c[key]
    return 'manhwa'


def _beat(p, pid, index):
    """Four-cell strip beat (ki/sho/ten/ketsu): from the panel, else from its position, else from a `p<N>` id."""
    beat = str(p.get('beat') or p.get('arc_beat') or '').strip().lower()
    if beat in BEATS:
        return beat
    if isinstance(index, int) and index >= 0:
        return BEATS[index % 4]
    m = re.fullmatch(r'\D*(\d+)', pid)
    return BEATS[(int(m.group(1)) - 1) % 4] if m and int(m.group(1)) >= 1 else None


def _head_offset(look, s):
    """Distance from the feet line up to the head center, to place a character by its head."""
    if look['kind'] == 'human':
        return 230 * s
    k = s * (0.8 if look['small'] else 1.0)
    return (123 if look['kind'] == 'robot' else 140) * k + (40 * k if look['kind'] == 'robot' else 0)


def _burst(pen, cx, cy, r, color):
    pts = []
    n = 16
    for i in range(n * 2):
        a = math.tau * i / (n * 2) + pen.j(0.04)
        rr = r * (1.0 if i % 2 == 0 else 0.62) * (1 + pen.j(0.08))
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    pen.poly(pts, fill=color, w=pen.t['w'] * 0.8)


def render_panel_svg(panel, cast=None, style=None, seed=None, index=None):
    """One cell of a four-cell strip as an SVG string (800x600). Deterministic for the same (panel id, seed, content).

    The beat (`panel['beat']`, else derived from `index` or a `p<N>` id) shapes the picture: `ten` gets focus lines and
    an impact burst, `ketsu` a face close-up of the speaker.
    """
    p = _d(panel)
    pid = clean(p.get('id') or 'panel', 96)
    style = _cast_style(cast, style)
    scene = clean(p.get('scene'), 300)
    alt = clean(p.get('alt_text') or scene or f'Comic panel {pid}', 300)
    dialogue = _normalize_dialogue(p.get('dialogue'))
    emphasis = [clean(e, 60) for e in (p.get('emphasis') or []) if clean(e, 60)][:4] if isinstance(p.get('emphasis'), (list, tuple)) else []
    beat = _beat(p, pid, index)
    rng, digest = _rng('panel', pid, seed if seed is not None else '')
    uid = digest[:6]
    pen = Pen(rng, style, uid)
    t = pen.t
    log.info('sketch panel=%s style=%s beat=%s dialogue=%d emphasis=%d', pid, style, beat, len(dialogue), len(emphasis))

    # cast and who appears
    cast_chars = _cast_characters(cast) or _cast_characters(p.get('characters'))
    by_name = {_speaker_key(c.get('name') or c.get('id')): c for c in cast_chars}
    by_id = {_speaker_key(c.get('id') or c.get('name')): c for c in cast_chars}
    present = []
    for d in dialogue:
        key = _speaker_key(d['speaker'])
        if key in NARRATORS or not key:
            continue
        ch = by_name.get(key) or by_id.get(key) or {'id': _slug(key), 'name': d['speaker'], 'appearance': ''}
        if all(_speaker_key(q.get('name') or q.get('id')) != _speaker_key(ch.get('name') or ch.get('id')) for q in present):
            present.append(ch)
    scene_low = scene.lower()
    for c in cast_chars:
        nm = _speaker_key(c.get('name') or c.get('id'))
        if nm and re.search(r'\b' + re.escape(nm) + r'\b', scene_low) and all(_speaker_key(q.get('name') or q.get('id')) != nm for q in present):
            present.append(c)
    present = present[:3]
    if not present and cast_chars and not scene:
        present = cast_chars[:1]
    speaking_keys = {_speaker_key(d['speaker']) for d in dialogue}

    primary = ' '.join([scene, clean(p.get('image_prompt'), 300), alt])
    secondary = ' '.join([' '.join(emphasis)] + [d['text'] for d in dialogue])
    night = bool(NIGHT.search(primary))
    props = pick_props(primary, secondary, rng)
    heavy = any('!' in d['text'] for d in dialogue) or bool(emphasis)

    # beat: ketsu = close-up of the last speaking character; ten = impact on the first one
    def key_of(c):
        return _speaker_key(c.get('name') or c.get('id'))
    speakers = [c for c in present if key_of(c) in speaking_keys] or present
    closeup = speakers[-1] if beat == 'ketsu' and speakers else None
    focus = speakers[0] if beat == 'ten' and speakers else None
    if closeup is not None:
        present = [closeup]
        pen.t = t = {**t, 'w': t['w'] * 1.5}

    n_ch = len(present)
    xs = {0: [], 1: [400], 2: [270, 540], 3: [180, 400, 620]}[n_ch]
    scale = 3.0 if closeup is not None else {0: 1, 1: 0.95, 2: 0.88, 3: 0.74}[n_ch]
    feet = 535

    _background(pen, uid, primary, night)
    if beat == 'ten':
        _speed_lines(pen, 400, 330, True, inner=170)
    else:
        _speed_lines(pen, 400, 400, heavy or closeup is not None, inner=300)
    if focus is not None:
        fx = xs[present.index(focus)]
        fy = feet - _head_offset(look_for(focus, style), scale)
        _burst(pen, fx, fy, 125, '#ffe066' if style != 'manga' else '#ffffff')

    sky = [n for n in props if n in SKY_PROPS]
    back = [n for n in props if n in BACK_PROPS]
    front = [n for n in props if n not in SKY_PROPS and n not in BACK_PROPS and n != 'water']
    for n, (x, y, s) in zip(sky, [(690, 330, 110), (110, 330, 100), (400, 300, 90)]):
        draw_prop(pen, n, x, y, s)
    if night and 'moon' not in sky:
        draw_prop(pen, 'moon', 690, 330, 110)
    if closeup is None:
        back_slots = [(105, 470, 210), (700, 470, 200), (400, 450, 140)]
        flip = rng.random() < 0.5
        for n, (x, y, s) in zip(back, back_slots[::-1] if flip else back_slots):
            draw_prop(pen, n, x, y, s)
        if 'water' in props:
            draw_prop(pen, 'water', 400, 520, 280)

    heads = {}
    for ch, x in zip(present, xs):
        look = look_for(ch, style)
        key = key_of(ch)
        speaking = key in speaking_keys
        text_all = ' '.join(d['text'] for d in dialogue if _speaker_key(d['speaker']) == key)
        surprised = ('!' in text_all or beat == 'ten') or ('?' in text_all and speaking and rng.random() < 0.5)
        gaze = 1 if x < 400 else -1 if x > 400 else 0
        base = feet if closeup is None else 390 + _head_offset(look, scale)
        heads[key] = draw_character(pen, look, x, base, scale, speaking=speaking, mood='surprised' if surprised else 'calm', gaze=gaze)
    if focus is not None:  # "!" mark beside the head
        hx, htop = heads[key_of(focus)]
        pen.line(hx + 92, htop - 34, hx + 100, htop + 10, w=7, double=False)
        pen.blob(hx + 102, htop + 30, 6, 6, fill=t['ink'], n=8, stroke=False)
    if closeup is None:
        for n, (x, y, s) in zip(front, [(150, 572, 70), (330, 572, 70), (480, 572, 70)]):
            draw_prop(pen, n, x, y, s)

    # caption ribbon with the key term(s), bottom right
    ribbon = None
    if emphasis:
        label = clean(' • '.join(emphasis[:2]), 34)
        w = min(340, _tw(label, 17) + 50)
        x0 = W - 24 - w - 12
        pen.poly([(x0, 560), (x0 + w, 560), (x0 + w + 12, 574), (x0 + w, 588), (x0, 588)], fill='#ffe066', w=t['w'] * 0.8)
        ribbon = (x0 + 14, 580, label)

    # bubbles (max two)
    boxes, fs = _layout_bubbles(dialogue, emphasis, heads)
    y = 24
    bubble_text, nar_text = [], []
    for d, lines, w, h in boxes:
        key = _speaker_key(d['speaker'])
        target = heads.get(key)
        if target is None and key and key not in NARRATORS:  # speaker is outside the frame: tail points off the cell
            target = (W - 90 if len(boxes) > 1 and d is boxes[-1][0] else 110, y + h + 60)
        cx = min(max(target[0] if target else W / 2, w / 2 + 26), W - 26 - w / 2)
        x0, x1, y0, y1 = cx - w / 2, cx + w / 2, y, y + h
        if key in NARRATORS or not key or not target:
            pen.rect(x0, y0, w, h, fill='#fff3b0', w=t['w'])
            pen.rect(x0 + 5, y0 + 5, w - 10, h - 10, fill=None, w=1.2, double=False, amp=0.6)
        else:
            rad = min(24, h / 2)
            pts = []
            for ax, ay, a0 in ((x1 - rad, y0 + rad, -90), (x1 - rad, y1 - rad, 0), (x0 + rad, y1 - rad, 90), (x0 + rad, y0 + rad, 180)):
                for k in range(5):
                    ang = math.radians(a0 + k * 90 / 4)
                    pts.append((ax + rad * math.cos(ang), ay + rad * math.sin(ang)))
            pen.shape(pts, fill='#ffffff', closed=True, smooth=True, w=t['w'], amp=1.0)
            bx = min(max(target[0], x0 + 40), x1 - 40)
            tipy = min(target[1] - 4, y1 + 70)
            tipx = bx + (target[0] - bx) * 0.5
            pen.poly([(bx - 16, y1 - 1), (tipx, max(tipy, y1 + 14)), (bx + 16, y1 - 1)], fill='#ffffff', w=t['w'], double=False)
            pen.out.append(f'<path d="M{_num(bx - 13)} {_num(y1 - 1.6)} L{_num(bx + 13)} {_num(y1 - 1.6)}" stroke="#ffffff" stroke-width="{_num(t["w"] + 2.2)}" fill="none"/>')
        ty = y0 + 11 + fs
        for line in lines:
            bubble_text.append(_text_el(cx, ty - fs * 0.12, line, fs))
            ty += fs * 1.28
        y = y1 + 10
    if ribbon:
        nar_text.append(f'<text x="{_num(ribbon[0])}" y="{_num(ribbon[1])}" font-size="17" font-weight="700" fill="#1a1a24" xml:space="preserve">{escape(ribbon[2])}</text>')

    pen.rect(10, 10, W - 20, H - 20, fill=None, w=t['w'] * 1.9, amp=2.0)  # frame

    desc_bits = []
    if beat:
        desc_bits.append(f'Strip beat: {beat}.')
    if scene:
        desc_bits.append('Scene: ' + scene)
    if dialogue:
        desc_bits.append('Dialogue: ' + ' '.join(f"{d['speaker'] + ': ' if d['speaker'] else ''}{d['text']}" for d in dialogue))
    if emphasis:
        desc_bits.append('Key terms: ' + ', '.join(emphasis))
    desc_bits.append('Placeholder sketch drawn by the app; real artwork was not generated for this panel.')
    desc = ' '.join(desc_bits)
    art = ''.join(pen.out)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
            f'aria-labelledby="ti{uid} de{uid}" lang="en" font-family={quoteattr(FONT)}>'
            f'<title id="ti{uid}">{escape(alt)}</title><desc id="de{uid}">{escape(desc)}</desc>'
            f'{_defs(pen, uid, style, int(digest[:8], 16))}'
            f'<rect width="{W}" height="{H}" fill="{t["paper"]}"/>'
            f'<g clip-path="url(#cp{uid})"><g filter="url(#rg{uid})">{art}</g></g>'
            f'<g>{"".join(bubble_text)}{"".join(nar_text)}</g></svg>')


def render_character_svg(character, seed=None, style=None):
    """Full-body reference portrait of one character as a sketchy square SVG (placeholder for a cast portrait)."""
    ch = _d(character)
    style = style if style in STYLES else _cast_style(ch, None)
    look = look_for(ch, style)
    rng, digest = _rng('portrait', look['id'], seed if seed is not None else '')
    uid = digest[:6]
    pen = Pen(rng, style, uid)
    t = pen.t
    S = PORTRAIT
    log.info('sketch portrait character=%s style=%s', look['id'], style)
    pen.rect(0, 0, S, S, fill=t['wall'], stroke=False)
    pen.blob(384, 650, 230, 34, fill=t['ground'], double=False, w=2.4)
    if style == 'manga':
        pen.shape([(0, 0), (240, 0), (0, 240)], fill='#999999', closed=True, stroke=False, amp=2)
    else:
        pen.out.append(f'<path d="{pen._poly([(0, 0), (240, 0), (0, 240)], True)}" fill="url(#ht{uid})" opacity="0.3"/>')
    draw_character(pen, look, 384, 640, 1.5 if look['kind'] == 'human' else 2.2, speaking=False, mood='calm')
    pen.rect(10, 10, S - 20, S - 20, fill=None, w=t['w'] * 1.9, amp=2.0)
    name = clean(look['name'], 40)
    appearance = clean(ch.get('appearance') or ch.get('description') or '', 300)
    label_w = min(560, _tw(name, 34) + 80)
    pen.poly([(384 - label_w / 2, 690), (384 + label_w / 2, 690), (384 + label_w / 2, 742), (384 - label_w / 2, 742)], fill='#ffe066')
    desc = f'Placeholder reference sketch of {name}.' + (f' Appearance: {appearance}' if appearance else '')
    text = (f'<text x="384" y="727" font-size="34" font-weight="700" text-anchor="middle" fill="#1a1a24">{escape(name)}</text>'
            f'<text x="384" y="52" font-size="20" text-anchor="middle" fill="#555566">Placeholder sketch</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {S} {S}" width="{S}" height="{S}" role="img" '
            f'aria-labelledby="ti{uid} de{uid}" lang="en" font-family={quoteattr(FONT)}>'
            f'<title id="ti{uid}">{escape("Reference sketch of " + name)}</title><desc id="de{uid}">{escape(desc)}</desc>'
            f'{_defs(pen, uid, style, int(digest[:8], 16), S, S)}'
            f'<rect width="{S}" height="{S}" fill="{t["paper"]}"/>'
            f'<g clip-path="url(#cp{uid})"><g filter="url(#rg{uid})">{"".join(pen.out)}</g></g><g>{text}</g></svg>')


# ------------------------------------------------------------------------------------------------ chapter helper
def render_chapter_svgs(draft, chapter_id, media_root=None, only=None):
    """Write `<panel id>.svg` for every panel of a chapter draft; returns the visual-engine result shape.

    `only` limits the panels. Files are written atomically; existing identical files are left alone.
    """
    from pathlib import Path

    from .storage import DEFAULT_MEDIA_ROOT, atomic_write, identifier
    draft = _d(draft)
    cid = identifier(chapter_id)
    folder = Path(media_root or DEFAULT_MEDIA_ROOT).resolve() / cid
    cast = draft.get('cast') or {'style': draft.get('visual_style'), 'characters': draft.get('characters') or []}
    style = _cast_style(cast, draft.get('visual_style') if draft.get('visual_style') in STYLES else None)
    images, modes = {}, {}
    for idx, panel in enumerate(draft.get('panels') or []):
        pid = identifier(_d(panel).get('id'))
        if only is not None and pid not in only:
            continue
        data = render_panel_svg(panel, cast, style, index=idx).encode('utf-8')
        target = folder / (pid + '.svg')
        if not target.exists() or target.read_bytes() != data:
            atomic_write(target, data)
        for ext in ('.webp', '.png', '.jpg', '.jpeg'):  # a stale raster from an earlier run would shadow the sketch
            (folder / (pid + ext)).unlink(missing_ok=True)
        images[pid] = f'/media/{cid}/{pid}.svg'
        modes[pid] = 'placeholder'
    log.info('sketch chapter=%s panels=%d style=%s', cid, len(images), style)
    return {'images': images, 'visual_mode': 'placeholder', 'panel_modes': modes, 'errors': {}}
