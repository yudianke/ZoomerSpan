"""Document access control (SEC-10): with accounts on, ids are not capabilities."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from app.config import Settings
from app.db import Database
from app.main import create_app

PW = "correct horse battery"
L1, L2 = "learner-aaaaaa01", "learner-bbbbbb02"


@pytest.fixture
def auth_app(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'a.db'}", media_dir=tmp_path / "media", agent_cache_dir=tmp_path / "cache",
                        agent_cache_enabled=False, assets_dir=tmp_path / "assets", auth_enabled=True)
    with TestClient(create_app(settings)) as first:
        yield first.app, first


def account(app, email):
    client = TestClient(app)
    assert client.post("/api/auth/register", json={"email": email, "password": PW}).status_code in (200, 201)
    return client


def upload(client, lesson, **kw):
    r = client.post("/api/upload", files={"file": ("l.txt", lesson, "text/plain")}, **kw)
    assert r.status_code == 200, r.text
    return r.json()["document_id"]


def chapter(client, doc, **kw):
    r = client.post("/api/generate", json={"document_id": doc, "genre": "fantasy", "difficulty": "beginner"}, **kw)
    assert r.status_code == 200, r.text
    return r.json()


def doc_routes(doc):
    return [("get", f"/api/documents/{doc}"), ("get", f"/api/documents/{doc}/pages/1"), ("get", f"/api/documents/{doc}/graph"),
            ("get", f"/api/documents/{doc}/cast"), ("get", f"/api/documents/{doc}/progress"), ("get", f"/api/documents/{doc}/progress/config"),
            ("get", f"/api/search?q=energy&document_id={doc}"), ("get", f"/api/concepts?document_id={doc}"),
            ("get", f"/api/documents/{doc}/pages/1/image"), ("post", f"/api/knowledge/index/{doc}")]


def test_other_account_gets_404_everywhere(auth_app, lesson):
    app, _ = auth_app
    ann, bob = account(app, "ann@example.com"), account(app, "bob@example.com")
    doc = upload(ann, lesson)
    ch = chapter(ann, doc)
    assert ann.get(f"/api/documents/{doc}").status_code == 200
    for method, url in doc_routes(doc):
        assert getattr(bob, method)(url).status_code == 404, url
        assert getattr(TestClient(app), method)(url).status_code == 404, ("anonymous", url)  # no session, no learner id
    assert bob.post("/api/generate", json={"document_id": doc}).status_code == 404
    assert bob.post("/api/jobs/generate", json={"document_id": doc}).status_code == 404
    assert bob.post(f"/api/documents/{doc}/sections/s1/generate", json={}).status_code == 404
    assert bob.put(f"/api/documents/{doc}/progress/config", json={"pass_score": 0}).status_code == 404
    assert bob.post("/api/answer", json={"chapter_id": ch["chapter_id"], "quiz_id": "q1", "selected_index": 0}).status_code == 404
    assert bob.post("/api/quiz/next", json={"chapter_id": ch["chapter_id"]}).status_code == 404
    assert bob.post("/api/quiz/grade", json={"chapter_id": ch["chapter_id"], "question_id": "q1", "selected_index": 0}).status_code == 404
    assert doc not in [d["id"] for d in bob.get("/api/documents").json()]


def test_jobs_follow_document_visibility(auth_app, lesson):
    app, _ = auth_app
    ann, bob = account(app, "ann@example.com"), account(app, "bob@example.com")
    doc = upload(ann, lesson)
    job = ann.post("/api/jobs/generate", json={"document_id": doc}).json()["job_id"]
    assert ann.get(f"/api/jobs/{job}").status_code == 200
    for method, url in [("get", f"/api/jobs/{job}"), ("post", f"/api/jobs/{job}/cancel"), ("post", f"/api/jobs/{job}/retry"),
                        ("get", f"/api/jobs/{job}/events")]:
        assert getattr(bob, method)(url).status_code == 404, url
    assert job in [j["id"] for j in ann.get("/api/jobs").json()["jobs"]]
    assert job not in [j["id"] for j in bob.get("/api/jobs").json()["jobs"]]


def test_search_without_document_id_only_returns_visible_documents(auth_app, lesson):
    app, _ = auth_app
    ann, bob = account(app, "ann@example.com"), account(app, "bob@example.com")
    doc = upload(ann, lesson)
    assert ann.get("/api/search?q=energy").json()
    assert {r["document_id"] for r in ann.get("/api/search?q=energy").json()} == {doc}
    assert bob.get("/api/search?q=energy").json() == []
    assert bob.get("/api/concepts").json() == []


def test_unowned_documents_stay_public(auth_app, lesson):
    app, _ = auth_app
    shared = upload(TestClient(app), lesson)  # no session and no learner id: nobody owns it (samples, legacy uploads)
    bob = account(app, "bob@example.com")
    assert bob.get(f"/api/documents/{shared}").status_code == 200
    assert bob.get(f"/api/documents/{shared}/pages/1").status_code == 200
    assert shared in [d["id"] for d in bob.get("/api/documents").json()]


def test_anonymous_learner_sees_only_its_own_uploads(auth_app, lesson):
    app, _ = auth_app
    one, two = TestClient(app), TestClient(app)
    doc = upload(one, lesson, headers={"X-Learner-Id": L1})
    assert one.get(f"/api/documents/{doc}", headers={"X-Learner-Id": L1}).status_code == 200
    assert two.get(f"/api/documents/{doc}", headers={"X-Learner-Id": L2}).status_code == 404
    assert two.get(f"/api/documents/{doc}").status_code == 404


def test_accounts_off_keeps_everything_open(client, lesson):
    doc = client.post("/api/upload", files={"file": ("l.txt", lesson)}, headers={"X-Learner-Id": L1}).json()["document_id"]
    assert client.get(f"/api/documents/{doc}", headers={"X-Learner-Id": L2}).status_code == 200


def test_answers_and_mastery_are_per_learner(client, lesson):
    doc = client.post("/api/upload", files={"file": ("l.txt", lesson)}).json()["document_id"]
    ch = client.post("/api/generate", json={"document_id": doc}).json()
    wrong = client.post("/api/answer", json={"chapter_id": ch["chapter_id"], "quiz_id": "q1", "selected_index": 0}, headers={"X-Learner-Id": L1}).json()
    assert wrong["correct"] is False
    other = client.post("/api/answer", json={"chapter_id": ch["chapter_id"], "quiz_id": "q1", "selected_index": 1}, headers={"X-Learner-Id": L2}).json()
    assert other["mastery"] != wrong["mastery"] or other["correct"] != wrong["correct"]
    database = client.app.state.database
    assert database.mastery(doc, L1) == {"concept_1": 0}
    assert database.mastery(doc, L2) == {"concept_1": int(other["correct"])}
    assert database.mastery(doc, "learner-nobody-01") == {}


def test_quiz_attempts_follow_the_caller_not_the_body(client, lesson):
    doc = client.post("/api/upload", files={"file": ("l.txt", lesson)}).json()["document_id"]
    ch = client.post("/api/generate", json={"document_id": doc}).json()
    body = {"chapter_id": ch["chapter_id"], "question_id": "concept_1-e1", "selected_index": 0, "session_id": "s", "user_id": L2}
    assert client.post("/api/quiz/grade", json=body, headers={"X-Learner-Id": L1}).status_code == 200
    from app.quiz.store import QuizStore
    store = QuizStore(client.app.state.database)
    assert len(store.attempts(L1, ch["chapter_id"])) == 1
    assert store.attempts(L2, ch["chapter_id"]) == []  # a client-chosen user_id in the body is ignored


def test_attempt_learner_column_migration_is_idempotent(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_engine(url)
    with engine.begin() as c:
        c.execute(text("CREATE TABLE attempts (id INTEGER PRIMARY KEY, document_id TEXT, chapter_id TEXT, quiz_id TEXT, "
                       "concept_id TEXT, selected_index INTEGER, correct BOOLEAN, created_at DATETIME)"))
    engine.dispose()
    for _ in range(2):
        database = Database(url)
        database.initialize()
        assert "learner_id" in {c["name"] for c in inspect(database.engine).get_columns("attempts")}
        database.close()
