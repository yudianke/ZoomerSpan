"""Chat-completions style (LLM gateway + DeepSeek) with mocked HTTP: python -m unittest backend.app.agents.test_llm_gateway -v"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from openai import AsyncOpenAI
from pydantic import BaseModel

from . import llm
from .llm import AgentError, ask


class Out(BaseModel):
    model_config = {'extra': 'forbid'}
    word: str


def completion(content, finish='stop'):
    return {'id': 'x', 'object': 'chat.completion', 'created': 1, 'model': 'deepseek-flash',
            'choices': [{'index': 0, 'finish_reason': finish,
                         'message': {'role': 'assistant', 'content': content}}],
            'usage': {'prompt_tokens': 5, 'completion_tokens': 3, 'total_tokens': 8}}


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            'AGENT_RAW_DIR': self.tmp.name, 'LLM_API_STYLE': 'chat', 'LLM_API_KEY': 'k',
            'LLM_BASE_URL': 'https://gw.test/llm/v1', 'LLM_TEXT_MODEL': 'deepseek/deepseek-flash',
            'OPENAI_API_KEY': '', 'LLM_RESPONSE_FORMAT': ''})
        self.env.start()
        self.requests = []

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def client(self, *replies):
        replies = list(replies)

        def handler(request):
            self.requests.append(request)
            status, body = replies.pop(0)
            return httpx.Response(status, json=body)
        return AsyncOpenAI(api_key='k', base_url=os.environ['LLM_BASE_URL'], max_retries=0,
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    async def test_chat_call_uses_json_schema_saves_raw_and_caches(self):
        api = self.client((200, completion('{"word": "hi"}')))
        self.assertEqual(await ask('t', 'be brief', {'q': 1}, Out, client=api), {'word': 'hi'})
        request = self.requests[0]
        self.assertEqual(request.url.path, '/llm/v1/chat/completions')
        body = json.loads(request.content)
        self.assertEqual(body['model'], 'deepseek/deepseek-flash')
        self.assertEqual(body['response_format']['type'], 'json_schema')
        self.assertEqual(body['response_format']['json_schema']['name'], 'Out')
        self.assertEqual([m['role'] for m in body['messages']], ['system', 'user'])
        self.assertTrue(list(Path(self.tmp.name).glob('t-*.raw.json')))
        self.assertEqual(await ask('t', 'be brief', {'q': 1}, Out), {'word': 'hi'})  # cache hit, no key or client
        self.assertEqual(len(self.requests), 1)

    async def test_json_object_format_embeds_schema_in_prompt(self):
        os.environ['LLM_RESPONSE_FORMAT'] = 'json_object'
        api = self.client((200, completion('{"word": "hi"}')))
        await ask('t', 'be brief', {}, Out, client=api)
        body = json.loads(self.requests[0].content)
        self.assertEqual(body['response_format'], {'type': 'json_object'})
        self.assertIn('"word"', body['messages'][0]['content'])

    async def test_invalid_output_retries_once_then_fails(self):
        api = self.client((200, completion('not json')), (200, completion('{"word": "ok"}')))
        self.assertEqual(await ask('t', 'x', {}, Out, client=api), {'word': 'ok'})
        self.assertIn('rejected', json.loads(self.requests[1].content)['messages'][1]['content'])
        api = self.client((200, completion('{"bad": 1}')), (200, completion('{"bad": 2}')))
        with self.assertRaises(AgentError):
            await ask('u', 'x', {}, Out, client=api)

    async def test_truncated_output_is_rejected(self):
        api = self.client((200, completion('{"word": "h', 'length')), (200, completion('{"word": "hi"}')))
        self.assertEqual(await ask('t', 'x', {}, Out, client=api), {'word': 'hi'})
        self.assertEqual(len(self.requests), 2)

    async def test_http_error_becomes_agent_error(self):
        api = self.client((402, {'error': {'message': 'insufficient_quota'}}))
        with self.assertRaises(AgentError):
            await ask('t', 'x', {}, Out, client=api)
        self.assertEqual(len(self.requests), 1)  # provider failures are not retried

    async def test_missing_key_and_bad_style(self):
        os.environ['LLM_API_KEY'] = ''
        with self.assertRaises(AgentError):
            await ask('t', 'x', {}, Out)
        os.environ['LLM_API_STYLE'] = 'soap'
        with self.assertRaises(AgentError):
            await ask('t', 'x', {}, Out)

    def test_cache_key_depends_on_provider_and_model(self):
        def key(**env):
            with patch.dict(os.environ, env):
                cfg = llm._settings()
            return [cfg[k] for k in ('style', 'base_url', 'model')]
        self.assertNotEqual(key(LLM_TEXT_MODEL='a'), key(LLM_TEXT_MODEL='b'))
        self.assertNotEqual(key(LLM_BASE_URL='https://a'), key(LLM_BASE_URL='https://b'))

    async def test_cache_not_shared_across_models(self):
        await ask('t', 'x', {}, Out, client=self.client((200, completion('{"word": "a"}'))))
        os.environ['LLM_TEXT_MODEL'] = 'deepseek/deepseek-v4-pro'
        out = await ask('t', 'x', {}, Out, client=self.client((200, completion('{"word": "b"}'))))
        self.assertEqual(out, {'word': 'b'})

    def test_defaults_stay_openai_responses(self):
        with patch.dict(os.environ, {'LLM_API_STYLE': '', 'LLM_TEXT_MODEL': '', 'LLM_BASE_URL': '',
                                     'OPENAI_TEXT_MODEL': '', 'LLM_API_KEY': '', 'OPENAI_API_KEY': 'o'}):
            cfg = llm._settings()
        self.assertEqual((cfg['style'], cfg['model'], cfg['base_url'], cfg['api_key']),
                         ('responses', 'gpt-6.2-sol', '', 'o'))


if __name__ == '__main__':
    unittest.main()
