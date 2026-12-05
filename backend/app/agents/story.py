"""Story Generation Agent."""
import re
import logging
from .grounding import (MAX_CONCEPTS_PER_PANEL, MAX_LINE_WORDS, MAX_PANEL_LINES, MAX_STRIPS,
                        MIN_STRIPS, STRIP_PANELS, build_strips, clean_emphasis, panel_words,
                        repair_sources, source_paragraphs, strip_count, strip_plan)
from .context import build_context
from .llm import ask
from .prompts import CAST_RULES, LANGUAGE_RULES, OPENING, REST, REVISE, STORY
from .schemas import Chapter, Opening, Remainder, Revision

log = logging.getLogger(__name__)


def concept_list(concepts):
    """Accept the extract_knowledge result or its concept list."""
    if isinstance(concepts, dict):
        concepts = concepts.get('concepts', [])
    if not concepts:
        raise ValueError('concepts are required')
    return list(concepts)


def _valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,95}', value))


def structure_errors(chapter, concept_ids, partial=False):
    """Deterministic checks, shared with the validator."""
    errors = []
    panels, quiz = chapter.get('panels', []), chapter.get('quiz') or {}
    stripped = bool(panels) and all(p.get('strip_id') for p in panels)
    if stripped and not partial:  # yonkoma: 2-4 strips of exactly 4 panels each
        counts = {}
        for p in panels:
            counts[p['strip_id']] = counts.get(p['strip_id'], 0) + 1
        if not MIN_STRIPS <= len(counts) <= MAX_STRIPS or set(counts.values()) != {STRIP_PANELS}:
            errors.append(f'a lesson is {MIN_STRIPS}-{MAX_STRIPS} four-panel strips ({MIN_STRIPS * 4}-{MAX_STRIPS * 4} panels '
                          f'in all, a multiple of 4); got {len(panels)} panels')
    elif not 4 <= len(panels) <= 6:
        errors.append('a chapter needs 4-6 panels')
    if [p.get('id') for p in panels] != [f'p{i}' for i in range(1, len(panels) + 1)]:
        errors.append('panel ids must be p1, p2, ... in order')
    characters = chapter.get('characters', [])
    names = {c.get('name') for c in characters}
    ids = [c.get('id') for c in characters]
    if not ids or len(set(ids)) != len(ids) or not all(map(_valid_id, ids + ([] if partial else [quiz.get('id')]))):
        errors.append('character and quiz ids must be unique ASCII slugs')
    for p in panels:
        if not p.get('dialogue') or not p.get('image_prompt'):
            errors.append(f"{p.get('id')}: dialogue and image_prompt are required")
        if any(line.get('speaker') not in names for line in p.get('dialogue', [])):
            errors.append(f"{p.get('id')}: speaker is not a listed character")
        if not p.get('alt_text') or not p.get('scene'):
            errors.append(f"{p.get('id')}: scene and alt_text are required")
        if not p.get('concept_ids') or set(p['concept_ids']) - concept_ids:
            errors.append(f"{p.get('id')}: unknown concept id")
        if len(p.get('concept_ids', [])) > MAX_CONCEPTS_PER_PANEL:
            errors.append(f"{p.get('id')}: teach at most {MAX_CONCEPTS_PER_PANEL} key concepts per panel")
        lines = p.get('dialogue', [])
        if stripped:  # short bubbles carry the four-panel rhythm
            if len(lines) > MAX_PANEL_LINES or any(len(l.get('text', '').split()) > MAX_LINE_WORDS for l in lines):
                errors.append(f"{p.get('id')}: at most {MAX_PANEL_LINES} speech bubbles of about 15 words each; "
                              f"shorten it")
        elif len(lines) > 4 or panel_words(p) > 80:
            errors.append(f"{p.get('id')}: keep a panel to 4 lines and 80 words")
    if not partial:
        arc = chapter.get('arc')
        if arc is not None and not str(arc.get('hook', '')).strip():
            errors.append('arc.hook is required: end on a hook that points to the next lesson concept')
        options = quiz.get('options', [])
        if not 3 <= len(options) <= 4 or len(set(options)) != len(options):
            errors.append('quiz needs 3-4 distinct options')
        index = quiz.get('correct_index')
        if not isinstance(index, int) or not 0 <= index < len(options):
            errors.append('quiz correct_index is out of range')
        if quiz.get('concept_id') not in concept_ids:
            errors.append('quiz concept_id is unknown')
    return errors


class _Plan:
    """Everything the story calls share: payload, source paragraphs and the code-side repairs."""

    def __init__(self, concepts, genre, difficulty, previous_chapter, feedback, cast, paragraphs, context,
                 story_bible, keep_terms):
        self.concepts, self.cast, self.paragraphs = concepts, cast, paragraphs
        self.ids = {c['id'] for c in concepts}
        self.previous = previous_chapter or {}
        self.story_bible = story_bible
        style = genre if genre in ('manga', 'manhwa') else self.previous.get('visual_style', 'manhwa')
        self.payload = {'concepts': concepts, 'genre': genre, 'difficulty': difficulty,
                        'source_paragraphs': paragraphs, 'strip_count': strip_count(concepts),
                        'strip_plan': strip_plan(concepts)}
        if self.previous:
            self.payload['previous_chapter'] = {k: self.previous.get(k) for k in
                                                ('title', 'characters', 'panels', 'story_summary')}
        if feedback:
            self.payload['feedback'] = feedback
        if context:
            self.payload['context'] = context
        if story_bible:  # series plan: main plot, this module's arc, character arcs, open foreshadowing
            self.payload['story_bible'] = story_bible
        # Product language is fixed to English; the quiz is part of the chapter, so it follows.
        self.payload['output_language'] = 'en'
        self.payload['keep_terms_in_source_language'] = bool(keep_terms)
        if cast:  # fixed per-document cast: characters, style and dialogue voices
            self.payload['cast'] = cast
            style = cast.get('style') or style
        self.style = style

    def instructions(self, extra=''):
        return STORY + extra + (CAST_RULES if self.cast else '') + LANGUAGE_RULES

    @classmethod
    async def create(cls, concepts, genre, difficulty, previous_chapter, feedback, cast, pages, document_id,
                     retrieve, earlier_story, story_bible, keep_terms):
        concepts = concept_list(concepts)
        context = await build_context(concepts, pages, document_id, earlier_story, retrieve)
        paragraphs = source_paragraphs(pages, concepts, context.get('earlier_sections', []))
        log.info('story: %d concepts, %d source paragraphs, genre=%s', len(concepts), len(paragraphs), genre)
        return cls(concepts, genre, difficulty, previous_chapter, feedback, cast, paragraphs, context,
                   story_bible, keep_terms)

    def fix_characters(self, data):
        if self.cast:
            data['characters'] = [{k: c[k] for k in ('id', 'name', 'description')} for c in self.cast['characters']]
        elif self.previous.get('characters'):
            # Identity continuity is enforced in code, not trusted to the model.
            data['characters'] = [dict(c) for c in self.previous['characters']]

    def repair_panels(self, panels):
        """Grounding is repaired in code (never rejected): quotes become verbatim, terms real."""
        stats = repair_sources(panels, self.concepts, self.paragraphs)
        for panel in panels:
            clean_emphasis(panel, self.concepts)
        log.info('story: sources %s, emphasis %s', stats, [len(p['emphasis']) for p in panels])

    def set_strips(self, data):
        """Yonkoma structure is enforced in code: strips of 4, beats by position; segments mirror strips."""
        titles = {x['id']: x['title'] for x in data.get('strips', []) if x.get('title')}
        data['strips'] = build_strips(data['panels'], self.concepts, titles)
        data['segments'] = [dict(x) for x in data['strips']]

    def set_arc_title(self, data):
        module = (self.story_bible or {}).get('current_module') or {}
        if module.get('arc_title'):  # the series page shows this title, so it comes from the bible
            data['arc']['module_arc_title'] = module['arc_title']

    def finish(self, chapter):
        chapter['visual_style'] = self.style
        chapter['concepts'] = self.concepts
        return chapter


async def generate_chapter(concepts, genre, difficulty, previous_chapter=None, feedback=None,
                           *, client=None, cast=None, pages=None, document_id=None, retrieve=None,
                           earlier_story=None, output_language="en", keep_terms_in_source_language=True,
                           story_bible=None):
    """Return a chapter shaped like assets/demo/chapter.json (includes the private answer).

    pages: the source pages ([{page, text, section_id?}]); panels cite verbatim quotes from them.
    Without pages the concepts' verified excerpts are the only citable text.
    document_id / retrieve / earlier_story feed optional retrieval context (prerequisites, earlier
    sections, the story so far); without them, or if retrieval fails, generation is unchanged.
    """
    plan = await _Plan.create(concepts, genre, difficulty, previous_chapter, feedback, cast, pages, document_id,
                              retrieve, earlier_story, story_bible, keep_terms_in_source_language)

    def check(data):
        plan.fix_characters(data)
        plan.repair_panels(data['panels'])
        plan.set_strips(data)
        plan.set_arc_title(data)
        errors = structure_errors(data, plan.ids)
        if errors:
            raise ValueError('; '.join(errors))

    chapter = await ask('story', plan.instructions(), plan.payload, Chapter, client=client, check=check)
    return plan.finish(chapter)


async def generate_opening(concepts, genre, difficulty, previous_chapter=None, feedback=None,
                           *, client=None, cast=None, pages=None, document_id=None, retrieve=None,
                           earlier_story=None, output_language="en", keep_terms_in_source_language=True,
                           story_bible=None):
    """Staged writing, part 1: title, characters and strip s1 only, quick enough to read while the rest is written."""
    plan = await _Plan.create(concepts, genre, difficulty, previous_chapter, feedback, cast, pages, document_id,
                              retrieve, earlier_story, story_bible, keep_terms_in_source_language)

    def check(data):
        plan.fix_characters(data)
        if len(data['panels']) != STRIP_PANELS:
            raise ValueError(f'return exactly {STRIP_PANELS} panels (strip s1: p1-p{STRIP_PANELS}); '
                             f'got {len(data["panels"])}')
        plan.repair_panels(data['panels'])
        plan.set_strips(data)
        errors = structure_errors(data, plan.ids, partial=True)
        if errors:
            raise ValueError('; '.join(errors))

    return await ask('story_open', plan.instructions(OPENING), plan.payload, Opening, client=client, check=check)


async def generate_chapter_rest(concepts, genre, difficulty, opening, previous_chapter=None, feedback=None,
                                *, client=None, cast=None, pages=None, document_id=None, retrieve=None,
                                earlier_story=None, output_language="en", keep_terms_in_source_language=True,
                                story_bible=None):
    """Staged writing, part 2: strips 2..N, summary, arc and quiz; returns the complete chapter."""
    plan = await _Plan.create(concepts, genre, difficulty, previous_chapter, feedback, cast, pages, document_id,
                              retrieve, earlier_story, story_bible, keep_terms_in_source_language)
    first = opening['panels']
    plan.payload['opening'] = {'title': opening['title'], 'characters': opening['characters'], 'panels': first}

    def check(data):
        n = len(data['panels'])
        if n % STRIP_PANELS or not MIN_STRIPS - 1 <= n // STRIP_PANELS <= MAX_STRIPS - 1:
            raise ValueError(f'return {MIN_STRIPS - 1}-{MAX_STRIPS - 1} further strips of {STRIP_PANELS} panels '
                             f'(ids from p{len(first) + 1}); got {n} panels')
        for i, panel in enumerate(data['panels'], len(first) + 1):
            panel['id'] = f'p{i}'  # numbering is fixed by code
        plan.repair_panels(data['panels'])
        full = {**data, 'title': opening['title'], 'characters': opening['characters'],
                'panels': [*first, *data['panels']]}
        plan.set_strips(full)
        plan.set_arc_title(full)
        errors = structure_errors(full, plan.ids)
        if errors:
            raise ValueError('; '.join(errors))
        data['arc'] = full['arc']

    data = await ask('story_rest', plan.instructions(REST), plan.payload, Remainder, client=client, check=check)
    chapter = {'title': opening['title'], 'characters': opening['characters'],
               'panels': [*first, *data['panels']], 'story_summary': data['story_summary'],
               'arc': data['arc'], 'quiz': data['quiz'], 'strips': data['strips']}
    plan.set_strips(chapter)
    return plan.finish(chapter)


async def revise_panels(concepts, draft, panel_ids, notes, *, client=None, pages=None, cast=None,
                        document_id=None, **_ignored):
    """Rewrite only the strips that contain `panel_ids`; every other panel is kept as it is.

    Returns the whole draft with the replaced panels merged in (ids, strips and beats unchanged).
    """
    concepts = concept_list(concepts)
    ids = {c['id'] for c in concepts}
    wanted = set(panel_ids)
    strips = {p['strip_id'] for p in draft['panels'] if p['id'] in wanted and p.get('strip_id')}
    targets = [p for p in draft['panels'] if p['id'] in wanted or p.get('strip_id') in strips]
    if not targets:
        raise ValueError('no panels to revise')
    target_ids = [p['id'] for p in targets]
    paragraphs = source_paragraphs(pages, concepts)
    keep = ('id', 'strip_id', 'arc_beat', 'scene', 'image_prompt', 'alt_text', 'dialogue', 'concept_ids',
            'source', 'sources', 'emphasis', 'role')
    rest = [{'id': p['id'], 'dialogue': p['dialogue']} for p in draft['panels'] if p['id'] not in target_ids]
    payload = {'concepts': concepts, 'source_paragraphs': paragraphs, 'notes': list(notes)[:12],
               'characters': draft.get('characters', []),
               'strips_to_rewrite': [{k: p.get(k) for k in keep} for p in targets], 'rest_of_lesson': rest}
    log.info('revise: panels=%s (strips %s), %d notes', target_ids, sorted(strips), len(notes))

    def check(data):
        if [p['id'] for p in data['panels']] != target_ids:
            raise ValueError(f'return exactly these panel ids in order: {target_ids}')
        old = {p['id']: p for p in targets}
        for p in data['panels']:  # structure is fixed by code; only the words change
            for k in ('strip_id', 'arc_beat'):
                p[k] = old[p['id']].get(k)
        repair_sources(data['panels'], concepts, paragraphs)
        for p in data['panels']:
            clean_emphasis(p, concepts)
        trial = {**draft, 'panels': [data['panels'][target_ids.index(p['id'])] if p['id'] in target_ids else p
                                     for p in draft['panels']]}
        errors = [e for e in structure_errors(trial, ids) if e.split(':')[0] in target_ids]
        if errors:
            raise ValueError('; '.join(errors))

    result = await ask('revise', REVISE + (CAST_RULES if cast else ''), payload, Revision, client=client, check=check)
    new = {p['id']: p for p in result['panels']}
    merged = dict(draft)
    merged['panels'] = []
    for p in draft['panels']:
        if p['id'] in new:
            q = {**new[p['id']], 'beat': p.get('beat'), 'image_url': p.get('image_url')}
            merged['panels'].append(q)
        else:
            merged['panels'].append(p)
    return merged
