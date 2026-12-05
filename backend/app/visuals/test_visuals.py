import asyncio
import base64
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image
from .generator import render_panels
from .storage import DEMO_ROOT

class Response:
    def __init__(self):
        out = io.BytesIO()
        Image.new('RGB', (1200, 1200), 'green').save(out, 'PNG')
        self.data = [SimpleNamespace(b64_json=base64.b64encode(out.getvalue()).decode())]
    def model_dump_json(self):
        return json.dumps({'data': [{'b64_json': self.data[0].b64_json}]})

class FakeImages:
    def __init__(self, error=None):
        self.calls = []
        self.error = error
    async def generate(self, **kwargs):
        self.calls.append(('generate', kwargs))
        if self.error:
            raise self.error
        return Response()
    async def edit(self, **kwargs):
        self.calls.append(('edit', kwargs))
        return Response()

class VisualTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'media'
        self.draft = json.loads((DEMO_ROOT / 'chapter.json').read_text())
        self.env = patch.dict(os.environ, {'VISUAL_MODE': 'demo', 'VISUAL_TIMEOUT_SECONDS': '1'})
        self.env.start()
    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
    async def render(self, draft=None, chapter='test', **kwargs):
        return await render_panels(draft or self.draft, chapter, media_root=self.root, **kwargs)
    async def test_demo_assets_and_urls(self):
        result = await self.render()
        self.assertEqual(result['visual_mode'], 'cached')
        self.assertEqual(len(result['images']), 4)
        for url in result['images'].values():
            file = self.root / url.removeprefix('/media/')
            with Image.open(file) as image:
                self.assertEqual(image.format, 'WEBP')
                self.assertLessEqual(max(image.size), 1024)
    async def test_unrelated_story_uses_placeholder(self):
        self.draft['panels'][0]['scene'] = 'A different story'
        self.assertEqual((await self.render())['visual_mode'], 'placeholder')
    async def test_live_reference_cache_and_invalidation(self):
        os.environ['VISUAL_MODE'] = 'live'
        api = FakeImages()
        client = SimpleNamespace(images=api)
        first = await self.render(client=client)
        self.assertEqual(first['visual_mode'], 'live')
        self.assertEqual([x[0] for x in api.calls], ['generate', 'edit', 'edit', 'edit'])
        self.assertIn('NO writing', api.calls[0][1]['prompt'])
        self.assertEqual(len(list((self.root.parent/'visual_raw').glob('*.json'))), 4)
        second = await self.render(client=client, chapter='other')
        self.assertEqual(second['visual_mode'], 'cached')
        self.assertEqual(len(api.calls), 4)
        self.draft['characters'][0]['description'] = 'New appearance'
        await self.render(client=client)
        self.assertEqual(len(api.calls), 8)
    async def test_provider_failure_is_labeled(self):
        os.environ['VISUAL_MODE'] = 'live'
        self.draft['panels'][0]['scene'] = 'Unrelated'
        result = await self.render(client=SimpleNamespace(images=FakeImages(RuntimeError('private detail'))))
        self.assertEqual(result['visual_mode'], 'placeholder')
        self.assertNotIn('private detail', json.dumps(result))
    async def test_timeout(self):
        os.environ.update(VISUAL_MODE='live', VISUAL_TIMEOUT_SECONDS='0.001')
        async def slow(**kwargs):
            await asyncio.sleep(1)
        result = await self.render(client=SimpleNamespace(images=SimpleNamespace(generate=slow, edit=slow)))
        self.assertEqual(result['visual_mode'], 'cached')
        self.assertEqual(set(result['errors'].values()), {'TimeoutError'})
    async def test_mixed_modes(self):
        os.environ['VISUAL_MODE'] = 'live'
        api = FakeImages()
        async def fail(**kwargs):
            raise RuntimeError()
        api.edit = fail
        self.draft['panels'][0]['scene'] = 'Different'
        result = await self.render(client=SimpleNamespace(images=api))
        self.assertEqual(result['visual_mode'], 'mixed')
    async def test_invalid_ids_and_duplicate_ids(self):
        for chapter in ['../escape', '/tmp/a', '', 'x.y']:
            with self.assertRaises(ValueError):
                await self.render(chapter=chapter)
        self.draft['panels'][1]['id'] = 'p1'
        with self.assertRaises(ValueError):
            await self.render()
    async def test_corrupt_provider_image_falls_back(self):
        os.environ["VISUAL_MODE"] = "live"
        async def corrupt(**kwargs):
            response = Response()
            response.data[0].b64_json = "not base64"
            return response
        result = await self.render(client=SimpleNamespace(images=SimpleNamespace(generate=corrupt, edit=corrupt)))
        self.assertEqual(result["visual_mode"], "cached")
        self.assertEqual(len(result["errors"]), 4)

    async def test_pydantic_input(self):
        from pydantic import BaseModel
        class Draft(BaseModel):
            characters: list
            panels: list
            visual_style: str
        result = await self.render(draft=Draft(**self.draft))
        self.assertEqual(result["visual_mode"], "cached")

    async def test_style_rejects_invalid_values(self):
        self.draft['visual_style'] = 'unsupported'
        with self.assertRaises(ValueError):
            await self.render()

    def cast_draft(self, color):
        refs = {}
        for cid in ('nova', 'pip'):
            path = Path(self.tmp.name) / (cid + '.webp')
            Image.new('RGB', (64, 64), color if cid == 'nova' else 'red').save(path, 'WEBP')
            refs[cid] = str(path)
        chars = [{'id': c['id'], 'name': c['name'], 'appearance': c['description'], 'palette': 'x', 'personality': 'y',
                  'ref_path': refs[c['id']]} for c in self.draft['characters']]
        return {**self.draft, 'cast': {'style': 'comic', 'genre': 'adventure', 'characters': chars}}

    async def test_cast_refs_attached_cached_and_invalidated(self):
        os.environ['VISUAL_MODE'] = 'live'
        api = FakeImages()
        client = SimpleNamespace(images=api)
        draft = self.cast_draft('green')
        self.assertEqual((await self.render(draft=draft, client=client))['visual_mode'], 'live')
        self.assertEqual([x[0] for x in api.calls], ['edit'] * 4)
        first = api.calls[0][1]
        self.assertTrue(all(len(x[1]['image']) >= 1 for x in api.calls))
        self.assertIn('American comic', first['prompt'])
        self.assertEqual((await self.render(draft=draft, client=client, chapter='again'))['visual_mode'], 'cached')
        self.assertEqual(len(api.calls), 4)
        await self.render(draft=self.cast_draft('blue'), client=client)  # new reference image -> new cache keys
        self.assertEqual(len(api.calls), 8)

    async def test_panel_size_beat_hint_and_cache_key(self):
        os.environ['VISUAL_MODE'] = 'live'
        os.environ.pop('PANEL_WIDTH', None)
        os.environ.pop('PANEL_HEIGHT', None)
        api = FakeImages()
        client = SimpleNamespace(images=api)
        self.draft['panels'][0]['beat'] = 'ten'
        await self.render(client=client)
        self.assertEqual({x[1]['size'] for x in api.calls}, {'1536x1024'})
        first, second = api.calls[0][1]['prompt'], api.calls[1][1]['prompt']
        self.assertIn('yonkoma', first)
        self.assertIn('dramatic angle', first)
        self.assertNotIn('yonkoma', second)  # panels without a beat get no composition hint
        with patch.dict(os.environ, {'PANEL_WIDTH': '1024', 'PANEL_HEIGHT': '768'}):
            await self.render(client=client, chapter='again')
        self.assertEqual(len(api.calls), 8)  # a different size is a different cache key
        self.assertEqual(api.calls[4][1]['size'], '1024x768')
        with patch.dict(os.environ, {'PANEL_WIDTH': 'wide'}):
            with self.assertRaises(ValueError):
                await self.render(client=client)

    async def test_cast_refs_only_for_characters_in_the_panel(self):
        os.environ['VISUAL_MODE'] = 'live'
        api = FakeImages()
        draft = self.cast_draft('green')
        names = [c['name'] for c in draft['cast']['characters']]
        draft['panels'] = [
            {'id': 'a1', 'scene': f'{names[0]} walks alone', 'image_prompt': f'{names[0]} in a field'},
            {'id': 'a2', 'scene': 'An empty lantern on a table', 'image_prompt': 'a lantern close-up'},
            {'id': 'a3', 'scene': 'A quiet street', 'image_prompt': 'a street', 'dialogue': [{'speaker': names[1], 'text': 'Hi'}]},
            {'id': 'a4', 'scene': f'{names[0]} and {names[1]} talk', 'image_prompt': 'two friends'}]
        await self.render(draft=draft, client=SimpleNamespace(images=api))
        kinds = [(k, len(v['image']) if k == 'edit' else 0) for k, v in api.calls]
        self.assertEqual(kinds, [('edit', 1), ('generate', 0), ('edit', 1), ('edit', 2)])
        self.assertNotIn('Reference images are attached', api.calls[1][1]['prompt'])

    async def test_concurrency_keeps_panel_order_and_results(self):
        os.environ.update(VISUAL_MODE='live', PANEL_CONCURRENCY='3')
        api = FakeImages()
        result = await self.render(draft=self.cast_draft('green'), client=SimpleNamespace(images=api))
        self.assertEqual(list(result['images']), ['p1', 'p2', 'p3', 'p4'])
        self.assertEqual(result['visual_mode'], 'live')

if __name__ == '__main__':
    unittest.main()
