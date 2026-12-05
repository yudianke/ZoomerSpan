"""Academic Validation Agent."""
import logging
from .grounding import MAX_QUOTE_WORDS, MIN_QUOTE_WORDS
from .knowledge import normalize_pages
from .llm import ask
from .prompts import REVIEW
from .schemas import Review
from .story import concept_list, structure_errors


log = logging.getLogger(__name__)


def _error(location, message, correction):
    return {'severity': 'error', 'location': location, 'message': message, 'correction': correction}


def _warning(location, message, correction):
    return {'severity': 'warning', 'location': location, 'message': message, 'correction': correction}


def source_issues(pages, draft):
    """Deterministic per-panel checks: the cited quote must really be on the cited page.

    Panels without a source (older drafts) only get a warning. Emphasis terms that are not in
    the dialogue cannot be highlighted by the reader and are flagged.
    """
    text = {}
    for p in pages:
        text[p['page']] = text.get(p['page'], '') + ' ' + ' '.join(p['text'].split())
    issues = []
    for panel in draft.get('panels', []):
        pid, src = panel.get('id'), panel.get('source')
        if not src:
            issues.append(_warning(pid, 'panel has no source quote', 'cite a verbatim quote'))
            continue
        quote = ' '.join(str(src.get('quote', '')).split())
        if not quote or quote not in text.get(src.get('page'), ''):
            issues.append(_error(pid, f"source quote is not on page {src.get('page')}",
                                 'copy a verbatim 15-40 word quote from the page this panel teaches'))
        elif not MIN_QUOTE_WORDS <= len(quote.split()) <= MAX_QUOTE_WORDS:
            issues.append(_warning(pid, 'source quote length is outside 15-40 words', 'use a 15-40 word quote'))
        if src.get('verified') is False:
            issues.append(_warning(pid, 'source quote was substituted because the original was not verbatim',
                                   'cite the sentence this panel actually teaches'))
        spoken = ' '.join(line.get('text', '') for line in panel.get('dialogue', [])).casefold()
        for term in panel.get('emphasis', []):
            if term.casefold() not in spoken:
                issues.append(_warning(pid, f'emphasis term "{term}" is not in the dialogue',
                                       'copy emphasis terms exactly from the dialogue'))
    return issues


async def validate_chapter(pages, concepts, draft, *, client=None):
    """Return {status, notes, passed, issues, uncovered_concept_ids, answer_correct, correction_instructions}."""
    pages, concepts = normalize_pages(pages), concept_list(concepts)
    ids = {c['id'] for c in concepts}
    issues = [_error('structure', m, m) for m in structure_errors(draft, ids)]
    issues += source_issues(pages, draft)
    log.info('validate: %d deterministic issues (%d errors)', len(issues),
             sum(i['severity'] == 'error' for i in issues))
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
