"""Private on-disk assets keyed by file hash: source PDF, extraction cache, lazily rendered figures and pages."""
import hashlib
import io
import json
import logging
import os
import shutil
import tempfile
from pathlib import Path

import pymupdf
from PIL import Image

from . import ocr
from .errors import ServiceError
from .pdf_extract import EXTRACTOR_VERSION

log = logging.getLogger(__name__)
MAX_PAGE_SCALE = 3.0
MAX_PAGE_PIXELS = 24_000_000  # a hostile MediaBox (up to 14400 pt a side) must not allocate gigabytes


def asset_key(content: bytes, settings) -> str:
    """Cache key: file bytes plus every setting that changes extraction output."""
    digest = hashlib.sha256(content).hexdigest()[:40]
    tag = ocr.config_tag(settings)
    return f"{digest}-v{EXTRACTOR_VERSION}-p{settings.max_pdf_pages}-f{settings.max_figures}" + (f"-{tag}" if tag else "")


def asset_dir(settings, key: str) -> Path:
    path = (settings.assets_dir / key).resolve()
    if not path.is_relative_to(settings.assets_dir) or not key.replace("-", "").replace("v", "").replace("p", "").replace("f", "").isalnum():
        raise ServiceError(404, "Asset not found.")
    return path


def load_extraction(settings, key):
    try:
        return json.loads((asset_dir(settings, key) / "extraction.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, ServiceError):
        return None


def store_extraction(settings, key, content: bytes, extraction: dict):
    """Atomically publish source.pdf + extraction.json. Truncated-by-timeout results are not cached."""
    target = asset_dir(settings, key)
    if target.exists():
        return
    settings.assets_dir.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(dir=settings.assets_dir, prefix=".tmp-"))
    try:
        (staging / "source.pdf").write_bytes(content)
        (staging / "extraction.json").write_text(json.dumps(extraction, ensure_ascii=False), encoding="utf-8")
        os.replace(staging, target)
    except OSError:
        shutil.rmtree(staging, ignore_errors=True)  # a concurrent identical upload already published it


def _encode(pix, kind):
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    out = io.BytesIO()
    if kind == "raster":
        image.save(out, "WEBP", quality=85, method=4)
        return out.getvalue(), "image/webp", "webp"
    image.save(out, "PNG", optimize=True)
    return out.getvalue(), "image/png", "png"


def _write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _open(settings, key):
    source = asset_dir(settings, key) / "source.pdf"
    if not source.is_file():
        raise ServiceError(404, "The original file is no longer available.")
    return pymupdf.open(source)


def figure_image(settings, key: str, figure: dict) -> tuple[Path, str]:
    """Render (once) and return (path, media_type) for a figure."""
    if figure.get("kind") == "caption_only" or not figure.get("zoom"):
        raise ServiceError(404, "This figure has no image.")
    ext, media = ("webp", "image/webp") if figure["kind"] == "raster" else ("png", "image/png")
    path = asset_dir(settings, key) / "figures" / f"{figure['local_id']}.{ext}"
    if path.is_file():
        return path, media
    with _open(settings, key) as pdf:
        page = pdf[figure["page"] - 1]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(figure["zoom"], figure["zoom"]), clip=pymupdf.Rect(*figure["bbox"]), alpha=False)
        data, media, _ = _encode(pix, figure["kind"])
    _write(path, data)
    log.info("asset figure=%s rendered bytes=%s size=%sx%s", figure["id"], len(data), pix.width, pix.height)
    return path, media


def page_image(settings, key: str, page_no: int, scale: float) -> Path:
    scale = min(max(round(scale * 4) / 4, 0.5), MAX_PAGE_SCALE)
    path = asset_dir(settings, key) / "pages" / f"{page_no}@{scale}.png"
    if path.is_file():
        return path
    with _open(settings, key) as pdf:
        if not 1 <= page_no <= pdf.page_count:
            raise ServiceError(404, "Page not found.")
        page = pdf[page_no - 1]
        area = page.rect.width * page.rect.height
        if area <= 0:
            raise ServiceError(422, "This page has no printable area.")
        if area * scale * scale > MAX_PAGE_PIXELS:
            clamped = (MAX_PAGE_PIXELS / area) ** 0.5
            log.warning("asset page=%s scale=%s clamped=%.3f page_pt=%sx%s", page_no, scale, clamped, page.rect.width, page.rect.height)
            if clamped < 0.1:
                raise ServiceError(422, "This page is too large to render.")
            scale = clamped
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        data = pix.tobytes("png")
    _write(path, data)
    log.info("asset page=%s scale=%s bytes=%s", page_no, scale, len(data))
    return path
