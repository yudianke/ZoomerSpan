"""Deterministic question bank (demo mode and live fallback). No network, no key."""
import re

STOP = set("the a an and or of to in on for with is are was were be by as at it its that this from which when "
           "then than into each both not no if so do does can will have has had their there these those".split())

# Hand-written bank for the bundled demo lesson (renewable_energy.txt): concept_1 = energy and power.
# Each question: (type, difficulty, prompt, spec, explanation).
ENERGY = [
    ("single", 1, "What does power describe?",
     {"options": ["How quickly energy is transferred", "The total energy stored in a battery", "How long a device has been on", "The size of a solar panel"], "correct_index": 0},
     "Power describes how quickly energy is transferred, and it is measured in watts (W)."),
    ("truefalse", 1, "True or false: power is measured in watts (W).",
     {"correct_bool": True}, "The lesson states that power is measured in watts (W)."),
    ("single", 2, "For constant power and no losses, which formula gives energy?",
     {"options": ["E = P / t", "E = P x t", "E = t / P", "E = P + t"], "correct_index": 1},
     "Energy equals power multiplied by time: E = P x t."),
    ("truefalse", 2, "True or false: a solar panel delivering a constant 200 W for 4 hours supplies 200 Wh.",
     {"correct_bool": False}, "200 W x 4 h = 800 Wh, not 200 Wh."),
    ("truefalse", 2, "True or false: at the same constant power, twice as much time produces twice as much energy.",
     {"correct_bool": True}, "E = P x t, so doubling t doubles E."),
    ("ordering", 2, "Put the steps for finding the energy of a constant 200 W source running 4 hours in order.",
     {"items": ["Read the constant power: 200 W", "Read the time: 4 hours", "Multiply power by time: E = P x t", "State the result: 800 Wh"]},
     "First read P and t, then multiply: 200 W x 4 h = 800 Wh."),
    ("short", 2, "In one or two sentences, explain the difference between power and energy.",
     {"groups": [["rate", "how quickly", "how fast", "per second", "per unit time"], ["energy", "total", "amount", "transferred", "watt-hour", "wh"], ["time", "over", "hour", "multiply", "x t"]],
      "pass_ratio": 0.67, "model_answer": "Power is the rate at which energy is transferred; energy is the total transferred over time (E = P x t)."},
     "Power is the rate of energy transfer (W). Energy is the total transferred over a time: E = P x t."),
    ("matching", 3, "Match each term to its meaning.",
     {"pairs": [["Power", "Rate of energy transfer, in watts"], ["Energy at constant power", "E = P x t"], ["Watt-hour", "Unit of energy for watts x hours"], ["200 W for 8 h", "1600 Wh"]]},
     "Power is a rate (W); energy at constant power is P x t; watt-hours measure energy; 200 W x 8 h = 1600 Wh."),
    ("single", 3, "A device draws a constant 150 W for 6 hours with no losses. How much energy does it use?",
     {"options": ["25 Wh", "900 Wh", "156 Wh", "90 Wh"], "correct_index": 1}, "E = P x t = 150 W x 6 h = 900 Wh."),
    ("single", 3, "A lamp uses a constant 40 W for 5 hours with no losses. How much energy is that?",
     {"options": ["200 Wh", "8 Wh", "45 Wh", "400 Wh"], "correct_index": 0}, "E = P x t = 40 W x 5 h = 200 Wh."),
    ("single", 2, "A heater uses a constant 500 W for 2 hours with no losses. How much energy is that?",
     {"options": ["250 Wh", "1000 Wh", "502 Wh", "100 Wh"], "correct_index": 1}, "E = P x t = 500 W x 2 h = 1000 Wh."),
    ("short", 3, "Explain why running the same constant-power device for twice as long gives twice the energy.",
     {"groups": [["twice", "double", "2x", "two times", "2 times"], ["time", "longer", "hours"], ["p x t", "power x time", "power times time", "multiply", "proportional", "e = p"]],
      "pass_ratio": 0.67, "model_answer": "Energy = power x time, so with constant power, doubling the time doubles the energy."},
     "Because E = P x t: with P constant, E grows in proportion to t."),
]


def keywords(text, limit=6):
    seen, out = set(), []
    for word in re.findall(r"[A-Za-z][A-Za-z-]{3,}", text.lower()):
        if word not in STOP and word not in seen:
            seen.add(word)
            out.append(word)
    return out[:limit]


def _mk(qid, concept, qtype, difficulty, prompt, spec, explanation):
    q = {"id": qid, "type": qtype, "difficulty": difficulty, "prompt": prompt, "explanation": explanation,
         "concept_id": concept["id"], "concept_name": concept["name"], "source_page": concept["source_page"],
         "section_id": concept.get("section_id"), "excerpt": concept["source_excerpt"]}
    q.update(spec)
    return q


def _generic(concept, others):
    """Fallback questions for any concept: only what the concept itself says."""
    cid, name, expl = concept["id"], concept["name"], concept["explanation"]
    words = keywords(expl)
    out = [
        _mk(f"{cid}-tf1", concept, "truefalse", 1, f"True or false: the source says \"{concept['source_excerpt']}\"",
            {"correct_bool": True}, f"This is quoted from page {concept['source_page']} of the source."),
        _mk(f"{cid}-short1", concept, "short", 1, f"In your own words, what is \"{name}\"?",
            {"groups": [[w] for w in words] or [[name.lower()]], "pass_ratio": 0.34,
             "model_answer": expl}, expl),
        _mk(f"{cid}-short2", concept, "short", 3, f"Explain \"{name}\" and give a situation where it applies.",
            {"groups": [[w] for w in words] or [[name.lower()]], "pass_ratio": 0.5, "model_answer": expl}, expl),
    ]
    if len(others) >= 2:
        names = [name] + [o["name"] for o in others[:3]]
        out.append(_mk(f"{cid}-mc1", concept, "single", 2, f"Which concept does this describe? \"{expl}\"",
                       {"options": names, "correct_index": 0}, f"That describes \"{name}\"."))
    return out


def build_bank(concepts):
    """concepts: list of public concept dicts (id, name, explanation, source_page, source_excerpt, section_id?)."""
    bank = []
    for concept in concepts:
        if concept["id"] == "concept_1" and "energy equals power" in concept["source_excerpt"]:
            for i, (qtype, diff, prompt, spec, expl) in enumerate(ENERGY, 1):
                bank.append(_mk(f"{concept['id']}-e{i}", concept, qtype, diff, prompt, spec, expl))
        else:
            bank += _generic(concept, [c for c in concepts if c["id"] != concept["id"]])
    return bank


def pick_panel(chapter_panels, question):
    """Panel (id) that best matches the question: concept link first, then word overlap."""
    cand = [p for p in chapter_panels if question["concept_id"] in p.get("concept_ids", [])] or list(chapter_panels)
    if not cand:
        return None
    target = set(keywords(question["prompt"] + " " + question["explanation"], 40))

    def score(p):
        text = p.get("scene", "") + " " + " ".join(d.get("text", "") for d in p.get("dialogue", []))
        return len(target & set(keywords(text, 80)))
    return max(cand, key=score)["id"]


# ---------------------------------------------------------------- retry variants

def _rng(*parts):
    import random
    return random.Random("|".join(str(p) for p in parts))


SHORT_REPHRASE = [
    "Explain \"{name}\" as if you were teaching a friend.",
    "Why does \"{name}\" matter? Answer in a sentence or two.",
    "Describe \"{name}\" and give an example of it in use.",
]


def _energy_variants(concept, rnd):
    """Fresh numbers for the bundled demo lesson (E = P x t)."""
    out = []
    for i in range(3):
        r = _rng("energy", rnd, i)
        p, t = r.choice([30, 40, 60, 75, 120, 150, 250, 300]), r.choice([2, 3, 5, 6, 8, 12])
        right = p * t
        opts = {f"{right} Wh", f"{p + t} Wh", f"{p // t if p % t == 0 else p * t + p} Wh", f"{right * 2} Wh"}
        options = sorted(opts)
        r.shuffle(options)
        out.append(_mk(f"{concept['id']}-v{rnd}n{i}", concept, "single", 1 + i, f"A device draws a constant {p} W for {t} hours with no losses. How much energy does it use?",
                       {"options": options, "correct_index": options.index(f"{right} Wh")}, f"E = P x t = {p} W x {t} h = {right} Wh."))
    r = _rng("energy-tf", rnd)
    p, t = r.choice([50, 100, 250]), r.choice([2, 4, 10])
    claim = r.random() < 0.5
    shown = p * t if claim else p * t + p
    out.append(_mk(f"{concept['id']}-v{rnd}t", concept, "truefalse", 2, f"True or false: a constant {p} W for {t} hours supplies {shown} Wh.",
                   {"correct_bool": claim}, f"E = P x t = {p} W x {t} h = {p * t} Wh."))
    return out


def _cloze(concept, others, rnd):
    words = keywords(concept["source_excerpt"], 30)
    pool = [w for o in others for w in keywords(o["source_excerpt"], 30)]
    pool = [w for w in dict.fromkeys(pool) if w not in concept["source_excerpt"].lower()]
    if not words or len(pool) < 2:
        return []
    word = words[rnd % len(words)]
    r = _rng("cloze", concept["id"], rnd)
    options = [word] + r.sample(pool, min(3, len(pool)))
    r.shuffle(options)
    blanked = re.sub(re.escape(word), "_____", concept["source_excerpt"], count=1, flags=re.I)
    return [_mk(f"{concept['id']}-v{rnd}c", concept, "single", 2, f"Fill in the blank: \"{blanked}\"",
                {"options": options, "correct_index": options.index(word)}, f"The source says: \"{concept['source_excerpt']}\"")]


def make_variants(bank, concepts, rnd):
    """New questions for retry round `rnd` (>=1): reshuffled copies of the bank, numeric/cloze/rephrased variants.
    Deterministic per (bank, rnd); ids end in -v{rnd}... so they never collide with earlier rounds."""
    out = []
    for q in bank:
        if "-v" in q["id"]:
            continue
        v = dict(q, id=f"{q['id']}-v{rnd}")
        r = _rng(q["id"], rnd)
        if q["type"] == "single":
            order = list(range(len(q["options"])))
            r.shuffle(order)
            v["options"] = [q["options"][i] for i in order]
            v["correct_index"] = order.index(q["correct_index"])
        elif q["type"] == "short":
            v["prompt"] = SHORT_REPHRASE[(rnd + len(q["id"])) % len(SHORT_REPHRASE)].format(name=q["concept_name"])
        elif q["type"] == "truefalse" and q["id"].endswith("-tf1"):
            continue  # identical quote statement: nothing to vary
        out.append(v)
    for concept in concepts:
        others = [c for c in concepts if c["id"] != concept["id"]]
        if concept["id"] == "concept_1" and "energy equals power" in concept["source_excerpt"]:
            out += _energy_variants(concept, rnd)
        out += _cloze(concept, others, rnd)
    return out
