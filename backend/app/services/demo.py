"""Original, deterministic lesson fixtures. Never present this as arbitrary document AI."""
from copy import deepcopy
from pathlib import Path

from ..agents.grounding import build_strips, repair_sources, source_paragraphs
from .errors import ServiceError

SOURCE_PATH = Path(__file__).resolve().parents[2] / "tests/fixtures/renewable_energy.txt"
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
    # Two four-panel strips (ki, sho, ten, ketsu each); one (scene, speaker, line, source key, key terms) per panel.
    if kind == "remediation":
        title = "One Hour at a Time"
        titles = ["One hour of energy", "Adding the hours"]
        beats = [
            ("The lantern bridge is still dark.", "Nova", "Still dark. Let's rebuild the calculation one hour at a time.", "formula", ["one hour at a time"]),
            ("Pip frowns at the 200 W crystal label.", "Pip", "Wait, does 200 W mean 200 Wh right away?", "units", ["200 W"]),
            ("Pip places an hour token beside the solar crystal.", "Pip", "Each hour supplies 200 Wh, assuming no losses.", "example", ["200 Wh"]),
            ("Nova taps the first token.", "Nova", "One hour, 200 Wh. Hours add up.", "example", ["200 Wh"]),
            ("Nova stacks four glowing energy blocks.", "Nova", "Now stack four hours of energy.", "example", ["four hours"]),
            ("Pip counts on his fingers.", "Pip", "Do we add them up or multiply?", "formula", ["multiply"]),
            ("The blocks flash 800 on the map.", "Nova", "200 + 200 + 200 + 200 = 800 Wh, so power times time.", "example", ["800 Wh"]),
            ("The four blocks illuminate the first bridge arch.", "Pip", "Power is the rate, energy the total. Try again!", "power", ["Power", "energy"]),
        ]
        question = "At constant 200 W with no losses, how much energy is supplied in 4 hours?"
        options, correct = ["50 Wh", "800 Wh", "200 Wh"], 1
        explanation = "Energy = power x time. At constant power with no losses, 200 W x 4 h = 800 Wh."
    elif kind == "advancement":
        title = "Beyond the Lantern Bridge"
        titles = ["Twice as long", "One-step energy"]
        beats = [
            ("The lantern bridge opens toward a second tower.", "Nova", "Your 800 Wh lit the way to a second tower.", "example", ["800 Wh"]),
            ("Pip compares four hour tokens with eight.", "Pip", "What if the crystal runs twice as long?", "double", ["twice as long"]),
            ("Nova arranges eight equal energy blocks by the tower.", "Nova", "Same constant power, twice the time means twice the energy.", "double", ["twice the time", "twice the energy"]),
            ("Eight blocks glow in a row.", "Pip", "Double the time, double the energy. No losses assumed!", "double", ["double the energy"]),
            ("A new gate waits at the top of the tower.", "Nova", "Eight hours at 200 W. Let's plan it.", "example", ["200 W"]),
            ("Pip starts drawing tokens again.", "Pip", "Do we count every hour by hand?", "formula", ["by hand"]),
            ("Nova writes one line on the gate.", "Nova", "No! E = P x t does it in one step.", "formula", ["E = P x t"]),
            ("The gate lights up.", "Pip", "Use E = P x t for eight hours and unlock the gate!", "formula", ["E = P x t"]),
        ]
        question = "At constant 200 W with no losses, how much energy is supplied in 8 hours?"
        options, correct = ["1600 Wh", "800 Wh", "25 Wh"], 0
        explanation = "Energy = power x time. At constant power with no losses, 200 W x 8 h = 1600 Wh."
    else:
        title = "The Last Light"
        titles = ["What is power?", "Energy = P x t"]
        beats = [
            ("Nova and Pip reach an unlit lantern bridge at sunset.", "Nova", "The bridge is dark. Our solar crystal might help!", "power", ["solar crystal"]),
            ("Pip reads a 200 W label on a rooftop solar crystal.", "Pip", "200 W! Is that how much energy it holds?", "power", ["200 W"]),
            ("Nova points at the label.", "Nova", "Power is how quickly energy is transferred, measured in watts.", "power", ["Power", "watts"]),
            ("Pip nods as the label glows.", "Pip", "So watts tell speed, not stored energy. Got it!", "power", ["watts"]),
            ("Nova draws four hour tokens on a map.", "Nova", "The crystal shines at 200 W for four hours.", "example", ["200 W"]),
            ("Pip scratches his head.", "Pip", "So how much energy is that in total?", "formula", ["energy"]),
            ("Nova writes a formula across the map.", "Nova", "Constant power, no losses: energy equals power times time, E = P x t.", "formula", ["E = P x t"]),
            ("Four glowing tokens lead toward the bridge.", "Pip", "Watts times hours gives watt-hours. Can you work out our total?", "units", ["watt-hours"]),
        ]
        question = "Assuming constant power and no losses, 200 W for 4 hours produces how much energy?"
        options, correct = ["50 Wh", "800 Wh", "200 Wh"], 1
        explanation = "Energy = power x time. At constant power with no losses, 200 W x 4 h = 800 Wh."
    panels = []
    for i, (scene, speaker, text, key, terms) in enumerate(beats, 1):
        source = _source(key)
        panels.append({"id": f"p{i}", "scene": scene, "image_prompt": scene,
                       "dialogue": [{"speaker": speaker, "text": text}], "alt_text": scene,
                       "concept_ids": ["concept_1"], "image_url": None,
                       "source": source, "sources": [source], "emphasis": terms,
                       "role": "summary" if i % 4 == 0 else "teach"})
    strips = build_strips(panels, [{"id": "concept_1", "name": "Energy and power"}], {"s1": titles[0], "s2": titles[1]})
    return {
        "title": title, "characters": deepcopy(previous_chapter["characters"] if previous_chapter else CHARACTERS),
        "panels": panels, "strips": strips, "segments": deepcopy(strips),
        "story_summary": f"{title}: Nova and Pip use power and time to calculate the energy that lights the bridge.",
        "arc": {"module_arc_title": "The Lantern Bridge", "beat_summary": "Multiplying power by time tells Nova and Pip how much energy the bridge needs.",
                "hook": "The bridge is lit, but how do they store energy for the night? Next: batteries and stored energy.",
                "planted_foreshadowing": [], "resolved_foreshadowing": [], "character_growth": ["Pip: from guessing to calculating with E = P x t."]},
        "quiz": {"id": "q1", "concept_id": "concept_1", "question": question,
                 "options": options, "correct_index": correct, "explanation": explanation},
        "visual_style": "manhwa",
    }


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
    # Two to four strips of four panels: ki setup, sho question, ten the source sentence, ketsu recap.
    count = max(2, min(4, len(concepts)))
    panels = []
    for j in range(count):
        concept = concepts[j % len(concepts)]
        words = concept["source_excerpt"].split()
        excerpt = " ".join(words[:15]) + ("..." if len(words) > 15 else "")
        beats = [("Nova", f"Next up: {concept['name'][:60]}."), ("Pip", f"What does the text say about {concept['name'][:50]}?"),
                 ("Nova", excerpt), ("Pip", f"So remember {concept['name'][:50]}!")]
        for k, (speaker, text) in enumerate(beats):
            i = len(panels) + 1
            scene = f"Strip {j + 1}, panel {k + 1}: {speaker} talks about {concept['name']}."
            panels.append({"id": f"p{i}", "scene": scene, "image_prompt": scene, "dialogue": [{"speaker": speaker, "text": text}],
                           "alt_text": scene, "concept_ids": [concept["id"]], "image_url": None, "emphasis": [concept["name"][:40]],
                           "role": "summary" if k == 3 else "teach"})
    repair_sources(panels, concepts, source_paragraphs(pages, concepts))  # every panel cites a verbatim quote
    for panel in panels:
        if panel["emphasis"][0].casefold() not in panel["dialogue"][0]["text"].casefold():
            panel["emphasis"] = []
        panel["sources"] = [panel["source"]]
    strips = build_strips(panels, concepts)
    return {"title": f"{prefix}{title}"[:120],
            "characters": deepcopy(previous_chapter["characters"] if previous_chapter else CHARACTERS),
            "panels": panels, "strips": strips, "segments": deepcopy(strips),
            "quiz": {"id": "q1", "concept_id": focus["id"], "question": question, "options": options, "correct_index": correct,
                     "explanation": f"The source says: \"{focus['source_excerpt']}\" (answer: {answer})."},
            "visual_style": "manhwa"}
