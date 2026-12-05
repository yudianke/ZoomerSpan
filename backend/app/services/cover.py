"""Cover images: pick the page (or embedded picture) that looks like a cover, render a ~480 px thumbnail and its main colour.

Everything lives in the asset directory of the file hash: `cover.webp` + `cover.json`. `cover.json` is
`{"version", "method": "page"|"image"|"none", "page", "color", "width", "height", "score"}`; "none" is cached too so
a document without a cover is analysed once. CPU-bound: callers run `ensure_cover` in a worker thread.
"""
import io
import json
import logging
import re
import threading
import time

import pymupdf
from PIL import Image

from . import assets
from .errors import ServiceError

log = logging.getLogger(__name__)

COVER_VERSION = 1
COVER_WIDTH = 480
MAX_COVER_HEIGHT = 720  # a very tall or wide source never makes a huge thumbnail
CANDIDATE_PAGES = 3
COVER_THRESHOLD = 0.45  # a page scoring below this is not a cover
MIN_IMAGE_AREA = 0.05  # fallback picture: at least 5 % of the page ...
MIN_IMAGE_PX = 120  # ... and 120 px on both sides (the repeated logo in a header never qualifies)
ANALYSIS_WIDTH = 200  # blank check and colour use a small render of the same cover

_COPYRIGHT = re.compile(r"©|copyright|all rights reserved|isbn|published by|printed in|first (?:published|edition)|licen[sc]e", re.I)
_CONTENTS = re.compile(r"^\s*(?:table of )?contents\s*$", re.I | re.M)

_locks_guard = threading.Lock()
_locks: dict[str, threading.Lock] = {}


def _lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _cover_paths(settings, key):
    base = assets.asset_dir(settings, key)
    return base / "cover.webp", base / "cover.json"


def read_meta(settings, key) -> dict | None:
    """Cached cover metadata, or None when the cover was never analysed (or by an older selection version)."""
    try:
        _, meta_path = _cover_paths(settings, key)
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, ServiceError):
        return None
    return meta if meta.get("version") == COVER_VERSION else None


def _page_features(page) -> dict:
    """What a page looks like to a reader: text amount, biggest type, share of the page covered by pictures."""
    area = max(page.rect.width * page.rect.height, 1.0)
    words = len(page.get_text("words"))
    max_font = 0.0
    data = page.get_text("dict")
    for block in data["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if span["text"].strip():
                    max_font = max(max_font, span["size"])
    covered = 0.0
    for info in page.get_image_info():
        rect = pymupdf.Rect(info["bbox"]) & page.rect
        if not rect.is_empty:
            covered += rect.width * rect.height
    for drawing in page.get_drawings():  # a full-bleed vector background counts as artwork
        rect = pymupdf.Rect(drawing["rect"]) & page.rect
        if drawing.get("fill") is not None and not rect.is_empty and rect.width * rect.height > 0.25 * area:
            covered = max(covered, rect.width * rect.height)
    text = page.get_text()
    return {"words": words, "max_font": max_font, "image_cover": min(covered / area, 1.0),
            "copyright": bool(_COPYRIGHT.search(text)) and max_font < 18, "contents": bool(_CONTENTS.search(text))}


def score_page(features: dict) -> float:
    """0..1: big picture, big type and little text make a cover; copyright and contents pages are penalised."""
    words = features["words"]
    image = min(features["image_cover"] / 0.6, 1.0)  # 60 % coverage is as good as a full bleed
    type_size = min(max((features["max_font"] - 14) / 22, 0.0), 1.0)  # 14 pt body-ish -> 36 pt title
    sparse = min(max((250 - words) / 210, 0.0), 1.0)  # <= 40 words full marks, >= 250 none
    score = 0.5 * image + 0.25 * type_size + 0.25 * sparse
    if features["image_cover"] < 0.05 and type_size == 0:  # nothing visual: sparse text alone is not a cover
        score = 0.0
    if features["copyright"] or features["contents"]:
        score *= 0.4
    return round(score, 3)


def _render(page, clip=None, width=COVER_WIDTH, max_pixels=assets.MAX_PAGE_PIXELS):
    rect = clip or page.rect
    if rect.width <= 0 or rect.height <= 0:
        return None
    scale = min(width / rect.width, (MAX_COVER_HEIGHT * width / COVER_WIDTH) / rect.height)
    if rect.width * rect.height * scale * scale > max_pixels:
        return None
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=rect, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _rgb(image):
    raw = image.tobytes()
    return zip(raw[0::3], raw[1::3], raw[2::3])


def _is_blank(image: Image.Image) -> bool:
    """Nearly one flat colour: fewer than 0.5 % of the pixels differ from the dominant one."""
    small = image.resize((64, max(int(64 * image.height / image.width), 1)))
    quant = [(r >> 4, g >> 4, b >> 4) for r, g, b in _rgb(small)]
    top = max(set(quant), key=quant.count)
    return quant.count(top) / len(quant) > 0.995


def dominant_color(image: Image.Image) -> str:
    """The main colour of the picture as #rrggbb: the most populated 4-bit bucket, ignoring paper white and near black
    (saturated colours win); a mostly white or black page keeps its paper colour."""
    small = image.resize((48, max(int(48 * image.height / image.width), 1)))
    buckets: dict[tuple, list] = {}
    for r, g, b in _rgb(small):
        entry = buckets.setdefault((r >> 4, g >> 4, b >> 4), [0, 0, 0, 0])
        entry[0] += 1
        entry[1] += r
        entry[2] += g
        entry[3] += b
    total = sum(e[0] for e in buckets.values())

    def mean(entry):
        return entry[1] / entry[0], entry[2] / entry[0], entry[3] / entry[0]

    def spread(entry):
        m = mean(entry)
        return (max(m) - min(m)) / 255

    colourful = [e for e in buckets.values() if min(mean(e)) < 225 and max(mean(e)) > 40]
    pool = colourful if sum(e[0] for e in colourful) >= 0.15 * total else list(buckets.values())
    best = max(pool, key=lambda e: e[0] * (1 + 2 * spread(e)))
    r, g, b = mean(best)
    return "#{:02x}{:02x}{:02x}".format(round(r), round(g), round(b))


def _largest_picture(page):
    """Rect of the biggest embedded picture on the page that is large enough to stand for a cover, else None."""
    best, best_area = None, 0.0
    page_area = max(page.rect.width * page.rect.height, 1.0)
    for info in page.get_image_info():
        rect = pymupdf.Rect(info["bbox"]) & page.rect
        area = rect.width * rect.height
        if (area >= MIN_IMAGE_AREA * page_area and min(info.get("width", 0), info.get("height", 0)) >= MIN_IMAGE_PX
                and area > best_area):
            best, best_area = rect, area
    return best


def choose_cover(pdf) -> dict | None:
    """{"method", "page", "image": PIL.Image, "score"} for the best cover, or None. Rules:
    1. page 1 if it scores as a cover; 2. else the best-scoring page among the first 3 (page order breaks ties);
    3. else the largest embedded picture on page 1; 4. else None. A blank render never qualifies."""
    pages = min(pdf.page_count, CANDIDATE_PAGES)
    scored = []
    for index in range(pages):
        page = pdf[index]
        try:
            features = _page_features(page)
        except Exception as error:  # noqa: BLE001 - a damaged page must not hide the others
            log.warning("cover page=%s features_failed error=%s", index + 1, type(error).__name__)
            continue
        score = score_page(features)
        scored.append((index, score, features))
        log.info("cover page=%s score=%s words=%s font=%.1f image=%.2f copyright=%s contents=%s", index + 1, score,
                 features["words"], features["max_font"], features["image_cover"], features["copyright"], features["contents"])
    candidates = [s for s in scored if s[1] >= COVER_THRESHOLD]
    candidates.sort(key=lambda s: (s[0] != 0, -(s[1] - 0.02 * s[0])))  # page 1 first, then best score (earlier page wins ties)
    for index, score, _ in candidates:
        image = _render(pdf[index])
        if image is not None and not _is_blank(image):
            return {"method": "page", "page": index + 1, "image": image, "score": score}
    if pdf.page_count:
        page = pdf[0]
        rect = _largest_picture(page)
        if rect is not None:
            image = _render(page, clip=rect)
            if image is not None and not _is_blank(image):
                return {"method": "image", "page": 1, "image": image, "score": 0.0}
    return None


def ensure_cover(settings, key: str) -> dict | None:
    """Metadata of the document's cover (generating and caching it on first use), or None when it has none.

    Concurrent calls for the same file hash share one render."""
    meta = read_meta(settings, key)
    if meta is not None:
        return None if meta["method"] == "none" else meta
    image_path, meta_path = _cover_paths(settings, key)
    with _lock_for(key):
        meta = read_meta(settings, key)
        if meta is not None:
            return None if meta["method"] == "none" else meta
        started = time.monotonic()
        with assets._open(settings, key) as pdf:
            chosen = choose_cover(pdf)
        if chosen is None:
            meta = {"version": COVER_VERSION, "method": "none", "page": None, "color": None, "width": None, "height": None, "score": 0.0}
            assets._write(meta_path, json.dumps(meta).encode())
            log.info("cover key=%s result=none ms=%d", key, (time.monotonic() - started) * 1000)
            return None
        image = chosen["image"]
        out = io.BytesIO()
        image.save(out, "WEBP", quality=82, method=4)
        meta = {"version": COVER_VERSION, "method": chosen["method"], "page": chosen["page"], "color": dominant_color(image),
                "width": image.width, "height": image.height, "score": chosen["score"]}
        assets._write(image_path, out.getvalue())
        assets._write(meta_path, json.dumps(meta).encode())  # meta last: its presence means the image is complete
        log.info("cover key=%s method=%s page=%s color=%s size=%sx%s bytes=%s ms=%d", key, meta["method"], meta["page"],
                 meta["color"], image.width, image.height, len(out.getvalue()), (time.monotonic() - started) * 1000)
        return meta


def cover_path(settings, key):
    return _cover_paths(settings, key)[0]
