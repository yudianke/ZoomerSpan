"""Story bible: the series-level plan (main plot, module arcs, character arcs, foreshadowing).

make_bible: one cached LLM call per document. bible_view / update_bible / public_bible are
deterministic. The bible dict has the model's plan plus a `progress` section the code maintains.
"""
import logging
from .llm import ask
from .prompts import BIBLE
from .schemas import Bible

log = logging.getLogger(__name__)
MAX_SECTIONS = 80


def _outline(sections):
    out = [{'id': s['id'], 'title': s.get('title', ''), 'module_id': s.get('module_id') or s['id'],
            'kind': s.get('kind', 'lesson')} for s in sections or []]
    return out[:MAX_SECTIONS]


def module_ids(sections):
    return list(dict.fromkeys(s['module_id'] for s in _outline(sections)))


async def make_bible(title, sections, characters=None, *, client=None):
    """Plan the whole work from the table of contents (one LLM call, cached by llm.ask)."""
    outline = _outline(sections)
    if not outline:
        raise ValueError('sections are required')
    mods = module_ids(outline)
    payload = {'document_title': title, 'sections': outline, 'module_ids': mods,
               'characters': [{k: c.get(k, '') for k in ('id', 'name', 'description')}
                              for c in characters or []]}

    def check(data):
        known = set(mods)
        data['modules'] = [m for m in data['modules'] if m['module_id'] in known]
        have = {m['module_id'] for m in data['modules']}
        for mid in mods:  # a module the model skipped still gets a placeholder arc
            if mid not in have:
                t = next((s['title'] for s in outline if s['id'] == mid), mid)
                data['modules'].append({'module_id': mid, 'arc_title': t, 'summary': '', 'conflict': '',
                                        'resolution': ''})
        data['modules'].sort(key=lambda m: mods.index(m['module_id']))
        if not data['logline'].strip():
            raise ValueError('logline is required')

    bible = await ask('bible', BIBLE, payload, Bible, client=client, check=check)
    bible['progress'] = {'sections': [], 'character_growth': {}, 'planted': [], 'resolved': []}
    log.info('bible: %d modules, %d characters, %d foreshadows', len(bible['modules']),
             len(bible['character_arcs']), len(bible['foreshadowing']))
    return bible


def bible_view(bible, module_id=None, next_title=None):
    """Compact slice of the bible for one lesson's prompt."""
    if not bible:
        return None
    prog = bible.get('progress', {})
    resolved = {r['id'] for r in prog.get('resolved', [])}
    planted = {p['id'] for p in prog.get('planted', [])}
    module = next((m for m in bible['modules'] if m['module_id'] == module_id), None)
    return {
        'logline': bible['logline'], 'protagonist_goal': bible['protagonist_goal'],
        'central_conflict': bible['central_conflict'], 'climax': bible['climax'],
        'current_module': module,
        'character_arcs': [{**c, 'progress': prog.get('character_growth', {}).get(c['name'], [])[-2:]}
                           for c in bible['character_arcs']],
        'open_foreshadowing': [f for f in bible['foreshadowing']
                               if f['id'] in planted and f['id'] not in resolved],
        'unplanted_foreshadowing': [f for f in bible['foreshadowing'] if f['id'] not in planted][:3],
        'lessons_so_far': prog.get('sections', [])[-4:],
        'next_lesson_title': next_title,
    }


def _match_foreshadow(text, items):
    text = text.casefold().strip()
    for f in items:
        if f['id'].casefold() == text or f['text'].casefold() in text or text in f['text'].casefold():
            return f
    return None


def update_bible(bible, draft, section_id, module_id):
    """Fold a finished chapter into the bible (idempotent per section: a regeneration replaces it)."""
    prog = bible.setdefault('progress', {'sections': [], 'character_growth': {}, 'planted': [], 'resolved': []})
    arc = draft.get('arc') or {}
    prog['sections'] = [s for s in prog['sections'] if s['section_id'] != section_id] + [{
        'section_id': section_id, 'module_id': module_id, 'title': draft.get('title', ''),
        'summary': draft.get('story_summary', ''), 'beat_summary': arc.get('beat_summary', ''),
        'hook': arc.get('hook', '')}]
    for note in arc.get('character_growth', []):
        for c in bible['character_arcs']:
            if c['name'].casefold() in note.casefold():
                prog['character_growth'].setdefault(c['name'], []).append(note)
    for text in arc.get('planted_foreshadowing', []):
        f = _match_foreshadow(text, bible['foreshadowing'])
        if f and f['id'] not in {p['id'] for p in prog['planted']}:
            prog['planted'].append({'id': f['id'], 'section_id': section_id})
    for text in arc.get('resolved_foreshadowing', []):
        f = _match_foreshadow(text, bible['foreshadowing'])
        if f and f['id'] in {p['id'] for p in prog['planted']} and f['id'] not in {r['id'] for r in prog['resolved']}:
            prog['resolved'].append({'id': f['id'], 'section_id': section_id})
    log.info('bible: section=%s planted=%d resolved=%d', section_id, len(prog['planted']), len(prog['resolved']))
    return bible


def public_bible(bible):
    """What the series page may show: no climax, no foreshadowing (spoilers)."""
    if not bible:
        return {'status': 'none', 'logline': '', 'protagonist_goal': '', 'central_conflict': '',
                'modules': [], 'characters': []}
    done = {s['module_id']: s for s in bible.get('progress', {}).get('sections', [])}
    growth = bible.get('progress', {}).get('character_growth', {})
    return {
        'status': 'ready', 'logline': bible['logline'], 'protagonist_goal': bible['protagonist_goal'],
        'central_conflict': bible['central_conflict'],
        'modules': [{'module_id': m['module_id'], 'arc_title': m['arc_title'], 'summary': m['summary'],
                     'started': m['module_id'] in done} for m in bible['modules']],
        'characters': [{'name': c['name'], 'role': c['role'], 'start': c['start'],
                        'latest_growth': (growth.get(c['name']) or [''])[-1]} for c in bible['character_arcs']],
    }
