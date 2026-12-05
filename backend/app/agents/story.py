"""Story Generation Agent."""
import re
import logging
from .grounding import (MAX_CONCEPTS_PER_PANEL, MAX_PANEL_LINES, MAX_PANEL_WORDS, build_segments,
                        clean_emphasis, panel_words, repair_sources, segments_valid,
                        source_paragraphs)
from .context import build_context
from .llm import ask
from .prompts import CAST_RULES, LANGUAGE_RULES, STORY
from .schemas import Chapter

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


def structure_errors(chapter, concept_ids):
    """Deterministic checks, shared with the validator."""
    errors = []
    panels, quiz = chapter.get('panels', []), chapter.get('quiz') or {}
    if not 4 <= len(panels) <= 6:
        errors.append('a chapter needs 4-6 panels')
    if [p.get('id') for p in panels] != [f'p{i}' for i in range(1, len(panels) + 1)]:
        errors.append('panel ids must be p1, p2, ... in order')
    characters = chapter.get('characters', [])
    names = {c.get('name') for c in characters}
    ids = [c.get('id') for c in characters]
    if not ids or len(set(ids)) != len(ids) or not all(map(_valid_id, ids + [quiz.get('id')])):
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
        if len(p.get('dialogue', [])) > MAX_PANEL_LINES or panel_words(p) > MAX_PANEL_WORDS:
            errors.append(f"{p.get('id')}: keep a panel to {MAX_PANEL_LINES} lines and "
                          f"{MAX_PANEL_WORDS} words; cut anything that does not teach the concept")
    beats = [p.get('arc_beat') for p in panels]
    if beats and all(beats):  # story arc: ki -> sho -> ten -> ketsu, never backwards, ending on ketsu
        order = ['ki', 'sho', 'ten', 'ketsu']
        if [order.index(b) for b in beats] != sorted(order.index(b) for b in beats) or beats[-1] != 'ketsu':
            errors.append('arc_beat must run ki, sho, ten, ketsu in order and the last panel must be ketsu')
        if 'ten' not in beats:
            errors.append('the lesson needs a ten (twist) panel where the concept turns the situation around')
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


async def generate_chapter(concepts, genre, difficulty, previous_chapter=None, feedback=None,
                           *, client=None, cast=None, pages=None, document_id=None, retrieve=None,
                           earlier_story=None, output_language=None, keep_terms_in_source_language=True,
                           story_bible=None):
    """Return a chapter shaped like assets/demo/chapter.json (includes the private answer).

    pages: the source pages ([{page, text, section_id?}]); panels cite verbatim quotes from them.
    Without pages the concepts' verified excerpts are the only citable text.
    document_id / retrieve / earlier_story feed optional retrieval context (prerequisites, earlier
    sections, the story so far); without them, or if retrieval fails, generation is unchanged.
    """
    concepts = concept_list(concepts)
    ids = {c['id'] for c in concepts}
    previous = previous_chapter or {}
    style = genre if genre in ('manga', 'manhwa') else previous.get('visual_style', 'manhwa')
    context = await build_context(concepts, pages, document_id, earlier_story, retrieve)
    paragraphs = source_paragraphs(pages, concepts, context.get('earlier_sections', []))
    payload = {'concepts': concepts, 'genre': genre, 'difficulty': difficulty,
               'source_paragraphs': paragraphs}
    if previous:
        payload['previous_chapter'] = {k: previous.get(k) for k in
                                       ('title', 'characters', 'panels', 'story_summary')}
    if feedback:
        payload['feedback'] = feedback
    if context:
        payload['context'] = context
    if story_bible:  # series plan: main plot, this module's arc, character arcs, open foreshadowing
        payload['story_bible'] = story_bible
    if output_language and output_language != 'auto':  # the quiz is part of the chapter, so it follows
        payload['output_language'] = output_language
        payload['keep_terms_in_source_language'] = bool(keep_terms_in_source_language)
    log.info('story: %d concepts, %d source paragraphs, genre=%s', len(concepts), len(paragraphs), genre)
    if cast:  # fixed per-document cast: characters, style and dialogue voices
        payload['cast'] = cast
        style = cast.get('style') or style

    def check(data):
        if cast:
            data['characters'] = [{k: c[k] for k in ('id', 'name', 'description')} for c in cast['characters']]
        elif previous.get('characters'):
            # Identity continuity is enforced in code, not trusted to the model.
            data['characters'] = [dict(c) for c in previous['characters']]
        # Grounding is repaired in code (never rejected): quotes become verbatim, terms real.
        stats = repair_sources(data['panels'], concepts, paragraphs)
        for panel in data['panels']:
            clean_emphasis(panel, concepts)
        if not segments_valid(data):
            data['segments'] = build_segments(data['panels'], concepts)
        log.info('story: sources %s, emphasis %s', stats,
                 [len(p['emphasis']) for p in data['panels']])
        module = (story_bible or {}).get('current_module') or {}
        if module.get('arc_title'):  # the series page shows this title, so it comes from the bible
            data['arc']['module_arc_title'] = module['arc_title']
        errors = structure_errors(data, ids)
        if errors:
            raise ValueError('; '.join(errors))

    chapter = await ask('story', STORY + (CAST_RULES if cast else '') + (LANGUAGE_RULES if 'output_language' in payload else ''), payload, Chapter, client=client, check=check)
    chapter['visual_style'] = style
    chapter['concepts'] = concepts
    return chapter
