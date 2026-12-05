"""Local ComfyUI image provider (free replacement for the paid OpenAI image API).

Exposes the small subset of the OpenAI client that the visual engine calls
(`client.images.generate(...)`, `client.images.edit(image=[...], ...)`, `client.close()`),
so generator.py and cast_refs.py need no provider-specific branches beyond client creation.

Flow per request: (upload reference images) -> POST /prompt -> poll /history/<id> -> GET /view.
Enable with IMAGE_PROVIDER=comfyui and COMFYUI_URL=http://<host>:8188. Any failure raises, and the
caller already falls back to a labeled placeholder.
"""
import asyncio
import base64
import hashlib
import json
import logging
import os
import time
import uuid
from types import SimpleNamespace

import httpx

log = logging.getLogger(__name__)

DEFAULTS = {
    'COMFYUI_UNET': 'qwen_image_2.1_turbo_int8_convrot.safetensors',
    'COMFYUI_CLIP': 'qwen3vl_8b_int8_convrot.safetensors',
    'COMFYUI_VAE': 'qwen_image_2.1_vae_bf16.safetensors',
    'COMFYUI_STEPS': '6',
    'COMFYUI_CFG': '1',
    'COMFYUI_REF_RESOLUTION': '512',
    'COMFYUI_STYLE_PREFIX': 'One single full-frame illustration (no collage, no panel borders), polished comic art, clean line art, vivid colors, clear readable composition. ',
    'COMFYUI_NEGATIVE': 'text, letters, words, captions, speech bubbles, watermark, logo, signature, blurry, low quality, deformed hands',
}


def setting(name):
    return os.getenv(name) or DEFAULTS[name]


def model_name():
    """Used in cache keys so switching provider/model never serves stale art."""
    return ('comfyui:' + setting('COMFYUI_UNET').removesuffix('.safetensors')
            + f":s{setting('COMFYUI_STEPS')}:r{setting('COMFYUI_REF_RESOLUTION')}")


def build_workflow(prompt, *, width, height, seed, ref_names=()):
    """ComfyUI API-format graph: Qwen-Image-2.1 text-to-image, or edit with reference images."""
    g = {
        '1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': setting('COMFYUI_UNET'), 'weight_dtype': 'default'}},
        '2': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': setting('COMFYUI_CLIP'), 'type': 'qwen_image', 'device': 'default'}},
        '3': {'class_type': 'VAELoader', 'inputs': {'vae_name': setting('COMFYUI_VAE')}},
    }
    enc = {'clip': ['2', 0], 'prompt': setting('COMFYUI_STYLE_PREFIX') + prompt,
           'negative_prompt': setting('COMFYUI_NEGATIVE'), 'vae': ['3', 0],
           'resolution': int(setting('COMFYUI_REF_RESOLUTION'))}
    for i, name in enumerate(ref_names, 1):
        g[f'ref{i}'] = {'class_type': 'LoadImage', 'inputs': {'image': name}}
        enc[f'images.image_{i}'] = [f'ref{i}', 0]
    g['4'] = {'class_type': 'TextEncodeQwenImage21', 'inputs': enc}
    g['5'] = {'class_type': 'EmptyLatentImage', 'inputs': {'width': width, 'height': height, 'batch_size': 1}}
    g['6'] = {'class_type': 'KSampler', 'inputs': {
        'model': ['1', 0], 'positive': ['4', 0], 'negative': ['4', 1], 'latent_image': ['5', 0], 'seed': seed,
        'steps': int(setting('COMFYUI_STEPS')), 'cfg': float(setting('COMFYUI_CFG')),
        'sampler_name': 'euler', 'scheduler': 'simple', 'denoise': 1.0}}
    g['7'] = {'class_type': 'VAEDecode', 'inputs': {'samples': ['6', 0], 'vae': ['3', 0]}}
    g['8'] = {'class_type': 'SaveImage', 'inputs': {'images': ['7', 0], 'filename_prefix': 'zoomerspan'}}
    return g


class _Response:
    """Shaped like an OpenAI images response; the dump holds metadata only (the image is free to regenerate)."""
    def __init__(self, png, meta):
        self.data = [SimpleNamespace(b64_json=base64.b64encode(png).decode())]
        self.usage = meta
        self._meta = meta

    def model_dump_json(self):
        return json.dumps({'provider': 'comfyui', **self._meta})


class _Images:
    def __init__(self, owner):
        self.owner = owner

    async def generate(self, *, prompt, size='1024x1024', **_ignored):
        return await self.owner.run(prompt, size, [])

    async def edit(self, *, image, prompt, size='1024x1024', **_ignored):
        files = image if isinstance(image, list) else [image]
        return await self.owner.run(prompt, size, files)


class ComfyUIClient:
    def __init__(self, base_url, timeout=120.0, transport=None):
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self.images = _Images(self)
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0), transport=transport)

    async def close(self):
        await self.http.aclose()

    async def _upload(self, name, data, mime):
        unique = f'zs-{uuid.uuid4().hex[:10]}-{name}'
        r = await self.http.post(f'{self.base_url}/upload/image', files={'image': (unique, data, mime)},
                                 data={'overwrite': 'true'})
        r.raise_for_status()
        return r.json()['name']

    async def run(self, prompt, size, files):
        started = time.monotonic()
        width, height = (int(x) for x in size.split('x'))
        seed = int(hashlib.sha256(prompt.encode()).hexdigest()[:12], 16)
        refs = [await self._upload(n, d, m) for n, d, m in files]
        graph = build_workflow(prompt, width=width, height=height, seed=seed, ref_names=refs)
        r = await self.http.post(f'{self.base_url}/prompt', json={'prompt': graph, 'client_id': 'zoomerspan'})
        if r.status_code != 200:
            raise RuntimeError(f'ComfyUI rejected workflow: HTTP {r.status_code} {r.text[:300]}')
        prompt_id = r.json()['prompt_id']
        log.info('comfyui queued prompt_id=%s refs=%d size=%s', prompt_id, len(refs), size)
        deadline = started + self.timeout
        while True:
            h = await self.http.get(f'{self.base_url}/history/{prompt_id}')
            h.raise_for_status()
            entry = h.json().get(prompt_id)
            if entry and entry.get('status', {}).get('status_str') == 'error':
                raise RuntimeError('ComfyUI execution error: ' + json.dumps(entry['status'].get('messages', ''))[:300])
            if entry and entry.get('outputs'):
                break
            if time.monotonic() > deadline:
                raise TimeoutError('ComfyUI generation timed out')
            await asyncio.sleep(0.5)
        img = next(i for o in entry['outputs'].values() for i in o.get('images', []))
        v = await self.http.get(f'{self.base_url}/view', params={
            'filename': img['filename'], 'subfolder': img.get('subfolder', ''), 'type': img.get('type', 'output')})
        v.raise_for_status()
        ms = int((time.monotonic() - started) * 1000)
        meta = {'prompt_id': prompt_id, 'ms': ms, 'refs': len(refs), 'filename': img['filename'], 'model': model_name()}
        log.info('comfyui done prompt_id=%s ms=%d refs=%d bytes=%d', prompt_id, ms, len(refs), len(v.content))
        return _Response(v.content, meta)
