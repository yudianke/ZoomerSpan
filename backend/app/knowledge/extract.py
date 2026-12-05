"""Concept + relation extraction.

Output (both extractors): {"concepts": [{name, aliases, definition, page, section_id}],
                           "relations": [{source, target, type, evidence, page, section_id}]}
`source`/`target` are concept names. Live mode asks the LLM (via agents.llm.ask: raw responses on
disk + cache); demo mode / no key uses the heuristic extractor (headings, bold terms, definition
patterns, TF-IDF over chunks).
"""
import asyncio
import logging
import math
import re
from collections import Counter, defaultdict
from typing import List, Literal

from pydantic import BaseModel, ConfigDict

from .chunking import _SENT
from .quality import is_clean_word, usable_text
from .types import Chunk

log = logging.getLogger("app.knowledge.extract")
RELATION_TYPES = ("prerequisite_of", "part_of", "example_of", "contrasts_with", "related_to")
MAX_CONCEPTS = 40
MAX_RELATION_SENTENCES = 8000

STOP = set("""a an the and or but if then else of in on at to for from by with without within into onto over under about as is are was were be been being
am do does did done have has had having it its this that these those there here which who whom whose what when where why how not no nor so than too very can could
may might must shall should will would also such each every any all both either neither more most less least many much some other another same own only just
one two three four first second third per via using used use uses given gives give let lets we you your our their they them he she his her i me my us
equals equal multiplied divided measured describes describe called known like etc example examples e g ie eg while since because however therefore thus hence
between among through during before after above below up down out off again further once always never often sometimes usually typically around
twice half double constant total""".split())
GENERIC = set("""thing things way ways case cases part parts kind type types form number amount value values result results fact point lot set
chapter section page figure table unit units level levels
large larger small smaller big look looks different differently name names picture pictures paper area areas new old good high low long short
make makes give gives find finds name label draw drawing living great important various several""".split())


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LLMConcept(_Strict):
    name: str
    aliases: List[str]
    definition: str  # one or two sentences grounded in the text; "" when the text never explains the concept
    evidence: str  # ONE sentence copied verbatim from the text that supports the definition ("" with no definition)
    page: int  # page of the evidence sentence (or of the first mention when there is no definition)


class LLMRelation(_Strict):
    source: str
    target: str
    type: Literal["prerequisite_of", "part_of", "example_of", "contrasts_with", "related_to"]
    evidence: str
    page: int


class LLMKnowledge(_Strict):
    concepts: List[LLMConcept]
    relations: List[LLMRelation]


INSTRUCTIONS = """You build a concept wiki from textbook excerpts. Input: {section, chunks:[{page, section_id, text}]}.
Return the teachable concepts of this excerpt (at most 20; skip headings, exercise words, page furniture, names of
people or places unless they are themselves the topic, and anything that looks like garbled text such as
"8nterdependence"). For each concept:
- name: short noun phrase, singular, spelled as in the text.
- aliases: abbreviations, synonyms, plural/alternate names (may be empty).
- definition: one or two sentences that explain the concept, grounded ONLY in the text. If the text never explains it, use "".
- evidence: ONE sentence copied verbatim, character for character, from the text that supports the definition ("" if no definition).
- page: the page the evidence sentence is on (the page of the first mention when there is no definition).
Also return relations between the concepts you listed (use the exact concept names). type is one of:
prerequisite_of (source must be understood before target), part_of (source is a component of target),
example_of (source is an example of target), contrasts_with (source is contrasted with target), related_to (anything else).
evidence is ONE sentence copied verbatim from the text that supports the relation; page is the page it is on.
Never invent facts that are not in the text."""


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


_TOKEN = re.compile(r"[^\W_][\w'\-]{0,40}")
_BOLD = re.compile(r"\*\*([^*\n]{2,60})\*\*|__([^_\n]{2,60})__")
_DEF_VERBS = r"(?:is|are|refers? to|means?|describes?|represents?|denotes?|is defined as|are defined as|can be defined as)"
_DEF = re.compile(r"^(?:(?:An?|The)\s+)?([A-Za-z][A-Za-z\- ]{1,40}?)\s+" + _DEF_VERBS + r"\b", re.I)
_CALLED = re.compile(r"\b(?:called|termed|known as|named)\s+(?:an?\s+|the\s+)?([A-Za-z][A-Za-z\-]*(?:\s+[A-Za-z][A-Za-z\-]*){0,2})", re.I)
_ABBR = re.compile(r"([A-Za-z][A-Za-z\-]+(?: [A-Za-z][A-Za-z\-]+)?)\s*\(([A-Za-z]{1,6})\)")
_DET = {"a", "an", "the", "many", "some", "these", "those", "each", "other", "their", "its", "of", "most", "several", "all", "any", "our"}
DEF_MIN_CHARS, DEF_MAX_CHARS, DEF_MIN_WORDS, DEF_MAX_WORDS = 25, 320, 5, 55


def _is_heading(text):
    words = text.split()
    return (0 < len(words) <= 8 and not re.search(r"[.!?:;,]$", text) and len(text) < 80
            and all(is_clean_word(w.strip("()\"'")) for w in words)
            and words[0][:1].isupper() and words[-1].lower() not in STOP
            and all(w[:1].isupper() or w.lower() in STOP for w in words))


def _trim_garbled_lead(sentence):
    """Drop a corrupted 1-3 char first token (a broken capital such as '1n' for 'An') and recapitalise."""
    first, _, rest = sentence.partition(" ")
    if rest and len(first) <= 3 and not is_clean_word(first) and is_clean_word(rest.split(" ", 1)[0].strip(",.;:")):
        return rest[:1].upper() + rest[1:]
    return sentence


def _tokens(sentence):
    return [(m.group(0), m.start()) for m in _TOKEN.finditer(sentence)]


def _ngrams(sentence):
    """Yield (phrase, start_char, preceded_by_determiner) for 1-3 word candidates without stopwords or garbled tokens."""
    words = _tokens(sentence)
    for i in range(len(words)):
        for n in (1, 2, 3):
            if i + n > len(words):
                break
            span = words[i:i + n]
            toks = [w.lower() for w, _ in span]
            if any(t in STOP or t in GENERIC or len(t) < 2 or not is_clean_word(w) for t, (w, _) in zip(toks, span)):
                break
            if n == 1 and len(toks[0]) < 4:
                continue
            det = i > 0 and words[i - 1][0].lower() in _DET
            yield " ".join(w for w, _ in span), span[0][1], det


def valid_definition(sentence, forms=()):
    """A definition must be a plain explanatory sentence: sensible length, no bullets/questions/garbling, and
    (when `forms` are given) mention the concept."""
    sentence = sentence.strip()
    words = sentence.split()
    if not (DEF_MIN_CHARS <= len(sentence) <= DEF_MAX_CHARS and DEF_MIN_WORDS <= len(words) <= DEF_MAX_WORDS):
        return False
    if "•" in sentence or sentence.endswith("?") or not usable_text(sentence, 0.1):
        return False
    if sum(c.isalpha() for c in sentence) < 0.7 * len(sentence.replace(" ", "")):
        return False
    low = sentence.lower()
    return not forms or any(f.lower() in low for f in forms if f)


def n_words(key):
    return len(key.split())


def heuristic_extract(chunks: list[Chunk], max_concepts: int | None = None) -> dict:
    """Concepts from headings, bold terms, definition sentences and TF-IDF. A concept's definition is a real
    definitional sentence ("X is a ...", "X means ...", "called X") or empty; it is never padded."""
    if not chunks:
        return {"concepts": [], "relations": []}
    n_chunks = len(chunks)
    max_concepts = max_concepts or min(120, max(25, n_chunks // 4))
    tf, df, det_count = Counter(), Counter(), Counter()
    surface = defaultdict(Counter)
    bonus = Counter()
    first_pos = {}
    abbrs = defaultdict(set)
    definitions = defaultdict(list)  # key -> [(sentence, chunk)]
    for ci, chunk in enumerate(chunks):
        seen = set()
        if _is_heading(chunk.text):
            k = _phrase_key(chunk.text)
            if k:
                surface[k][chunk.text] += 1
                bonus[k] += 4
        for m in _BOLD.finditer(chunk.text):
            term = (m.group(1) or m.group(2)).strip()
            if all(is_clean_word(w) for w in term.split()):
                k = _phrase_key(term)
                if k:
                    surface[k][term] += 1
                    bonus[k] += 3
        for si, sent in enumerate(sentences(chunk)):
            sent = _trim_garbled_lead(sent)
            dm = _DEF.match(sent)
            if dm and valid_definition(sent):
                subj = dm.group(1).strip()
                if (len(subj.split()) <= 4 and all(is_clean_word(w) for w in subj.split())
                        and not any(w.lower() in STOP for w in subj.split())):
                    k = _phrase_key(subj)
                    if k:
                        bonus[k] += 3
                        surface[k][subj] += 1
                        definitions[k].append((sent, chunk))
            for cm in _CALLED.finditer(sent):
                term = cm.group(1).strip()
                words = term.split()
                while words and (words[-1].lower() in STOP or not is_clean_word(words[-1])):
                    words.pop()
                if words and all(is_clean_word(w) and w.lower() not in STOP for w in words) and valid_definition(sent):
                    k = _phrase_key(" ".join(words))
                    if k:
                        bonus[k] += 3
                        surface[k][" ".join(words)] += 1
                        definitions[k].append((sent, chunk))
            for am in _ABBR.finditer(sent):
                full, abbr = am.group(1), am.group(2)
                full_words = [w for w in full.split() if w.lower() not in STOP]
                if full_words and abbr[0].isupper() and all(is_clean_word(w) for w in full_words):
                    k = _phrase_key(" ".join(full_words))
                    if k:
                        abbrs[k].add(abbr)
                        surface[k][" ".join(full_words)] += 1
                        bonus[k] += 3
            for phrase, _, det in _ngrams(sent):
                k = _phrase_key(phrase)
                tf[k] += 1
                det_count[k] += det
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
        if bonus[k] < 3 and (det_count[k] == 0 or (n_words(k) == 1 and k.endswith("ing"))):
            continue  # never used as a noun phrase ("the X", "a X"): likely a verb or adjective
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
    all_sents = [(chunk, s) for chunk in chunks for s in sentences(chunk)][:MAX_RELATION_SENTENCES]
    concepts = []
    for k in chosen:
        forms = surface[k].most_common()
        name = forms[0][0]
        name = name[:1].upper() + name[1:]
        aliases = [f for f, _ in forms[1:] if f.lower() != name.lower()]
        aliases += sorted(abbrs.get(k, []))
        names = [name, *aliases]
        sent, chunk = next(((s, c) for s, c in definitions.get(k, []) if valid_definition(s, names)), ("", None))
        if chunk is None:  # location only: first chunk that mentions the concept
            chunk = next((c for c in chunks if k in _phrase_key(c.text)), chunks[0])
        concepts.append({"name": name, "aliases": list(dict.fromkeys(aliases)), "definition": sent,
                         "evidence": sent, "page": chunk.page, "section_id": chunk.section_id, "_key": k})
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


_MATCH_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9'\-]*")
MAX_PHRASE_WORDS = 5


def build_matcher(concepts):
    """Return find(text) -> sorted [(start, end, concept_index)], first occurrence per concept.

    Dictionary lookup over word n-grams (singular/plural folded): O(words), unlike one regex per concept,
    which is what froze the server on large documents."""
    forms = {}
    for i, c in enumerate(concepts):
        for form in [c["name"], *c["aliases"]]:
            words = _MATCH_TOKEN.findall(form)
            if not words or len(words) > MAX_PHRASE_WORDS or len(form.strip()) < 2:
                continue
            exact = len(form.strip()) <= 3  # abbreviations such as "W" or "Wh" are case-sensitive
            key = tuple(w if exact else _key(w) for w in words)
            forms.setdefault((key, exact), i)
    if not forms:
        return lambda text: []
    max_len = max(len(k[0]) for k in forms)

    def find(text):
        words = [(m.group(0), m.start(), m.end()) for m in _MATCH_TOKEN.finditer(text)]
        found = {}
        for i in range(len(words)):
            for n in range(1, min(max_len, len(words) - i) + 1):
                span = words[i:i + n]
                idx = forms.get((tuple(_key(w) for w, _, _ in span), False))
                if idx is None:
                    idx = forms.get((tuple(w for w, _, _ in span), True))
                if idx is not None and idx not in found:
                    found[idx] = (span[0][1], span[-1][2])
        return sorted((s, e, i) for i, (s, e) in found.items())
    return find


def _heuristic_relations(concepts, all_sents):
    found = {}
    find = build_matcher(concepts)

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
        pos = find(sent)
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
        pos = find(c["definition"])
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


BATCH_CHARS = 12_000
LLM_CONCURRENCY = 4
MAX_LLM_CONCEPTS = 300


def section_batches(chunks, limit=BATCH_CHARS):
    """One batch per section (document order); a section over `limit` chars is split into several batches."""
    groups, order = {}, []
    for c in chunks:
        if c.section_id not in groups:
            groups[c.section_id] = []
            order.append(c.section_id)
        groups[c.section_id].append(c)
    batches = []
    for sid in order:
        part, size = [], 0
        for c in groups[sid]:
            if part and size + len(c.text) > limit:
                batches.append(part)
                part, size = [], 0
            part.append(c)
            size += len(c.text)
        if part:
            batches.append(part)
    return batches


def _verified(evidence, page, batch):
    """First chunk (preferring `page`) whose text contains the evidence sentence verbatim (whitespace-insensitive)."""
    ev = squash(evidence)
    if len(ev) < 10:
        return None
    pool = [c for c in batch if c.page == page] + [c for c in batch if c.page != page]
    return next((c for c in pool if ev in squash(c.text)), None)


async def llm_extract(chunks: list[Chunk], llm=None, on_batch=None) -> dict:
    """Section-batched LLM extraction. Every concept must be found in the text, every definition must be backed
    by a verbatim evidence sentence (else the definition is dropped), every relation needs a verbatim evidence
    sentence. Batches run concurrently; a failed batch is logged and skipped, all-failed raises."""
    llm = llm or default_llm
    batches = section_batches(chunks)
    sem = asyncio.Semaphore(LLM_CONCURRENCY)
    failures = []

    async def run(n, batch):
        async with sem:
            payload = {"section": batch[0].section_id,
                       "chunks": [{"page": c.page, "section_id": c.section_id, "text": c.text} for c in batch]}
            log.info("llm_extract batch=%d/%d section=%s chunks=%d chars=%d", n, len(batches), batch[0].section_id,
                     len(batch), sum(len(c.text) for c in batch))
            try:
                return batch, await llm("kg_extract", INSTRUCTIONS, payload, LLMKnowledge)
            except Exception as exc:
                failures.append(exc)
                log.warning("llm_extract batch=%d failed: %s", n, type(exc).__name__)
                return batch, None

    results = await asyncio.gather(*(run(i, b) for i, b in enumerate(batches, 1)))
    if batches and len(failures) == len(batches):
        raise failures[0]
    concepts, relations, by_key = [], [], {}
    for batch, data in results:
        if data is None:
            continue
        for c in data["concepts"]:
            name = c["name"].strip()
            name = name[:1].upper() + name[1:] if name.islower() else name
            if not name or not all(is_clean_word(w.strip("()")) for w in name.split()) or len(concepts) >= MAX_LLM_CONCEPTS:
                continue
            k = _phrase_key(name)
            aliases = [a.strip() for a in c["aliases"] if a.strip() and usable_text(a)]
            definition, evidence, home = "", "", None
            if c["definition"].strip() and c["evidence"].strip():
                home = _verified(c["evidence"], c["page"], batch)
                if home is not None and usable_text(c["definition"], 0.1):
                    definition, evidence = c["definition"].strip(), squash(c["evidence"])
                else:
                    log.warning("llm definition dropped (evidence not verbatim): %s", name)
                    home = None
            if home is None:
                home = _locate(name, aliases, c["page"], batch)
            if home is None:
                log.warning("llm concept dropped (not found in text): %s", name)
                continue
            entry = {"name": name, "aliases": aliases, "definition": definition, "evidence": evidence,
                     "page": home.page, "section_id": home.section_id}
            if k in by_key:  # same concept from another batch: keep the one that has a definition, merge aliases
                old = concepts[by_key[k]]
                old["aliases"] = list(dict.fromkeys(old["aliases"] + [a for a in aliases if a.lower() != old["name"].lower()]))
                if not old["definition"] and definition:
                    old.update(definition=definition, evidence=evidence, page=home.page, section_id=home.section_id)
                continue
            by_key[k] = len(concepts)
            concepts.append(entry)
        for r in data["relations"]:
            sk, tk = _phrase_key(r["source"]), _phrase_key(r["target"])
            if sk not in by_key or tk not in by_key or sk == tk:
                continue
            home = _verified(r["evidence"], r["page"], batch)
            if home is None:
                log.warning("llm relation dropped (evidence not verbatim): %s -> %s", r["source"], r["target"])
                continue
            relations.append({"source": concepts[by_key[sk]]["name"], "target": concepts[by_key[tk]]["name"],
                              "type": r["type"], "evidence": squash(r["evidence"]), "page": home.page,
                              "section_id": home.section_id})
    log.info("llm_extract done batches=%d failed=%d concepts=%d relations=%d", len(batches), len(failures),
             len(concepts), len(relations))
    return {"concepts": concepts, "relations": relations}


def _locate(name, aliases, page, chunks):
    forms = [f.lower() for f in [name, *aliases] if f.strip()]
    pool = [c for c in chunks if c.page == page] + [c for c in chunks if c.page != page]
    return next((c for c in pool if any(f in c.text.lower() for f in forms)), None)
