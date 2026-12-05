"""Shelf management: archive (soft delete), restore, rename; same ownership rules as SEC-10."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from app.config import Settings
from app.db import Database
from app.main import create_app

PW = "correct horse battery"
L1, L2 = "learner-aaaaaa01", "learner-bbbbbb02"


@pytest.fixture
def make_app(tmp_path):
    def build(auth):
        settings = Settings(database_url=f"sqlite:///{tmp_path / 'm.db'}", media_dir=tmp_path / "media", agent_cache_dir=tmp_path / "cache",
                            agent_cache_enabled=False, assets_dir=tmp_path / "assets", auth_enabled=auth)
        return create_app(settings)
    return build


def upload(client, lesson, **kw):
    r = client.post("/api/upload", files={"file": ("l.txt", lesson, "text/plain")}, **kw)
    assert r.status_code == 200, r.text
    return r.json()["document_id"]


def ids(client, query="", **kw):
    r = client.get("/api/documents" + query, **kw)
    assert r.status_code == 200, r.text
    return [d["id"] for d in r.json()]


def test_archive_restore_rename_roundtrip(make_app, lesson):
    with TestClient(make_app(False)) as client:
        doc = upload(client, lesson)
        chapter = client.post("/api/generate", json={"document_id": doc, "genre": "fantasy", "difficulty": "beginner"})
        assert chapter.status_code == 200
        assert doc in ids(client)

        r = client.delete(f"/api/documents/{doc}")
        assert r.status_code == 200 and r.json()["archived_at"]
        assert doc not in ids(client)
        assert doc in ids(client, "?archived=1")
        assert client.delete(f"/api/documents/{doc}").status_code == 200  # idempotent
        # nothing was deleted: the document, its pages and generated chapter still resolve
        assert client.get(f"/api/documents/{doc}").status_code == 200
        assert client.get(f"/api/documents/{doc}/pages/1").status_code == 200
        assert client.post("/api/generate", json={"document_id": doc, "genre": "fantasy", "difficulty": "beginner"}).status_code == 200

        r = client.post(f"/api/documents/{doc}/restore")
        assert r.status_code == 200 and r.json()["archived_at"] is None
        assert doc in ids(client) and doc not in ids(client, "?archived=1")

        r = client.patch(f"/api/documents/{doc}", json={"title": "  My   renamed\nbook "})
        assert r.status_code == 200 and r.json()["title"] == "My renamed book"
        assert client.get(f"/api/documents/{doc}").json()["title"] == "My renamed book"
        assert next(d for d in client.get("/api/documents").json() if d["id"] == doc)["title"] == "My renamed book"


def test_rename_validation_and_missing(make_app, lesson):
    with TestClient(make_app(False)) as client:
        doc = upload(client, lesson)
        assert client.patch(f"/api/documents/{doc}", json={"title": ""}).status_code == 422
        assert client.patch(f"/api/documents/{doc}", json={"title": "   "}).status_code == 422
        assert client.patch(f"/api/documents/{doc}", json={"title": "x" * 201}).status_code == 422
        missing = "00000000-0000-4000-8000-000000000000"
        assert client.delete(f"/api/documents/{missing}").status_code == 404
        assert client.post(f"/api/documents/{missing}/restore").status_code == 404


def test_other_caller_gets_404_and_nothing_changes(make_app, lesson):
    with TestClient(make_app(True)) as first:
        app = first.app
        a, b = TestClient(app), TestClient(app)
        doc = upload(a, lesson, headers={"X-Learner-Id": L1})
        theirs = {"X-Learner-Id": L2}
        assert b.delete(f"/api/documents/{doc}", headers=theirs).status_code == 404
        assert b.post(f"/api/documents/{doc}/restore", headers=theirs).status_code == 404
        assert b.patch(f"/api/documents/{doc}", json={"title": "pwn"}, headers=theirs).status_code == 404
        assert b.delete(f"/api/documents/{doc}").status_code == 404  # no learner id at all
        assert ids(a, headers={"X-Learner-Id": L1}) == [doc]
        assert a.get(f"/api/documents/{doc}", headers={"X-Learner-Id": L1}).json()["title"] != "pwn"
        # the owner can archive; the stranger still cannot see or restore it
        assert a.delete(f"/api/documents/{doc}", headers={"X-Learner-Id": L1}).status_code == 200
        assert doc not in ids(a, headers={"X-Learner-Id": L1})
        assert ids(a, "?archived=1", headers={"X-Learner-Id": L1}) == [doc]
        assert ids(b, "?archived=1", headers=theirs) == []
        assert b.post(f"/api/documents/{doc}/restore", headers=theirs).status_code == 404
        assert a.post(f"/api/documents/{doc}/restore", headers={"X-Learner-Id": L1}).status_code == 200


def test_account_owner_only(make_app, lesson):
    with TestClient(make_app(True)) as first:
        app = first.app
        ann, bob = TestClient(app), TestClient(app)
        for c, mail in ((ann, "ann@example.com"), (bob, "bob@example.com")):
            assert c.post("/api/auth/register", json={"email": mail, "password": PW}).status_code in (200, 201)
        doc = upload(ann, lesson)
        assert bob.delete(f"/api/documents/{doc}").status_code == 404
        assert bob.patch(f"/api/documents/{doc}", json={"title": "x"}).status_code == 404
        assert ann.patch(f"/api/documents/{doc}", json={"title": "Mine"}).status_code == 200
        assert ann.delete(f"/api/documents/{doc}").status_code == 200
        assert ids(ann, "?archived=1") == [doc]


def test_unowned_sample_documents_cannot_be_changed(make_app, lesson):
    with TestClient(make_app(True)) as client:
        sample = upload(client, lesson)  # no session, no learner id -> unowned, like a seeded sample
        assert sample in ids(client)
        assert client.delete(f"/api/documents/{sample}").status_code == 403
        assert client.post(f"/api/documents/{sample}/restore").status_code == 403
        assert client.patch(f"/api/documents/{sample}", json={"title": "x"}).status_code == 403
        assert sample in ids(client)
        assert client.get(f"/api/documents/{sample}").json()["title"] != "x"


def test_archived_at_migration_is_idempotent(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_engine(url)
    with engine.begin() as c:
        c.execute(text("CREATE TABLE documents (id VARCHAR PRIMARY KEY, title VARCHAR, page_count INTEGER, truncated BOOLEAN, pages JSON)"))
        c.execute(text("INSERT INTO documents VALUES ('d1', 'Old', 1, 0, '[]')"))
    for _ in range(2):
        db = Database(url)
        db.initialize()
        db.close()
    columns = {c["name"] for c in inspect(create_engine(url)).get_columns("documents")}
    assert "archived_at" in columns
    db = Database(url)
    assert [d["id"] for d in db.documents()] == ["d1"]  # NULL archived_at = on the shelf
    db.set_archived("d1", True)
    assert db.documents() == [] and [d["id"] for d in db.documents(archived=True)] == ["d1"]


def test_cors_preflight_allows_patch_and_delete(make_app):
    with TestClient(make_app(False)) as client:
        for method in ("PATCH", "DELETE"):
            r = client.options("/api/documents/00000000-0000-4000-8000-000000000000",
                               headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": method,
                                        "Access-Control-Request-Headers": "content-type,x-learner-id"})
            assert r.status_code == 200 and method in r.headers["access-control-allow-methods"], (method, r.text)
