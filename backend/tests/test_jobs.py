import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.db import Database
from app.jobs import JobManager, JobsConfig, PermanentError
from app.main import create_app
from app.services.errors import ServiceError
from test_api import upload
from test_pipeline import FakeAgents


def run(coro):
    return asyncio.run(coro)


def config(**overrides):
    base = dict(max_concurrency=2, max_attempts=3, backoff_base_seconds=0.02, backoff_max_seconds=0.1,
                poll_interval_seconds=0.02, job_timeout_seconds=5)
    return JobsConfig(**{**base, **overrides})


@pytest.fixture
def db(tmp_path):
    database = Database(f"sqlite:///{tmp_path / 'jobs.db'}")
    database.initialize()
    yield database
    database.close()


async def started(db, **overrides):
    manager = JobManager(db, config(**overrides))
    await manager.start()
    return manager


def test_runs_job_with_progress_and_partial_results(db):
    async def scenario():
        manager = await started(db)

        async def handler(ctx):
            for i in range(1, 4):
                await ctx.progress("visuals", current=i, total=3, message=f"Panel {i}/3",
                                   partial={"panels": {f"p{i}": f"/media/c/p{i}.webp"}})
            return {"result": {"ok": True}, "ref": {"type": "demo", "id": "x"}}

        manager.register("fake", handler)
        job_id = await manager.enqueue("fake", {"a": 1})
        job = await manager.wait(job_id)
        await manager.stop()
        return manager, job_id, job

    manager, job_id, job = run(scenario())
    assert job["status"] == "succeeded" and job["result"] == {"ok": True}
    assert job["result_ref"] == {"type": "demo", "id": "x"} and job["progress"]["percent"] == 100
    assert job["partial"]["panels"] == {"p1": "/media/c/p1.webp", "p2": "/media/c/p2.webp", "p3": "/media/c/p3.webp"}
    events = manager.store.events_after(job_id)
    assert [e["data"].get("status") for e in events if e["type"] == "status"] == ["queued", "running", "succeeded"]
    assert [e["data"]["current"] for e in events if e["type"] == "progress"] == [1, 2, 3]
    assert [e["id"] for e in events] == sorted(e["id"] for e in events)


def test_dedupe_returns_active_job_then_allows_new_one(db):
    async def scenario():
        manager = await started(db)
        gate = asyncio.Event()

        async def handler(ctx):
            await gate.wait()

        manager.register("slow", handler)
        first = await manager.enqueue("slow", {}, "k1")
        assert await manager.enqueue("slow", {}, "k1") == first
        other = await manager.enqueue("slow", {}, "k2")
        assert other != first
        await asyncio.sleep(0.1)  # now running: still deduped
        assert await manager.enqueue("slow", {}, "k1") == first
        gate.set()
        await manager.wait(first)
        again = await manager.enqueue("slow", {}, "k1")
        await manager.wait(again)
        await manager.stop()
        return first, again

    first, again = run(scenario())
    assert first != again


def test_concurrent_enqueue_same_key_creates_one_job(db):
    async def scenario():
        manager = await started(db)
        manager.register("noop", lambda ctx: asyncio.sleep(0.05))
        ids = await asyncio.gather(*[manager.enqueue("noop", {}, "same") for _ in range(8)])
        await manager.wait(ids[0])
        await manager.stop()
        return set(ids)

    assert len(run(scenario())) == 1


def test_concurrency_limit_is_respected(db):
    async def scenario():
        manager = await started(db, max_concurrency=2)
        state = {"now": 0, "peak": 0}

        async def handler(ctx):
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
            await asyncio.sleep(0.05)
            state["now"] -= 1

        manager.register("w", handler)
        ids = [await manager.enqueue("w", {"i": i}) for i in range(6)]
        jobs = [await manager.wait(i) for i in ids]
        await manager.stop()
        return state, jobs

    state, jobs = run(scenario())
    assert state["peak"] == 2 and all(j["status"] == "succeeded" for j in jobs)


def test_cancel_running_and_queued_jobs(db):
    async def scenario():
        manager = await started(db, max_concurrency=1)
        cleaned = []

        async def handler(ctx):
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                cleaned.append(ctx.job_id)
                raise

        manager.register("hang", handler)
        running = await manager.enqueue("hang", {})
        queued = await manager.enqueue("hang", {})
        await asyncio.sleep(0.15)
        assert (await manager.get(running))["status"] == "running"
        assert (await manager.cancel(queued))["status"] == "cancelled"
        assert (await manager.cancel(running))["cancel_requested"]
        final = await manager.wait(running)
        again = await manager.cancel(running)  # idempotent on terminal jobs
        await manager.stop()
        return running, queued, final, again, cleaned, (await manager.get(queued))

    running, queued, final, again, cleaned, queued_job = run(scenario())
    assert final["status"] == "cancelled" and again["status"] == "cancelled"
    assert cleaned == [running] and queued_job["status"] == "cancelled" and queued_job["attempts"] == 0


def test_transient_failure_retries_with_backoff_then_succeeds(db):
    async def scenario():
        manager = await started(db)
        calls = []

        async def flaky(ctx):
            calls.append(ctx.attempt)
            if ctx.attempt < 3:
                raise ServiceError(502, "AI step story failed.")
            return {"result": {"attempt": ctx.attempt}}

        manager.register("flaky", flaky)
        job_id = await manager.enqueue("flaky", {})
        job = await manager.wait(job_id)
        await manager.stop()
        return manager, job_id, job, calls

    manager, job_id, job, calls = run(scenario())
    assert calls == [1, 2, 3] and job["status"] == "succeeded" and job["attempts"] == 3 and job["error"] is None
    retries = [e["data"] for e in manager.store.events_after(job_id) if e["data"].get("status") == "retrying"]
    assert [r["retry_in"] for r in retries] == [0.02, 0.04]  # exponential backoff
    assert retries[0]["error"]["message"] == "AI step story failed."


def test_permanent_errors_and_exhausted_retries_fail_then_manual_retry_works(db):
    async def scenario():
        manager = await started(db, max_attempts=2)
        calls = {"permanent": 0, "bad_request": 0, "always": 0, "fixed": False}

        async def permanent(ctx):
            calls["permanent"] += 1
            raise PermanentError("nope")

        async def bad_request(ctx):
            calls["bad_request"] += 1
            raise ServiceError(422, "Demo mode supports genre=fantasy only.")

        async def always(ctx):
            calls["always"] += 1
            if not calls["fixed"]:
                raise RuntimeError("boom")

        for name, fn in (("permanent", permanent), ("bad_request", bad_request), ("always", always)):
            manager.register(name, fn)
        jobs = {name: await manager.wait(await manager.enqueue(name, {})) for name in ("permanent", "bad_request", "always")}
        calls["fixed"] = True
        retried = await manager.retry(jobs["always"]["id"])
        final = await manager.wait(retried["id"])
        await manager.stop()
        return calls, jobs, final

    calls, jobs, final = run(scenario())
    assert calls["permanent"] == 1 and calls["bad_request"] == 1 and calls["always"] == 3
    assert jobs["bad_request"]["error"]["message"] == "Demo mode supports genre=fantasy only."
    assert jobs["always"]["status"] == "failed" and jobs["always"]["attempts"] == 2
    assert jobs["always"]["error"]["message"] == "Job failed (RuntimeError)."
    assert final["status"] == "succeeded" and final["attempts"] == 1


def test_restart_marks_stuck_jobs_and_resumes_them(db):
    async def scenario(auto_resume):
        crashed = JobManager(db, config(auto_resume=auto_resume))
        await run_in_threadpool_init(crashed)
        job_id, _ = crashed.store.enqueue("resumable", {"n": 1}, "dk", 3)
        crashed.store.claim_next()  # running, then the "process dies" without finishing
        assert crashed.store.get(job_id)["status"] == "running"
        fresh = JobManager(db, config(auto_resume=auto_resume))

        async def handler(ctx):
            return {"result": {"attempt": ctx.attempt, "n": ctx.payload["n"]}}

        fresh.register("resumable", handler)
        await fresh.start()
        return fresh, job_id

    async def run_in_threadpool_init(manager):
        await asyncio.to_thread(manager.store.initialize)

    async def auto():
        fresh, job_id = await scenario(True)
        job = await fresh.wait(job_id)
        events = fresh.store.events_after(job_id)
        await fresh.stop()
        return job, events

    job, events = run(auto())
    assert job["status"] == "succeeded" and job["result"] == {"attempt": 2, "n": 1}
    statuses = [(e["data"]["status"], e["data"].get("reason")) for e in events if e["type"] == "status"]
    assert ("interrupted", "restart") in statuses and ("queued", "resumed") in statuses

    async def manual():
        fresh, job_id = await scenario(False)
        await asyncio.sleep(0.2)
        stuck = await fresh.get(job_id)
        assert await fresh.enqueue("resumable", {"n": 1}, "dk") == job_id  # interrupted still counts as active for dedupe
        resumed = await fresh.retry(job_id)
        final = await fresh.wait(job_id)
        await fresh.stop()
        return stuck, resumed, final

    stuck, resumed, final = run(manual())
    assert stuck["status"] == "interrupted" and stuck["attempts"] == 1
    assert resumed["status"] in ("queued", "running", "succeeded") and final["status"] == "succeeded"
    assert final["attempts"] == 2  # attempt counter kept when resuming


def test_graceful_stop_interrupts_running_job_and_next_start_resumes(db):
    async def scenario():
        first = await started(db)
        gate = asyncio.Event()

        async def slow(ctx):
            if ctx.attempt == 1:
                await gate.wait()
            return {"result": {"attempt": ctx.attempt}}

        first.register("slow", slow)
        job_id = await first.enqueue("slow", {})
        await asyncio.sleep(0.15)
        await first.stop()
        assert (await first.get(job_id))["status"] == "interrupted"
        second = JobManager(db, config())
        second.register("slow", slow)
        await second.start()
        job = await second.wait(job_id)
        await second.stop()
        return job

    job = run(scenario())
    assert job["status"] == "succeeded" and job["result"] == {"attempt": 2}


def test_unknown_kind_fails_without_retry(db):
    async def scenario():
        manager = await started(db)
        job = await manager.wait(await manager.enqueue("nobody", {}))
        await manager.stop()
        return job

    job = run(scenario())
    assert job["status"] == "failed" and "No handler" in job["error"]["message"]


# ---- HTTP: poll, SSE, cancel, and the real pipeline through the job runner -----------------

def parse_sse(text):
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line and not line.startswith(":"))
        if "event" in fields:
            events.append((int(fields["id"]), fields["event"], json.loads(fields["data"])))
    return events


def wait_done(client, job_id, timeout=10):
    import time
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("succeeded", "failed", "cancelled"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_demo_generate_job_end_to_end_with_sse_and_polling(settings, lesson):
    with TestClient(create_app(settings)) as client:
        document_id = upload(client, lesson).json()["document_id"]
        submitted = client.post("/api/jobs/generate", json={"document_id": document_id})
        assert submitted.status_code == 200, submitted.text
        body = submitted.json()
        job_id = body["job_id"]
        assert body["deduped"] is False
        with client.stream("GET", f"/api/jobs/{job_id}/events") as stream:
            assert stream.headers["content-type"].startswith("text/event-stream")
            text = "".join(stream.iter_text())
        events = parse_sse(text)
        assert events[-1][1] == "end" and events[-1][2]["status"] == "succeeded"
        steps = [e[2]["step"] for e in events if e[1] == "progress"]
        assert steps[:3] == ["extract", "story", "validate"] and steps[-1] == "save"
        # Resume from Last-Event-ID: only newer events
        first_id = events[1][0]
        with client.stream("GET", f"/api/jobs/{job_id}/events", headers={"Last-Event-ID": str(first_id)}) as stream:
            replay = parse_sse("".join(stream.iter_text()))
        assert all(e[0] > first_id for e in replay[:-1]) and replay[-1][1] == "end"
        job = client.get(f"/api/jobs/{job_id}").json()
        assert job["status"] == "succeeded" and job["result_ref"]["type"] == "chapter"
        assert job["result"]["chapter_id"] == job["result_ref"]["id"] and "correct_index" not in json.dumps(job)
        assert "payload" not in job
        assert client.get("/api/jobs").json()["jobs"][0]["id"] == job_id
        assert client.get("/api/jobs/missing").status_code == 404
        assert client.get("/api/jobs/missing/events").status_code == 404
        assert client.post("/api/jobs/missing/cancel").status_code == 404
        assert client.post(f"/api/jobs/{job_id}/retry").status_code == 409
        # The synchronous endpoint is unchanged.
        sync = client.post("/api/generate", json={"document_id": document_id, "genre": "fantasy", "difficulty": "beginner"})
        assert sync.status_code == 200 and sync.json()["chapter_id"] != job["result"]["chapter_id"]


def test_demo_job_rejects_unsupported_genre_without_retry(settings, lesson):
    with TestClient(create_app(settings)) as client:
        document_id = upload(client, lesson).json()["document_id"]
        job_id = client.post("/api/jobs/generate", json={"document_id": document_id, "genre": "scifi"}).json()["job_id"]
        job = wait_done(client, job_id)
        assert job["status"] == "failed" and job["attempts"] == 1 and "supports genre=fantasy" in job["error"]["message"]
        assert client.post("/api/jobs/generate", json={"document_id": "00000000-0000-4000-8000-000000000000"}).status_code == 404


def test_live_job_streams_panels_as_they_are_drawn_and_can_be_cancelled(settings, lesson):
    settings.app_mode = "live"
    agents = FakeAgents()
    gate = {"panels": 0}

    async def renderer(draft, chapter_id, media_root=None):
        images = {}
        for panel in draft["panels"]:
            await asyncio.sleep(0.4)
            path = media_root / chapter_id / f"{panel['id']}.webp"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")
            images[panel["id"]] = f"/media/{chapter_id}/{panel['id']}.webp"
            gate["panels"] += 1
        return {"images": images, "visual_mode": "live"}

    with TestClient(create_app(settings, agents=agents.functions(), renderer=renderer)) as client:
        document_id = upload(client, lesson).json()["document_id"]
        body = {"document_id": document_id, "genre": "fantasy", "difficulty": "beginner"}
        job_id = client.post("/api/jobs/generate", json=body).json()["job_id"]
        # Same request while active is deduped to the same job.
        assert client.post("/api/jobs/generate", json=body).json() == {"job_id": job_id, "status": client.get(f"/api/jobs/{job_id}").json()["status"], "deduped": True} \
            or client.post("/api/jobs/generate", json=body).json()["job_id"] == job_id
        with client.stream("GET", f"/api/jobs/{job_id}/events") as stream:
            events = parse_sse("".join(stream.iter_text()))
        assert events[-1][2]["status"] == "succeeded"
        panel_events = [e[2] for e in events if e[1] == "progress" and e[2]["step"] == "visuals" and e[2].get("partial")]
        total = panel_events[0]["total"]
        assert [e["current"] for e in panel_events] == list(range(1, total + 1))
        assert all(e["partial"]["panels"] for e in panel_events) and total >= 4
        job = client.get(f"/api/jobs/{job_id}").json()
        assert len(job["partial"]["panels"]) == total
        assert all(p["image_url"] for p in job["result"]["panels"])
        assert agents.events[:3] == ["extract", "story", "validate"]

        # Cancel mid-render: the chapter is never saved.
        gate["panels"] = 0
        other = client.post("/api/jobs/generate", json={**body, "difficulty": "advanced"}).json()["job_id"]
        import time
        while gate["panels"] < 1:
            time.sleep(0.05)
        assert client.post(f"/api/jobs/{other}/cancel").status_code == 200
        job = wait_done(client, other)
        assert job["status"] == "cancelled" and job["result"] is None
        retried = client.post(f"/api/jobs/{other}/retry").json()
        assert retried["status"] in ("queued", "running")
        assert wait_done(client, other)["status"] == "succeeded"
