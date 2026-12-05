"""Who may read or change provider settings (they hold API keys and trigger outbound requests)."""
import hmac
import ipaddress
import logging
import os
import re
from urllib.parse import urlparse

from fastapi import HTTPException, Request

log = logging.getLogger("app.providers.guard")
PROXY_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip")


def _is_local(host: str | None, allow_private: bool) -> bool:
    if host in ("localhost", "testclient"):  # Starlette's TestClient reports "testclient"
        return True
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        return False
    if ip.is_loopback:
        return True
    # Docker publishes ports from the bridge gateway (a private address); compose binds them to 127.0.0.1.
    return allow_private and ip.is_private


def _origin_ok(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return True  # curl and server-side callers send no Origin
    allowed = set(request.app.state.settings.cors_origins)
    pattern = getattr(request.app.state, "cors_origin_regex", None)
    return (origin in allowed or urlparse(origin).netloc == request.headers.get("host")
            or bool(pattern and re.fullmatch(pattern, origin)))


async def require_admin(request: Request) -> None:
    """ADMIN_TOKEN set: a matching `Authorization: Bearer` or `X-Admin-Token` header is required.
    Not set: the caller must be on this machine (loopback, or the Docker bridge when SETTINGS_ALLOW_PRIVATE=true),
    must not come through a reverse proxy, and a browser Origin must be an allowed frontend."""
    token = os.environ.get("ADMIN_TOKEN", "")
    client = request.client.host if request.client else None
    if token:
        given = request.headers.get("x-admin-token") or request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not given or not hmac.compare_digest(given.encode(), token.encode()):
            log.warning("settings access denied: bad or missing admin token client=%s", client)
            raise HTTPException(401, "Admin token required: send it as 'Authorization: Bearer <ADMIN_TOKEN>'.")
        return
    allow_private = os.environ.get("SETTINGS_ALLOW_PRIVATE", "").lower() == "true"
    if any(h in request.headers for h in PROXY_HEADERS) or not _is_local(client, allow_private) or not _origin_ok(request):
        log.warning("settings access denied: client=%s proxied=%s", client, any(h in request.headers for h in PROXY_HEADERS))
        raise HTTPException(403, "Settings can only be changed from this machine. Set ADMIN_TOKEN to allow remote access.")
