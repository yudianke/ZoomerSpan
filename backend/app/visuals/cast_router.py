"""GET/PUT /api/documents/{id}/cast and POST .../cast/regenerate, plus the pipeline-facing CastService."""
import logging
import os
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from ..services.errors import ServiceError
from .cast import GENRES, STYLES, CastStore, clean_characters, ref_is_fresh
from .cast_refs import ensure_refs, live_available, ref_path, ref_url

log = logging.getLogger(__name__)
router = APIRouter(prefix='/api/documents/{document_id}/cast', tags=['cast'])


def cast_enabled():
    """The pipeline uses the cast unless CAST_ENABLED=false; the endpoints are always available."""
    return os.getenv('CAST_ENABLED', 'true').lower() in ('1', 'true', 'yes')


class CharacterBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str | None = None
    name: str
    appearance: str
    palette: str
    personality: str
    catchphrase: str = ''


class CastBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    style: str | None = None
    genre: str | None = None
    characters: list[CharacterBody] | None = None


class RegenerateBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    character_id: Annotated[str | None, Field(max_length=96)] = None


class CastService:
    def __init__(self, database, settings, image_client=None):
        self.database, self.settings, self.client = database, settings, image_client
        self.store = CastStore(database.engine)

    def _check_document(self, document_id):
        self.database.document(document_id)  # raises ServiceError(404)

    def view(self, cast):
        did = cast['document_id']
        chars = [{**{k: c[k] for k in ('id', 'name', 'appearance', 'palette', 'personality', 'catchphrase')},
                  'ref_url': ref_url(did, c), 'ref_mode': c.get('ref_mode'),
                  'ref_stale': bool(c.get('ref_file')) and not ref_is_fresh(cast, c)} for c in cast['characters']]
        return {'document_id': did, 'style': cast['style'], 'genre': cast['genre'], 'characters': chars,
                'live_refs': live_available(self.settings, self.client), 'enabled': cast_enabled(),
                'styles': [{'id': k, **v} for k, v in STYLES.items()],
                'genres': [{'id': k, 'label': v['label']} for k, v in GENRES.items()]}

    def get(self, document_id):
        self._check_document(document_id)
        return self.view(self.store.get_or_create(document_id))

    def put(self, document_id, body):
        self._check_document(document_id)
        cast = self.store.get_or_create(document_id)
        style = body.style or cast['style']
        genre = body.genre or cast['genre']
        if style not in STYLES:
            raise ServiceError(422, 'Unknown art style.')
        if genre not in GENRES:
            raise ServiceError(422, 'Unknown genre.')
        try:
            chars = (clean_characters([c.model_dump() for c in body.characters])
                     if body.characters is not None else [dict(c) for c in cast['characters']])
        except ValueError as exc:
            raise ServiceError(422, str(exc)) from None
        removed = self.store.save(document_id, style, genre, chars)
        for name in removed:
            (ref_path(self.settings.media_dir, document_id, {'ref_file': name})).unlink(missing_ok=True)
        return self.view(self.store.load(document_id))

    async def regenerate(self, document_id, character_id):
        await run_in_threadpool(self._check_document, document_id)
        cast = await run_in_threadpool(self.store.get_or_create, document_id)
        if character_id is not None and character_id not in {c['id'] for c in cast['characters']}:
            raise ServiceError(404, 'Character not found.')
        await ensure_refs(self.settings, cast, self.store, client=self.client,
                          only=None if character_id is None else {character_id}, force=character_id is not None)
        return self.view(await run_in_threadpool(self.store.load, document_id))

    async def prepare(self, document_id):
        """Pipeline hook: ensure every reference exists; return story/render views, or None if the
        document has no cast yet (a cast is created when its cast is first opened or edited)."""
        self.store.ensure_tables()
        cast = await run_in_threadpool(self.store.load, document_id)
        if cast is None:
            return None
        await ensure_refs(self.settings, cast, self.store, client=self.client)
        chars = cast['characters']
        story = {'style': cast['style'], 'genre': cast['genre'], 'characters': [
            {'id': c['id'], 'name': c['name'], 'description': f"{c['appearance']} Colors: {c['palette']}.",
             'personality': c['personality'], 'catchphrase': c['catchphrase']} for c in chars]}
        render = {'style': cast['style'], 'genre': cast['genre'], 'characters': [
            {**{k: c[k] for k in ('id', 'name', 'appearance', 'palette', 'personality')},
             'ref_path': str(ref_path(self.settings.media_dir, document_id, c))} for c in chars]}
        log.info('cast prepared document=%s style=%s genre=%s characters=%d', document_id, cast['style'],
                 cast['genre'], len(chars))
        return {'story': story, 'render': render, 'style': cast['style'], 'genre': cast['genre'],
                'characters': [{k: c[k] for k in ('id', 'name', 'description')} for c in story['characters']]}


def service(request: Request) -> CastService:
    return request.app.state.cast


@router.get('')
async def get_cast(document_id: str, request: Request):
    return await run_in_threadpool(service(request).get, document_id)


@router.put('')
async def put_cast(document_id: str, body: CastBody, request: Request):
    return await run_in_threadpool(service(request).put, document_id, body)


@router.post('/regenerate')
async def regenerate_cast(document_id: str, request: Request, body: RegenerateBody | None = None):
    return await service(request).regenerate(document_id, body.character_id if body else None)


def install(app, database, settings, pipeline=None, image_client=None):
    """Single entry point for main.py: register the router and hand the service to the pipeline."""
    cast = CastService(database, settings, image_client)
    app.state.cast = cast
    if pipeline is not None:
        pipeline.cast_service = cast
    app.include_router(router)
    return cast
