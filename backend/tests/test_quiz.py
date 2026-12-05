import json

import pytest

from app.quiz import bank as bank_mod
from app.quiz.grading import keyword_grade
from app.quiz.models import QuizItem
from app.quiz.service import choose, replay


def setup(client, lesson):
    doc = client.post("/api/upload", files={"file": ("lesson.txt", lesson)}).json()
    ch = client.post("/api/generate", json={"document_id": doc["document_id"], "genre": "fantasy", "difficulty": "beginner"}).json()
    return ch


def nxt(client, ch, sid, **kw):
    r = client.post("/api/quiz/next", json={"chapter_id": ch["chapter_id"], "session_id": sid, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def grade(client, ch, qid, sid, **ans):
    r = client.post("/api/quiz/grade", json={"chapter_id": ch["chapter_id"], "question_id": qid, "session_id": sid, **ans})
    assert r.status_code == 200, r.text
    return r.json()


def wrong_answer(q):
    t = q["type"]
    if t == "single": return {"selected_index": (q["correct_index"] + 1) % len(q["options"])}
    if t == "truefalse": return {"selected_bool": not q["correct_bool"]}
    if t == "ordering": return {"order": list(reversed(q["items"]))}
    if t == "matching": return {"pairs": {l: "x" for l, _ in q["pairs"]}}
    return {"text": "zzz"}


def bank_for(ch):
    concepts = [dict(c, section_id=None) for c in ch["concepts"]]
    return bank_mod.build_bank(concepts)


def right_answer(q):
    t = q["type"]
    if t == "single": return {"selected_index": q["correct_index"]}
    if t == "truefalse": return {"selected_bool": q["correct_bool"]}
    if t == "ordering": return {"order": q["items"]}
    if t == "matching": return {"pairs": {l: r for l, r in q["pairs"]}}
    return {"text": q["model_answer"]}


def test_public_item_schema_hides_answers_and_binds_concept(client, lesson):
    ch = setup(client, lesson)
    data = nxt(client, ch, "t1")
    item = data["item"]
    QuizItem.model_validate(item)
    assert item["concept_id"] == "concept_1" and item["source_page"] == 1
    assert item["difficulty"] == 1
    blob = json.dumps(data)
    assert "correct_index" not in blob and "correct_bool" not in blob and "model_answer" not in blob


def test_bank_covers_all_five_types_and_difficulties(client, lesson):
    bank = bank_for(setup(client, lesson))
    assert {q["type"] for q in bank} == {"single", "truefalse", "ordering", "matching", "short"}
    assert {q["difficulty"] for q in bank} == {1, 2, 3}
    for q in bank:
        assert q["concept_id"] and q["source_page"] and q["excerpt"]


def test_all_types_graded_correct_and_wrong_with_source_links(client, lesson):
    ch = setup(client, lesson)
    for q in bank_for(ch):
        ok = grade(client, ch, q["id"], "all-" + q["id"], **right_answer(q))
        assert ok["correct"] is True, q["id"]
        assert ok["source"]["page"] == 1 and ok["source"]["panel_id"].startswith("p")
    wrong = grade(client, ch, "concept_1-e3", "w1", selected_index=0)
    assert wrong["correct"] is False and wrong["points_earned"] == 0
    assert "E = P x t" in wrong["explanation"] and wrong["correct_answer"] == "E = P x t"
    assert wrong["source"]["excerpt"] and wrong["source"]["panel_id"]
    assert grade(client, ch, "concept_1-e2", "w2", selected_bool=False)["correct"] is False
    assert grade(client, ch, "concept_1-e6", "w3", order=["a"])["correct"] is False


def test_short_answer_keyword_fallback():
    rubric = {"groups": [["rate", "how quickly"], ["energy", "total"], ["time", "hour"]], "pass_ratio": 0.67}
    assert keyword_grade("Power is the rate of energy transfer; energy is total over time", rubric) == 1.0
    assert keyword_grade("it is a number", rubric) == 0.0
    assert 0.3 < keyword_grade("power is the rate", rubric) < 0.4


def test_short_answer_via_api_and_empty_rejected(client, lesson):
    ch = setup(client, lesson)
    good = grade(client, ch, "concept_1-e7", "s1", text="Power is the rate energy is transferred, while energy is the total over time.")
    assert good["correct"] and good["grader"] == "keyword"
    bad = grade(client, ch, "concept_1-e7", "s2", text="no idea")
    assert not bad["correct"]
    r = client.post("/api/quiz/grade", json={"chapter_id": ch["chapter_id"], "question_id": "concept_1-e7", "session_id": "s3", "text": "  "})
    assert r.status_code == 422


def test_adaptive_difficulty_up_after_streak_and_variant_after_miss(client, lesson):
    ch = setup(client, lesson)
    bank = {q["id"]: q for q in bank_for(ch)}
    sid, levels = "ad", []
    for _ in range(2):  # two right in a row -> level 2
        data = nxt(client, ch, sid)
        levels.append(data["item"]["difficulty"])
        grade(client, ch, data["item"]["id"], sid, **right_answer(bank[data["item"]["id"]]))
    third = nxt(client, ch, sid)
    assert levels == [1, 1] and third["progress"]["level"] == 2 and third["item"]["difficulty"] == 2
    assert third["progress"]["combo"] == 2
    q = bank[third["item"]["id"]]
    wrong = wrong_answer(q)
    assert grade(client, ch, q["id"], sid, **wrong)["correct"] is False
    variant = nxt(client, ch, sid)
    assert variant["item"]["variant_of"] == q["id"] and variant["item"]["concept_id"] == "concept_1"
    assert variant["item"]["id"] != q["id"] and variant["progress"]["combo"] == 0


def test_replay_levels():
    up = [{"correct": True, "difficulty": 1}] * 4
    assert replay(up)[0] == 3
    down = up + [{"correct": False}, {"correct": False}]
    assert replay(down)[0] == 2


def test_session_summary_pass_fail_retry_uses_new_questions(client, lesson):
    ch = setup(client, lesson)
    bank = {q["id"]: q for q in bank_for(ch)}
    first = []
    for _ in range(5):
        data = nxt(client, ch, "a1", max_questions=5)
        first.append(data["item"]["id"])
        grade(client, ch, data["item"]["id"], "a1", **right_answer(bank[data["item"]["id"]]))
    done = nxt(client, ch, "a1", max_questions=5)
    assert done["done"] and done["summary"]["passed"] and done["summary"]["score"] == 1.0
    assert done["summary"]["pass_threshold"] == 0.7 and done["summary"]["attempts"] == 1
    assert done["summary"]["best_combo"] == 5 and done["summary"]["points"] > 0
    # Retry: a new session with retry=True prefers unseen variants; all-wrong fails the 70% bar.
    second = []
    for _ in range(5):
        data = nxt(client, ch, "a2", max_questions=5, retry=True)
        second.append(data["item"]["id"])
        grade(client, ch, data["item"]["id"], "a2", **wrong_answer(bank[data["item"]["id"]]))
    assert len(set(second) - set(first)) >= 4
    done2 = nxt(client, ch, "a2", max_questions=5, retry=True)
    assert done2["done"] and not done2["summary"]["passed"] and done2["summary"]["attempts"] == 2
    assert done2["summary"]["weak_concepts"] == ["concept_1"]
    lenient = nxt(client, ch, "a2", max_questions=5, retry=True, pass_threshold=0.0)
    assert lenient["summary"]["passed"] is True


def test_inline_checks_are_practice_only(client, lesson):
    ch = setup(client, lesson)
    items = client.post("/api/quiz/inline", json={"chapter_id": ch["chapter_id"], "concept_id": "concept_1"}).json()["items"]
    assert 1 <= len(items) <= 2 and all(i["type"] in ("single", "truefalse") for i in items)
    q = next(q for q in bank_for(ch) if q["id"] == items[0]["id"])
    r = grade(client, ch, q["id"], "ignored", practice=True, **right_answer(q))
    assert r["correct"] and r["progress"] is None and r["points_earned"] == 0 and r["session_id"] == "practice"


def test_review_questions_from_earlier_chapter_are_mixed_in(client, lesson):
    a, b = setup(client, lesson), setup(client, lesson)
    ids = []
    for _ in range(5):
        data = nxt(client, b, "rv", review_chapter_ids=[a["chapter_id"]])
        ids.append(data["item"]["id"])
    # nothing answered yet, so only the first question is served; answer sequentially to reach the review slot
    bank = {q["id"]: q for q in bank_for(b)}
    sid, served = "rv2", []
    for _ in range(5):
        item = nxt(client, b, sid, review_chapter_ids=[a["chapter_id"]])["item"]
        served.append(item["id"])
        qid = item["id"]
        q = bank.get(qid) or bank[qid.split("_", 2)[2]]
        grade(client, b, qid, sid, **right_answer(q))
    reviews = [s for s in served if s.startswith("r_")]
    assert reviews and a["chapter_id"].replace("-", "") in reviews[0]


def test_attempts_recorded_and_legacy_answer_enriched(client, lesson):
    ch = setup(client, lesson)
    ch_id = ch["chapter_id"]
    legacy = client.post("/api/answer", json={"chapter_id": ch_id, "quiz_id": "q1", "selected_index": 0}).json()
    assert legacy["correct"] is False and {"correct", "feedback", "mastery", "next_chapter"} <= legacy.keys()
    assert legacy["concept_id"] == "concept_1" and legacy["source_page"] == 1 and legacy["panel_id"]
    assert "800 Wh" in legacy["explanation"]
    grade(client, ch, "concept_1-e1", "rec", selected_index=0)
    store = client.app.state.database
    from app.quiz.store import QuizStore
    rows = QuizStore(store).attempts("anonymous", ch_id)
    assert [(r["question_id"], r["correct"]) for r in rows] == [("q1", False), ("concept_1-e1", True)]


def test_bad_requests(client, lesson):
    ch = setup(client, lesson)
    assert client.post("/api/quiz/grade", json={"chapter_id": ch["chapter_id"], "question_id": "nope"}).status_code in (404, 422)
    assert client.post("/api/quiz/grade", json={"chapter_id": ch["chapter_id"], "question_id": "concept_1-e1"}).status_code == 422
    assert client.post("/api/quiz/next", json={"chapter_id": ch["chapter_id"], "bogus": 1}).status_code == 422


def test_generic_bank_for_other_concepts():
    concept = {"id": "c9", "name": "Photosynthesis", "explanation": "Plants convert light energy into chemical energy stored in glucose.",
               "source_page": 3, "source_excerpt": "Plants convert light energy into chemical energy.", "section_id": "s2"}
    others = [dict(concept, id=f"c{i}", name=f"N{i}") for i in range(2)]
    bank = bank_mod.build_bank([concept] + others)
    mine = [q for q in bank if q["concept_id"] == "c9"]
    assert {q["type"] for q in mine} == {"truefalse", "short", "single"}
    assert all(q["section_id"] == "s2" and q["source_page"] == 3 for q in mine)


def test_retry_rounds_never_repeat_questions_and_log_variants(client, lesson, caplog):
    ch = setup(client, lesson)
    bank = {q["id"]: q for q in bank_for(ch)}
    seen = []
    for rnd in range(4):
        sid, ids = f"rt{rnd}", []
        for _ in range(5):
            item = nxt(client, ch, sid, max_questions=5, retry=True)["item"]
            ids.append(item["id"])
            q = bank.get(item["id"]) or private_variant(client, ch, item["id"])
            grade(client, ch, item["id"], sid, **wrong_answer(q))
        assert len(set(ids)) == 5
        assert not set(ids) & set(seen), f"round {rnd} repeated {set(ids) & set(seen)}"
        seen += ids
    assert any("degraded_to_repeats=False" in r.getMessage() for r in caplog.records if "quiz retry" in r.getMessage())


def private_variant(client, ch, qid):
    from app.quiz.store import QuizStore
    import json
    raw = QuizStore(client.app.state.database).load_bank(ch["chapter_id"])
    return next(q for q in json.loads(raw) if q["id"] == qid)


def test_variants_for_generic_concepts_are_valid():
    concepts = [{"id": f"c{i}", "name": f"Name {i}", "explanation": f"Explanation about topic number {i} with several useful words",
                 "source_page": i, "source_excerpt": ex}
                for i, ex in enumerate(["The mitochondria produce chemical energy through respiration.",
                                        "Photosynthesis converts sunlight into glucose inside chloroplasts.",
                                        "Ribosomes assemble proteins following messenger instructions."], 1)]
    bank = bank_mod.build_bank(concepts)
    v1, v2 = bank_mod.make_variants(bank, concepts, 1), bank_mod.make_variants(bank, concepts, 2)
    ids = [q["id"] for q in bank + v1 + v2]
    assert len(ids) == len(set(ids))
    for q in v1:
        if q["type"] == "single":
            assert 0 <= q["correct_index"] < len(q["options"]) and len(set(q["options"])) == len(q["options"])
    orig = {q["id"]: q for q in bank}
    reshuffled = [q for q in v1 if q["id"].rsplit("-v", 1)[0] in orig and q["type"] == "single"]
    for q in reshuffled:
        base = orig[q["id"].rsplit("-v", 1)[0]]
        assert q["options"][q["correct_index"]] == base["options"][base["correct_index"]]
    assert any(q["id"].endswith("c") for q in v1)  # cloze with moved blank


def test_bank_exists_as_soon_as_the_chapter_is_generated(client, lesson):
    from app.quiz.store import QuizStore
    ch = setup(client, lesson)
    raw = QuizStore(client.app.state.database).load_bank(ch["chapter_id"])  # no /api/quiz request has happened yet
    assert raw and len(json.loads(raw)) >= 8
    assert client.post("/api/quiz/inline", json={"chapter_id": ch["chapter_id"]}).json()["items"]


def test_prewarm_failure_never_blocks_the_chapter_and_falls_back_to_lazy(client, lesson, monkeypatch):
    from app.quiz import service
    from app.quiz.store import QuizStore

    async def boom(*a, **k):
        raise RuntimeError("llm down")
    monkeypatch.setattr(service, "_build_bank", boom)
    ch = setup(client, lesson)                                     # chapter still published
    assert ch["chapter_id"]
    assert QuizStore(client.app.state.database).load_bank(ch["chapter_id"]) is None
    monkeypatch.undo()                                             # lazy path builds it on the first quiz request
    assert nxt(client, ch, "lazy")["item"]["id"]
    assert QuizStore(client.app.state.database).load_bank(ch["chapter_id"])


def test_concurrent_bank_builds_share_one_generation(monkeypatch):
    import asyncio
    from app.quiz import service
    calls = []

    class Store:
        saved = None
        def load_bank(self, _id): return self.saved

    async def slow(store, settings, chapter):
        calls.append(chapter["id"])
        await asyncio.sleep(0.05)
        store.saved = "[]"
        return []
    monkeypatch.setattr(service, "_build_bank", slow)

    async def run():
        chapter, store = {"id": "c1", "concepts": []}, Store()
        return await asyncio.gather(*[service.load_bank(store, None, chapter) for _ in range(5)])
    asyncio.run(run())
    assert calls == ["c1"]
