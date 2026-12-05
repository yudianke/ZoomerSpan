"""Offline tests with a fake client: python -m unittest backend.app.agents.test_agents -v"""
import asyncio
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from . import (AgentError, extract_knowledge, generate_chapter, personalize, public_chapter,
               validate_chapter)
from . import grounding
from . import bible as bible_mod
from . import context as context_mod
from .story import generate_chapter_rest, generate_opening, revise_panels
from .schemas import Bible, Chapter, Knowledge, Review

SAMPLES = Path(__file__).resolve().parent / 'samples'
SAMPLE = json.loads((SAMPLES / 'pipeline.json').read_text())
PAGES = [(SAMPLES / 'source.txt').read_text()]
CHAPTER = copy.deepcopy({k: SAMPLE['chapter'][k] for k in
                         ('title', 'characters', 'panels', 'strips', 'story_summary', 'arc', 'quiz')})
for _panel in CHAPTER['panels']:  # "verified" is added by the story agent, never by the model
    for _src in [_panel['source'], *_panel['sources']]:
        _src.pop('verified', None)
    _panel.pop('beat', None)  # derived in code, like verified


class Fake:
    def __init__(self, *outputs):
        self.outputs, self.calls = list(outputs), []
        self.responses = self

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        text = out if isinstance(out, str) else json.dumps(out)
        return SimpleNamespace(output_text=text, model_dump_json=lambda: json.dumps({'text': text}))


class AgentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'AGENT_RAW_DIR': self.tmp.name, 'OPENAI_API_KEY': '', 'LLM_API_KEY': '',
                                                 'LLM_BASE_URL': '', 'LLM_TEXT_MODEL': '', 'LLM_API_STYLE': ''})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_schemas_are_strict(self):
        for model in (Knowledge, Chapter, Review, Bible):
            schema = model.model_json_schema()
            for node in [schema, *schema.get('$defs', {}).values()]:
                self.assertFalse(node['additionalProperties'])
                self.assertEqual(set(node['required']), set(node['properties']))

    async def test_extract_drops_invented_excerpts_and_caches(self):
        data = {'concepts': copy.deepcopy(SAMPLE['knowledge'])}
        data['concepts'].append(dict(data['concepts'][0], name='Fake', source_excerpt='not on page'))
        api = Fake(data)
        first = await extract_knowledge(PAGES, client=api)
        self.assertEqual([c['id'] for c in first], ['food_chains'])
        self.assertEqual(await extract_knowledge(PAGES), first)  # cached, no key needed
        self.assertEqual(len(api.calls), 1)
        self.assertTrue(list(Path(self.tmp.name).glob('extract-*.raw.json')))

    async def test_story_retries_invalid_output(self):
        bad = copy.deepcopy(CHAPTER)
        bad['quiz']['correct_index'] = 9
        api = Fake(bad, CHAPTER)
        chapter = await generate_chapter(SAMPLE['knowledge'], 'mystery', 'beginner', client=api)
        self.assertEqual(chapter['visual_style'], 'manhwa')
        self.assertIn('rejected', api.calls[1]['input'])

    async def test_continuation_keeps_characters(self):
        changed = copy.deepcopy(CHAPTER)
        changed['characters'][0]['description'] = 'Totally different'
        chapter = await generate_chapter(SAMPLE['knowledge'], 'manga', 'beginner',
                                         previous_chapter=SAMPLE['chapter'], client=Fake(changed))
        self.assertEqual(chapter['characters'], SAMPLE['chapter']['characters'])
        self.assertEqual(chapter['visual_style'], 'manga')

    async def test_validation_flags_wrong_answer_and_coverage(self):
        api = Fake({'issues': [], 'covered_concept_ids': [], 'answer_correct': False, 'panel_checks': []})
        report = await validate_chapter(PAGES, SAMPLE['knowledge'], SAMPLE['chapter'], client=api)
        self.assertFalse(report['passed'])
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['uncovered_concept_ids'], ['food_chains'])
        self.assertEqual(len(report['correction_instructions']), 1)  # coverage is a warning, only the quiz is an error
        self.assertTrue(any(i['location'] == 'coverage' and i['severity'] == 'warning' for i in report['issues']))

    async def test_wrong_answer_gets_remedial(self):
        api = Fake({'feedback': 'Try again.'}, CHAPTER)
        result = await personalize(SAMPLE['chapter'], 1, client=api)
        self.assertEqual((result['correct'], result['mode']), (False, 'remedial'))
        self.assertIsNotNone(result['next_chapter'])

    async def test_offline_answer_still_graded(self):
        result = await personalize(SAMPLE['chapter'], 0)
        self.assertTrue(result['correct'])
        self.assertIsNone(result['next_chapter'])
        self.assertEqual(result['feedback'], SAMPLE['chapter']['quiz']['explanation'])

    async def test_errors(self):
        for client in (None, Fake(RuntimeError('detail')), Fake('', '')):
            with self.assertRaises(AgentError):
                await extract_knowledge(PAGES, client=client)
        with self.assertRaises(ValueError):
            await extract_knowledge(['  '])
        with self.assertRaises(ValueError):
            await personalize(SAMPLE['chapter'], -1)

    async def test_story_grounds_sources_and_emphasis(self):
        draft = copy.deepcopy(CHAPTER)
        draft['panels'][0]['source']['quote'] = 'Plants are fed by the sun, as everyone knows.'  # invented
        draft['panels'][0]['sources'] = [draft['panels'][0]['source']]
        draft['panels'][1]['emphasis'] = ['not spoken', 'Consumer']
        draft['strips'] = []  # missing on purpose: rebuilt in code
        chapter = await generate_chapter(SAMPLE['knowledge'], 'manga', 'beginner', client=Fake(draft),
                                         pages=[{'page': 1, 'text': PAGES[0], 'section_id': 'sec-1'}])
        text = ' '.join(PAGES[0].split())
        for panel in chapter['panels']:
            self.assertIn(panel['source']['quote'], text)  # always verbatim, so it can be located
            self.assertEqual(panel['sources'][0], panel['source'])
            self.assertEqual(panel['source']['section_id'], 'sec-1')
            joined = ' '.join(line['text'] for line in panel['dialogue']).casefold()
            self.assertTrue(all(t.casefold() in joined for t in panel['emphasis']))
        self.assertFalse(chapter['panels'][0]['source']['verified'])
        self.assertTrue(chapter['panels'][2]['source']['verified'])
        self.assertEqual(chapter['panels'][1]['emphasis'], ['consumer'])
        self.assertEqual(chapter['strips'][0]['panel_ids'], ['p1', 'p2', 'p3', 'p4'])
        self.assertEqual(chapter['segments'], chapter['strips'])
        self.assertEqual([p['beat'] for p in chapter['panels'][:4]], ['ki', 'sho', 'ten', 'ketsu'])
        self.assertEqual(chapter['panels'][5]['strip_id'], 's2')

    async def test_story_rejects_overloaded_panels(self):
        bad = copy.deepcopy(CHAPTER)
        bad['panels'][0]['concept_ids'] = ['food_chains', 'food_chains', 'food_chains']
        bad['panels'][1]['dialogue'] = [{'speaker': 'Nova', 'text': 'word ' * 90}]
        api = Fake(bad, CHAPTER)
        await generate_chapter(SAMPLE['knowledge'], 'manga', 'beginner', client=api)
        self.assertIn('at most 2 key concepts', api.calls[1]['input'])
        self.assertIn('speech bubbles', api.calls[1]['input'])

    async def test_story_payload_offers_citable_paragraphs(self):
        api = Fake(CHAPTER)
        await generate_chapter(SAMPLE['knowledge'], 'manga', 'beginner', client=api, pages=PAGES)
        payload = json.loads(api.calls[0]['input'])
        self.assertEqual(payload['source_paragraphs'][0]['id'], 'pg1-p1')
        # Without pages, the verified concept excerpts are the citable text.
        offline = grounding.source_paragraphs(None, SAMPLE['knowledge'])
        self.assertEqual(offline[0]['text'], 'Green plants are producers')

    async def test_story_and_quiz_carry_output_language(self):
        api = Fake(CHAPTER)
        await generate_chapter(SAMPLE['knowledge'], 'manga', 'beginner', client=api, pages=PAGES,
                               keep_terms_in_source_language=True)
        payload = json.loads(api.calls[0]['input'])
        self.assertEqual(payload['output_language'], 'en')
        self.assertTrue(payload['keep_terms_in_source_language'])
        self.assertIn('source.quote', json.dumps(api.calls[0]))
        self.assertIn('All learner-facing text', json.dumps(api.calls[0]))

    async def test_validation_flags_quote_not_on_page(self):
        draft = copy.deepcopy(SAMPLE['chapter'])
        draft['panels'][0]['source']['quote'] = 'Plants love Mondays and eat pizza on the weekend.'
        draft['panels'][1]['emphasis'] = ['pizza']
        api = Fake({'issues': [], 'covered_concept_ids': ['food_chains'], 'answer_correct': True, 'panel_checks': []})
        report = await validate_chapter(PAGES, SAMPLE['knowledge'], draft, client=api)
        self.assertEqual(report['status'], 'failed')
        locations = [(i['severity'], i['location']) for i in report['issues']]
        self.assertIn(('error', 'p1'), locations)
        self.assertIn(('warning', 'p2'), locations)
        self.assertEqual(len(report['correction_instructions']), 1)

    async def test_validation_panel_checks_flag_unsupported_and_decorative(self):
        def check(pid, support='supported', decorative=False, claims=()):
            return {'panel_id': pid, 'support': support, 'unsupported_claims': list(claims),
                    'decorative': decorative, 'correction': 'say what the source says' if claims else ''}
        checks = [check('p1', 'unsupported', claims=['frogs eat grass']), check('p2', 'partial', claims=['x']),
                  check('p3', decorative=True), check('p4', decorative=True), check('p5', decorative=True),
                  check('p6'), check('p7'), check('p8')]
        api = Fake({'issues': [], 'covered_concept_ids': ['food_chains'], 'answer_correct': True,
                    'panel_checks': checks})
        report = await validate_chapter(PAGES, SAMPLE['knowledge'], SAMPLE['chapter'], client=api)
        self.assertEqual(report['status'], 'failed')
        notes = ' | '.join(report['correction_instructions'])
        self.assertIn('p1', notes)
        self.assertIn('story', notes)  # three decorative panels out of eight overshadow the concepts
        self.assertNotIn('p2:', notes)  # partial support is only a warning
        sev = {(i['location'], i['severity']) for i in report['issues']}
        self.assertIn(('p2', 'warning'), sev)

    async def test_validation_skips_quotes_from_pages_not_provided(self):
        draft = copy.deepcopy(SAMPLE['chapter'])
        draft['panels'][0]['source'].update(page=9, quote='A recap quote from an earlier section of the book.')
        api = Fake({'issues': [], 'covered_concept_ids': ['food_chains'], 'answer_correct': True, 'panel_checks': []})
        report = await validate_chapter(PAGES, SAMPLE['knowledge'], draft, client=api)
        self.assertTrue(report['passed'], report['issues'])

    async def test_story_uses_retrieval_context_and_survives_its_failure(self):
        async def retrieve(query, document_id, k):
            return [{'id': 'c9', 'page': 2, 'text': 'same page chunk', 'concepts': [{'id': 'kg1', 'name': 'x'}]},
                    {'id': 'c1', 'page': 1, 'section_id': 'sec-0', 'text': 'Earlier section: atoms form molecules.'}]
        pre = lambda cid: [{'name': 'Atoms', 'definition': 'The smallest units.', 'page': 1}]
        cur = [{'page': 2, 'text': PAGES[0]}]
        api = Fake(CHAPTER)
        story = [{'section_id': 'sec-0', 'title': 'Before', 'summary': 'Nova found a map.'}]
        await generate_chapter(SAMPLE['knowledge'], 'manga', 'beginner', client=api, pages=cur,
                               document_id='d1', retrieve=retrieve, earlier_story=story)
        ctx = json.loads(api.calls[0]['input'])['context']
        self.assertEqual(ctx['earlier_story'][0]['summary'], 'Nova found a map.')
        self.assertEqual(ctx['earlier_sections'][0]['section_id'], 'sec-0')
        self.assertIn({'id': 'c1', 'page': 1, 'section_id': 'sec-0', 'text': 'Earlier section: atoms form molecules.'},
                      json.loads(api.calls[0]['input'])['source_paragraphs'])
        from .context import build_context
        ctx = await build_context(SAMPLE['knowledge'], cur, 'd1', retrieve=retrieve,
                                  prerequisites=pre)
        self.assertEqual(ctx['prerequisites'][0]['name'], 'Atoms')

        async def boom(*a):
            raise RuntimeError('index down')
        api = Fake(CHAPTER)
        await generate_chapter(SAMPLE['knowledge'], 'manga', 'beginner', client=api, pages=cur,
                               document_id='d1', retrieve=boom)
        self.assertNotIn('context', json.loads(api.calls[0]['input']))

    async def test_revise_panels_rewrites_only_the_failing_strip(self):
        draft = copy.deepcopy(SAMPLE['chapter'])
        new = copy.deepcopy(CHAPTER['panels'][4:8])  # strip s2 comes back rewritten
        for p in new:
            p['dialogue'] = [{'speaker': 'Nova', 'text': 'Only what the page says.'}]
            p['source']['quote'] = 'Invented quote that is not on the page at all.'  # repaired in code
        api = Fake({'panels': new})
        merged = await revise_panels(SAMPLE['knowledge'], draft, ['p6'], ['p6: unsupported claim'], client=api, pages=PAGES)
        sent = json.loads(api.calls[0]['input'])
        self.assertEqual([p['id'] for p in sent['strips_to_rewrite']], ['p5', 'p6', 'p7', 'p8'])
        self.assertEqual([p['id'] for p in sent['rest_of_lesson']], ['p1', 'p2', 'p3', 'p4'])
        self.assertEqual(merged['panels'][:4], draft['panels'][:4])  # untouched
        self.assertEqual(merged['panels'][5]['dialogue'][0]['text'], 'Only what the page says.')
        self.assertEqual(merged['panels'][5]['strip_id'], 's2')
        self.assertIn(merged['panels'][5]['source']['quote'], ' '.join(PAGES[0].split()))
        wrong = Fake({'panels': new[:2]}, {'panels': new})
        await revise_panels(SAMPLE['knowledge'], draft, ['p6'], [], client=wrong, pages=PAGES)
        self.assertIn('exactly these panel ids', wrong.calls[1]['input'])

    async def test_retrieval_is_bounded_and_skipped_until_indexed(self):
        async def slow(query, document_id, k):
            await asyncio.sleep(5)
        with patch.object(context_mod, 'RETRIEVE_TIMEOUT', 0.05):
            ctx = await context_mod.build_context(SAMPLE['knowledge'], [{'page': 1, 'text': 't'}], 'd1', retrieve=slow)
        self.assertEqual(ctx, {})
        calls = []

        class Engine:
            pass

        class Kg:
            engine = Engine()

            def retrieve(self, q, d, k):
                calls.append(q)
                return []

        class Store:
            @staticmethod
            def connect(engine):
                from contextlib import contextmanager

                @contextmanager
                def cm():
                    yield SimpleNamespace(execute=lambda *a: SimpleNamespace(fetchone=lambda: None))
                return cm()

        know = SimpleNamespace(get_default=lambda: Kg())
        with patch.object(context_mod.importlib, 'import_module', return_value=Store):
            retrieve = await context_mod._indexed_retrieve(know)
            self.assertEqual(await retrieve('q', 'd1', 5), [])
        self.assertEqual(calls, [])  # not indexed: the index was never queried and nothing waited

    async def test_staged_opening_and_rest(self):
        opening_out = {k: copy.deepcopy(CHAPTER[k]) for k in ('title', 'characters')}
        opening_out['panels'] = copy.deepcopy(CHAPTER['panels'][:4])
        opening_out['strips'] = copy.deepcopy(CHAPTER['strips'][:1])
        api = Fake({**opening_out, 'panels': opening_out['panels'][:3]}, opening_out)  # first answer has 3 panels
        opening = await generate_opening(SAMPLE['knowledge'], 'manga', 'beginner', client=api, pages=PAGES)
        self.assertIn('exactly 4 panels', api.calls[1]['input'])
        self.assertIn('part 1 of 2', api.calls[0]['instructions'])
        self.assertEqual([p['strip_id'] for p in opening['panels']], ['s1'] * 4)
        rest_out = {'panels': copy.deepcopy(CHAPTER['panels'][4:]), 'strips': copy.deepcopy(CHAPTER['strips'][1:]),
                    'story_summary': CHAPTER['story_summary'], 'arc': CHAPTER['arc'], 'quiz': CHAPTER['quiz']}
        for p in rest_out['panels']:
            p['id'] = 'p99'  # numbering is fixed by code
        api = Fake(rest_out)
        chapter = await generate_chapter_rest(SAMPLE['knowledge'], 'manga', 'beginner', opening, client=api, pages=PAGES)
        self.assertEqual([p['id'] for p in chapter['panels']], [f'p{i}' for i in range(1, 9)])
        self.assertEqual([s['panel_ids'] for s in chapter['strips']], [['p1', 'p2', 'p3', 'p4'], ['p5', 'p6', 'p7', 'p8']])
        self.assertEqual(chapter['segments'], chapter['strips'])
        self.assertEqual(json.loads(api.calls[0]['input'])['opening']['title'], opening['title'])
        self.assertEqual(chapter['quiz']['id'], 'q1')
        short = dict(rest_out, panels=rest_out['panels'][:3])
        api = Fake(short, rest_out)
        await generate_chapter_rest(SAMPLE['knowledge'], 'manga', 'beginner', opening, client=api, pages=PAGES)
        self.assertIn('further strips', api.calls[1]['input'])

    def test_strip_plan_allocates_concepts(self):
        c = lambda n: [{'id': f'c{i}'} for i in range(n)]
        self.assertEqual([x['concept_ids'] for x in grounding.strip_plan(c(1))], [['c0'], ['c0']])
        self.assertEqual([x['concept_ids'] for x in grounding.strip_plan(c(3))], [['c0'], ['c1'], ['c2']])
        self.assertEqual([x['concept_ids'] for x in grounding.strip_plan(c(6))], [['c0'], ['c1', 'c2'], ['c3'], ['c4', 'c5']])
        self.assertEqual([x['concept_ids'] for x in grounding.strip_plan(c(2))], [['c0'], ['c1']])

    async def test_validation_accepts_grounded_sample(self):
        api = Fake({'issues': [], 'covered_concept_ids': ['food_chains'], 'answer_correct': True, 'panel_checks': []})
        report = await validate_chapter(PAGES, SAMPLE['knowledge'], SAMPLE['chapter'], client=api)
        self.assertTrue(report['passed'], report['issues'])

    def test_grounding_helpers(self):
        paras = grounding.source_paragraphs([{'page': 3, 'text': 'First idea here.\n\nSecond idea is longer than the first one.'}])
        self.assertEqual([p['id'] for p in paras], ['pg3-p1', 'pg3-p2'])
        self.assertEqual(paras[0]['section_id'], 'page-3')
        self.assertEqual(grounding.locate('Second   idea is longer', paras)['id'], 'pg3-p2')
        self.assertIsNone(grounding.locate('SECOND idea', paras))  # case-sensitive, like the PDF locator
        long = ' '.join(f'Sentence number {i} is here.' for i in range(30))
        quote = grounding.snippet(long, 'Sentence number 12')
        self.assertIn(quote, long)
        self.assertTrue(15 <= len(quote.split()) <= 40)

    async def test_story_rejects_broken_strips_and_hook(self):
        bad = copy.deepcopy(CHAPTER)
        bad['panels'] = bad['panels'][:5]  # strip 2 would have a single panel
        bad['arc']['hook'] = ' '
        api = Fake(bad, CHAPTER)
        chapter = await generate_chapter(SAMPLE['knowledge'], 'manga', 'beginner', client=api)
        self.assertIn('four-panel strips', api.calls[1]['input'])
        self.assertIn('arc.hook is required', api.calls[1]['input'])
        self.assertEqual(len(chapter['panels']), 8)
        scrambled = copy.deepcopy(CHAPTER)  # the model's beats are advisory: code assigns them by position
        scrambled['panels'][0]['arc_beat'] = 'ketsu'
        chapter = await generate_chapter(SAMPLE['knowledge'], 'manga', 'beginner', client=Fake(scrambled))
        self.assertEqual([p['arc_beat'] for p in chapter['panels'][:4]], ['ki', 'sho', 'ten', 'ketsu'])

    async def test_story_takes_arc_title_from_bible(self):
        view = {'logline': 'x', 'current_module': {'module_id': 'm1', 'arc_title': 'The Bridge Arc'}}
        api = Fake(CHAPTER)
        chapter = await generate_chapter(SAMPLE['knowledge'], 'manga', 'beginner', client=api, story_bible=view)
        self.assertEqual(chapter['arc']['module_arc_title'], 'The Bridge Arc')
        self.assertEqual(json.loads(api.calls[0]['input'])['story_bible']['logline'], 'x')

    async def test_bible_make_view_update_public(self):
        sections = [{'id': 'a', 'title': 'Intro', 'module_id': 'm1'}, {'id': 'b', 'title': 'Food', 'module_id': 'm1'},
                    {'id': 'c', 'title': 'Energy', 'module_id': 'm2'}]
        plan = {'logline': 'Two kids restore a meadow.', 'protagonist_goal': 'Save the meadow',
                'central_conflict': 'The food chain is breaking', 'climax': 'They rebuild it',
                'modules': [{'module_id': 'm9', 'arc_title': 'Ghost', 'summary': '', 'conflict': '', 'resolution': ''},
                            {'module_id': 'm1', 'arc_title': 'Who eats whom', 'summary': 's', 'conflict': 'c', 'resolution': 'r'}],
                'character_arcs': [{'name': 'Nova', 'role': 'protagonist', 'start': 'guesses', 'growth': 'tests', 'end': 'reasons'}],
                'foreshadowing': [{'id': 'f1', 'text': 'a silent frog pond', 'pays_off_in_module': 'm2'}]}
        bible = await bible_mod.make_bible('Meadow', sections, [{'id': 'nova', 'name': 'Nova', 'description': 'd'}],
                                           client=Fake(plan))
        self.assertEqual([m['module_id'] for m in bible['modules']], ['m1', 'm2'])  # unknown dropped, missing added
        self.assertEqual(bible['progress']['sections'], [])
        view = bible_mod.bible_view(bible, 'm1', 'Energy')
        self.assertEqual(view['current_module']['arc_title'], 'Who eats whom')
        self.assertEqual(view['unplanted_foreshadowing'][0]['id'], 'f1')
        draft = copy.deepcopy(SAMPLE['chapter'])
        draft['arc']['planted_foreshadowing'] = ['A silent frog pond']
        draft['arc']['character_growth'] = ['Nova: stops guessing, now tests']
        bible_mod.update_bible(bible, draft, 'a', 'm1')
        bible_mod.update_bible(bible, draft, 'a', 'm1')  # regenerating a section is idempotent
        self.assertEqual(len(bible['progress']['sections']), 1)
        self.assertEqual([p['id'] for p in bible['progress']['planted']], ['f1'])
        view = bible_mod.bible_view(bible, 'm1', 'Energy')
        self.assertEqual([f['id'] for f in view['open_foreshadowing']], ['f1'])
        self.assertEqual(view['unplanted_foreshadowing'], [])
        draft['arc'].update(planted_foreshadowing=[], resolved_foreshadowing=['f1'])
        bible_mod.update_bible(bible, draft, 'c', 'm2')
        self.assertEqual(bible_mod.bible_view(bible, 'm2')['open_foreshadowing'], [])
        public = bible_mod.public_bible(bible)
        self.assertEqual(public['status'], 'ready')
        self.assertNotIn('climax', public)
        self.assertNotIn('foreshadowing', json.dumps(public))
        self.assertTrue(public['modules'][0]['started'])
        self.assertEqual(public['characters'][0]['latest_growth'], 'Nova: stops guessing, now tests')
        self.assertEqual(bible_mod.public_bible(None)['status'], 'none')
        with self.assertRaises(ValueError):
            await bible_mod.make_bible('x', [])

    def test_public_chapter_hides_answer(self):
        quiz = public_chapter(SAMPLE['chapter'])['quiz']
        self.assertNotIn('correct_index', quiz)
        self.assertNotIn('explanation', quiz)
        self.assertIn('correct_index', SAMPLE['chapter']['quiz'])


if __name__ == '__main__':
    unittest.main()
