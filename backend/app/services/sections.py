"""Split an extracted document into sections (PDF outline first, then detected headings) and LLM-sized parts."""
import logging
import re
import statistics

log = logging.getLogger(__name__)


def _key(text):
    return re.sub(r"[^a-z0-9一-鿿]+", "", text.lower())


def flat_blocks(pages):
    """Reading-order list of (page, block_index, block)."""
    return [(p["page"], b["i"], b) for p in pages for b in p["blocks"]]


def _words(text):
    return len(text.split())


def _toc_candidates(toc, pages, index_of):
    by_page = {p["page"]: p for p in pages}
    out = []
    for level, title, page_no in toc:
        page = by_page.get(page_no)
        if page is None:
            continue
        want, pos = _key(title), None
        for block in page["blocks"]:
            have = _key(block["text"])
            if want and have and (have == want or (block["type"] == "heading" and (have.startswith(want) or want.startswith(have)))
                                  or (len(want) >= 8 and have.startswith(want))):
                pos = index_of[(page_no, block["i"])]
                break
        out.append((level, title, pos if pos is not None else index_of.get((page_no, 0), None)))
    return [c for c in out if c[2] is not None]


def _heading_candidates(flat, index_of):
    return [(b["level"], b["text"], k) for k, (_, _, b) in enumerate(flat) if b["type"] == "heading"]


def _choose(candidates, flat, prefix, min_words):
    """Pick the deepest outline level whose median section is still substantial."""
    best = None
    for depth in sorted({c[0] for c in candidates})[:4]:
        cuts = sorted({(c[2], c[0], c[1]) for c in candidates if c[0] <= depth})
        starts = [c[0] for c in cuts]
        words = [prefix[(starts[i + 1] if i + 1 < len(starts) else len(flat))] - prefix[s] for i, s in enumerate(starts)]
        if len(words) >= 2 and statistics.median(words) >= 3 * min_words:
            best = depth
        elif best is None:
            best = depth
    return best


def build_sections(pages, toc, title, settings):
    """Return (sections, outline_source). Sections carry block ranges [start, end) as flat indices."""
    flat = flat_blocks(pages)
    if not flat:
        return [], "none"
    index_of = {(p, i): k for k, (p, i, _) in enumerate(flat)}
    prefix = [0]
    for _, _, b in flat:
        prefix.append(prefix[-1] + _words(b["text"]))
    candidates, source = [], "none"
    if len(toc) >= 2:
        candidates = _toc_candidates(toc, pages, index_of)
        source = "outline"
    if len(candidates) < 2:
        candidates = _heading_candidates(flat, index_of)
        source = "headings" if len(candidates) >= 2 else "none"
    cuts = []
    if source != "none":
        depth = _choose(candidates, flat, prefix, settings.min_section_words)
        seen = set()
        for level, text, start in sorted((c for c in candidates if c[0] <= depth), key=lambda c: c[2]):
            if start not in seen:
                seen.add(start)
                cuts.append({"level": level, "title": text.strip()[:160], "start": start})
        if cuts[0]["start"] > 0:  # front matter before the first heading
            cuts.insert(0, {"level": 1, "title": "Front matter", "start": 0})
    else:
        cuts = [{"level": 1, "title": title, "start": 0}]
    for i, cut in enumerate(cuts):
        cut["end"] = cuts[i + 1]["start"] if i + 1 < len(cuts) else len(flat)
    # Merge stubs (a chapter title followed at once by its first subsection) into the following section.
    merged = []
    carry = None
    for i, cut in enumerate(cuts):
        if carry:
            cut["start"] = carry["start"]
            carry = None
        following = cuts[i + 1] if i + 1 < len(cuts) else None
        if prefix[cut["end"]] - prefix[cut["start"]] < settings.min_section_words and following and following["level"] <= cut["level"]:
            carry = cut
            continue
        merged.append(cut)
    if carry:
        if merged:
            merged[-1]["end"] = carry["end"]
        else:
            merged.append(carry)
    # Module -> Lesson: lessons sit at the deepest chosen outline level, everything shallower is a module (level 1).
    deepest = max(c["level"] for c in merged)
    for cut in merged:
        cut["outline_level"] = cut["level"]
        cut["level"] = 2 if deepest >= 2 and cut["level"] == deepest else 1
    squeezed = []  # title-only modules that precede another module (book wrappers such as "gr5A.pdf") fold into the next one
    carry = None
    for i, cut in enumerate(merged):
        if carry:
            cut["start"] = carry["start"]
            carry = None
        following = merged[i + 1] if i + 1 < len(merged) else None
        if (cut["level"] == 1 and following and following["level"] == 1
                and prefix[cut["end"]] - prefix[cut["start"]] < settings.min_section_words):
            carry = cut
            continue
        squeezed.append(cut)
    if carry:
        squeezed[-1]["end"] = carry["end"] if squeezed else carry["end"]
    merged = squeezed or merged
    # Split sections that exceed one LLM call at paragraph boundaries.
    sections = []
    for cut in merged:
        chars = sum(len(flat[k][2]["text"]) + 2 for k in range(cut["start"], cut["end"]))
        words = prefix[cut["end"]] - prefix[cut["start"]]
        pieces = max(1, -(-chars // settings.chunk_max_chars), -(-words // settings.max_section_words))
        target = words / pieces
        spans, begin, size = [], cut["start"], 0
        for k in range(cut["start"], cut["end"]):
            n = len(flat[k][2]["text"]) + 2
            reached = prefix[k] - prefix[cut["start"]] >= target * (len(spans) + 1)
            if k > begin and len(spans) < pieces - 1 and (reached or size + n > settings.chunk_max_chars):
                spans.append((begin, k))
                begin, size = k, 0
            elif size and size + n > settings.chunk_max_chars:  # a very long paragraph run: never exceed one LLM call
                spans.append((begin, k))
                begin, size = k, 0
            size += n
        spans.append((begin, cut["end"]))
        for part, (a, b) in enumerate(spans, 1):
            if b <= a:
                continue
            first, last = flat[a], flat[b - 1]
            sections.append({
                "id": f"s{len(sections) + 1}", "title": cut["title"] if len(spans) == 1 else f"{cut['title']} (part {part}/{len(spans)})",
                "level": cut["level"] + (1 if part > 1 else 0), "outline_level": cut["outline_level"] if "outline_level" in cut else cut["level"], "page_start": first[0], "page_end": last[0],
                "word_count": prefix[b] - prefix[a], "part": part, "parts": len(spans), "start": a, "end": b,
                "start_pos": [first[0], first[1]], "end_pos": [last[0], last[1] + 1],
                "figure_ids": sorted({f for _, _, blk in flat[a:b] for f in [blk.get("figure_id")] if f})})
    stack = []
    for order, section in enumerate(sections):
        while stack and stack[-1]["level"] >= section["level"]:
            stack.pop()
        section["order"] = order
        section["parent_id"] = stack[-1]["id"] if stack else None
        stack.append(section)
        section["module_id"] = stack[0]["id"]
    parents = {s["parent_id"] for s in sections}
    for section in sections:
        section["kind"] = "module" if section["id"] in parents else "lesson"
    log.info("sections source=%s count=%s levels=%s", source, len(sections), sorted({s["level"] for s in sections}))
    return sections, source


def attach_reference_figures(sections, pages):
    """Add figures that the section's paragraphs reference to `figure_ids` (captions already contributed theirs)."""
    flat = flat_blocks(pages)
    index_of = {(p, i): k for k, (p, i, _) in enumerate(flat)}
    for section in sections:
        ids = set(section["figure_ids"])
        for page in pages:
            for ref in page["references"]:
                k = index_of.get((page["page"], ref["block"]))
                if k is not None and section["start"] <= k < section["end"] and ref["target_figure_id"]:
                    ids.add(ref["target_figure_id"])
        section["figure_ids"] = sorted(ids)


def section_pages(entry, pages):
    """[{page, text}] limited to the section's blocks, for the agents; `pages` may be only the section's page range."""
    lo, hi = tuple(entry["start_pos"]), tuple(entry["end_pos"])
    out = []
    for page in pages:
        texts = [b["text"] for b in page["blocks"] if lo <= (page["page"], b["i"]) < hi]
        if texts:
            out.append({"page": page["page"], "section_id": entry["id"], "text": "\n\n".join(texts)})
    return out


def concept_figures(concept, entry, pages, figures_by_id):
    """Figure ids for a concept: figures referenced by the paragraph(s) holding its excerpt, else figures on that page."""
    page = next((p for p in pages if p["page"] == concept["source_page"]), None)
    if page is None:
        return []
    excerpt = " ".join(concept["source_excerpt"].split())
    ids = []
    for block in page["blocks"]:
        text = " ".join(block["text"].split())
        if excerpt in text or (len(text) > 20 and text in excerpt):
            ids += [r["target_figure_id"] for r in page["references"] if r["block"] == block["i"] and r["target_figure_id"]]
            if block.get("figure_id"):
                ids.append(block["figure_id"])
    ids = list(dict.fromkeys(ids))
    if not ids:
        same_page = [f for f in entry["figure_ids"] if f in figures_by_id and figures_by_id[f]["page"] == concept["source_page"]]
        if 0 < len(same_page) <= 2:
            ids = same_page
    return ids
