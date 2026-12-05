"""Safe local storage and web-sized assets."""
import io
import os
import re
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MEDIA_ROOT = ROOT / 'backend' / 'media'
DEMO_ROOT = ROOT / 'assets' / 'demo'

def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,95}', value):
        raise ValueError('IDs must contain only letters, digits, underscores and hyphens (1-96 characters)')
    return value

def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)

def optimize(data):
    with Image.open(io.BytesIO(data)) as image:
        image = ImageOps.exif_transpose(image).convert('RGB')
        image.thumbnail((1024, 1024))
        out = io.BytesIO()
        image.save(out, 'WEBP', quality=82, method=6)
        return out.getvalue()

def placeholder(panel_id):
    image = Image.new('RGB', (768, 768), '#eef0f7')
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((90, 170, 678, 598), radius=30, outline='#6b7390', width=5)
    draw.text((150, 330), 'Artwork unavailable', fill='#31394f', font_size=32)
    draw.text((150, 380), 'Read the story text below.', fill='#31394f', font_size=24)
    out = io.BytesIO()
    image.save(out, 'WEBP', quality=82)
    return out.getvalue()
