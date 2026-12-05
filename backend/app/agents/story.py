"""Story Generation Agent."""
import re
from .llm import ask
from .prompts import CAST_RULES, STORY
from .schemas import Chapter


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
                           *, client=None, cast=None):
    """Return a chapter shaped like assets/demo/chapter.json (includes the private answer)."""
    concepts = concept_list(concepts)
    ids = {c['id'] for c in concepts}
    previous = previous_chapter or {}
    style = genre if genre in ('manga', 'manhwa') else previous.get('visual_style', 'manhwa')
    payload = {'concepts': concepts, 'genre': genre, 'difficulty': difficulty}
    if previous:
        payload['previous_chapter'] = {k: previous.get(k) for k in ('title', 'characters', 'panels')}
    if feedback:
        payload['feedback'] = feedback
    if cast:  # fixed per-document cast: characters, style and dialogue voices
        payload['cast'] = cast
        style = cast.get('style') or style

    def check(data):
        if cast:
            data['characters'] = [{k: c[k] for k in ('id', 'name', 'description')} for c in cast['characters']]
        elif previous.get('characters'):
            # Identity continuity is enforced in code, not trusted to the model.
            data['characters'] = [dict(c) for c in previous['characters']]
        errors = structure_errors(data, ids)
        if errors:
            raise ValueError('; '.join(errors))

    chapter = await ask('story', STORY + CAST_RULES if cast else STORY, payload, Chapter, client=client, check=check)
    chapter['visual_style'] = style
    chapter['concepts'] = concepts
    return chapter
