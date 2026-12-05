# Background jobs

In-process asyncio worker plus SQLite tables `job_tasks` / `job_events` (no Redis). Slow work
(chapter generation: extract, story, validate, per-panel visuals) runs as a job; the client gets a
`job_id` immediately, then polls or streams.

```python
job_id = await app.state.jobs.enqueue("generate_chapter", payload, dedupe_key)  # active dedupe_key -> same id
```

Config (env): `JOBS_MAX_CONCURRENCY=2`, `JOBS_MAX_ATTEMPTS=3`, `JOBS_BACKOFF_BASE_SECONDS=2`,
`JOBS_BACKOFF_MAX_SECONDS=60`, `JOBS_TIMEOUT_SECONDS=900`, `JOBS_AUTO_RESUME=true`.
Transient errors (ServiceError 5xx/408/429, unknown exceptions) retry with exponential backoff;
`PermanentError` and 4xx ServiceErrors fail at once. A restart marks `running` jobs `interrupted`
and requeues them when `JOBS_AUTO_RESUME` is true.

## Endpoints

| Method | Path | Notes |
|---|---|---|
| POST | `/api/jobs/generate` | body `{document_id, genre?, difficulty?}` -> `{job_id, status, deduped}` |
| GET | `/api/jobs/{id}` | job view (below) |
| GET | `/api/jobs/{id}/events` | SSE; replays from `?after=<event id>` or `Last-Event-ID`; ends with `event: end` |
| POST | `/api/jobs/{id}/cancel` | idempotent; returns the job view |
| POST | `/api/jobs/{id}/retry` | failed / cancelled / interrupted only, else 409 |
| GET | `/api/jobs?status=&kind=&limit=` | `{jobs: [...]}` newest first |

Status: `queued | running | retrying | interrupted | succeeded | failed | cancelled`.

```json
{"id": "…", "kind": "generate_chapter", "status": "running", "attempts": 1, "max_attempts": 3,
 "progress": {"step": "visuals", "current": 2, "total": 5, "message": "Panel 2/5", "percent": 74},
 "partial": {"panels": {"p1": "/media/<chapter>/p1.webp", "p2": "/media/<chapter>/p2.webp"}},
 "result": null, "result_ref": null, "error": null, "cancel_requested": false,
 "created_at": "…Z", "updated_at": "…Z", "started_at": "…Z", "finished_at": null, "next_run_at": null}
```

On success `result` is the public chapter (same shape as `POST /api/generate`) and
`result_ref` is `{"type": "chapter", "id": "<chapter_id>"}`. `error` is `{"message": "…"}`.
Steps in order: `extract`, `story`, `validate`, `visuals`, `save`.

SSE events (`id:` is the event id; `data` is JSON):

```
event: status    data: {"job_id":"…","status":"running","attempt":1,"at":"…"}
event: progress  data: {"job_id":"…","step":"visuals","current":2,"total":5,"message":"Panel 2/5","percent":74,"partial":{"panels":{"p2":"/media/…/p2.webp"}}}
event: status    data: {"job_id":"…","status":"retrying","retry_in":2.0,"next_run_at":"…","error":{"message":"…"}}
event: status    data: {"job_id":"…","status":"succeeded","result_ref":{"type":"chapter","id":"…"}}
event: end       data: {"job_id":"…","status":"succeeded"}
```

Close the `EventSource` on `end`. Polling `GET /api/jobs/{id}` works without SSE.
Panel images are reported by watching `/media/<chapter>/` while the visual engine renders, so the
engine is untouched.
