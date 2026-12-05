"""HTTP hardening in one place: request-body caps, per-client rate limits, in-flight caps, response headers.

Pure ASGI middleware (no extra dependency, no per-request thread). State is in memory, per process; run one worker
or move the counters to Redis before scaling out. Every denial is logged (client, rule, never request content).

Environment (all optional):
  MAX_BODY_KB              non-upload request body cap, default 1024
  RATE_LIMIT_ENABLED       default true
  RATE_LIMIT_MULTIPLIER    scale every limit, e.g. 0.5 for a stricter public demo, default 1
  TRUST_PROXY_HEADERS      true: client IP = first X-Forwarded-For hop (only behind a proxy that overwrites it)
"""
import json
import logging
import os
import re
import time
from collections import defaultdict, deque

log = logging.getLogger("app.security")

MIB = 1024 * 1024
SECURITY_HEADERS = ((b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"), (b"cross-origin-resource-policy", b"same-site"))

# (name, methods, path regex, [(max requests, window seconds), ...], max in flight across all clients, max in flight per client)
# Paid or CPU-heavy work first; the last rule is the catch-all for every other /api call.
RULES = (
    ("upload", {"POST"}, r"^/api/(upload|documents)$", [(10, 60), (60, 86400)], 3, 2),
    ("generate", {"POST"}, r"^/api/(generate|answer|jobs/generate|jobs/[^/]+/retry|documents/[^/]+/sections/[^/]+/generate"
                           r"|documents/[^/]+/cast/regenerate)$", [(20, 60), (300, 86400)], 6, 3),
    ("quiz", {"POST"}, r"^/api/quiz/(next|grade|inline)$", [(90, 60), (2000, 86400)], 8, 4),  # builds banks, grades short answers with the LLM
    ("reindex", {"POST"}, r"^/api/knowledge/index/[^/]+$", [(6, 60)], 2, 1),
    ("search", {"GET"}, r"^/api/search$", [(90, 60)], None, None),
    ("events", {"GET"}, r"^/api/jobs/[^/]+/events$", [(60, 60)], None, 10),
    ("api", None, r"^/api/", [(600, 60)], None, None),
)
COMPILED = tuple((n, m, re.compile(p), w, g, c) for n, m, p, w, g, c in RULES)


def client_key(scope, trust_proxy):
    if trust_proxy:
        for name, value in scope.get("headers", ()):
            if name == b"x-forwarded-for":
                first = value.decode("latin-1").split(",")[0].strip()
                if first:
                    return first
    client = scope.get("client")
    return client[0] if client else "unknown"


async def _send_json(send, status, detail, extra_headers=()):
    body = json.dumps({"detail": detail}).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), *extra_headers]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class BodyTooLarge(Exception):
    pass


class SecurityMiddleware:
    def __init__(self, app, *, max_upload_bytes=50 * MIB, max_body_bytes=None, rate_limit=None, trust_proxy=None,
                 multiplier=None, clock=time.monotonic):
        self.app = app
        self.upload_cap = max_upload_bytes + MIB  # multipart framing overhead
        self.body_cap = max_body_bytes if max_body_bytes is not None else int(float(os.getenv("MAX_BODY_KB", "1024")) * 1024)
        self.rate_limit = rate_limit if rate_limit is not None else os.getenv("RATE_LIMIT_ENABLED", "true").lower() != "false"
        self.trust_proxy = trust_proxy if trust_proxy is not None else os.getenv("TRUST_PROXY_HEADERS", "").lower() == "true"
        self.multiplier = multiplier if multiplier is not None else float(os.getenv("RATE_LIMIT_MULTIPLIER", "1"))
        self.clock = clock
        self.hits = defaultdict(deque)  # (rule, client) -> request timestamps
        self.inflight = defaultdict(int)  # (rule, client or "*") -> running requests

    def _limit(self, value):
        return max(1, int(value * self.multiplier))

    def _check(self, scope, rules):
        """Return (rule name, retry-after seconds) when a rule rejects the request, else None. Records the hit."""
        client, now = client_key(scope, self.trust_proxy), self.clock()
        for name, windows, per_client_cap, global_cap in rules:
            if global_cap is not None and self.inflight[(name, "*")] >= self._limit(global_cap):
                return name, 5
            if per_client_cap is not None and self.inflight[(name, client)] >= self._limit(per_client_cap):
                return name, 5
            hits = self.hits[(name, client)]
            longest = max(w for _, w in windows)
            while hits and now - hits[0] > longest:
                hits.popleft()
            for limit, window in windows:
                limit = self._limit(limit)
                recent = [t for t in hits if now - t <= window]
                if len(recent) >= limit:
                    return name, max(1, int(window - (now - recent[0])) + 1)
        for name, *_ in rules:
            self.hits[(name, client)].append(now)
        return None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        method, path = scope["method"], scope["path"]
        matched = [(n, w, g, c) for n, m, rx, w, g, c in COMPILED if (m is None or method in m) and rx.match(path)]
        is_upload = bool(matched) and matched[0][0] == "upload"
        cap = self.upload_cap if is_upload else self.body_cap
        client = client_key(scope, self.trust_proxy)

        declared = next((v for k, v in scope["headers"] if k == b"content-length"), None)
        if declared is not None and declared.isdigit() and int(declared) > cap:
            log.warning("security deny rule=body_cap client=%s path_kind=%s declared=%s cap=%s", client,
                        "upload" if is_upload else "api", declared.decode(), cap)
            return await _send_json(send, 413, f"Request body exceeds the {cap // 1024} KiB limit.")

        gated = []
        if self.rate_limit and matched and method != "OPTIONS":
            denied = self._check(scope, [(n, w, c, g) for n, w, g, c in matched])
            if denied:
                name, retry = denied
                log.warning("security deny rule=%s client=%s retry_after=%ss", name, client, retry)
                return await _send_json(send, 429, "Too many requests. Please wait and retry.",
                                        [(b"retry-after", str(retry).encode())])
            gated = [n for n, *_ in matched]
            for name in gated:
                self.inflight[(name, "*")] += 1
                self.inflight[(name, client)] += 1

        received, started, exceeded = 0, False, False
        too_large = f"Request body exceeds the {cap // 1024} KiB limit."

        async def guarded_receive():
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > cap:
                    exceeded = True
                    raise BodyTooLarge
            return message

        async def guarded_send(message):
            nonlocal started
            if exceeded:
                # FastAPI turns a failed body read into a 400; the real reason is the size cap.
                if message["type"] == "http.response.start" and not started:
                    started = True
                    body = json.dumps({"detail": too_large}).encode()
                    await send({"type": "http.response.start", "status": 413, "headers": [
                        (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), *SECURITY_HEADERS]})
                    await send({"type": "http.response.body", "body": body})
                return
            if message["type"] == "http.response.start":
                started = True
                names = {k.lower() for k, _ in message.get("headers", ())}
                message = {**message, "headers": [*message.get("headers", ()),
                                                  *((k, v) for k, v in SECURITY_HEADERS if k not in names)]}
            await send(message)

        try:
            await self.app(scope, guarded_receive, guarded_send)
        except BodyTooLarge:
            log.warning("security deny rule=body_cap client=%s streamed=%s cap=%s", client, received, cap)
            if not started:
                await _send_json(send, 413, too_large)
        finally:
            for name in gated:
                for key in ((name, "*"), (name, client)):
                    self.inflight[key] -= 1
                    if self.inflight[key] <= 0:
                        self.inflight.pop(key, None)
