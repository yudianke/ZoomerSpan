"""Safe local storage and web-sized assets."""
import io
import os
import re
import tempfile
from pathlib import Path
from PIL import Image, ImageOps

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
        image.thumbnail((1600, 1600))
        out = io.BytesIO()
        image.save(out, 'WEBP', quality=82, method=6)
        return out.getvalue()
