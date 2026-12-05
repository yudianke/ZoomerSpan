"""Optional retrieval context for story generation: earlier sections, prerequisites, story so far.

Uses app.knowledge (retrieve / get_default().prerequisites) when it is importable and indexed.
Everything here is best effort: any failure or empty result returns {} and generation proceeds.
"""
import asyncio
import importlib
import inspect
import logging

log = logging.getLogger(__name__)
MAX_TEXT = 600
MAX_ITEMS = 4
RETRIEVE_TIMEOUT = 20  # seconds; retrieval is a bonus, never a blocker


def _knowledge():
    try:
        return importlib.import_module('..knowledge', package=__package__)
    except Exception as exc:  # module missing or its deps unavailable
        log.info('context: knowledge module unavailable (%s)', type(exc).__name__)
        return None


async def _call_retrieve(retrieve, query, document_id, k):
    result = retrieve(query, document_id, k)
    if inspect.isawaitable(result):
        result = await result
    return result or []


def _clip(text):
    return ' '.join(str(text).split())[:MAX_TEXT]


async def build_context(concepts, pages, document_id=None, earlier_story=None, retrieve=None,
                        prerequisites=None):
    """Return {earlier_story, earlier_sections, prerequisites} (only non-empty keys), or {}.

    earlier_story: [{section_id, title, summary}] from previously generated sections.
    retrieve: async/sync callable (query, document_id, k) -> chunks; default app.knowledge.aretrieve.
    prerequisites: callable (concept_id) -> [{name, definition, page}]; default knowledge graph.
    """
    context = {}
    story = [{k: str(s.get(k, ''))[:400] for k in ('section_id', 'title', 'summary')}
             for s in (earlier_story or []) if s.get('summary')][-MAX_ITEMS:]
    if story:
        context['earlier_story'] = story
    knowledge = None
    if retrieve is None:
        knowledge = _knowledge()
        retrieve = getattr(knowledge, 'aretrieve', None) if knowledge else None
    if retrieve is None or not document_id:
        log.info('context: no retrieval (story=%d)', len(story))
        return context
    here = {p['page'] for p in pages or [] if isinstance(p, dict) and 'page' in p}
    names = {c['name'].casefold() for c in concepts}
    try:
        query = '; '.join(c['name'] for c in concepts)[:400]
        chunks = await asyncio.wait_for(_call_retrieve(retrieve, query, document_id, 12), RETRIEVE_TIMEOUT)
    except Exception as exc:
        log.warning('context: retrieve failed (%s); continuing without it', type(exc).__name__)
        return context
    earlier, current_ids = [], []
    for ch in chunks:
        if not isinstance(ch, dict) or not ch.get('text'):
            continue
        if ch.get('page') in here:
            current_ids += [c.get('id') for c in ch.get('concepts', []) if isinstance(c, dict) and c.get('id')]
        elif ch.get('page'):
            earlier.append({'id': str(ch.get('id') or f"ctx{len(earlier) + 1}"), 'page': int(ch['page']),
                            'section_id': ch.get('section_id') or f"page-{ch['page']}",
                            'text': _clip(ch['text'])})
    if earlier:
        context['earlier_sections'] = earlier[:MAX_ITEMS]
    if prerequisites is None and knowledge is not None and hasattr(knowledge, 'get_default'):
        try:
            prerequisites = knowledge.get_default().prerequisites
        except Exception as exc:
            log.info('context: knowledge graph unavailable (%s)', type(exc).__name__)
    found, seen = [], set(names)
    for cid in list(dict.fromkeys(current_ids))[:MAX_ITEMS]:
        if prerequisites is None:
            break
        try:
            for pre in prerequisites(cid) or []:
                name = str(pre.get('name', ''))
                if name and name.casefold() not in seen:
                    seen.add(name.casefold())
                    found.append({'name': name, 'definition': _clip(pre.get('definition') or ''),
                                  'page': pre.get('page')})
        except Exception as exc:
            log.warning('context: prerequisites failed (%s)', type(exc).__name__)
    if found:
        context['prerequisites'] = found[:MAX_ITEMS]
    log.info('context: story=%d earlier_sections=%d prerequisites=%d', len(story),
             len(context.get('earlier_sections', [])), len(context.get('prerequisites', [])))
    return context
