"""Original, deterministic lesson fixtures. Never present this as arbitrary document AI."""
from copy import deepcopy
from pathlib import Path

from .errors import ServiceError

SOURCE_PATH = Path(__file__).resolve().parents[2] / "tests/fixtures/renewable_energy.txt"
CHARACTERS = [
    {"id": "nova", "name": "Nova", "description": "Short dark hair, green jacket, silver compass."},
    {"id": "pip", "name": "Pip", "description": "Curly orange hair, blue cloak, round glasses."},
]


def normalize(text):
    return " ".join(text.split())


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
        question = "Assuming constant power and no losses, 200 W for 4 hours produces how much energy?"
        options, correct = ["50 Wh", "800 Wh", "200 Wh"], 1
        explanation = "Energy = power x time. At constant power with no losses, 200 W x 4 h = 800 Wh."
    return {
        "title": title, "characters": deepcopy(previous_chapter["characters"] if previous_chapter else CHARACTERS),
        "panels": [{"id": f"p{i}", "scene": scene, "image_prompt": scene,
                    "dialogue": [{"speaker": speaker, "text": text}], "alt_text": scene,
                    "concept_ids": ["concept_1"], "image_url": None}
                   for i, (scene, speaker, text) in enumerate(scenes, 1)],
        "quiz": {"id": "q1", "concept_id": "concept_1", "question": question,
                 "options": options, "correct_index": correct, "explanation": explanation},
        "visual_style": "manhwa",
    }
