"""Grading. Exact for choice/ordering/matching; rubric for short answers (LLM in live mode, keywords otherwise)."""
import logging
import re

log = logging.getLogger(__name__)


def _norm(text):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9.+*/= -]", " ", text.lower())).strip()


def keyword_grade(text, rubric):
    """Fraction of rubric groups hit (any synonym in a group counts). Passing = ratio >= pass_ratio."""
    body = _norm(text or "")
    groups = rubric.get("groups") or []
    if not body or not groups:
        return 0.0
    hit = sum(1 for g in groups if any(_norm(s) in body for s in g))
    return hit / len(groups)


def correct_answer_text(q):
    t = q["type"]
    if t == "single":
        return q["options"][q["correct_index"]]
    if t == "truefalse":
        return "True" if q["correct_bool"] else "False"
    if t == "ordering":
        return " -> ".join(q["items"])
    if t == "matching":
        return "; ".join(f"{l} = {r}" for l, r in q["pairs"])
    return q["model_answer"] if "model_answer" in q else q.get("rubric", {}).get("model_answer", "")


def grade_objective(q, req):
    """Returns (score 0..1, answered: bool)."""
    t = q["type"]
    if t == "single":
        return (float(req.selected_index == q["correct_index"]), req.selected_index is not None)
    if t == "truefalse":
        return (float(req.selected_bool == q["correct_bool"]), req.selected_bool is not None)
    if t == "ordering":
        return (float(req.order == q["items"]), req.order is not None)
    if t == "matching":
        want = {l: r for l, r in q["pairs"]}
        got = req.pairs or {}
        return (sum(1 for l, r in want.items() if got.get(l) == r) / len(want), req.pairs is not None)
    raise ValueError(t)


def short_rubric(q):
    return {"groups": q.get("groups", []), "pass_ratio": q.get("pass_ratio", 0.67),
            "model_answer": q.get("model_answer", "")}
