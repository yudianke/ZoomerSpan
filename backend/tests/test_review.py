from datetime import datetime, timedelta, timezone

import pytest

from app.progress import service as progress_module
from app.review import scheduler, sources
from app.review.service import NEW_PER_DAY, local_day_bounds

ME = "learner-review1"
H = {"X-Learner-Id": ME, "X-Timezone": "UTC"}


class Clock:
    now = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(progress_module, "utcnow", c)
    return c


def setup(client, lesson, quiz_user=ME):
    doc = client.post("/api/upload", files={"file": ("lesson.txt", lesson)}).json()
    ch = client.post("/api/generate", json={"document_id": doc["document_id"], "genre": "fantasy", "difficulty": "beginner"}).json()
    return doc["document_id"], ch


def learn(client, doc, ch, user=ME, miss=False):
    """The learner finishes the lesson: progress with concept names, and one quiz answer."""
    names = [c["name"] for c in ch["concepts"]]
    r = client.post(f"/api/documents/{doc}/sections/s1/progress", headers=H, json={"read_pct": 100, "quiz_score": 100, "quiz_passed": True, "concepts": names})
    assert r.status_code == 200, r.text
    nxt = client.post("/api/quiz/next", json={"chapter_id": ch["chapter_id"], "session_id": "rv1"}, headers=H).json()
    q = nxt["item"]
    ans = {"selected_index": 99} if miss and q["type"] == "single" else {"text": "zzz"} if q["type"] == "short" else {"selected_bool": True} if q["type"] == "truefalse" else {"selected_index": 0}
    client.post("/api/quiz/grade", json={"chapter_id": ch["chapter_id"], "question_id": q["id"], "session_id": "rv1", **ans}, headers=H)


def queue(client, doc=None, **kw):
    r = client.get("/api/review/queue", params={"document_id": doc} if doc else {}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------- scheduling algorithm ----------------
def test_parse_grade_accepts_names_and_numbers():
    assert [scheduler.parse_grade(v) for v in ("again", "Hard", "good", "easy", 1, 4, "3")] == [1, 2, 3, 4, 1, 4, 3]
    for bad in (0, 5, "meh", True, None):
        with pytest.raises(ValueError):
            scheduler.parse_grade(bad)


def test_intervals_grow_with_grade_and_with_repetition():
    now = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
    first = {g: scheduler.review(scheduler.new_memory(now), g, now) for g in (1, 2, 3, 4)}
    days = {g: (m.due - now).total_seconds() / 86400 for g, m in first.items()}
    assert days[1] <= days[2] <= days[3] < days[4]
    assert days[1] >= 1 - 1e-6  # daily app: a miss is retried tomorrow, never later today
    memory, when = first[3], first[3].due
    gaps = []
    for _ in range(3):
        memory = scheduler.review(memory, 3, when)
        gaps.append((memory.due - when).days)
        when = memory.due
    assert gaps == sorted(gaps) and gaps[-1] > gaps[0]  # spacing expands while recall succeeds


def test_a_lapse_shrinks_the_interval():
    now = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
    m = scheduler.review(scheduler.new_memory(now), 3, now)
    for _ in range(3):
        m = scheduler.review(m, 3, m.due)
    grown = (m.due - m.last_review).days
    lapsed = scheduler.review(m, 1, m.due)
    assert (lapsed.due - lapsed.last_review).days < grown and lapsed.stability < m.stability


def test_retrievability_decays_over_time():
    now = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
    m = scheduler.review(scheduler.new_memory(now), 3, now)
    assert scheduler.retrievability(scheduler.new_memory(now), now) is None
    assert scheduler.retrievability(m, m.due) == pytest.approx(0.9, abs=0.02)
    assert scheduler.retrievability(m, m.due + timedelta(days=30)) < scheduler.retrievability(m, m.due + timedelta(days=3)) < 0.9


def test_local_day_bounds_follow_the_learner_timezone():
    now = datetime(2026, 12, 7, 3, 30, tzinfo=timezone.utc)  # still Dec 6 evening in New York
    start, end = local_day_bounds(now, "America/New_York")
    assert start == datetime(2026, 12, 6, 5, tzinfo=timezone.utc) and end - start == timedelta(days=1)
    assert local_day_bounds(now, "Not/AZone")[0] == datetime(2026, 12, 7, tzinfo=timezone.utc)


def test_concept_cards_only_for_learned_concepts():
    known = [{"id": "a", "name": "Power", "aliases": ["watt rate"], "definition": "Rate of energy transfer", "page": 2, "section_id": "s1"},
             {"id": "b", "name": "Entropy", "aliases": [], "definition": "Disorder", "page": 9, "section_id": "s2"},
             {"id": "c", "name": "Nothing", "aliases": [], "definition": None, "page": 1, "section_id": "s1"}]
    cards = sources.concept_cards(known, {"watt rate"}, set())
    assert [c["concept"] for c in cards] == ["Power"] and cards[0]["back"]["text"] == "Rate of energy transfer"
    assert [c["concept"] for c in sources.concept_cards(known, set(), {"s2"})] == ["Entropy"]


# ---------------- due queue ----------------
def test_queue_is_empty_until_something_is_learned(client, lesson, clock):
    doc, _ = setup(client, lesson)
    q = queue(client, doc)
    assert q["due_count"] == 0 and q["cards"] == []


def test_queue_builds_cards_from_three_sources(client, lesson, clock):
    doc, ch = setup(client, lesson)
    learn(client, doc, ch)
    q = queue(client, doc)
    kinds = {c["kind"] for c in q["cards"]}
    assert kinds == {"concept", "quiz", "panel"}
    assert q["due_count"] == len(q["cards"]) and all(c["is_new"] for c in q["cards"])
    concept = next(c for c in q["cards"] if c["kind"] == "concept")
    assert concept["front"]["text"] and concept["back"]["text"] and concept["document_id"] == doc
    again = queue(client, doc)  # idempotent: no duplicate cards on the next request
    assert sorted(c["id"] for c in again["cards"]) == sorted(c["id"] for c in q["cards"])


def test_quiz_cards_ignore_attempts_of_other_learners(client, lesson, clock):
    doc, ch = setup(client, lesson)
    client.post("/api/quiz/grade", json={"chapter_id": ch["chapter_id"], "question_id": "concept_1-e1", "session_id": "x", "selected_index": 0},
                headers={"X-Learner-Id": "learner-other-01"})
    assert "quiz" not in {c["kind"] for c in queue(client, doc)["cards"]}


def test_quiz_card_does_not_leak_private_answer_fields(client, lesson, clock):
    doc, ch = setup(client, lesson)
    learn(client, doc, ch)
    card = next(c for c in queue(client, doc)["cards"] if c["kind"] == "quiz")
    assert "correct_index" not in str(card) and card["back"]["text"]


def test_answer_reschedules_and_removes_card_from_today(client, lesson, clock):
    doc, ch = setup(client, lesson)
    learn(client, doc, ch)
    q = queue(client, doc)
    card = q["cards"][0]
    r = client.post(f"/api/review/{card['id']}/answer", json={"grade": "good"}, headers=H)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["correct"] and out["remaining"] == q["due_count"] - 1 and out["interval_days"] >= 1
    assert card["id"] not in [c["id"] for c in queue(client, doc)["cards"]]
    assert client.post(f"/api/review/{card['id']}/answer", json={"grade": "good"}, headers=H).status_code == 409  # not due again


def test_card_comes_back_when_due_and_again_counts_as_lapse(client, lesson, clock):
    doc, ch = setup(client, lesson)
    learn(client, doc, ch)
    card = queue(client, doc)["cards"][0]
    out = client.post(f"/api/review/{card['id']}/answer", json={"grade": "easy"}, headers=H).json()
    clock.now += timedelta(days=out["interval_days"] + 0.01)
    back = next(c for c in queue(client, doc)["cards"] if c["id"] == card["id"])
    assert not back["is_new"] and back["reps"] == 1 and back["retrievability"] is not None
    client.post(f"/api/review/{card['id']}/answer", json={"grade": "again"}, headers=H)
    clock.now += timedelta(days=2)
    assert next(c for c in queue(client, doc)["cards"] if c["id"] == card["id"])["lapses"] == 1


def test_new_cards_are_capped_per_day(client, lesson, clock, monkeypatch):
    import app.review.service as svc_module
    monkeypatch.setattr(svc_module, "NEW_PER_DAY", 2)
    doc, ch = setup(client, lesson)
    learn(client, doc, ch)
    q = queue(client, doc)
    assert q["due_count"] == 2
    for card in q["cards"]:
        client.post(f"/api/review/{card['id']}/answer", json={"grade": "good"}, headers=H)
    assert queue(client, doc)["due_count"] == 0  # budget used up today ...
    clock.now += timedelta(days=1)
    assert queue(client, doc)["due_count"] == 2  # ... two more new cards come tomorrow (the cap again), the reviewed ones later
    assert NEW_PER_DAY == 15


def test_other_learner_cannot_answer_my_card(client, lesson, clock):
    doc, ch = setup(client, lesson)
    learn(client, doc, ch)
    card = queue(client, doc)["cards"][0]
    r = client.post(f"/api/review/{card['id']}/answer", json={"grade": 3}, headers={"X-Learner-Id": "someone-else-1"})
    assert r.status_code == 404
    assert client.post(f"/api/review/{card['id']}/answer", json={"grade": 9}, headers=H).status_code == 422
    assert client.get("/api/review/queue", headers={"X-Learner-Id": "x"}).status_code == 422


# ---------------- progress link ----------------
def test_answers_feed_xp_mastery_and_streak(client, lesson, clock):
    doc, ch = setup(client, lesson)
    learn(client, doc, ch)
    before = client.get("/api/me/stats", headers=H).json()
    clock.now += timedelta(days=1)  # next day: the streak needs a review to continue
    cards = queue(client, doc)["cards"]
    concept_card = next(c for c in cards if c["kind"] == "concept")
    out = client.post(f"/api/review/{concept_card['id']}/answer", json={"grade": "good"}, headers=H).json()
    assert out["xp_gained"] == 4 and out["xp"] == before["xp"] + 4
    assert out["streak_days"] == before["streak_days"] + 1  # a review keeps the streak going
    after = client.get("/api/me/stats", headers=H).json()
    assert after["xp"] == out["xp"] and after["streak_days"] == out["streak_days"]
    prog = client.get(f"/api/documents/{doc}/progress", headers=H).json()
    level = next(c["level"] for c in prog["concepts"] if c["concept"].casefold() == concept_card["concept"].casefold())
    assert level == out["concept"]["level"]


def test_again_earns_no_xp_and_lowers_mastery(client, lesson, clock):
    doc, ch = setup(client, lesson)
    learn(client, doc, ch)
    cards = queue(client, doc)["cards"]
    card = next(c for c in cards if c["kind"] == "concept")
    levels = []
    for grade in ("good", "good", "again", "again"):
        out = client.post(f"/api/review/{card['id']}/answer", json={"grade": grade}, headers=H)
        assert out.status_code == 200, out.text
        data = out.json()
        levels.append(data["concept"]["level"])
        if grade == "again":
            assert data["xp_gained"] == 0 and data["correct"] is False
        clock.now = datetime.fromisoformat(data["next_due"])  # wait until it is due again
    assert levels[-1] != "mastered" and levels[1] in ("proficient", "mastered")


def test_review_creates_streak_for_a_fresh_learner_and_xp_events(client, lesson, clock):
    doc, ch = setup(client, lesson)
    learn(client, doc, ch)
    other = {"X-Learner-Id": "learner-fresh1", "X-Timezone": "UTC"}
    client.post(f"/api/documents/{doc}/sections/s1/progress", headers=other, json={"read_pct": 100, "quiz_passed": True, "concepts": [c["name"] for c in ch["concepts"]]})
    cards = client.get("/api/review/queue", params={"document_id": doc}, headers=other).json()["cards"]
    out = client.post(f"/api/review/{cards[0]['id']}/answer", json={"grade": "easy"}, headers=other).json()
    assert out["xp_gained"] == 5 and out["streak_days"] >= 1


# ---------------- stats ----------------
def test_stats_report_due_tomorrow_and_retention(client, lesson, clock):
    doc, ch = setup(client, lesson)
    learn(client, doc, ch)
    cards = queue(client, doc)["cards"]
    for card in cards:
        client.post(f"/api/review/{card['id']}/answer", json={"grade": "good" if card["kind"] != "panel" else "again"}, headers=H)
    st = client.get("/api/review/stats", params={"document_id": doc}, headers=H).json()
    assert st["total_cards"] == len(cards) and st["due_count"] == 0 and st["reviewed_today"] == len(cards)
    assert st["algorithm"].startswith("FSRS") and 0 < st["retention_7d"] < 1
    assert sum(st["forecast_7d"]) >= 1 and st["tomorrow_count"] == st["forecast_7d"][0]
    assert st["level"] >= 1 and st["by_kind"]["concept"] >= 1
    assert client.get("/api/review/stats", headers=H).json()["total_cards"] == st["total_cards"]  # all documents
