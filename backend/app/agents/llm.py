"""One structured Responses API call: cache, save raw response, then parse."""
import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)
DEFAULT_RAW_DIR = Path(__file__).resolve().parent / '.raw'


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


async def ask(step, instructions, payload, schema, *, client=None, check=None):
    model = os.getenv('OPENAI_TEXT_MODEL', 'gpt-6.2-sol')
    timeout = float(os.getenv('AGENT_TIMEOUT_SECONDS', '90'))
    raw_dir = Path(os.getenv('AGENT_RAW_DIR') or DEFAULT_RAW_DIR)
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json_schema = schema.model_json_schema()
    key = hashlib.sha256(json.dumps([model, instructions, body, json_schema]).encode()).hexdigest()[:20]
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
        if not os.getenv('OPENAI_API_KEY'):
            raise AgentError('OPENAI_API_KEY is not set and no cached result exists')
        from openai import AsyncOpenAI
        client = AsyncOpenAI(timeout=timeout, max_retries=0)
    problem = ''
    try:
        for attempt in (1, 2):
            log.info('%s: calling %s (attempt %d, %d chars)', step, model, attempt, len(body))
            try:
                response = await asyncio.wait_for(client.responses.create(
                    model=model, instructions=instructions, input=body + problem,
                    text={'format': {'type': 'json_schema', 'name': schema.__name__,
                                     'schema': json_schema, 'strict': True}}), timeout)
            except Exception as exc:
                log.warning('%s: provider call failed: %s', step, type(exc).__name__)
                raise AgentError(f'{step}: provider call failed ({type(exc).__name__})') from exc
            # The paid response is kept on disk before any parsing.
            _write(raw_dir / f'{step}-{key}-{attempt}.raw.json', response.model_dump_json())
            try:
                data = _parse(response.output_text, schema, check)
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
