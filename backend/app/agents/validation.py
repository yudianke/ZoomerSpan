"""Academic Validation Agent."""
from .knowledge import normalize_pages
from .llm import ask
from .prompts import REVIEW
from .schemas import Review
from .story import concept_list, structure_errors


def _error(location, message, correction):
    return {'severity': 'error', 'location': location, 'message': message, 'correction': correction}


async def validate_chapter(pages, concepts, draft, *, client=None):
    """Return {status, notes, passed, issues, uncovered_concept_ids, answer_correct, correction_instructions}."""
    pages, concepts = normalize_pages(pages), concept_list(concepts)
    ids = {c['id'] for c in concepts}
    issues = [_error('structure', m, m) for m in structure_errors(draft, ids)]
    view = {k: draft.get(k) for k in ('title', 'characters', 'panels', 'quiz')}
    review = await ask('validate', REVIEW, {'pages': pages, 'concepts': concepts, 'draft': view},
                       Review, client=client)
    issues += review['issues']
    uncovered = sorted(ids - set(review['covered_concept_ids']))
    issues += [_error('coverage', f'concept {c} is not taught', f'teach concept {c} in a panel')
               for c in uncovered]
    if not review['answer_correct']:
        issues.append(_error('quiz', 'quiz answer is not correct',
                             'make exactly one option correct and point correct_index at it'))
    errors = [i for i in issues if i['severity'] == 'error']
    notes = [f"{i['location']}: {i['correction']}" for i in errors]
    return {'status': 'failed' if errors else 'passed', 'notes': notes, 'passed': not errors, 'issues': issues, 'uncovered_concept_ids': uncovered,
            'answer_correct': review['answer_correct'],
            'correction_instructions': notes}
