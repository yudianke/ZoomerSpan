"""Personalized Learning Agent."""
import copy
import logging
from .llm import AgentError, ask
from .prompts import FEEDBACK
from .schemas import Feedback
from .story import concept_list, generate_chapter

log = logging.getLogger(__name__)


def public_chapter(chapter):
    """Copy that is safe to send to the browser (no answer key)."""
    safe = copy.deepcopy(chapter)
    for key in ('correct_index', 'explanation'):
        safe.get('quiz', {}).pop(key, None)
    return safe


async def personalize(chapter, selected_index, genre='adventure', difficulty='beginner',
                      *, client=None):
    """Grade one answer and write the next chapter: remedial if wrong, advanced if right."""
    quiz = chapter['quiz']
    options = quiz['options']
    if type(selected_index) is not int or not 0 <= selected_index < len(options):
        raise ValueError('selected_index is out of range')
    correct = selected_index == quiz['correct_index']
    concepts = concept_list(chapter.get('concepts'))
    try:
        feedback = (await ask('feedback', FEEDBACK, {
            'question': quiz['question'], 'chosen': options[selected_index],
            'correct_answer': options[quiz['correct_index']], 'explanation': quiz['explanation'],
        }, Feedback, client=client))['feedback']
    except AgentError:
        log.warning('Feedback unavailable; using the quiz explanation')
        feedback = quiz['explanation']
    if correct:
        targets = concepts
        instruction = 'Advance the story: apply these concepts to a harder situation.'
    else:
        targets = [c for c in concepts if c['id'] == quiz['concept_id']] or concepts
        instruction = (f"Remedial chapter: the learner chose '{options[selected_index]}' for "
                       f"'{quiz['question']}'. Re-teach the concept differently and fix that mistake.")
    try:
        next_chapter = await generate_chapter(targets, genre, difficulty, previous_chapter=chapter,
                                              feedback=instruction, client=client)
    except AgentError:
        log.warning('Follow-up chapter unavailable')
        next_chapter = None
    return {'correct': correct, 'concept_id': quiz['concept_id'],
            'mode': 'advanced' if correct else 'remedial',
            'feedback': feedback, 'next_chapter': next_chapter}
