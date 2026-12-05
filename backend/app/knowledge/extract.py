"""Concept + relation extraction.

Output (both extractors): {"concepts": [{name, aliases, definition, page, section_id}],
                           "relations": [{source, target, type, evidence, page, section_id}]}
`source`/`target` are concept names. Live mode asks the LLM (via agents.llm.ask: raw responses on
disk + cache); demo mode / no key uses the heuristic extractor (headings, bold terms, definition
patterns, TF-IDF over chunks).
"""
import logging
import math
import re
from collections import Counter, defaultdict
from typing import List, Literal

from pydantic import BaseModel, ConfigDict

from .chunking import _SENT
from .types import Chunk

log = logging.getLogger("app.knowledge.extract")
RELATION_TYPES = ("prerequisite_of", "part_of", "example_of", "contrasts_with", "related_to")
MAX_CONCEPTS = 40

STOP = set("""a an the and or but if then else of in on at to for from by with without within into onto over under about as is are was were be been being
am do does did done have has had having it its this that these those there here which who whom whose what when where why how not no nor so than too very can could
may might must shall should will would also such each every any all both either neither more most less least many much some other another same own only just
one two three four first second third per via using used use uses given gives give let lets we you your our their they them he she his her i me my us
equals equal multiplied divided measured describes describe called known like etc example examples e g ie eg while since because however therefore thus hence
between among through during before after above below up down out off again further once always never often sometimes usually typically around
twice half double constant total""".split())
GENERIC = set("""thing things way ways case cases part parts kind type types form number amount value values result results fact point lot set
chapter section page figure table unit units level levels""".split())


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LLMConcept(_Strict):
    name: str
    aliases: List[str]
    definition: str
    page: int


class LLMRelation(_Strict):
    source: str
    target: str
    type: Literal["prerequisite_of", "part_of", "example_of", "contrasts_with", "related_to"]
    evidence: str
    page: int


class LLMKnowledge(_Strict):
    concepts: List[LLMConcept]
    relations: List[LLMRelation]


INSTRUCTIONS = """You build a concept wiki from textbook excerpts. Input: chunks, each {page, section_id, text}.
Return the 8-30 most important teachable concepts: name (short noun phrase, singular), aliases (abbreviations,
synonyms, plural/alternate names, may be empty), definition (one or two sentences, grounded in the text), page
(page where it is best defined).
Also return relations between the concepts you listed (use the exact concept names), type one of:
prerequisite_of (source must be understood before target), part_of (source is part/component of target),
example_of (source is an example/instance of target), contrasts_with (source is contrasted with target),
related_to (anything else). evidence must be ONE sentence copied verbatim from the text that supports the
relation; page is the page it appears on. Never invent facts that are not in the text."""


def squash(text):
    return " ".join(text.split())


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:60] or "concept"


def _key(word):
    """Crude stem key so watt/watts and panel/panels merge."""
    word = word.lower()
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _phrase_key(phrase):
    return " ".join(_key(w) for w in re.findall(r"[A-Za-z][A-Za-z\-']*", phrase))


def sentences(chunk: Chunk):
    return [s.strip() for s in _SENT.split(chunk.text) if s.strip()]


_WORD = re.compile(r"[A-Za-z][A-Za-z\-']*[A-Za-z]|[A-Za-z]")
_DEF = re.compile(r"^(?:An?|The)?\s*([A-Za-z][A-Za-z\- ]{1,40}?)\s+(?:is|are|refers to|means|describes|represents|denotes|is defined as|can be defined as)\b", re.I)
_ABBR = re.compile(r"([A-Za-z][A-Za-z\-]+(?: [A-Za-z][A-Za-z\-]+)?)\s*\(([A-Za-z]{1,6})\)")
_BOLD = re.compile(r"\*\*([^*\n]{2,60})\*\*|__([^_\n]{2,60})__")


def _is_heading(text):
    words = text.split()
    return 0 < len(words) <= 8 and not re.search(r"[.!?:;,]$", text) and len(text) < 80


def _ngrams(sentence):
    """Yield (phrase, start_char) candidate noun-ish phrases (1-3 words, no stopwords)."""
    words = [(m.group(0), m.start()) for m in _WORD.finditer(sentence)]
    for i in range(len(words)):
        for n in (1, 2, 3):
            if i + n > len(words):
                break
            span = words[i:i + n]
            toks = [w.lower() for w, _ in span]
            if any(t in STOP or t in GENERIC or len(t) < 2 for t in toks):
                break
            if n == 1 and len(toks[0]) < 4:
                continue
            yield " ".join(w for w, _ in span), span[0][1]


def heuristic_extract(chunks: list[Chunk], max_concepts: int = MAX_CONCEPTS) -> dict:
    if not chunks:
        return {"concepts": [], "relations": []}
    n_chunks = len(chunks)
    tf, df = Counter(), Counter()
    surface = defaultdict(Counter)
    bonus = Counter()
    first_pos = {}
    abbrs = defaultdict(set)
    definition_of = {}
    for ci, chunk in enumerate(chunks):
        seen = set()
        if _is_heading(chunk.text):
            k = _phrase_key(chunk.text)
            if k:
                surface[k][chunk.text] += 1
                bonus[k] += 4
        for m in _BOLD.finditer(chunk.text):
            term = (m.group(1) or m.group(2)).strip()
            k = _phrase_key(term)
            if k:
                surface[k][term] += 1
                bonus[k] += 3
        for si, sent in enumerate(sentences(chunk)):
            dm = _DEF.match(sent)
            if dm:
                subj = dm.group(1).strip()
                if len(subj.split()) <= 4 and not any(w.lower() in STOP for w in subj.split()):
                    k = _phrase_key(subj)
                    if k:
                        bonus[k] += 3
                        surface[k][subj] += 1
                        definition_of.setdefault(k, (sent, chunk))
            for am in _ABBR.finditer(sent):
                full, abbr = am.group(1), am.group(2)
                # keep trailing word(s) that are not stopwords
                full_words = [w for w in full.split() if w.lower() not in STOP]
                if full_words and abbr[0].isupper():
                    k = _phrase_key(" ".join(full_words))
                    if k:
                        abbrs[k].add(abbr)
                        surface[k][" ".join(full_words)] += 1
                        bonus[k] += 3
            for phrase, _ in _ngrams(sent):
                k = _phrase_key(phrase)
                tf[k] += 1
                surface[k][phrase] += 1
                if k not in seen:
                    df[k] += 1
                    seen.add(k)
                first_pos.setdefault(k, (ci, si))
    scores = {}
    for k in set(tf) | set(bonus):
        t = tf[k]
        if t < 2 and bonus[k] < 3:
            continue
        n = len(k.split())
        idf = math.log(1 + n_chunks / max(df[k], 1))
        scores[k] = (t + 0.5) * (0.5 + idf) * (1 + 0.4 * (n - 1)) + 3 * bonus[k]
    ranked = sorted(scores, key=lambda k: (-scores[k], first_pos.get(k, (0, 0))))
    chosen = []
    for k in ranked:
        n = len(k.split())
        parts = k.split()
        if n > 1 and bonus[k] < 3 and any(tf[p] > 0 and tf[k] < 0.6 * tf[p] for p in parts):
            continue  # "constant power" is mostly just "power"
        if n == 1 and any(k in c.split() and tf[c] >= 0.8 * tf[k] for c in chosen if len(c.split()) > 1):
            continue  # the unigram is almost always part of a chosen phrase
        chosen.append(k)
        if len(chosen) >= max_concepts:
            break
    # keys of every chosen concept -> locate surfaces
    all_sents = [(chunk, s) for chunk in chunks for s in sentences(chunk)]
    concepts = []
    for k in chosen:
        forms = surface[k].most_common()
        name = forms[0][0]
        name = name[:1].upper() + name[1:]
        aliases = [f for f, _ in forms[1:] if f.lower() != name.lower()]
        aliases += sorted(abbrs.get(k, []))
        # definition: pattern sentence, else first sentence containing the term
        if k in definition_of:
            sent, chunk = definition_of[k]
        else:
            sent, chunk = next(((s, c) for c, s in all_sents if k in _phrase_key(s) and s != c.text or
                                (k in _phrase_key(s) and not _is_heading(s))), (None, None))
        if sent is None:
            sent, chunk = next(((c.text, c) for c in chunks if k in _phrase_key(c.text)), (name, chunks[0]))
        concepts.append({"name": name, "aliases": list(dict.fromkeys(aliases)), "definition": sent,
                         "page": chunk.page, "section_id": chunk.section_id, "_key": k})
    relations = _heuristic_relations(concepts, all_sents)
    for c in concepts:
        c.pop("_key", None)
    return {"concepts": concepts, "relations": relations}


_PATTERNS = [  # (regex on text between A and B, type, reverse)
    (re.compile(r"\b(?:is|are) (?:an? )?(?:example|instance|type|kind|form) of\b", re.I), "example_of", False),
    (re.compile(r"\b(?:is|are) (?:a )?(?:part|component|piece|subset) of\b", re.I), "part_of", False),
    (re.compile(r"\b(?:consists? of|is composed of|is made up of|contains?|includes?)\b", re.I), "part_of", True),
    (re.compile(r"\b(?:unlike|in contrast (?:to|with)|whereas|compared (?:to|with)|differs? from|versus|vs\.?)\b", re.I), "contrasts_with", False),
    (re.compile(r"\b(?:requires?|depends? on|is based on|builds? on|relies on|is derived from|needs?)\b", re.I), "prerequisite_of", True),
    (re.compile(r"\b(?:such as|for example|for instance|e\.g\.|including)\b", re.I), "example_of", True),
]


def _mention_positions(sentence, concepts):
    low = sentence.lower()
    out = []
    for i, c in enumerate(concepts):
        best = None
        for form in [c["name"], *c["aliases"]]:
            if len(form) < 2:
                continue
            m = re.search(r"(?<![A-Za-z])" + re.escape(form.lower()) + r"s?(?![A-Za-z])", low)
            if m and (best is None or m.start() < best[0]):
                best = (m.start(), m.end())
        if best:
            out.append((best[0], best[1], i))
    return sorted(out)


def _heuristic_relations(concepts, all_sents):
    found = {}

    def add(a, b, typ, sent, chunk):
        if a == b:
            return
        pair = tuple(sorted((a, b))) if typ in ("contrasts_with", "related_to") else (a, b)
        cur = found.get((pair, typ))
        if cur is None:
            found[(pair, typ)] = {"source": concepts[pair[0]]["name"], "target": concepts[pair[1]]["name"], "type": typ,
                                  "evidence": sent, "page": chunk.page, "section_id": chunk.section_id}
    for chunk, sent in all_sents:
        if _is_heading(sent):
            continue
        pos = _mention_positions(sent, concepts)
        for (s1, e1, a), (s2, e2, b) in zip(pos, pos[1:]):
            if a == b:
                continue
            between = sent[e1:s2]
            leading = sent[:s1]
            typed = False
            for rx, typ, rev in _PATTERNS:
                if rx.search(between) or (typ == "contrasts_with" and rx.search(leading)):
                    add(*((b, a) if rev else (a, b)), typ, sent, chunk)
                    typed = True
                    break
            if not typed:
                add(a, b, "related_to", sent, chunk)
    # a definition that mentions an earlier-introduced concept implies it is a prerequisite
    order = {i: (c["page"], c["section_id"]) for i, c in enumerate(concepts)}
    for j, c in enumerate(concepts):
        pos = _mention_positions(c["definition"], concepts)
        for _, _, i in pos:
            if i != j and order[i] < order[j] and (((i, j), "related_to") in found or ((j, i), "related_to") in found):
                found.pop(((i, j), "related_to"), None)
                found.pop(((j, i), "related_to"), None)
                add(i, j, "prerequisite_of", c["definition"], Chunk("", c["section_id"], c["page"], ""))
    return list(found.values())[:120]


# ---------------------------------------------------------------- LLM extraction

async def default_llm(step, instructions, payload, schema):
    from ..agents.llm import ask  # lazy: demo mode never imports agents/
    return await ask(step, instructions, payload, schema)


def _batches(chunks, limit=40_000):
    cur, size = [], 0
    for chunk in chunks:
        if cur and size + len(chunk.text) > limit:
            yield cur
            cur, size = [], 0
        cur.append(chunk)
        size += len(chunk.text)
    if cur:
        yield cur


async def llm_extract(chunks: list[Chunk], llm=None) -> dict:
    llm = llm or default_llm
    concepts, relations, by_key = [], [], {}
    for n, batch in enumerate(_batches(chunks), 1):
        payload = {"chunks": [{"page": c.page, "section_id": c.section_id, "text": c.text} for c in batch]}
        log.info("llm_extract batch=%d chunks=%d chars=%d", n, len(batch), sum(len(c.text) for c in batch))
        data = await llm("kg_extract", INSTRUCTIONS, payload, LLMKnowledge)
        for c in data["concepts"]:
            k = _phrase_key(c["name"])
            if not k or k in by_key:
                continue
            home = _locate(c["name"], c["aliases"], c["page"], chunks)
            if home is None:
                log.warning("llm concept dropped (not found in text): %s", c["name"])
                continue
            by_key[k] = c["name"]
            concepts.append({"name": c["name"], "aliases": [a for a in c["aliases"] if a.strip()],
                             "definition": c["definition"], "page": home.page, "section_id": home.section_id})
        for r in data["relations"]:
            sk, tk = _phrase_key(r["source"]), _phrase_key(r["target"])
            if sk not in by_key or tk not in by_key or sk == tk:
                continue
            ev = squash(r["evidence"])
            home = next((c for c in chunks if c.page == r["page"] and ev in squash(c.text)), None) \
                or next((c for c in chunks if ev in squash(c.text)), None)
            if home is None:
                log.warning("llm relation dropped (evidence not verbatim): %s -> %s", r["source"], r["target"])
                continue
            relations.append({"source": by_key[sk], "target": by_key[tk], "type": r["type"], "evidence": ev,
                              "page": home.page, "section_id": home.section_id})
    return {"concepts": concepts, "relations": relations}


def _locate(name, aliases, page, chunks):
    forms = [f.lower() for f in [name, *aliases] if f.strip()]
    pool = [c for c in chunks if c.page == page] + [c for c in chunks if c.page != page]
    return next((c for c in pool if any(f in c.text.lower() for f in forms)), None)
