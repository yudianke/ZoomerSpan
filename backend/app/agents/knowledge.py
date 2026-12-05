"""Knowledge Extraction Agent."""
import logging
import re
from .llm import ask
from .prompts import EXTRACT
from .schemas import Knowledge

log = logging.getLogger(__name__)
MAX_CHARS = 60_000


def normalize_pages(pages):
    """Accept a string, a list of strings, or a list of {page|page_number, text}."""
    if isinstance(pages, str):
        pages = [pages]
    out = []
    for i, item in enumerate(pages or [], 1):
        if isinstance(item, str):
            number, text = i, item
        else:
            number = item.get('page', item.get('page_number', i))
            text = item.get('text') or ''
        if text.strip():
            out.append({'page': int(number), 'text': text})
    if not out:
        raise ValueError('pages contain no text')
    if sum(len(p['text']) for p in out) > MAX_CHARS:
        raise ValueError(f'pages exceed {MAX_CHARS} characters; send one chapter at a time')
    return out


def _squash(text):
    return ' '.join(text.split())


async def extract_knowledge(pages, *, client=None):
    """Return a list of concepts; each has a verbatim source excerpt and a learning objective."""
    pages = normalize_pages(pages)
    text = {}
    for p in pages:
        text[p['page']] = text.get(p['page'], '') + ' ' + _squash(p['text'])

    def check(data):
        kept, seen = [], set()
        for concept in data['concepts']:
            excerpt = _squash(concept['source_excerpt'])
            if not excerpt or excerpt not in text.get(concept['source_page'], ''):
                log.warning('Dropping a concept with an unverifiable excerpt')
                continue
            slug = re.sub(r'[^a-z0-9]+', '_', concept['name'].casefold()).strip('_')[:60]
            base = slug or f'concept_{len(kept) + 1}'
            cid, n = base, 2
            while cid in seen:
                cid, n = f'{base}_{n}', n + 1
            seen.add(cid)
            concept['id'] = cid
            kept.append(concept)
        if not kept:
            raise ValueError('no source_excerpt was copied verbatim from its source_page')
        data['concepts'] = kept

    result = await ask('extract', EXTRACT, {'pages': pages}, Knowledge, client=client, check=check)
    return result['concepts']
