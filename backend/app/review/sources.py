"""Card candidates for one learner and document, from three sources:
concept definitions, variants of quiz questions the learner attempted, key comic panels.

Everything here is a pure function of rows already read from the database, so it is cheap to test.
A candidate is {source_key, kind, concept, concept_id, section_id, page, front, back}."""
import json
import logging

log = logging.getLogger("app.review")
LABELS = "ABCDEFGHIJ"


def norm(name: str | None) -> str:
    return " ".join((name or "").casefold().split())


# ---------------- concept definitions ----------------
def concept_cards(known: list[dict], learned_names: set[str], completed_sections: set[str]) -> list[dict]:
    """known: [{id, name, aliases, definition, page, section_id}] (knowledge layer or chapter concepts).
    A concept is learned when the learner has a mastery row for it (by name or alias) or finished its section."""
    out = []
    for c in known:
        forms = {norm(c["name"]), *(norm(a) for a in c.get("aliases") or [])}
        if not (forms & learned_names or (c.get("section_id") and c["section_id"] in completed_sections)):
            continue
        if not c.get("definition"):
            continue
        out.append({"source_key": f"concept:{c['id']}", "kind": "concept", "concept": c["name"], "concept_id": c["id"],
                    "section_id": c.get("section_id"), "page": c.get("page"),
                    "front": {"text": f"What is \"{c['name']}\"? Say it in your own words, then flip."},
                    "back": {"text": c["definition"], "source": _source(c.get("page"))}})
    return out


def _source(page) -> str | None:
    return f"Textbook page {page}" if page else None


# ---------------- quiz variants ----------------
def quiz_cards(attempts: list[dict], banks: dict[str, list[dict]], concept_names: dict[tuple[str, str], str]) -> list[dict]:
    """attempts: quiz_attempts rows [{chapter_id, concept, question_id, correct}] (oldest first).
    banks: chapter_id -> private question dicts from the quiz service.
    One card per (chapter, concept). The question comes from the quiz service's own selector (`choose`: a miss
    serves a variant of the same concept, difficulty adapts); when the bank has nothing unseen the attempted
    question is shown again with its options reshuffled. Concepts the learner missed come first."""
    from ..quiz import grading, service as quiz_service

    by_chapter_concept: dict[tuple[str, str], list[dict]] = {}
    for a in attempts:
        by_chapter_concept.setdefault((a["chapter_id"], a["concept"]), []).append(a)
    out = []
    for (chapter_id, concept_id), rows in by_chapter_concept.items():
        pool = [q for q in banks.get(chapter_id) or [] if q.get("concept_id") == concept_id]
        history = quiz_service.first_attempts([{**r, "score": float(r["correct"])} for r in rows])
        base, variant_of = quiz_service.choose(pool, history, set()) if pool else (None, None)
        if base is None:  # everything was asked already: re-ask the last question
            base = next((q for q in pool if q["id"] == rows[-1]["question_id"]), None)
        if base is None:
            continue
        item = quiz_service.public_item(base, variant_of).model_dump()
        front = {"text": base["prompt"]}
        shown = item["options"] or item["items"] or item["left"]
        if shown:
            front["options"] = shown
        if base["type"] == "ordering":
            front["text"] += " Put these in order in your head, then flip."
        wrong = any(not r["correct"] for r in rows)
        out.append({"source_key": f"quiz:{chapter_id}:{concept_id}", "kind": "quiz",
                    "concept": concept_names.get((chapter_id, concept_id)) or base.get("concept_name") or concept_id,
                    "concept_id": concept_id, "section_id": base.get("section_id"), "page": base.get("source_page"),
                    "variant_of": variant_of or rows[-1]["question_id"], "missed": wrong, "front": front,
                    "back": {"text": grading.correct_answer_text(base), "explanation": base.get("explanation"),
                             "source": _source(base.get("source_page"))}})
    out.sort(key=lambda c: not c["missed"])
    return out


def draft_quiz_bank(chapter: dict) -> list[dict]:
    """Fallback bank for chapters without a quiz bank: the single question stored in the chapter draft."""
    quiz = (chapter.get("draft") or {}).get("quiz") or {}
    if not quiz.get("question") or quiz.get("correct_index") is None:
        return []
    concept = next((c for c in chapter.get("concepts") or [] if c.get("id") == quiz.get("concept_id")), {})
    return [{"id": quiz["id"], "type": "single", "prompt": quiz["question"], "options": quiz.get("options") or [],
             "correct_index": quiz["correct_index"], "concept_id": quiz.get("concept_id"),
             "concept_name": concept.get("name"), "explanation": concept.get("explanation"),
             "source_page": concept.get("source_page")}]


def parse_bank(payload: str | None) -> list[dict]:
    try:
        data = json.loads(payload) if payload else []
        return data if isinstance(data, list) else []
    except ValueError:
        return []


# ---------------- comic panels ----------------
def panel_cards(chapters: list[dict], learned_names: set[str]) -> list[dict]:
    """One card per learned concept: the panel that best shows it (a verbatim source quote beats none)."""
    out, seen = [], set()
    for chapter in chapters:
        panels = (chapter.get("draft") or {}).get("panels") or []
        for concept in chapter.get("concepts") or []:
            if norm(concept.get("name")) not in learned_names or concept["id"] in {s[1] for s in seen if s[0] == chapter["id"]}:
                continue
            linked = [p for p in panels if concept["id"] in (p.get("concept_ids") or [])]
            if not linked:
                continue
            panel = max(linked, key=lambda p: bool((p.get("source") or {}).get("quote")))
            seen.add((chapter["id"], concept["id"]))
            lines = " ".join(f"{d['speaker']}: \"{d['text']}\"" for d in (panel.get("dialogue") or [])[:2])
            quote = (panel.get("source") or {}).get("quote")
            front = {"text": f"{panel['scene']} {lines} Which idea from the lesson is this panel showing? Explain it, then flip.".strip()}
            if panel.get("image_url"):
                front["image_url"] = panel["image_url"]
            if panel.get("alt_text"):
                front["alt"] = panel["alt_text"]
            out.append({"source_key": f"panel:{chapter['id']}:{panel['id']}:{concept['id']}", "kind": "panel",
                        "concept": concept["name"], "concept_id": concept["id"], "section_id": chapter.get("section_id"),
                        "page": concept.get("source_page"), "front": front,
                        "back": {"text": f"{concept['name']}: {concept.get('explanation', '')}".strip(),
                                 "explanation": quote, "source": _source(concept.get("source_page"))}})
    return out
