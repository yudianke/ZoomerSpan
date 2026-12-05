from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.auth.models import AuthSession, User
from app.auth.ratelimit import RateLimiter
from app.config import Settings
from app.main import create_app

PW = "correct horse battery"
ANON = "l-anon00000001"


@pytest.fixture
def auth_settings(tmp_path):
    return Settings(database_url=f"sqlite:///{tmp_path / 'auth.db'}", media_dir=tmp_path / "media",
                    agent_cache_dir=tmp_path / "cache", agent_cache_enabled=False, assets_dir=tmp_path / "assets",
                    auth_enabled=True, auth_login_max_attempts=3)


@pytest.fixture
def auth_client(auth_settings):
    with TestClient(create_app(auth_settings)) as client:
        yield client


def register(client, email="Ann@Example.com", password=PW, **kw):
    return client.post("/api/auth/register", json={"email": email, "password": password}, **kw)


def login(client, email="ann@example.com", password=PW, **kw):
    return client.post("/api/auth/login", json={"email": email, "password": password}, **kw)


def upload(client, lesson, **kw):
    return client.post("/api/upload", files={"file": ("l.txt", lesson, "text/plain")}, **kw).json()["document_id"]


def earn(client, doc, **kw):
    body = {"read_pct": 100, "quiz_score": 100, "quiz_passed": True}
    r = client.post(f"/api/documents/{doc}/sections/s1/progress", json=body, **kw)
    assert r.status_code == 200, r.text
    return r.json()


def stats(client, **kw):
    return client.get("/api/me/stats", **kw).json()


# ---- registration ------------------------------------------------------------------------------------
def test_register_sets_httponly_lax_cookie_and_me(auth_client):
    r = register(auth_client)
    assert r.status_code == 201 and r.json()["user"]["email"] == "ann@example.com"
    cookie = r.headers["set-cookie"].lower()
    assert "zs_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie
    me = auth_client.get("/api/auth/me").json()
    assert me["auth_enabled"] is True and me["user"]["email"] == "ann@example.com" and me["learner_id"].startswith("user-")
    assert "password" not in str(me) and "hash" not in r.text


def test_register_validation_and_duplicates(auth_client):
    assert register(auth_client, email="not-an-email").status_code == 422
    assert register(auth_client, password="short").status_code == 422
    assert auth_client.post("/api/auth/register", json={"email": "a@b.co"}).status_code == 422
    assert register(auth_client).status_code == 201
    assert register(auth_client, email="ANN@example.com").status_code == 409


def test_password_is_stored_as_argon2_hash(auth_client):
    register(auth_client)
    with auth_client.app.state.database.sessions() as s:
        row = s.scalars(select(User)).one()
    assert row.password_hash.startswith("$argon2") and PW not in row.password_hash


# ---- login / session ---------------------------------------------------------------------------------
def test_login_errors_are_indistinguishable(auth_client):
    register(auth_client)
    wrong = login(auth_client, password="wrong-password")
    unknown = login(auth_client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json()
    assert "set-cookie" not in wrong.headers


def test_session_lifecycle_login_me_logout(auth_client):
    register(auth_client)
    auth_client.post("/api/auth/logout")
    assert auth_client.get("/api/auth/me").json()["user"] is None
    r = login(auth_client)
    assert r.status_code == 200
    token = auth_client.cookies.get("zs_session")
    assert auth_client.get("/api/auth/me").json()["user"]["email"] == "ann@example.com"
    assert auth_client.post("/api/auth/logout").json() == {"ok": True}
    assert auth_client.get("/api/auth/me").json()["user"] is None
    # a copied cookie is dead after logout: the session is gone server-side
    auth_client.cookies.set("zs_session", token)
    assert auth_client.get("/api/auth/me").json()["user"] is None


def test_expired_session_is_rejected(auth_client):
    register(auth_client)
    with auth_client.app.state.database.sessions.begin() as s:
        s.execute(update(AuthSession).values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
    assert auth_client.get("/api/auth/me").json()["user"] is None


def test_session_token_is_stored_hashed(auth_client):
    register(auth_client)
    token = auth_client.cookies.get("zs_session")
    with auth_client.app.state.database.sessions() as s:
        assert token not in [row.token_hash for row in s.scalars(select(AuthSession))]


# ---- rate limit --------------------------------------------------------------------------------------
def test_login_rate_limit_locks_out_then_recovers(auth_client):
    register(auth_client)
    auth_client.post("/api/auth/logout")
    for _ in range(3):
        assert login(auth_client, password="wrong-password").status_code == 401
    locked = login(auth_client, password="wrong-password")
    assert locked.status_code == 429 and int(locked.headers["retry-after"]) > 0
    assert login(auth_client).status_code == 429  # the right password does not bypass the lockout
    other = auth_client.post("/api/auth/register", json={"email": "bob@example.com", "password": PW})
    assert other.status_code == 201  # lockout is per IP+email, other accounts are not affected


def test_successful_login_resets_the_counter(auth_client):
    register(auth_client)
    for _ in range(2):
        login(auth_client, password="wrong-password")
    assert login(auth_client).status_code == 200
    for _ in range(2):
        assert login(auth_client, password="wrong-password").status_code == 401


def test_rate_limiter_window_expires():
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])
    for _ in range(3):
        limiter.hit("k", 60)
    assert limiter.retry_after("k", 3, 60) > 0
    now[0] = 61
    assert limiter.retry_after("k", 3, 60) == 0


# ---- anonymous data merge ----------------------------------------------------------------------------
def test_anonymous_progress_and_documents_merge_at_login(auth_client, lesson):
    h = {"X-Learner-Id": ANON}
    doc = upload(auth_client, lesson, headers=h)
    xp = earn(auth_client, doc, headers=h)["xp"]
    assert xp > 0 and stats(auth_client, headers=h)["xp"] == xp

    r = register(auth_client, headers=h)  # sign-up with the anonymous id attached merges it
    assert r.status_code == 201 and r.json()["merged"]["documents"] == 1 and r.json()["merged"]["sections"] == 1
    assert stats(auth_client)["xp"] == xp  # cookie => account learner
    p = auth_client.get(f"/api/documents/{doc}/progress").json()
    assert p["sections"]["s1"]["status"] == "completed"
    assert stats(auth_client, headers=h)["xp"] == xp  # header is ignored while logged in

    # the anonymous id is empty now, and a second device sees the data after login
    other = TestClient(auth_client.app)
    assert stats(other, headers=h)["xp"] == 0
    assert login(other, headers=h).status_code == 200
    assert stats(other)["xp"] == xp
    assert [d["id"] for d in other.get("/api/documents").json()] == [doc]
    with auth_client.app.state.database.sessions() as s:
        from app.db import Document
        row = s.get(Document, doc)
        user = s.scalars(select(User)).one()
        assert row.owner_id == user.id and row.learner_id == user.learner_id


def test_merge_is_idempotent(auth_client, lesson):
    h = {"X-Learner-Id": ANON}
    doc = upload(auth_client, lesson, headers=h)
    earn(auth_client, doc, headers=h)
    register(auth_client, headers=h)
    xp = stats(auth_client)["xp"]
    for _ in range(3):
        auth_client.post("/api/auth/logout")
        again = login(auth_client, headers=h)
        assert again.status_code == 200 and again.json()["merged"]["sections"] == 0
        assert stats(auth_client)["xp"] == xp


def test_merge_combines_overlapping_progress(auth_client, lesson):
    doc = upload(auth_client, lesson)
    register(auth_client)
    auth_client.post(f"/api/documents/{doc}/sections/s1/progress", json={"read_pct": 40})
    auth_client.post("/api/auth/logout")
    h = {"X-Learner-Id": ANON}
    anon = earn(auth_client, doc, headers=h)
    assert login(auth_client, headers=h).json()["merged"]["sections"] == 1
    me = stats(auth_client)
    assert me["xp"] >= anon["xp"] and me["totals"]["sections_completed"] == 1
    assert auth_client.get(f"/api/documents/{doc}/progress").json()["sections"]["s1"]["status"] == "completed"


def test_merge_never_takes_account_or_default_ids(auth_client):
    register(auth_client)
    uid = auth_client.get("/api/auth/me").json()["learner_id"]
    auth_client.post("/api/auth/logout")
    assert auth_client.get("/api/me/stats", headers={"X-Learner-Id": uid}).status_code == 422  # reserved prefix
    r = login(auth_client)
    assert r.json()["merged"] == {}  # no anonymous id => nothing to merge


# ---- shelves and anonymous use with auth on ----------------------------------------------------------
def test_shelf_is_private_per_owner(auth_client, lesson):
    a = upload(auth_client, lesson, headers={"X-Learner-Id": "l-anon0000000a"})
    b = upload(auth_client, lesson, headers={"X-Learner-Id": "l-anon0000000b"})
    ids = lambda **kw: {d["id"] for d in auth_client.get("/api/documents", **kw).json()}
    assert ids(headers={"X-Learner-Id": "l-anon0000000a"}) == {a}
    assert ids(headers={"X-Learner-Id": "l-anon0000000b"}) == {b}
    assert ids() == set()


def test_anonymous_use_still_works_with_auth_enabled(auth_client, lesson):
    h = {"X-Learner-Id": ANON}
    doc = upload(auth_client, lesson, headers=h)
    assert earn(auth_client, doc, headers=h)["xp"] > 0
    assert auth_client.get("/api/auth/me", headers=h).json() == {"auth_enabled": True, "user": None, "learner_id": ANON}


def test_cors_allows_credentials_for_the_frontend(auth_client):
    r = auth_client.options("/api/auth/login", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
    assert r.headers["access-control-allow-credentials"] == "true"


# ---- AUTH_ENABLED=false (default) --------------------------------------------------------------------
def test_defaults_to_disabled(settings):
    assert settings.auth_enabled is False


def test_disabled_routes_and_me(client):
    assert client.post("/api/auth/register", json={"email": "a@b.co", "password": PW}).status_code == 404
    assert client.post("/api/auth/login", json={"email": "a@b.co", "password": PW}).status_code == 404
    assert client.post("/api/auth/logout").status_code == 404
    me = client.get("/api/auth/me", headers={"X-Learner-Id": ANON}).json()
    assert me == {"auth_enabled": False, "user": None, "learner_id": ANON}
    assert client.get("/api/auth/me").json()["learner_id"] == "anonymous"


def test_disabled_behaviour_is_unchanged(client, lesson):
    h = {"X-Learner-Id": ANON}
    doc = upload(client, lesson, headers=h)
    xp = earn(client, doc, headers=h)["xp"]
    assert stats(client, headers=h)["xp"] == xp
    assert stats(client, headers={"X-Learner-Id": "l-someoneelse1"})["xp"] == 0
    assert {d["id"] for d in client.get("/api/documents").json()} == {doc}  # shelf is global as before
    with client.app.state.database.sessions() as s:
        from app.db import Document
        row = s.get(Document, doc)
        assert row.owner_id is None and row.learner_id is None  # nothing is recorded
    assert client.get("/api/me/stats", headers={"X-Learner-Id": "bad id!"}).status_code == 422
    # a session cookie and the reserved prefix mean nothing when accounts are off
    client.cookies.set("zs_session", "whatever")
    assert stats(client, headers={"X-Learner-Id": "user-abcdef123"})["xp"] == 0
    assert client.get("/api/auth/me", headers={"X-Learner-Id": "user-abcdef123"}).json()["user"] is None


# ---- review cards (optional module) -------------------------------------------------------------------
def test_merge_moves_review_cards_and_keeps_the_more_practised_twin(auth_client):
    from app.review.models import ReviewCard, ReviewLog
    now = datetime.now(timezone.utc)

    def card(cid, learner, key, reps):
        return ReviewCard(id=cid, learner_id=learner, document_id="d", kind="concept", source_key=key, concept="c", front={}, back={},
                          due=now, created_at=now, reps=reps)

    register(auth_client)
    uid = auth_client.get("/api/auth/me").json()["learner_id"]
    auth_client.post("/api/auth/logout")
    with auth_client.app.state.database.sessions.begin() as s:
        s.add_all([card("a1", ANON, "concept:x", 5), card("a2", ANON, "concept:y", 1), card("u1", uid, "concept:x", 2)])
        s.flush()
        s.add(ReviewLog(card_id="u1", learner_id=uid, document_id="d", kind="concept", grade=3, correct=True, reviewed_at=now, due_before=now, due_after=now))
    assert login(auth_client, headers={"X-Learner-Id": ANON}).json()["merged"]["review_cards"] == 2
    with auth_client.app.state.database.sessions() as s:
        cards = {c.id: c for c in s.scalars(select(ReviewCard))}
        assert {i: c.learner_id for i, c in cards.items()} == {"a1": uid, "a2": uid}  # a1 (5 reps) beat u1 (2 reps)
        assert [log.card_id for log in s.scalars(select(ReviewLog))] == ["a1"]


def test_login_merges_every_anonymous_id_the_browser_used(auth_client, lesson):
    doc = upload(auth_client, lesson)
    earn(auth_client, doc, headers={"X-Learner-Id": "l-first000001"})
    other = {"X-Learner-Id": "l-second00002"}
    auth_client.post(f"/api/documents/{doc}/sections/s1/progress", json={"read_pct": 100}, headers=other)
    r = auth_client.post("/api/auth/register", json={"email": "a@b.co", "password": PW, "learner_ids": ["l-second00002", "bad id", "user-x12345"]},
                         headers={"X-Learner-Id": "l-first000001"})
    assert r.status_code == 201 and r.json()["merged"]["progress_profile"] == 2
    assert stats(auth_client, headers=other)["xp"] > 0 and stats(auth_client)["xp"] > 0
    assert stats(TestClient(auth_client.app), headers={"X-Learner-Id": "l-second00002"})["xp"] == 0
