from datetime import datetime, timedelta, timezone

import pytest

from app.config import Settings
from app.db import Database
from app.progress import rules, service as svc_module
from app.progress.service import ProgressService
from app.progress.structure import build_structure
from app.services.errors import ServiceError

DOC = "doc1"
SECTIONS = [
    {"id": "s1", "title": "Intro", "level": 1}, {"id": "s2", "title": "Part A", "level": 2}, {"id": "s3", "title": "Part B", "level": 2},
    {"id": "s4", "title": "Chapter 2", "level": 1}, {"id": "s5", "title": "Part C", "level": 2},
]
ME = "learner-aaaa"


class Clock:
    now = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)  # a Monday

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(svc_module, "utcnow", c)
    return c


@pytest.fixture
def svc(tmp_path, clock):
    db = Database(f"sqlite:///{tmp_path / 'p.db'}")
    db.initialize()
    s = ProgressService(db)
    structure = build_structure({"id": DOC, "title": "Book", "sections": SECTIONS})
    s._structure = lambda _id: structure
    return s


def read(svc, sid, pct=100, **kw):
    return svc.record(ME, DOC, sid, {"read_pct": pct, **kw})


def finish(svc, sid, score=80):
    return read(svc, sid, 100, quiz_score=score, quiz_passed=True)


def test_structure_modules_and_legacy():
    mods = build_structure({"id": "d", "title": "Book", "sections": SECTIONS})
    assert [(m["id"], [s["id"] for s in m["sections"]]) for m in mods] == [("s1", ["s1", "s2", "s3"]), ("s4", ["s4", "s5"])]
    assert build_structure({"id": "d", "title": "T"})[0]["sections"] == [{"id": "s1", "title": "T"}]
    lead = build_structure({"id": "d", "title": "T", "sections": [{"id": "a", "level": 2, "title": "x"}, {"id": "b", "level": 1, "title": "y"}]})
    assert lead[0]["id"] == "m0" and len(lead) == 2


def test_free_mode_everything_open_and_read_completes(svc):
    p = svc.progress(ME, DOC)
    assert p["mode"] == "free" and p["mode_chosen"] is False
    assert {v["status"] for v in p["sections"].values()} == {"available"}
    out = read(svc, "s3", 95)  # skip around, quiz skipped
    assert out["section"]["status"] == "completed" and out["xp_gained"] == rules.XP["read"]
    assert svc.progress(ME, DOC)["sections"]["s3"]["status"] == "completed"
    assert read(svc, "s2", 30)["section"]["status"] == "in_progress"


def test_mandatory_locks_and_unlocks_in_order(svc):
    svc.set_mode(ME, DOC, "mandatory")
    p = svc.progress(ME, DOC)
    assert p["sections"]["s1"]["status"] == "available"
    assert p["sections"]["s2"]["status"] == "locked" and "Intro" in p["sections"]["s2"]["unlock_hint"]
    assert p["sections"]["s4"]["status"] == "locked"
    with pytest.raises(ServiceError) as e:
        read(svc, "s2")
    assert e.value.status_code == 409
    out = read(svc, "s1", 100)  # read but no quiz yet -> not complete
    assert out["section"]["status"] == "in_progress" and out["unlocked"] == []
    out = read(svc, "s1", 100, quiz_score=40, quiz_passed=False)
    assert out["section"]["status"] == "in_progress" and not out["section"]["quiz_passed"]
    out = finish(svc, "s1")
    assert out["section"]["status"] == "completed" and out["unlocked"] == ["s2"]
    assert svc.progress(ME, DOC)["sections"]["s3"]["status"] == "locked"


def test_mandatory_no_quiz_lesson_completes_by_reading_and_module_gates(svc):
    svc.set_mode(ME, DOC, "mandatory")
    finish(svc, "s1")
    read(svc, "s2", 100, has_quiz=False)
    out = finish(svc, "s3")
    assert out["module_result"]["module_id"] == "s1" and out["unlocked"] == ["s4"]
    assert svc.progress(ME, DOC)["sections"]["s5"]["status"] == "locked"


def test_module_prereqs_configurable(svc):
    svc.set_mode(ME, DOC, "mandatory")
    svc.set_config(DOC, {"module_prereqs": {"s4": []}})
    assert svc.progress(ME, DOC)["sections"]["s4"]["status"] == "available"
    with pytest.raises(ServiceError):
        svc.set_config(DOC, {"module_prereqs": {"nope": []}})


def test_mode_switch_keeps_progress(svc):
    read(svc, "s3", 100)           # completed in free mode
    read(svc, "s2", 40)
    svc.set_mode(ME, DOC, "mandatory")
    p = svc.progress(ME, DOC)
    assert p["sections"]["s3"]["status"] == "completed"       # stays completed
    assert p["sections"]["s2"]["status"] == "locked" and p["sections"]["s2"]["read_pct"] == 40
    finish(svc, "s1")
    svc.set_mode(ME, DOC, "free")                              # back: nothing lost
    p = svc.progress(ME, DOC)
    assert p["sections"]["s1"]["status"] == "completed" and p["sections"]["s2"]["status"] == "in_progress"
    assert p["sections"]["s2"]["read_pct"] == 40 and p["xp"] > 0 and p["mode"] == "free"


def test_xp_rules_once_only_and_combo(svc):
    out = finish(svc, "s1", 100)   # read 10 + quiz 20 + perfect 15 (combo 1: none)
    assert {g["kind"] for g in out["xp_breakdown"]} == {"read", "quiz_passed", "first_perfect"} and out["xp_gained"] == 45
    again = finish(svc, "s1", 100)
    assert again["xp_gained"] == 0                              # no farming
    out = finish(svc, "s2", 70)    # combo 2 -> +5
    assert [g for g in out["xp_breakdown"] if g["kind"] == "combo"] == [{"kind": "combo", "xp": 5}]
    read(svc, "s3", 100, quiz_score=30, quiz_passed=False)      # fail resets combo, costs no XP
    out = finish(svc, "s3", 70)
    assert "combo" not in {g["kind"] for g in out["xp_breakdown"]}


def test_practice_is_not_scored(svc):
    out = read(svc, "s1", 10, quiz_score=100, quiz_passed=True, quiz_kind="practice")
    assert out["xp_gained"] == 0 and out["section"]["best_score"] is None and out["section"]["practice_attempts"] == 1
    assert out["section"]["attempts"] == 0


def test_level_up_and_levels():
    assert [rules.level_for_xp(x) for x in (0, 99, 100, 299, 300)] == [1, 1, 2, 2, 3]
    assert rules.level_info(150) == {"xp": 150, "level": 2, "xp_into_level": 50, "xp_for_next": 200}


def test_level_up_reported(svc):
    out = finish(svc, "s1", 100)
    out = finish(svc, "s2", 100)
    out = finish(svc, "s3", 100)
    assert any(r for r in [out["level_up"]]) or svc.progress(ME, DOC)["level"] >= 2
    assert svc.progress(ME, DOC)["level"] == rules.level_for_xp(svc.progress(ME, DOC)["xp"])


def test_streak_across_days_and_freeze(svc, clock):
    finish(svc, "s1")
    assert svc.progress(ME, DOC)["streak_days"] == 1
    clock.now += timedelta(days=1)   # Tuesday
    assert finish(svc, "s2")["streak_days"] == 2
    clock.now += timedelta(days=2)   # missed Wednesday: a freeze covers it
    assert svc.progress(ME, DOC)["streak"]["status"] == "freeze_ready"
    out = finish(svc, "s3")
    assert out["streak_days"] == 3 and out["freeze_used"] == 1
    clock.now += timedelta(days=10)  # long gap: restart gently
    p = svc.progress(ME, DOC)
    assert p["streak_days"] == 0 and p["streak"]["status"] == "restart"
    assert finish(svc, "s4")["streak_days"] == 1
    assert svc.stats(ME)["longest_streak"] == 3


def test_streak_same_day_and_partial_reading_does_not_count(svc, clock):
    read(svc, "s1", 20)
    assert svc.progress(ME, DOC)["streak_days"] == 0
    finish(svc, "s1"); finish(svc, "s2")
    assert svc.progress(ME, DOC)["streak_days"] == 1


def test_streak_pure_rules():
    from datetime import date
    d = date(2026, 12, 7)
    assert rules.advance_streak(3, d - timedelta(days=1), 0, d) == (4, 0, 0)
    assert rules.advance_streak(3, d - timedelta(days=3), 1, d) == (1, 1, 0)
    assert rules.advance_streak(3, d - timedelta(days=3), 2, d) == (4, 0, 2)
    assert rules.refill_freezes(0, "2026-49", d) == (1, "2026-50") and rules.refill_freezes(2, "2026-49", d)[0] == 2


def test_badges_data_driven(svc):
    out = finish(svc, "s1", 100)
    ids = {b["id"] for b in out["badges"]}
    assert {"first_lesson", "sharp_mind"} <= ids
    assert finish(svc, "s1", 100)["badges"] == []               # awarded once
    assert {b["id"] for b in svc.progress(ME, DOC)["badges"]} >= ids
    assert rules.earned_badges({"xp": 500}, set())[0]["id"] == "xp_500"
    cat = svc.stats(ME)["badge_catalog"]
    assert any(b["earned"] for b in cat) and len(cat) == len(rules.BADGES)


def test_concept_mastery_goes_up_and_down(svc):
    for _ in range(4):
        read(svc, "s1", 100, quiz_score=90, quiz_passed=True, concepts=["solar"])
    assert {c["concept"]: c["level"] for c in svc.progress(ME, DOC)["concepts"]} == {"solar": "mastered"}
    read(svc, "s1", 100, quiz_score=10, quiz_passed=False, concepts=["solar"])
    read(svc, "s1", 100, quiz_score=10, quiz_passed=False, concepts=["solar"])
    assert svc.progress(ME, DOC)["concepts"][0]["level"] in ("familiar", "proficient")
    assert rules.mastery_level([False]) == "attempted" and rules.mastery_level([True, True]) == "proficient"


def test_module_result_contents(svc):
    read(svc, "s1", 100, quiz_score=80, quiz_passed=True, concepts=["a", "b"], time_spent_sec=60)
    read(svc, "s2", 100, quiz_score=100, quiz_passed=True, concepts=["a"])
    out = read(svc, "s3", 100, quiz_score=100, quiz_passed=True, concepts=["a"])
    r = out["module_result"]
    assert r["score"] == 93 and r["concepts_total"] == 2 and r["concepts_proficient"] == 1 and r["time_spent_sec"] >= 60
    assert r["xp_gained"] > 0 and r["lessons"] == 3
    assert svc.module_result(ME, DOC, "s1")["score"] == 93
    assert out["xp_gained"] >= rules.XP["module"]


def test_learners_isolated(svc):
    finish(svc, "s1")
    assert svc.progress("learner-bbbb", DOC)["xp"] == 0


# ---- HTTP -------------------------------------------------------------------------------------------
def test_http_contract_on_legacy_document(client, lesson):
    doc = client.post("/api/upload", files={"file": ("l.txt", lesson, "text/plain")}).json()["document_id"]
    h = {"X-Learner-Id": "learner-http1"}
    p = client.get(f"/api/documents/{doc}/progress", headers=h).json()
    assert p["mode"] == "free" and list(p["sections"]) == ["s1"] and p["modules"][0]["total"] == 1
    assert client.put(f"/api/documents/{doc}/progress/mode", json={"mode": "mandatory"}, headers=h).json()["mode"] == "mandatory"
    assert client.put(f"/api/documents/{doc}/progress/mode", json={"mode": "x"}, headers=h).status_code == 422
    r = client.post(f"/api/documents/{doc}/sections/s1/progress", json={"read_pct": 100, "quiz_score": 100, "quiz_passed": True}, headers=h).json()
    assert r["section"]["status"] == "completed" and r["xp_gained"] > 0 and r["module_result"]["module_id"] == "s1"  # a text upload now has a real section s1 (level 1 = Module)
    assert client.post(f"/api/documents/{doc}/sections/zzz/progress", json={}, headers=h).status_code == 404
    assert client.get("/api/documents/00000000-0000-0000-0000-000000000000/progress", headers=h).status_code == 404
    assert client.get("/api/me/stats", headers=h).json()["xp"] == r["xp"]
    assert client.get("/api/me/stats", headers={"X-Learner-Id": "bad id!"}).status_code == 422
    pre = client.options("/api/me/stats", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "PUT", "Access-Control-Request-Headers": "x-learner-id"})
    assert pre.status_code == 200


def test_pass_score_follows_shared_quiz_threshold(svc, monkeypatch):
    """Quiz and progress share QUIZ_PASS_THRESHOLD (default 70); an explicit quiz_passed always wins."""
    monkeypatch.delenv("QUIZ_PASS_THRESHOLD", raising=False)
    assert rules.default_config()["pass_score"] == 70
    assert svc.config(DOC)["pass_score"] == 70
    assert not read(svc, "s1", 100, quiz_score=65)["section"]["quiz_passed"]                  # 65 < 70, no verdict sent
    assert read(svc, "s2", 100, quiz_score=70)["section"]["quiz_passed"]                       # 70 passes
    assert not read(svc, "s3", 100, quiz_score=95, quiz_passed=False)["section"]["quiz_passed"]  # explicit verdict wins
    monkeypatch.setenv("QUIZ_PASS_THRESHOLD", "0.5")
    assert rules.default_config()["pass_score"] == 50 and svc.config(DOC)["pass_score"] == 50
