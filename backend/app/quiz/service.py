"""Adaptive selection, grading orchestration, session summary."""
import asyncio
import json
import logging
import os
import random
import re
import time
from uuid import uuid4

from . import bank as bank_mod
from . import grading
from .models import GradeResponse, NextResponse, Progress, QuizItem, SourceRef, Summary

log = logging.getLogger(__name__)
PASS_DEFAULT = 0.7
UP_AFTER = 2  # consecutive correct answers that raise the difficulty


def default_threshold():
    from app.config import quiz_pass_threshold
    return quiz_pass_threshold()


def points_for(q, combo):
    return 100 * q["difficulty"] + 25 * min(combo, 4)


def public_item(q, variant_of=None):
    rng = random.Random(q["id"])
    items = list(q.get("items", []))
    right = [r for _, r in q.get("pairs", [])]
    for seq in (items, right):
        if len(seq) > 1:
            original = list(seq)
            for _ in range(5):
                rng.shuffle(seq)
                if seq != original:
                    break
    return QuizItem(id=q["id"], type=q["type"], prompt=q["prompt"], options=q.get("options", []),
                    items=items, left=[l for l, _ in q.get("pairs", [])], right=right,
                    concept_id=q["concept_id"], concept_name=q["concept_name"], difficulty=q["difficulty"],
                    source_page=q["source_page"], section_id=q.get("section_id"), variant_of=variant_of,
                    points=100 * q["difficulty"])


def replay(history):
    """Level/streak/combo from first-attempt history (list of dicts with correct, difficulty)."""
    level, streak, combo, best, wrong_run = 1, 0, 0, 0, 0
    for h in history:
        if h["correct"]:
            streak += 1; combo += 1; wrong_run = 0
            best = max(best, combo)
            if streak >= UP_AFTER:
                level, streak = min(3, level + 1), 0
        else:
            streak = combo = 0; wrong_run += 1
            if wrong_run >= 2:
                level = max(1, level - 1)
    return level, streak, combo, best


def first_attempts(attempts):
    seen, out = set(), []
    for a in attempts:
        if a["question_id"] not in seen:
            seen.add(a["question_id"])
            out.append(a)
    return out


def progress(history, total, bank):
    level, streak, combo, _ = replay(history)
    by_id = {q["id"]: q for q in bank}
    points, c = 0, 0
    for h in history:
        c = c + 1 if h["correct"] else 0
        if h["correct"] and h["question_id"] in by_id:
            points += points_for(by_id[h["question_id"]], c - 1)
    n_right = sum(1 for h in history if h["correct"])
    return Progress(answered=len(history), correct=n_right, total=total, level=level, streak=streak, combo=combo,
                    score=round(sum(h["score"] for h in history) / total, 3) if total else 0.0, points=points)


def choose(bank, history, earlier_seen):
    """Next private question or None. Wrong answer -> variant of the same concept."""
    asked = {h["question_id"] for h in history}
    level, _, _, _ = replay(history)
    pool = [q for q in bank if q["id"] not in asked]
    if not pool:
        return None, None
    last_wrong = history[-1] if history and not history[-1]["correct"] else None
    last_type = None
    if history:
        last_q = next((q for q in bank if q["id"] == history[-1]["question_id"]), None)
        last_type = last_q["type"] if last_q else None
    done_by_concept = {}
    for h in history:
        done_by_concept[h["concept"]] = done_by_concept.get(h["concept"], 0) + 1
    types_used = {}
    for h in history:
        q0 = next((x for x in bank if x["id"] == h["question_id"]), None)
        if q0:
            types_used[q0["type"]] = types_used.get(q0["type"], 0) + 1
    variant_of = None
    if last_wrong is not None:
        same = [q for q in pool if q["concept_id"] == last_wrong["concept"]]
        if same:
            pool, variant_of = same, last_wrong["question_id"]

    def key(q):
        return (q["id"] in earlier_seen, abs(q["difficulty"] - level), types_used.get(q["type"], 0), q["type"] == last_type,
                done_by_concept.get(q["concept_id"], 0), q["id"])
    return min(pool, key=key), variant_of


_inflight: dict = {}


async def load_bank(store, settings, chapter, agents=None):
    """Persisted bank for the chapter. A cache miss builds it once: concurrent callers (prewarm, /next, /inline)
    share one in-flight build instead of each calling the LLM."""
    cached = store.load_bank(chapter["id"])
    if cached:
        return json.loads(cached)
    key = chapter["id"]
    task = _inflight.get(key)
    if task is None:
        task = asyncio.ensure_future(_build_bank(store, settings, chapter))
        _inflight[key] = task
        task.add_done_callback(lambda _t, k=key: _inflight.pop(k, None))
    else:
        log.info("quiz bank chapter=%s joining in-flight build", key)
    return await asyncio.shield(task)


async def _build_bank(store, settings, chapter):
    started = time.monotonic()
    concepts = chapter["concepts"]
    built = bank_mod.build_bank(concepts)
    if settings.app_mode == "live":
        try:  # live: LLM questions on top of the deterministic ones
            module = __import__("app.agents.quiz", fromlist=["generate_questions"])
            raw = await module.generate_questions(concepts)
            built += live_questions(raw, concepts)
            log.info("quiz bank chapter=%s live_questions=%s", chapter["id"], len(raw))
        except Exception as exc:
            log.warning("quiz bank chapter=%s live generation failed (%s); using deterministic bank", chapter["id"], type(exc).__name__)
    store.save_bank(chapter["id"], json.dumps(built, ensure_ascii=False))
    log.info("quiz bank chapter=%s size=%s seconds=%.1f", chapter["id"], len(built), time.monotonic() - started)
    return built


async def prewarm(store, settings, record):
    """Generate and store the section's question bank right after the chapter is saved.
    Never raises: on failure the bank is built lazily on the learner's first quiz request."""
    try:
        await load_bank(store, settings, {"id": record["id"], "concepts": record["concepts"]})
        log.info("quiz prewarm chapter=%s ok", record["id"])
    except Exception as exc:
        log.warning("quiz prewarm chapter=%s failed error_type=%s; will build lazily", record.get("id"), type(exc).__name__)


def live_questions(raw, concepts):
    by_id = {c["id"]: c for c in concepts}
    out = []
    for i, r in enumerate(raw, 1):
        c = by_id.get(r["concept_id"])
        if c is None or not 1 <= r["difficulty"] <= 3:
            continue
        spec = {}
        t = r["type"]
        if t == "single" and 2 <= len(r["options"]) <= 6 and 0 <= r["correct_index"] < len(r["options"]):
            spec = {"options": r["options"], "correct_index": r["correct_index"]}
        elif t == "truefalse":
            spec = {"correct_bool": r["correct_bool"]}
        elif t == "ordering" and len(r["items"]) >= 2 and len(set(r["items"])) == len(r["items"]):
            spec = {"items": r["items"]}
        elif t == "matching" and len(r["pairs"]) >= 2:
            spec = {"pairs": [[p["left"], p["right"]] for p in r["pairs"]]}
        elif t == "short" and r["groups"]:
            spec = {"groups": [g["synonyms"] for g in r["groups"]], "pass_ratio": 0.67, "model_answer": r["model_answer"]}
        if spec:
            out.append(bank_mod._mk(f"{c['id']}-L{i}", c, t, r["difficulty"], r["prompt"], spec, r["explanation"]))
    return out


def summarize(bank, history, threshold, attempts_n):
    names = {q["concept_id"]: q["concept_name"] for q in bank}
    per = {}
    for h in history:
        p = per.setdefault(h["concept"], [0, 0])
        p[1] += 1
        p[0] += int(h["correct"])
    concepts = [{"concept_id": c, "concept_name": names.get(c, c), "correct": r, "total": n, "mastered": r == n}
                for c, (r, n) in per.items()]
    total = len(history) or 1
    score = round(sum(h["score"] for h in history) / total, 3)
    level, _, _, best = replay(history)
    prog = progress(history, len(history), bank)
    return Summary(score=score, passed=score >= threshold, pass_threshold=threshold, attempts=attempts_n,
                   points=prog.points, best_combo=best, concepts=concepts,
                   weak_concepts=[c["concept_id"] for c in concepts if not c["mastered"]])


def new_session_id():
    return "s" + uuid4().hex[:12]


def reveal(q, chapter, req_ok_score, correct):
    return SourceRef(page=q["source_page"], section_id=q.get("section_id"), excerpt=q["excerpt"],
                     panel_id=bank_mod.pick_panel(chapter["draft"]["panels"], q))


async def grade_short(q, text, settings):
    rubric = grading.short_rubric(q)
    if settings.app_mode == "live":
        try:
            module = __import__("app.agents.quiz", fromlist=["grade_short_answer"])
            r = await module.grade_short_answer(q["prompt"], rubric["model_answer"], rubric["groups"], text)
            return min(1.0, max(0.0, float(r["score"]))), "llm", r["feedback"], rubric["pass_ratio"]
        except Exception as exc:
            log.warning("quiz short-answer llm grading failed (%s); keyword fallback", type(exc).__name__)
    ratio = grading.keyword_grade(text, rubric)
    return ratio, "keyword", "", rubric["pass_ratio"]


def feedback_text(correct, q, extra=""):
    if correct:
        return ("Nice! " + extra).strip()
    return ("Not quite. " + q["explanation"] + " " + extra).strip()
