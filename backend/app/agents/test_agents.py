"""Offline tests with a fake client: python -m unittest backend.app.agents.test_agents -v"""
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
from .schemas import Chapter, Knowledge, Review

SAMPLES = Path(__file__).resolve().parent / 'samples'
SAMPLE = json.loads((SAMPLES / 'pipeline.json').read_text())
PAGES = [(SAMPLES / 'source.txt').read_text()]
CHAPTER = {k: SAMPLE['chapter'][k] for k in ('title', 'characters', 'panels', 'quiz')}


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
        for model in (Knowledge, Chapter, Review):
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
        api = Fake({'issues': [], 'covered_concept_ids': [], 'answer_correct': False})
        report = await validate_chapter(PAGES, SAMPLE['knowledge'], SAMPLE['chapter'], client=api)
        self.assertFalse(report['passed'])
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['uncovered_concept_ids'], ['food_chains'])
        self.assertEqual(len(report['correction_instructions']), 2)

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

    def test_public_chapter_hides_answer(self):
        quiz = public_chapter(SAMPLE['chapter'])['quiz']
        self.assertNotIn('correct_index', quiz)
        self.assertNotIn('explanation', quiz)
        self.assertIn('correct_index', SAMPLE['chapter']['quiz'])


if __name__ == '__main__':
    unittest.main()
