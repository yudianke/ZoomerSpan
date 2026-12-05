"""Per-document cast: fixed characters, art style and genre, stored in cast_* tables.

Pure data and SQL; no FastAPI. Reference-image generation is in cast_refs.py.
"""
import hashlib
import json
import logging
import os
import re
from datetime import datetime, timezone

from sqlalchemy import text

log = logging.getLogger(__name__)

STYLES = {
    'manga': {'label': 'Manga (B&W)', 'label_en': 'Manga (B&W)'},
    'manhwa': {'label': 'Manhwa / Webtoon (color)', 'label_en': 'Manhwa / Webtoon (color)'},
    'comic': {'label': 'Western comic', 'label_en': 'Western comic'},
}
DEFAULT_STYLE = 'manhwa'

# mood is appended to the panel prompt; cast is the default 3-person ensemble for the genre.
GENRES = {
    'adventure': {
        'label': 'Adventure', 'mood': 'Adventure story: open landscapes, motion, discovery.',
        'cast': [
            ('rin', 'Rin', 'Girl, short messy black hair, tan skin, red scarf, brown explorer vest, goggles on forehead.',
             'red, brown, cream', 'Bold, curious, leaps before looking.', "Let's go find out!"),
            ('kai', 'Kai', 'Tall boy, curly brown hair, round glasses, green backpack, rolled-up sleeves.',
             'green, khaki, teal', 'Careful planner who loves facts.', 'Actually, the numbers say...'),
            ('mochi', 'Mochi', 'Small white fox spirit with a blue ribbon and amber eyes.',
             'white, blue, amber', 'Playful, sarcastic sidekick.', 'Told you so!'),
        ]},
    'mystery': {
        'label': 'Mystery', 'mood': 'Mystery story: moody lighting, long shadows, clues in the frame.',
        'cast': [
            ('mei', 'Mei', 'Girl detective, long dark braid, navy trench coat, magnifying glass pendant.',
             'navy, grey, gold', 'Calm, observant, speaks softly.', 'Something does not add up.'),
            ('jo', 'Jo', 'Stocky boy, buzz cut, yellow raincoat, notebook always in hand.',
             'yellow, charcoal, white', 'Nervous but loyal, loves writing down clues.', 'Wait, let me note that.'),
            ('inspector', 'Inspector Vale', 'Middle-aged woman, silver bob, plum coat, sharp eyes.',
             'plum, silver, black', 'Dry wit, tests everyone with questions.', 'Prove it.'),
        ]},
    'school': {
        'label': 'School', 'mood': 'School-life story: classrooms, hallways, warm afternoon light.',
        'cast': [
            ('haru', 'Haru', 'Boy, spiky black hair, blue school blazer with loosened tie, sneakers.',
             'navy, white, red', 'Sleepy but secretly smart.', 'Five more minutes...'),
            ('sora', 'Sora', 'Girl, shoulder-length chestnut hair, yellow hairclip, cardigan, tote bag full of books.',
             'yellow, brown, cream', 'Diligent class rep, a little bossy.', 'Homework first!'),
            ('teacher', 'Ms. Ito', 'Young teacher, tied-back hair, round glasses, mint blouse, chalk in hand.',
             'mint, grey, pink', 'Warm, loves surprise pop quizzes.', 'Who can tell me why?'),
        ]},
    'scifi': {
        'label': 'Sci-fi', 'mood': 'Science-fiction story: neon accents, spaceship or lab interiors, holograms.',
        'cast': [
            ('nova', 'Nova', 'Girl pilot, short silver hair, teal flight suit, glowing wrist computer.',
             'teal, silver, orange', 'Fearless, quick-witted.', 'Engaging!'),
            ('zed', 'Zed', 'Boy engineer, dark skin, tight curls, orange vest, tool belt, one cybernetic arm.',
             'orange, charcoal, cyan', 'Tinkerer who explains everything twice.', 'Give me a wrench.'),
            ('ally', 'ALLY', 'Floating round robot, white shell, blue display face, tiny antenna.',
             'white, blue, grey', 'Literal-minded and endlessly polite.', 'Calculating...'),
        ]},
    'fantasy': {
        'label': 'Fantasy', 'mood': 'Fantasy story: lanterns, ancient bridges, soft magical glow.',
        'cast': [
            ('nova', 'Nova', 'Short dark hair, green jacket, silver compass.',
             'green, silver, dark brown', 'Brave and practical.', 'Follow the compass!'),
            ('pip', 'Pip', 'Curly orange hair, blue cloak, round glasses.',
             'orange, blue, cream', 'Bookish and cheerful.', 'I read about this!'),
            ('ember', 'Ember', 'Small red dragon the size of a cat, golden eyes, tiny satchel.',
             'red, gold, brown', 'Dramatic, easily excited.', 'Fire is the answer!'),
        ]},
}
DEFAULT_GENRE = 'adventure'

FIELD_LIMITS = {'name': 40, 'appearance': 400, 'palette': 200, 'personality': 300, 'catchphrase': 120}
MIN_CHARACTERS, MAX_CHARACTERS = 2, 4
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,95}')


def image_model():
    return os.getenv('OPENAI_IMAGE_MODEL', 'gpt-image-2')


def slugify(name):
    slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:40]
    return slug or 'c'


def default_characters(genre):
    return [dict(id=i, name=n, appearance=a, palette=p, personality=t, catchphrase=c)
            for i, n, a, p, t, c in GENRES[genre]['cast']]


def spec_hash(style, character):
    """Everything that changes how a character looks; personality and catchphrase do not."""
    payload = [image_model(), style, character['name'], character['appearance'], character['palette']]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()


def clean_characters(raw):
    """Validate and normalize a user-supplied character list. Raises ValueError."""
    if not isinstance(raw, list) or not MIN_CHARACTERS <= len(raw) <= MAX_CHARACTERS:
        raise ValueError(f'A cast needs {MIN_CHARACTERS}-{MAX_CHARACTERS} characters')
    out, seen = [], set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('Each character must be an object')
        row = {}
        for key, limit in FIELD_LIMITS.items():
            value = item.get(key, '')
            if not isinstance(value, str):
                raise ValueError(f'{key} must be text')
            value = ' '.join(value.split())
            if len(value) > limit:
                raise ValueError(f'{key} is limited to {limit} characters')
            if key != 'catchphrase' and not value:
                raise ValueError(f'{key} is required')
            row[key] = value
        cid = item.get('id') or slugify(row['name'])
        if not isinstance(cid, str) or not SLUG.fullmatch(cid):
            raise ValueError('Character id must be letters, digits, underscore or hyphen')
        base, n = cid, 2
        while cid in seen:
            cid, n = f'{base}-{n}', n + 1
        seen.add(cid)
        out.append({'id': cid, **row})
    names = [c['name'].lower() for c in out]
    if len(set(names)) != len(names):
        raise ValueError('Character names must be unique')
    return out


class CastStore:
    """SQL access over the app's SQLAlchemy engine. All methods are synchronous."""

    def __init__(self, engine):
        self.engine = engine
        self._ready = False

    def ensure_tables(self):
        if self._ready:
            return
        with self.engine.begin() as c:
            c.execute(text(
                'CREATE TABLE IF NOT EXISTS cast_documents ('
                'document_id TEXT PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE, '
                'style TEXT NOT NULL, genre TEXT NOT NULL, updated_at TEXT NOT NULL)'))
            c.execute(text(
                'CREATE TABLE IF NOT EXISTS cast_characters ('
                'document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE, '
                'id TEXT NOT NULL, position INTEGER NOT NULL, name TEXT NOT NULL, appearance TEXT NOT NULL, '
                "palette TEXT NOT NULL, personality TEXT NOT NULL, catchphrase TEXT NOT NULL DEFAULT '', "
                'ref_file TEXT, ref_spec TEXT, ref_mode TEXT, '
                'PRIMARY KEY (document_id, id))'))
        self._ready = True

    def load(self, document_id):
        """Return the stored cast dict or None."""
        self.ensure_tables()
        with self.engine.connect() as c:
            head = c.execute(text('SELECT style, genre FROM cast_documents WHERE document_id=:d'),
                             {'d': document_id}).mappings().first()
            if head is None:
                return None
            rows = c.execute(text('SELECT * FROM cast_characters WHERE document_id=:d ORDER BY position'),
                             {'d': document_id}).mappings().all()
        return {'document_id': document_id, 'style': head['style'], 'genre': head['genre'],
                'characters': [dict(r) for r in rows]}

    def save(self, document_id, style, genre, characters):
        """Replace the cast. Reference fields survive for characters whose id is unchanged."""
        self.ensure_tables()
        now = datetime.now(timezone.utc).isoformat()
        with self.engine.begin() as c:
            old = {r['id']: r for r in c.execute(
                text('SELECT id, ref_file, ref_spec, ref_mode FROM cast_characters WHERE document_id=:d'),
                {'d': document_id}).mappings()}
            c.execute(text('DELETE FROM cast_characters WHERE document_id=:d'), {'d': document_id})
            c.execute(text('DELETE FROM cast_documents WHERE document_id=:d'), {'d': document_id})
            c.execute(text('INSERT INTO cast_documents (document_id, style, genre, updated_at) '
                           'VALUES (:d, :s, :g, :t)'), {'d': document_id, 's': style, 'g': genre, 't': now})
            for pos, ch in enumerate(characters):
                prev = old.get(ch['id'])
                c.execute(text(
                    'INSERT INTO cast_characters (document_id, id, position, name, appearance, palette, '
                    'personality, catchphrase, ref_file, ref_spec, ref_mode) VALUES '
                    '(:d, :id, :pos, :name, :appearance, :palette, :personality, :catchphrase, :f, :sp, :m)'),
                    {'d': document_id, 'pos': pos, **{k: ch[k] for k in ('id', 'name', 'appearance', 'palette',
                                                                         'personality', 'catchphrase')},
                     'f': ch.get('ref_file', prev['ref_file'] if prev else None),
                     'sp': ch.get('ref_spec', prev['ref_spec'] if prev else None),
                     'm': ch.get('ref_mode', prev['ref_mode'] if prev else None)})
        removed = [r['ref_file'] for cid, r in old.items() if cid not in {c['id'] for c in characters} and r['ref_file']]
        log.info('cast save document=%s style=%s genre=%s characters=%s removed_refs=%s',
                 document_id, style, genre, [c['id'] for c in characters], len(removed))
        return removed

    def set_ref(self, document_id, character_id, ref_file, ref_spec, ref_mode):
        self.ensure_tables()
        with self.engine.begin() as c:
            c.execute(text('UPDATE cast_characters SET ref_file=:f, ref_spec=:s, ref_mode=:m '
                           'WHERE document_id=:d AND id=:i'),
                      {'f': ref_file, 's': ref_spec, 'm': ref_mode, 'd': document_id, 'i': character_id})

    def get_or_create(self, document_id):
        cast = self.load(document_id)
        if cast is None:
            self.save(document_id, DEFAULT_STYLE, DEFAULT_GENRE, default_characters(DEFAULT_GENRE))
            log.info('cast default created document=%s', document_id)
            cast = self.load(document_id)
        return cast


def ref_is_fresh(cast, character):
    return bool(character.get('ref_file')) and character.get('ref_spec') == spec_hash(cast['style'], character)
