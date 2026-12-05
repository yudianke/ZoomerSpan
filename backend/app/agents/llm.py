"""One structured LLM call: cache, save raw response, then parse.

Two API styles, picked by ``LLM_API_STYLE``:

* ``responses`` (default): OpenAI Responses API with strict json_schema.
* ``chat``: OpenAI-compatible ``/chat/completions`` with a json_schema (or json_object)
  response format, for gateways and providers such as DeepSeek that lack ``/responses``.

``LLM_API_KEY``/``LLM_BASE_URL``/``LLM_TEXT_MODEL`` override the ``OPENAI_*`` names, so a
teammate can point text generation at the gateway without touching image generation.
"""
import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
from urllib.parse import urlparse

log = logging.getLogger(__name__)
DEFAULT_RAW_DIR = Path(__file__).resolve().parent / '.raw'
STYLES = ('responses', 'chat')


class AgentError(RuntimeError):
    """No usable live result; callers should fall back to the demo chapter."""


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def _parse(text, schema, check):
    data = schema.model_validate_json(text).model_dump()
    if check:
        check(data)  # may edit data; raises ValueError to reject
    return data


def _env(*names, default=''):
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    return default


def _settings():
    style = _env('LLM_API_STYLE', default='responses').lower()
    if style not in STYLES:
        raise AgentError(f'LLM_API_STYLE must be one of {STYLES}, got {style!r}')
    return {
        'style': style,
        'model': _env('LLM_TEXT_MODEL', 'OPENAI_TEXT_MODEL', default='gpt-6.2-sol'),
        'base_url': _env('LLM_BASE_URL', 'OPENAI_BASE_URL'),
        'api_key': _env('LLM_API_KEY', 'OPENAI_API_KEY'),
        'format': _env('LLM_RESPONSE_FORMAT', default='json_schema').lower(),
    }


def _host(url):
    """Host only: a base URL may carry credentials (user:pass@host) or a key in its query string."""
    return (urlparse(url).hostname or 'invalid-url') if url else 'default base'


def _chat_messages(instructions, body, json_schema, problem, fmt):
    system = instructions
    if fmt == 'json_object':  # json_object does not carry the schema, so spell it out
        system += '\n\nReply with one JSON object that matches this JSON Schema:\n' + json.dumps(json_schema)
    return [{'role': 'system', 'content': system}, {'role': 'user', 'content': body + problem}]


async def _call(client, cfg, instructions, body, schema, json_schema, problem):
    """Return (raw_json, output_text, truncated) for one provider call."""
    if cfg['style'] == 'chat':
        fmt = ({'type': 'json_object'} if cfg['format'] == 'json_object' else
               {'type': 'json_schema', 'json_schema': {'name': schema.__name__, 'schema': json_schema, 'strict': True}})
        response = await client.chat.completions.create(
            model=cfg['model'], response_format=fmt,
            messages=_chat_messages(instructions, body, json_schema, problem, cfg['format']))
        choice = response.choices[0]
        text = choice.message.content or ''
        if not text and getattr(choice.message, 'refusal', None):
            text = choice.message.refusal
        return response.model_dump_json(), text, choice.finish_reason == 'length'
    response = await client.responses.create(
        model=cfg['model'], instructions=instructions, input=body + problem,
        text={'format': {'type': 'json_schema', 'name': schema.__name__,
                         'schema': json_schema, 'strict': True}})
    return response.model_dump_json(), response.output_text, False


async def ask(step, instructions, payload, schema, *, client=None, check=None):
    cfg = _settings()
    timeout = float(os.getenv('AGENT_TIMEOUT_SECONDS', '90'))
    raw_dir = Path(os.getenv('AGENT_RAW_DIR') or DEFAULT_RAW_DIR)
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json_schema = schema.model_json_schema()
    # The cache is per provider+model+style: switching gateways must not reuse another model's answers.
    key = hashlib.sha256(json.dumps([cfg['style'], cfg['base_url'], cfg['model'], cfg['format'],
                                     instructions, body, json_schema]).encode()).hexdigest()[:20]
    cache = raw_dir / f'{step}-{key}.cache.json'
    if cache.exists():
        try:
            data = _parse(cache.read_text(encoding='utf-8'), schema, check)
            log.info('%s: cache hit', step)
            return data
        except ValueError:
            log.warning('%s: ignoring invalid cache', step)

    owned = client is None
    if owned:
        if not cfg['api_key']:
            raise AgentError('LLM_API_KEY (or OPENAI_API_KEY) is not set and no cached result exists')
        from openai import AsyncOpenAI
        kwargs = {'api_key': cfg['api_key'], 'timeout': timeout, 'max_retries': 0}
        if cfg['base_url']:
            kwargs['base_url'] = cfg['base_url']
        client = AsyncOpenAI(**kwargs)
    problem = ''
    try:
        for attempt in (1, 2):
            log.info('%s: calling %s via %s at %s (attempt %d, %d chars)', step, cfg['model'], cfg['style'],
                     cfg['base_url'] or 'default base', attempt, len(body))
            started = asyncio.get_running_loop().time()
            try:
                raw, text, truncated = await asyncio.wait_for(
                    _call(client, cfg, instructions, body, schema, json_schema, problem), timeout)
            except Exception as exc:
                log.warning('%s: provider call failed: %s', step, type(exc).__name__)
                raise AgentError(f'{step}: provider call failed ({type(exc).__name__})') from exc
            # The paid response is kept on disk before any parsing.
            _write(raw_dir / f'{step}-{key}-{attempt}.raw.json', raw)
            log.info('%s: provider answered in %.1fs', step, asyncio.get_running_loop().time() - started)
            try:
                if truncated:
                    raise ValueError('output was truncated (finish_reason=length)')
                data = _parse(text, schema, check)
            except ValueError as exc:  # also covers refusals and truncation
                problem = '\nYour previous answer was rejected: ' + str(exc)[:600]
                log.warning('%s: rejected output on attempt %d', step, attempt)
                continue
            _write(cache, json.dumps(data, ensure_ascii=False))
            return data
    finally:
        if owned:
            await client.close()
    raise AgentError(f'{step}: model output stayed invalid')
