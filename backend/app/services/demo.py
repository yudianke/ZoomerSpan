"""Original, deterministic lesson fixtures. Never present this as arbitrary document AI."""
from copy import deepcopy
from pathlib import Path

from .errors import ServiceError

SOURCE_PATH = Path(__file__).resolve().parents[2] / "tests/fixtures/renewable_energy.txt"
ART_DIR = Path(__file__).resolve().parent / "fixtures" / "renewable-energy"
ART_URL = "/media/demo/renewable-energy"
CHARACTERS = [
    {"id": "nova", "name": "Nova", "description": "Short dark hair, green jacket, silver compass."},
    {"id": "pip", "name": "Pip", "description": "Curly orange hair, blue cloak, round glasses."},
]


def normalize(text):
    return " ".join(text.split())


QUOTES = {
    "power": "Power describes how quickly energy is transferred. Power is measured in watts (W).",
    "formula": "For constant power and no losses, energy equals power multiplied by time: E = P x t.",
    "units": "If power is measured in watts and time in hours, energy is measured in watt-hours (Wh).",
    "example": "A solar panel delivering a constant 200 W for 4 hours supplies 800 Wh of energy.",
    "double": "At the same constant power, twice as much time produces twice as much energy.",
}


ARC_BEATS = ["ki", "sho", "ten", "ketsu"]


def _source(key):
    return {"page": 1, "section_id": "page-1", "quote": QUOTES[key], "paragraph_id": "pg1-p1", "verified": True}


def concepts_for(pages):
    source = SOURCE_PATH.read_text(encoding="utf-8")
    if normalize(" ".join(p["text"] for p in pages)) != normalize(source):
        raise ServiceError(422, "Demo mode supports only backend/tests/fixtures/renewable_energy.txt. Upload that lesson or switch APP_MODE to live.")
    excerpt = "For constant power and no losses, energy equals power multiplied by time: E = P x t."
    source_page = next((p["page"] for p in pages if normalize(excerpt) in normalize(p["text"])), None)
    if source_page is None:
        raise ServiceError(422, "The demo lesson's energy formula must be on one page.")
    return [{"id": "concept_1", "name": "Energy and power",
             "explanation": excerpt, "source_page": source_page, "source_excerpt": excerpt}]


def chapter_draft(previous_chapter=None, feedback=None):
    kind = (feedback or {}).get("kind")
    if kind == "remediation":
        title = "One Hour at a Time"
        scenes = [
            ("The lantern bridge is still dark.", "Nova", "Let's rebuild the calculation one hour at a time."),
            ("Pip places four hour tokens beside the solar crystal.", "Pip", "At constant 200 W, each hour supplies 200 Wh, assuming no losses."),
            ("Nova stacks four glowing energy blocks.", "Nova", "200 + 200 + 200 + 200 = 800 Wh. We multiply power by time."),
            ("The four blocks illuminate the first bridge arch.", "Pip", "Power is the rate. Energy is the total transferred over time. Let's try again!"),
        ]
        meta = [("formula", ["one hour at a time"]), ("example", ["200 Wh"]), ("example", ["800 Wh"]), ("power", ["Power", "Energy"])]
        question = "At constant 200 W with no losses, how much energy is supplied in 4 hours?"
        options, correct = ["50 Wh", "800 Wh", "200 Wh"], 1
        explanation = "Energy = power x time. At constant power with no losses, 200 W x 4 h = 800 Wh."
    elif kind == "advancement":
        title = "Beyond the Lantern Bridge"
        scenes = [
            ("The lantern bridge opens toward a second tower.", "Nova", "Your 800 Wh calculation lit the way. Now we can plan a longer journey."),
            ("Pip compares four hour tokens with eight hour tokens.", "Pip", "What happens if the same solar crystal runs for twice as long?"),
            ("Nova arranges eight equal energy blocks by the tower.", "Nova", "At the same constant power, twice the time means twice the energy, assuming no losses."),
            ("A new gate waits at the top of the tower.", "Pip", "Use E = P x t to calculate energy for eight hours and unlock the next gate!"),
        ]
        meta = [("example", ["800 Wh"]), ("double", ["twice as long"]), ("double", ["twice the time", "twice the energy"]), ("formula", ["E = P x t"])]
        question = "At constant 200 W with no losses, how much energy is supplied in 8 hours?"
        options, correct = ["1600 Wh", "800 Wh", "25 Wh"], 0
        explanation = "Energy = power x time. At constant power with no losses, 200 W x 8 h = 1600 Wh."
    else:
        title = "The Last Light"
        scenes = [
            ("Nova and Pip reach an unlit lantern bridge at sunset.", "Nova", "We need energy to light the bridge. Our solar crystal can help!"),
            ("Pip reads a 200 W label on a rooftop solar crystal.", "Pip", "Power tells us how quickly energy is transferred. This crystal delivers constant power of 200 W."),
            ("Nova draws four hour tokens on a map.", "Nova", "Assuming no losses, energy equals power multiplied by time: E = P x t."),
            ("Four glowing tokens lead toward the bridge.", "Pip", "Multiply watts by hours to get watt-hours. Can you calculate our total for four hours?"),
        ]
        meta = [("power", ["energy"]), ("power", ["Power", "constant power"]), ("formula", ["E = P x t"]), ("units", ["watt-hours"])]
        question = "Assuming constant power and no losses, 200 W for 4 hours produces how much energy?"
        options, correct = ["50 Wh", "800 Wh", "200 Wh"], 1
        explanation = "Energy = power x time. At constant power with no losses, 200 W x 4 h = 800 Wh."
    panels = []
    for i, ((scene, speaker, text), (key, terms)) in enumerate(zip(scenes, meta), 1):
        source = _source(key)
        panels.append({"id": f"p{i}", "scene": scene, "image_prompt": scene,
                       "dialogue": [{"speaker": speaker, "text": text}], "alt_text": scene,
                       "concept_ids": ["concept_1"], "image_url": None,
                       "source": source, "sources": [source], "emphasis": terms,
                       "role": "summary" if i == len(scenes) else "teach",
                       "arc_beat": ARC_BEATS[min(i - 1, 3)]})
    return {
        "title": title, "characters": deepcopy(previous_chapter["characters"] if previous_chapter else CHARACTERS),
        "panels": panels,
        "segments": [{"id": "s1", "title": "Energy and power", "concept_ids": ["concept_1"],
                      "panel_ids": [p["id"] for p in panels]}],
        "story_summary": f"{title}: Nova and Pip use power and time to calculate the energy that lights the bridge.",
        "arc": {"module_arc_title": "The Lantern Bridge", "beat_summary": "Multiplying power by time tells Nova and Pip how much energy the bridge needs.",
                "hook": "The bridge is lit, but how do they store energy for the night? Next: batteries and stored energy.",
                "planted_foreshadowing": [], "resolved_foreshadowing": [], "character_growth": ["Pip: from guessing to calculating with E = P x t."]},
        "quiz": {"id": "q1", "concept_id": "concept_1", "question": question,
                 "options": options, "correct_index": correct, "explanation": explanation},
        "visual_style": "manhwa",
    }


def initial_art(draft):
    """Return bundled illustrations for the exact initial demo, including saved chapters."""
    if draft.get("title") != "The Last Light":
        return {}
    expected = [(panel["id"], panel["scene"]) for panel in chapter_draft()["panels"]]
    actual = [(panel["id"], panel["scene"]) for panel in draft["panels"]]
    if actual != expected or not all((ART_DIR / f"{panel_id}.webp").is_file() for panel_id, _ in expected):
        return {}
    return {panel_id: f"{ART_URL}/{panel_id}.webp" for panel_id, _ in expected}


# ---- Templated placeholder chapters for any document (demo mode, no API key) -------------------------------------
import hashlib  # noqa: E402
import re  # noqa: E402

_STOP = {"which", "their", "there", "these", "those", "about", "would", "could", "should", "because", "between", "through",
         "another", "during", "however", "within", "without", "being", "other", "where", "while", "after", "before"}


def is_fixture(pages):
    try:
        return normalize(" ".join(p["text"] for p in pages)) == normalize(SOURCE_PATH.read_text(encoding="utf-8"))
    except OSError:
        return False


def _sentences(pages):
    """[(page, sentence)] with sentences that occur verbatim in the normalized page text."""
    out = []
    for page in pages:
        text = normalize(page["text"])
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", text):
            sentence = sentence.strip()
            if 40 <= len(sentence) <= 260 and len(sentence.split()) >= 7 and sentence in text:
                out.append((page["page"], sentence))
    return out


def _pick(items, n):
    if len(items) <= n:
        return items
    step = len(items) / n
    return [items[int(i * step)] for i in range(n)]


def generic_concepts(pages, title):
    """Up to three concepts whose excerpts are real sentences from the section (so citations resolve)."""
    sentences = _sentences(pages)
    if not sentences:
        text = normalize(" ".join(p["text"] for p in pages))
        if not text:
            raise ServiceError(422, "This section has no text to build a chapter from.")
        page = pages[0]["page"]
        return [{"id": "concept_1", "name": (title or "Key idea")[:80], "explanation": text[:240], "source_page": page,
                 "source_excerpt": normalize(pages[0]["text"])[:200], "figure_ids": []}]
    concepts = []
    for i, (page, sentence) in enumerate(_pick(sentences, 3), 1):
        name = (title or "Key idea")[:80] if i == 1 else " ".join(sentence.split()[:5]).strip(",;:.")
        concepts.append({"id": f"concept_{i}", "name": name, "explanation": sentence, "source_page": page,
                         "source_excerpt": sentence, "figure_ids": []})
    return concepts


def _cloze(sentence, pool, seed):
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z-]{4,}", sentence) if w.lower() not in _STOP]
    # Skip the first word of the sentence so the blank is not trivially capitalised.
    body = [w for w in words if not sentence.startswith(w)] or words
    if not body:
        return None
    answer = max(body, key=lambda w: (len(w), w))
    distractors = []
    for w in pool:
        if w.lower() != answer.lower() and w.lower() not in {d.lower() for d in distractors} and w.lower() not in _STOP:
            distractors.append(w)
    distractors = sorted(distractors, key=lambda w: hashlib.md5((seed + w).encode()).hexdigest())[:3]
    if len(distractors) < 2:
        return None
    options = distractors + [answer]
    options.sort(key=lambda w: hashlib.md5((seed + "o" + w).encode()).hexdigest())
    return sentence.replace(answer, "_____", 1), options, options.index(answer), answer


def generic_draft(concepts, title, pages, previous_chapter=None, feedback=None):
    kind = (feedback or {}).get("kind")
    title = (title or concepts[0]["name"])[:80]
    pool = sorted({w for _, s in _sentences(pages) for w in re.findall(r"[A-Za-z][A-Za-z-]{5,}", s)})
    focus = concepts[min(1, len(concepts) - 1)] if kind == "advancement" else concepts[0]
    cloze = _cloze(focus["source_excerpt"], pool or re.findall(r"[A-Za-z][A-Za-z-]{5,}", focus["explanation"]), focus["id"] + kind.__str__())
    if cloze:
        question, options, correct, answer = f"Fill in the blank: \"{cloze[0]}\"", cloze[1], cloze[2], cloze[3]
    else:
        question, options, correct, answer = f"True or false: \"{focus['source_excerpt']}\"", ["True", "False"], 0, "True"
    prefix = {"remediation": "Review: ", "advancement": "Next: "}.get(kind, "")
    lines = [("Nova", f"Today's lesson is {title}. Let's read what the text says."),
             *[("Pip" if i % 2 else "Nova", c["source_excerpt"][:230]) for i, c in enumerate(concepts, 1)]]
    while len(lines) < 4:
        lines.append(("Pip", f"Remember: {focus['source_excerpt'][:200]}"))
    lines = lines[:4]
    panels = []
    for i, (speaker, text) in enumerate(lines, 1):
        concept = concepts[min(max(i - 2, 0), len(concepts) - 1)]
        scene = f"Panel {i}: {speaker} explains {concept['name']}."
        panels.append({"id": f"p{i}", "scene": scene, "image_prompt": scene, "dialogue": [{"speaker": speaker, "text": text}],
                       "alt_text": scene, "concept_ids": [concept["id"]], "image_url": None})
    return {"title": f"{prefix}{title}"[:120],
            "characters": deepcopy(previous_chapter["characters"] if previous_chapter else CHARACTERS),
            "panels": panels,
            "quiz": {"id": "q1", "concept_id": focus["id"], "question": question, "options": options, "correct_index": correct,
                     "explanation": f"The source says: \"{focus['source_excerpt']}\" (answer: {answer})."},
            "visual_style": "manhwa"}
