"""Layout-aware PDF extraction with PyMuPDF: ordered text blocks, figure regions, captions and references.

CPU-bound; callers run it in a worker thread. No pixels are rendered here (see assets.py): figures are
detected as page regions so that a several-hundred-page textbook is extracted in seconds and images are
rendered lazily on first request.
"""
import logging
import math
import re
import time
import unicodedata
from collections import Counter, defaultdict

import pymupdf

from . import ocr

log = logging.getLogger(__name__)
EXTRACTOR_VERSION = 2

KINDS = {"figure": "figure", "fig": "figure", "图": "figure", "圖": "figure", "table": "table", "tab": "table",
         "表": "table", "chart": "chart", "diagram": "diagram", "exhibit": "exhibit"}
KIND_NAMES = {"figure": "Figure", "table": "Table", "chart": "Chart", "diagram": "Diagram", "exhibit": "Exhibit"}
NUM = r"\d+(?:[.\-–]\d+)*(?:[a-z](?![a-z]))?"
LABEL_RE = re.compile(
    rf"(?:(?<![A-Za-z])(?P<en>Figures?|Figs?\.?|Tables?|Tabs?\.?|Charts?|Diagrams?|Exhibits?)|(?<![一-鿿])(?P<zh>[图圖表]))"
    rf"\s*(?P<num>{NUM})", re.IGNORECASE)
MORE_RE = re.compile(rf"\s*(?:,\s*and|,|and|&|、|和|与|及)\s*(?P<num>{NUM})", re.IGNORECASE)
PAGE_NUMBER_RE = re.compile(r"^(?:page\s*)?[-–—\s]*\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?[-–—\s]*$|^[ivxlcdm]{1,6}$",
                            re.IGNORECASE)


def norm_number(value):
    return value.replace("–", "-").lower().rstrip(".")


def parse_label(match):
    word = (match.group("en") or match.group("zh")).lower().rstrip(".")
    singular = word[:-1] if word.endswith("s") and word not in ("figs",) else word
    kind = KINDS.get(singular) or KINDS.get(word.rstrip("s")) or KINDS.get(word)
    return kind, norm_number(match.group("num"))


def label_text(kind, number):
    return f"{KIND_NAMES[kind]} {number}"


def caption_label(text):
    """Return (kind, number, rest) when `text` begins like a caption, else None."""
    text = text.strip()
    match = LABEL_RE.match(text)
    if not match:
        return None
    rest = text[match.end():]
    first = rest[:1]
    if rest == "" or first in ".:：|-–—":
        pass
    elif first.isspace() and (rest.lstrip()[:1].isupper() or "一" <= rest.lstrip()[:1] <= "鿿"):
        pass
    else:
        return None
    kind, number = parse_label(match)
    return kind, number, rest.lstrip(" .:：|-–—").strip()


class Box:
    __slots__ = ("x0", "y0", "x1", "y1")

    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1

    @property
    def w(self):
        return self.x1 - self.x0

    @property
    def h(self):
        return self.y1 - self.y0

    @property
    def area(self):
        return max(self.w, 0) * max(self.h, 0)

    def inter(self, o):
        return Box(max(self.x0, o.x0), max(self.y0, o.y0), min(self.x1, o.x1), min(self.y1, o.y1)).area

    def union(self, o):
        return Box(min(self.x0, o.x0), min(self.y0, o.y0), max(self.x1, o.x1), max(self.y1, o.y1))

    def pad(self, p):
        return Box(self.x0 - p, self.y0 - p, self.x1 + p, self.y1 + p)

    def clip(self, W, H):
        return Box(max(self.x0, 0), max(self.y0, 0), min(self.x1, W), min(self.y1, H))

    def list(self):
        return [round(self.x0, 1), round(self.y0, 1), round(self.x1, 1), round(self.y1, 1)]


LIGATURES = {c: unicodedata.normalize("NFKC", c) for c in "\ufb00\ufb01\ufb02\ufb03\ufb04\ufb05\ufb06"}
LIGATURE_TABLE = str.maketrans(LIGATURES)
BAD_CHARS = re.compile("[\ufffd\ue000-\uf8ff\x00-\x08\x0b\x0c\x0e-\x1f]")


def text_quality(text):
    """0..1 estimate that `text` is real readable text (broken font encodings give private-use or consonant soup).

    Pages with no text return 0.0 so callers can send them to OCR."""
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return 0.0
    bad = len(BAD_CHARS.findall(text)) + len(re.findall(r"\(cid:\d+\)", text)) * 6
    sane = max(0.0, 1 - bad / len(chars))
    letters = re.findall(r"[A-Za-z]+", text)
    latin = sum(map(len, letters)) / len(chars)
    if latin > 0.5 and letters:
        vowelled = sum(1 for w in letters if len(w) <= 25 and re.search(r"[aeiouyAEIOUY]", w)) / len(letters)
        sane *= 0.4 + 0.6 * vowelled
    return round(min(sane, 1.0), 3)


def join_lines(lines):
    out = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if out.endswith("-") and len(out) > 1 and out[-2].isalpha() and line[:1].islower():
            out = out[:-1] + line
        else:
            out = f"{out} {line}" if out else line
    return out


def raw_blocks(page):
    data = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_IMAGES)
    result = []
    for block in data["blocks"]:
        if block.get("type") != 0:
            continue
        lines, chars, size_sum, bold_chars = [], 0, 0.0, 0
        for line in block["lines"]:
            text = "".join(span["text"] for span in line["spans"]).replace("­", "")
            if not text.strip():
                continue
            lines.append(text)
            for span in line["spans"]:
                n = len(span["text"].strip())
                chars += n
                size_sum += span["size"] * n
                if span["flags"] & 16 or "bold" in span["font"].lower():
                    bold_chars += n
        text = join_lines(lines)
        if not text or not chars:
            continue
        result.append({"box": Box(*block["bbox"]), "text": text, "size": size_sum / chars, "bold": bold_chars / chars,
                       "lines": len(lines), "chars": chars})
    return result


def ocr_raw_blocks(items):
    """OCR output ({text, bbox, lines?, role?}) in the shape raw_blocks() returns; font size is estimated from the box."""
    result = []
    for item in items:
        box, text = Box(*item["bbox"]), item["text"]
        chars = len(text.replace(" ", ""))
        if not chars or box.area <= 0:
            continue
        if item.get("lines"):
            size = (box.h / item["lines"]) / 1.25
            lines = item["lines"]
        else:
            size = math.sqrt(box.area / (0.6 * chars))
            lines = max(1, round(box.h / (size * 1.25)))
        size = min(max(size, 5.0), 40.0)
        result.append({"box": box, "text": text, "size": size, "bold": 0.0, "lines": lines, "chars": chars,
                       "role": item.get("role"), "ocr": True})
    return result


def reading_order(blocks):
    """Full-width blocks separate bands; inside a band the left column is read before the right one."""
    if len(blocks) < 2:
        return blocks
    x_min, x_max = min(b["box"].x0 for b in blocks), max(b["box"].x1 for b in blocks)
    width = x_max - x_min
    narrow = [b for b in blocks if b["box"].w <= 0.62 * width]
    wide = sorted((b for b in blocks if b["box"].w > 0.62 * width), key=lambda b: b["box"].y0)
    mid = None
    spans = sorted((b["box"].x0, b["box"].x1) for b in narrow)
    merged = []
    for x0, x1 in spans:
        if merged and x0 <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], x1)
        else:
            merged.append([x0, x1])
    for (_, a), (b, _) in zip(merged, merged[1:]):
        if b - a >= 6 and x_min + 0.3 * width <= (a + b) / 2 <= x_min + 0.7 * width:
            mid = (a + b) / 2
            break
    if mid is None or sum(b["box"].x1 <= mid for b in narrow) < 2 or sum(b["box"].x0 >= mid for b in narrow) < 2:
        return sorted(blocks, key=lambda b: (round(b["box"].y0 / 4), b["box"].x0))

    def key(block):
        box = block["box"]
        if block in wide:
            return (wide.index(block) + 1, 0, 0, box.y0)
        above = sum(w["box"].y0 < (box.y0 + box.y1) / 2 for w in wide)
        return (above, 1, 0 if box.x1 <= mid else 1, box.y0)

    return sorted(blocks, key=key)


def find_references(text, skip_leading_label=False):
    """Yield (matched_text, kind, number) for every figure/table mention in `text`."""
    out, pos = [], 0
    while True:
        match = LABEL_RE.search(text, pos)
        if not match:
            return out
        pos = match.end()
        if skip_leading_label and match.start() == 0:
            continue
        kind, number = parse_label(match)
        plural = (match.group("en") or "").lower().rstrip(".") in ("figures", "figs", "tables", "tabs", "charts", "diagrams", "exhibits")
        out.append((match.group(0), kind, number))
        while plural:
            more = MORE_RE.match(text, pos)
            if not more:
                break
            pos = more.end()
            out.append((more.group(0).lstrip(" ,&").strip() or more.group("num"), kind, norm_number(more.group("num"))))


def _sentence(text, start, end):
    left = max(text.rfind(". ", 0, start), text.rfind("\n", 0, start)) + 1
    right = text.find(". ", end)
    right = len(text) if right < 0 else right + 1
    return text[left:right].strip()[:240]


def extract_pdf(pdf, settings, file_hash=None):
    """Extract an opened pymupdf document. Returns pages, figures, references resolved, toc, warnings."""
    started = time.monotonic()
    total = pdf.page_count
    limit = min(total, settings.max_pdf_pages)
    warnings, timed_out = [], False
    truncated = total > limit
    if truncated:
        warnings.append(f"Only the first {limit} of {total} pages were processed (MAX_PDF_PAGES).")
    log.info("extract start pages=%s processing=%s", total, limit)

    # OCR for scanned and garbled-font pages (their time does not count against the extraction timeout).
    ocr_results, ocr_info = {}, {"provider": None, "pages": [], "failed": [], "skipped": [], "scans": 0, "garbled": 0}
    candidates, stats = ocr.plan(pdf, limit, settings)
    ocr_info.update(stats)
    if candidates:
        name, reason = ocr.provider_status(settings)
        picked = candidates[:settings.ocr_page_limit] if name else []
        ocr_info["skipped"] = [n for n, _ in candidates[len(picked):]]
        if name:
            ocr_started = time.monotonic()
            ocr_results, report = ocr.ocr_pages(pdf, [n for n, _ in picked], settings, file_hash)
            ocr_info.update(provider=name, pages=report["pages"], failed=report["failed"])
            started += time.monotonic() - ocr_started
            if ocr_info["skipped"]:
                warnings.append(f"OCR processed only {len(picked)} of {len(candidates)} page(s) that need it; the rest keep their original text "
                                f"(raise OCR_MAX_PAGES, now {settings.ocr_page_limit}).")
            if report["failed"]:
                warnings.append(f"OCR failed on page(s) {report['failed'][:8]}; their original text was kept.")
            if ocr_results:
                warnings.append(f"OCR applied to {len(ocr_results)} page(s) ({stats['scans']} scanned, {stats['garbled']} garbled text) via {name}.")
        else:
            if stats["scans"]:
                warnings.append(f"{stats['scans']} page(s) have no text layer (scanned or image-only); enable OCR_PROVIDER=tesseract|llm to read them ({reason}).")
            if stats["garbled"]:  # these keep their original text layer
                warnings.append(f"{stats['garbled']} page(s) have garbled text (broken font encoding); the original text is kept. "
                                f"Enable OCR_PROVIDER=tesseract|llm to fix it ({reason}).")
            log.warning("extract %s pages need ocr but it is unavailable: %s", len(candidates), reason)

    # Pass 1: raw blocks, drawings and image placements for each page.
    raw, sizes, xref_pages = [], Counter(), defaultdict(set)
    for index in range(limit):
        if index and time.monotonic() - started > settings.extract_timeout_seconds:
            limit, truncated, timed_out = index, True, True
            warnings.append(f"Extraction time limit reached; only the first {index} of {total} pages were processed.")
            log.warning("extract timeout after_pages=%s", index)
            break
        page = pdf[index]
        W, H = page.rect.width, page.rect.height
        blocks = ocr_raw_blocks(ocr_results[index + 1]) if index + 1 in ocr_results else raw_blocks(page)
        for block in blocks:
            sizes[round(block["size"] * 2) / 2] += block["chars"]
        images = []
        try:
            # xrefs=True would decode and md5 every image (5 s of 6.6 s on a 232-page book): identify repeats by geometry.
            for info in page.get_image_info():
                box = Box(*info["bbox"]).clip(W, H)
                sig = (info["width"], info["height"], round(box.w / 3), round(box.h / 3))
                images.append({"xref": sig, "box": box, "px": (info["width"], info["height"])})
                xref_pages[sig].add(index)
        except Exception as exc:
            log.warning("extract page=%s image_info_error=%s", index + 1, type(exc).__name__)
        clusters = []
        try:
            drawings = page.get_drawings()
            if len(drawings) <= 6000:
                for rect in page.cluster_drawings(drawings=drawings):
                    box = Box(*rect).clip(W, H)
                    inside = sum(1 for d in drawings if d["rect"].x0 >= box.x0 - 1 and d["rect"].y0 >= box.y0 - 1
                                 and d["rect"].x1 <= box.x1 + 1 and d["rect"].y1 <= box.y1 + 1)
                    clusters.append({"box": box, "items": inside})
            else:
                log.warning("extract page=%s too_many_drawings=%s skipped", index + 1, len(drawings))
        except Exception as exc:
            log.warning("extract page=%s drawings_error=%s", index + 1, type(exc).__name__)
        raw.append({"page": index + 1, "W": W, "H": H, "blocks": blocks, "images": images, "clusters": clusters,
                    "ocr": index + 1 in ocr_results})
    body = sizes.most_common(1)[0][0] if sizes else 10.0
    repeat_min = min(max(2, math.ceil(0.3 * max(limit, 1))), 4)

    # Running headers/footers: identical text (digits masked) inside the top/bottom band on several pages.
    def band(page, block):
        box = block["box"]
        return "top" if box.y1 <= 0.065 * page["H"] else "bottom" if box.y0 >= 0.935 * page["H"] else None

    seen = Counter()
    for page in raw:
        keys = {(band(page, b), re.sub(r"\d+", "#", b["text"].lower())) for b in page["blocks"] if band(page, b)}
        seen.update(keys)
    dropped_margin = 0
    for page in raw:
        kept = []
        for block in page["blocks"]:
            where = band(page, block)
            if where and (PAGE_NUMBER_RE.match(block["text"].strip())
                          or seen[(where, re.sub(r"\d+", "#", block["text"].lower()))] >= repeat_min):
                dropped_margin += 1
                continue
            kept.append(block)
        page["blocks"] = reading_order(kept)

    # Figures per page.
    figures, skipped = [], Counter()
    for page in raw:
        W, H = page["W"], page["H"]
        cands = []
        for image in page["images"]:
            box = image["box"]
            repeated = len(xref_pages.get(image["xref"], ())) >= repeat_min and image["xref"]
            in_margin = box.y1 <= 0.12 * H or box.y0 >= 0.88 * H
            if min(box.w, box.h) < 30 or box.area < 2500 or min(image["px"]) < 40:
                skipped["small"] += 1
            elif repeated and (in_margin or box.area < 0.06 * W * H):
                skipped["repeated_logo"] += 1
            elif box.area > (0.5 if page["ocr"] else 0.85) * W * H:  # the scan itself is not a figure
                skipped["full_page"] += 1
            else:
                cands.append({"box": box, "kind": "raster", "px": image["px"], "xref": image["xref"]})
        for cluster in page["clusters"]:
            box = cluster["box"]
            text_chars = sum(b["chars"] for b in page["blocks"]
                             if b["size"] >= 0.95 * body and b["box"].inter(box) >= 0.8 * max(b["box"].area, 1e-6))
            if box.w < 50 or box.h < 40 or cluster["items"] < 6 or box.area > 0.85 * W * H:
                skipped["tiny_vector"] += 1
            elif box.y1 <= 0.1 * H or box.y0 >= 0.9 * H:
                skipped["margin_vector"] += 1
            elif text_chars > 400:
                skipped["text_box"] += 1
            else:
                cands.append({"box": box.pad(4).clip(W, H), "kind": "vector", "px": None, "xref": 0})
        merged = True
        while merged:
            merged = False
            for i, a in enumerate(cands):
                for b in cands[i + 1:]:
                    if a["box"].inter(b["box"]) > 0.2 * min(a["box"].area, b["box"].area):
                        a["box"] = a["box"].union(b["box"])
                        a["kind"] = "raster" if "raster" in (a["kind"], b["kind"]) else "vector"
                        a["px"] = a["px"] or b["px"]
                        cands.remove(b)
                        merged = True
                        break
                if merged:
                    break
        for cand in cands:  # pull in axis labels and legends that sit just outside the drawing
            for block in page["blocks"]:
                if (block["lines"] <= 2 and block["chars"] < 40 and block["size"] <= body
                        and block["box"].inter(cand["box"].pad(20)) >= 0.9 * block["box"].area
                        and not caption_label(block["text"])):
                    cand["box"] = cand["box"].union(block["box"])
            cand["box"] = cand["box"].clip(W, H)
        page["cands"] = sorted(cands, key=lambda c: (round(c["box"].y0), c["box"].x0))

    # Classify blocks (needs figure boxes for caption detection), then match captions.
    heading_sizes = set()
    for page in raw:
        fig_boxes = [c["box"] for c in page["cands"]]
        for block in page["blocks"]:
            box, text = block["box"], block["text"]
            if block.get("role") == "heading":  # OCR engines flag headings; their font size is only an estimate
                block["size"], block["bold"] = max(block["size"], 1.25 * body), 1.0
            near = any(box.x1 >= f.x0 - 20 and box.x0 <= f.x1 + 20 and (-6 <= box.y0 - f.y1 <= 90 or -6 <= f.y0 - box.y1 <= 90)
                       for f in fig_boxes)
            cap = caption_label(text)
            styled = block["size"] < 0.97 * body or block["bold"] >= 0.3
            if cap and (near or styled or (cap[2] == "" )):
                block["type"], block["label"] = "caption", cap[:2]
            elif (block["lines"] <= 3 and block["chars"] <= 160 and not PAGE_NUMBER_RE.match(text)
                  and (block["size"] >= body * 1.12 or (block["bold"] >= 0.8 and block["size"] >= body * 0.98
                                                         and block["chars"] <= 100 and not text.rstrip().endswith((".", ",", ";"))))):
                block["type"] = "heading"
                heading_sizes.add(round(block["size"] * 2) / 2 if block["size"] >= body * 1.12 else None)
            else:
                block["type"] = "paragraph"
        # A label alone ("Figure 3.2") followed by its text in the next block.
        for i, block in enumerate(page["blocks"][:-1]):
            if block["type"] == "caption" and not caption_label(block["text"])[2]:
                nxt = page["blocks"][i + 1]
                if nxt["type"] == "paragraph" and nxt["box"].y0 - block["box"].y1 < 20:
                    block["text"] += " " + nxt["text"]
                    block["box"] = block["box"].union(nxt["box"])
                    nxt["type"] = "merged"
        page["blocks"] = [b for b in page["blocks"] if b["type"] != "merged"]
    ranked = sorted((s for s in heading_sizes if s), reverse=True)

    def level(block):
        size = round(block["size"] * 2) / 2
        return min(ranked.index(size) + 1, 4) if size in ranked else min(len(ranked) + 1, 4)

    figure_count = 0
    for page in raw:
        W, H = page["W"], page["H"]
        captions = [(i, b) for i, b in enumerate(page["blocks"]) if b["type"] == "caption"]
        pairs = []
        for fi, cand in enumerate(page["cands"]):
            for ci, block in captions:
                fbox, cbox = cand["box"], block["box"]
                overlap = min(fbox.x1, cbox.x1) - max(fbox.x0, cbox.x0)
                if overlap < 0.1 * min(fbox.w, cbox.w):
                    continue
                below, above = cbox.y0 - fbox.y1, fbox.y0 - cbox.y1
                prefer_above = block["label"][0] == "table"
                if -8 <= below <= 90:
                    pairs.append((max(below, 0) + (25 if prefer_above else 0), fi, ci))
                elif -8 <= above <= 90:
                    pairs.append((max(above, 0) + (0 if prefer_above else 25), fi, ci))
        used_f, used_c, match = set(), set(), {}
        for _, fi, ci in sorted(pairs):
            if fi not in used_f and ci not in used_c:
                used_f.add(fi)
                used_c.add(ci)
                match[fi] = ci
        entries = []
        for fi, cand in enumerate(page["cands"]):
            entry = {"box": cand["box"], "kind": cand["kind"], "px": cand["px"], "xref": cand["xref"], "caption_block": None}
            if fi in match:
                entry["caption_block"] = match[fi]
            entries.append(entry)
        for ci, block in captions:  # labelled caption without a picture (text tables etc.)
            if ci not in used_c:
                entries.append({"box": block["box"], "kind": "caption_only", "px": None, "xref": 0, "caption_block": ci})
        for n, entry in enumerate(entries, 1):
            if figure_count >= settings.max_figures:
                skipped["max_figures"] += 1
                continue
            figure_count += 1
            block = page["blocks"][entry["caption_block"]] if entry["caption_block"] is not None else None
            kind_number = block["label"] if block else None
            box = entry["box"]
            if entry["kind"] == "caption_only":
                zoom, width, height = None, None, None
            else:
                native = (entry["px"][0] / box.w) if entry["px"] and box.w else 2.0
                zoom = min(max(native, 1.0), 3.0) if entry["kind"] == "raster" else 2.0
                zoom = min(zoom, 1600 / max(box.w, box.h, 1))
                width, height = max(1, round(box.w * zoom)), max(1, round(box.h * zoom))
            fid = f"fig_p{page['page']}_{n}"
            entry["id"] = fid
            if block is not None:
                block["figure_id"] = fid
            figures.append({
                "id": fid, "page": page["page"], "bbox": box.list(), "kind": entry["kind"],
                "type": kind_number[0] if kind_number else "figure",
                "label": label_text(*kind_number) if kind_number else None,
                "number": kind_number[1] if kind_number else None,
                "caption": block["text"] if block else None, "width": width, "height": height, "zoom": zoom,
                "page_width": round(W, 1), "page_height": round(H, 1)})

    by_label = defaultdict(list)
    for fig in figures:
        if fig["number"]:
            by_label[(fig["type"], fig["number"])].append(fig)

    def resolve(kind, number, page_no):
        found = by_label.get((kind, number))
        if not found:
            return None
        return min(found, key=lambda f: (abs(f["page"] - page_no), f["page"] < page_no))["id"]

    # Pass 2: page records and references.
    pages, n_refs = [], 0
    for page in raw:
        blocks_out, refs = [], []
        for i, block in enumerate(page["blocks"]):
            record = {"i": i, "type": block["type"], "text": block["text"], "bbox": block["box"].list(),
                      "size": round(block["size"], 1)}
            if block["type"] == "heading":
                record["level"] = level(block)
            if block.get("figure_id"):
                record["figure_id"] = block["figure_id"]
            blocks_out.append(record)
            for matched, kind, number in find_references(block["text"], skip_leading_label=block["type"] == "caption"):
                start = block["text"].find(matched)
                refs.append({"text": matched, "label": label_text(kind, number), "block": i,
                             "target_figure_id": resolve(kind, number, page["page"]),
                             "context": _sentence(block["text"], max(start, 0), max(start, 0) + len(matched))})
        n_refs += len(refs)
        page_text = "\n\n".join(b["text"] for b in blocks_out)
        pages.append({"page": page["page"], "width": round(page["W"], 1), "height": round(page["H"], 1),
                      "text": page_text, "text_quality": min(text_quality(page_text), ocr.text_quality(page_text)) if page_text.strip() else 0.0,
                      "blocks": blocks_out, "references": refs, "ocr": page["ocr"]})
    try:
        toc = [[int(l), str(t).strip(), int(p)] for l, t, p in pdf.get_toc() if t and str(t).strip() and 1 <= p <= total]
    except Exception:
        toc = []
    poor = [p["page"] for p in pages if p["text"].strip() and p["text_quality"] < 0.6]
    low = [(p["page"], p["text_quality"]) for p in pages if p["text"].strip() and p["text_quality"] < settings.ocr_min_text_quality]
    if low:
        log.warning("extract low text_quality pages=%s threshold=%s (garbled font encoding?)", low[:20], settings.ocr_min_text_quality)
    if poor and not candidates:  # OCR planning already warned about these
        warnings.append(f"{len(poor)} page(s) have garbled text (broken font encoding), e.g. pages {poor[:8]}; set OCR_PROVIDER to read them.")
    empty = [p["page"] for p in pages if not p["text"].strip()]
    if empty and len(empty) < len(pages):
        warnings.append(f"{len(empty)} page(s) have no text layer (scanned or image-only), e.g. pages {empty[:8]}; they were not read.")
    log.info("extract done pages=%s/%s figures=%s references=%s skipped=%s dropped_margin_blocks=%s body_size=%s toc=%s elapsed=%.2fs",
             len(pages), total, len(figures), n_refs, dict(skipped), dropped_margin, body, len(toc), time.monotonic() - started)
    return {"version": EXTRACTOR_VERSION, "page_count": total, "truncated": truncated, "timed_out": timed_out, "warnings": warnings,
            "pages": pages, "figures": figures, "toc": toc, "skipped": dict(skipped), "ocr": ocr_info}
