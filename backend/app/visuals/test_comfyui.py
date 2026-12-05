import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from PIL import Image

from .comfyui import ComfyUIClient, build_workflow, model_name
from .generator import render_panels
from .providers import image_provider, make_client
from .storage import DEMO_ROOT


def png():
    out = io.BytesIO()
    Image.new('RGB', (1024, 1024), 'orange').save(out, 'PNG')
    return out.getvalue()


class FakeComfy:
    """Minimal ComfyUI HTTP server: /upload/image, /prompt, /history/<id>, /view."""
    def __init__(self, pending_polls=1, fail=None):
        self.prompts, self.uploads, self.polls = [], [], 0
        self.pending_polls, self.fail = pending_polls, fail

    def __call__(self, request):
        path = request.url.path
        if path == '/upload/image':
            self.uploads.append(request.content)
            return httpx.Response(200, json={'name': f'up{len(self.uploads)}.webp'})
        if path == '/prompt':
            if self.fail == 'reject':
                return httpx.Response(400, text='bad graph')
            self.prompts.append(json.loads(request.content)['prompt'])
            return httpx.Response(200, json={'prompt_id': f'p{len(self.prompts)}'})
        if path.startswith('/history/'):
            pid = path.rsplit('/', 1)[1]
            self.polls += 1
            if self.fail == 'never' or self.polls <= self.pending_polls:
                return httpx.Response(200, json={})
            if self.fail == 'error':
                return httpx.Response(200, json={pid: {'status': {'status_str': 'error', 'messages': ['boom']}, 'outputs': {}}})
            return httpx.Response(200, json={pid: {'status': {'status_str': 'success'},
                                                   'outputs': {'8': {'images': [{'filename': 'a.png', 'subfolder': '', 'type': 'output'}]}}}})
        if path == '/view':
            return httpx.Response(200, content=png())
        return httpx.Response(404)


def client_for(fake, timeout=5):
    return ComfyUIClient('http://n8:8188', timeout=timeout, transport=httpx.MockTransport(fake))


class WorkflowTests(unittest.TestCase):
    def test_text_to_image_graph(self):
        g = build_workflow('hello', width=1024, height=768, seed=7)
        self.assertEqual(g['5']['inputs'], {'width': 1024, 'height': 768, 'batch_size': 1})
        self.assertTrue(g['4']['inputs']['prompt'].endswith('hello'))
        self.assertFalse(any(k.startswith('images.') for k in g['4']['inputs']))
        self.assertEqual(g['6']['inputs']['seed'], 7)

    def test_reference_images_are_wired(self):
        g = build_workflow('x', width=1024, height=1024, seed=1, ref_names=['a.webp', 'b.webp'])
        self.assertEqual(g['4']['inputs']['images.image_2'], ['ref2', 0])
        self.assertEqual(g['ref1']['inputs']['image'], 'a.webp')


class ClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_generate_polls_and_returns_image(self):
        fake = FakeComfy(pending_polls=2)
        c = client_for(fake)
        r = await c.images.generate(model='m', prompt='a cat', size='1024x1024', quality='low', output_format='webp')
        await c.close()
        self.assertEqual(fake.polls, 3)
        self.assertEqual(fake.uploads, [])
        self.assertTrue(r.data[0].b64_json)
        self.assertEqual(json.loads(r.model_dump_json())['provider'], 'comfyui')

    async def test_edit_uploads_every_reference(self):
        fake = FakeComfy(pending_polls=0)
        c = client_for(fake)
        await c.images.edit(image=[('a.webp', b'1', 'image/webp'), ('b.webp', b'2', 'image/webp')], prompt='p')
        await c.close()
        self.assertEqual(len(fake.uploads), 2)
        self.assertIn('images.image_2', fake.prompts[0]['4']['inputs'])

    async def test_failures_raise(self):
        for fail, exc in (('reject', RuntimeError), ('error', RuntimeError), ('never', TimeoutError)):
            c = client_for(FakeComfy(fail=fail), timeout=1)
            with self.assertRaises(exc):
                await c.images.generate(prompt='p')
            await c.close()

    async def test_unreachable_host_raises(self):
        def refuse(request):
            raise httpx.ConnectError('down')
        c = ComfyUIClient('http://n8:8188', transport=httpx.MockTransport(refuse))
        with self.assertRaises(httpx.ConnectError):
            await c.images.generate(prompt='p')
        await c.close()


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'media'
        self.draft = json.loads((DEMO_ROOT / 'chapter.json').read_text())
        self.env = patch.dict(os.environ, {'VISUAL_MODE': 'live', 'IMAGE_PROVIDER': 'comfyui',
                                           'COMFYUI_URL': 'http://n8:8188', 'OPENAI_API_KEY': ''})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_default_provider_is_openai(self):
        with patch.dict(os.environ, {'IMAGE_PROVIDER': ''}):
            self.assertEqual(image_provider(), 'openai')
            self.assertIsNone(make_client(5))
        with patch.dict(os.environ, {'IMAGE_PROVIDER': 'nope'}):
            with self.assertRaises(ValueError):
                image_provider()

    async def test_render_panels_with_comfyui_client(self):
        fake = FakeComfy(pending_polls=0)
        result = await render_panels(self.draft, 'c1', media_root=self.root, client=client_for(fake))
        self.assertEqual(result['visual_mode'], 'live')
        self.assertEqual(len(fake.prompts), 4)
        self.assertEqual(len(fake.uploads), 3)  # panels 2-4 edit against the first rendered panel
        self.assertTrue(model_name().startswith('comfyui:'))
        again = await render_panels(self.draft, 'c2', media_root=self.root, client=client_for(fake))
        self.assertEqual(again['visual_mode'], 'cached')
        self.assertEqual(len(fake.prompts), 4)

    async def test_offline_falls_back_to_placeholder(self):
        self.draft['panels'][0]['scene'] = 'Unrelated story'
        def refuse(request):
            raise httpx.ConnectError('down')
        c = ComfyUIClient('http://n8:8188', transport=httpx.MockTransport(refuse))
        result = await render_panels(self.draft, 'c3', media_root=self.root, client=c)
        self.assertEqual(result['visual_mode'], 'placeholder')
        self.assertEqual(set(result['errors'].values()), {'ConnectError'})
