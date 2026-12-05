"""Panel-to-source grounding: paragraph ids, quote verification, emphasis and coherence helpers.

Pure functions, no model calls. The story agent repairs with them; the validator re-checks with them.
"""
import logging
import re

log = logging.getLogger(__name__)
MAX_PANEL_LINES = 2          # yonkoma: at most two speech bubbles per panel
MAX_LINE_WORDS = 18          # prompt asks for about 15; a little slack avoids needless retries
MAX_PANEL_WORDS = 36
BEATS = ('ki', 'sho', 'ten', 'ketsu')
STRIP_PANELS = 4
MIN_STRIPS, MAX_STRIPS = 2, 4
MAX_CONCEPTS_PER_PANEL = 2   # segmenting: one or two key concepts per panel
MAX_EMPHASIS = 4
_PUNCT = re.compile(r'[^\w%.=+\-/ ]+', re.UNICODE)


def squash(text):
    """Whitespace- and case-insensitive form used for quote matching."""
    return ' '.join(_PUNCT.sub(' ', (text or '').casefold()).split())


def source_paragraphs(pages=None, concepts=(), extra=()):
    """Return [{id, page, section_id, text}]. Pages win; concept excerpts are the offline fallback.

    pages: str | [str] | [{page|page_number, text, section_id?}]. extra: retrieved passages
    ({text, page?, section_id?, id?} or str) so recap panels can cite earlier sections.
    """
    out, seen = [], set()

    def add(pid, page, section, text):
        text = ' '.join(str(text).split())
        if text and pid not in seen:
            seen.add(pid)
            out.append({'id': pid, 'page': int(page), 'section_id': section or f'page-{page}',
                        'text': text})

    if isinstance(pages, str):
        pages = [pages]
    for i, item in enumerate(pages or [], 1):
        number = i if isinstance(item, str) else item.get('page', item.get('page_number', i))
        text = item if isinstance(item, str) else (item.get('text') or '')
        section = None if isinstance(item, str) else item.get('section_id')
        chunks = [c for c in re.split(r'\n\s*\n', text) if c.strip()]
        if len(chunks) == 1 and len(chunks[0]) > 500:  # unbroken wall of text: split by sentence
            sentences, chunks, cur = re.split(r'(?<=[.!?。！？])\s+', chunks[0]), [], ''
            for s in sentences:
                if cur and len(cur) + len(s) > 400:
                    chunks.append(cur)
                    cur = ''
                cur = f'{cur} {s}'.strip()
            chunks.append(cur)
        for n, chunk in enumerate(chunks, 1):
            add(f'pg{number}-p{n}', number, section, chunk)
    for n, item in enumerate(extra or [], 1):
        if isinstance(item, dict) and item.get('text') and item.get('page'):
            add(str(item.get('id') or f'ctx{n}'), item['page'], item.get('section_id'), item['text'])
    if not out:  # no page text: the verbatim concept excerpts are the only citable text
        for n, c in enumerate(concepts, 1):
            add(f"pg{c.get('source_page', 1)}-c{n}", c.get('source_page', 1), None,
                c.get('source_excerpt', ''))
    return out


def locate(quote, paragraphs, prefer=None):
    """Paragraph containing the quote verbatim (whitespace-normalized substring, case-sensitive).

    This is the same test the backend/PDF locate endpoint applies, so a hit here is findable there.
    """
    q = ' '.join((quote or '').split())
    if len(q.split()) < 3:
        return None
    for p in sorted(paragraphs, key=lambda p: p['id'] != prefer):
        if q in p['text']:
            return p
    return None


MIN_QUOTE_WORDS, MAX_QUOTE_WORDS = 15, 40


def snippet(text, query):
    """A verbatim 15-40 word stretch of text, centred on the sentence most relevant to the query."""
    words = set(squash(query).split())
    sentences = [s for s in re.split(r'(?<=[.!?。！？])\s+', text) if s.strip()] or [text]
    best = max(range(len(sentences)), key=lambda i: len(words & set(squash(sentences[i]).split())))
    lo = hi = best
    while len(' '.join(sentences[lo:hi + 1]).split()) < MIN_QUOTE_WORDS and (lo > 0 or hi < len(sentences) - 1):
        if hi < len(sentences) - 1:
            hi += 1
        elif lo > 0:
            lo -= 1
    return ' '.join(' '.join(sentences[lo:hi + 1]).split()[:MAX_QUOTE_WORDS])


def repair_sources(panels, concepts, paragraphs):
    """Make every panel.source / sources entry a verbatim, locatable quote. Never raises.

    verified=True: the model's quote is verbatim in a source paragraph (ids are corrected if it
    cited the wrong one). verified=False: it was not, so a verbatim snippet of the cited paragraph
    (or of the concept's verified excerpt) replaced it, and the flag says so. Quotes beyond 40
    words are cut at a word boundary, which stays verbatim.
    """
    by_id = {c['id']: c for c in concepts}
    stats = {'verified': 0, 'fallback': 0}

    def fix(src, panel):
        src = dict(src or {})
        quote = ' '.join(src.get('quote', '').split())
        quote = ' '.join(quote.split()[:MAX_QUOTE_WORDS])
        hit = locate(quote, paragraphs, prefer=src.get('paragraph_id'))
        verified = bool(hit)
        if hit and len(quote.split()) < MIN_QUOTE_WORDS:  # widen to neighbouring sentences
            quote = snippet(hit['text'], quote) if quote in snippet(hit['text'], quote) else quote
        if not hit:
            cited = next((p for p in paragraphs if p['id'] == src.get('paragraph_id')), None)
            excerpt = next((by_id[c].get('source_excerpt', '') for c in panel.get('concept_ids', [])
                            if c in by_id), '')
            hit = cited or locate(excerpt, paragraphs) or (paragraphs[0] if paragraphs else None)
            lines = ' '.join(line.get('text', '') for line in panel.get('dialogue', []))
            quote = snippet(hit['text'], excerpt + ' ' + lines) if hit else ''
        out = {'page': hit['page'] if hit else src.get('page', 1),
               'section_id': hit['section_id'] if hit else src.get('section_id', ''),
               'paragraph_id': hit['id'] if hit else src.get('paragraph_id', ''),
               'quote': quote, 'verified': verified}
        stats['verified' if verified else 'fallback'] += 1
        if not verified:
            log.warning('%s: source quote not verbatim; replaced by a snippet of %s',
                        panel.get('id'), out['paragraph_id'])
        return out

    for panel in panels:
        primary = fix(panel.get('source'), panel)
        extra = [fix(s, panel) for s in panel.get('sources', [])[:4]]
        extra = [s for s in extra if s['verified'] and s['quote'] != primary['quote']]
        panel['source'], panel['sources'] = primary, [primary] + extra
    return stats


def clean_emphasis(panel, concepts):
    """Keep only terms that really occur in the dialogue (so the frontend can highlight them)."""
    text = ' '.join(line.get('text', '') for line in panel.get('dialogue', []))
    found, seen = [], set()

    def take(term):
        m = re.search(re.escape(term.strip()), text, re.IGNORECASE) if term and term.strip() else None
        if m and m.group(0).casefold() not in seen:
            seen.add(m.group(0).casefold())
            found.append(m.group(0))

    for term in panel.get('emphasis', []):
        take(term)
    if not found:  # model gave nothing usable: fall back to the panel's concept names
        for c in concepts:
            if c['id'] in panel.get('concept_ids', []):
                take(c.get('name', ''))
    panel['emphasis'] = found[:MAX_EMPHASIS]


def build_segments(panels, concepts):
    """One segment per run of panels teaching the same concepts, titled with concept names."""
    names = {c['id']: c.get('name', c['id']) for c in concepts}
    segments = []
    for panel in panels:
        key = tuple(panel.get('concept_ids', []))
        if segments and segments[-1]['_key'] == key:
            segments[-1]['panel_ids'].append(panel['id'])
        else:
            segments.append({'_key': key, 'panel_ids': [panel['id']], 'concept_ids': list(key),
                             'title': ' + '.join(names.get(c, c) for c in key)})
    for n, seg in enumerate(segments, 1):
        seg['id'] = f's{n}'
        del seg['_key']
    return segments


def strip_count(concepts):
    """Strips per lesson: one per concept (or concept aspect), 2 to 4."""
    return max(MIN_STRIPS, min(MAX_STRIPS, len(concepts)))


def strip_plan(concepts):
    """Which concepts each strip teaches: contiguous groups, or one concept per strip when concepts are few."""
    n, m = strip_count(concepts), len(concepts)
    if m >= n:
        groups = [concepts[j * m // n:(j + 1) * m // n] for j in range(n)]
    else:
        groups = [[concepts[j % m]] for j in range(n)]
    return [{'strip': f's{j + 1}', 'concept_ids': [c['id'] for c in group]} for j, group in enumerate(groups)]


def build_strips(panels, concepts, titles=None):
    """Group panels into 4-panel strips and force ki/sho/ten/ketsu by position (yonkoma).

    Mutates each panel (strip_id, beat, arc_beat) and returns the strips list. A strip's concepts
    are the union of its panels' concepts; its title is the model's if it gave one for that strip.
    """
    names = {c['id']: c.get('name', c['id']) for c in concepts}
    titles = titles or {}
    strips = []
    for n, start in enumerate(range(0, len(panels), STRIP_PANELS), 1):
        chunk = panels[start:start + STRIP_PANELS]
        ids = list(dict.fromkeys(c for p in chunk for c in p.get('concept_ids', [])))
        for panel, beat in zip(chunk, BEATS):
            panel['strip_id'], panel['beat'], panel['arc_beat'] = f's{n}', beat, beat
        strips.append({'id': f's{n}', 'title': titles.get(f's{n}') or ' + '.join(names.get(c, c) for c in ids[:2]),
                       'concept_ids': ids, 'panel_ids': [p['id'] for p in chunk]})
    return strips


def segments_valid(chapter):
    panel_ids = [p['id'] for p in chapter.get('panels', [])]
    segs = chapter.get('segments') or []
    flat = [pid for s in segs for pid in s.get('panel_ids', [])]
    ids = [s.get('id') for s in segs]
    return bool(segs) and flat == panel_ids and len(set(ids)) == len(ids) and all(
        s.get('title') and s.get('concept_ids') for s in segs)


def panel_words(panel):
    return sum(len(line.get('text', '').split()) for line in panel.get('dialogue', []))


_NUM = re.compile(r'\d+(?:[.,]\d+)*')


def unsupported_numbers(panel, source_text):
    """Digits spoken in dialogue that appear nowhere in the source (likely invented facts)."""
    known = set(_NUM.findall(source_text))
    spoken = ' '.join(line.get('text', '') for line in panel.get('dialogue', []))
    return sorted(set(_NUM.findall(spoken)) - known)
