"""Connectivity checks for the configured providers. Never returns or logs keys."""
import asyncio
import ipaddress
import logging
import shutil
import subprocess
import time

import httpx
from urllib.parse import urlsplit

from .resolve import Resolved

log = logging.getLogger("app.providers.probe")
TIMEOUT = 8.0
TRANSPORT: httpx.AsyncBaseTransport | None = None  # tests inject httpx.MockTransport


class BlockedTarget(Exception):
    """The URL points somewhere the connectivity test must never reach (SSRF guard)."""


# Loopback and private ranges stay allowed (Ollama, ComfyUI, LM Studio run there). Link-local (cloud metadata at
# 169.254.169.254 and fe80::/10), the unspecified address, multicast, reserved ranges and a few metadata endpoints are not.
_METADATA = [ipaddress.ip_network(n) for n in ("169.254.0.0/16", "0.0.0.0/8", "fd00:ec2::254/128", "100.100.100.200/32", "192.0.0.192/32")]


def blocked_reason(ip) -> str:
    ip = ipaddress.ip_address(ip) if not hasattr(ip, "version") else ip
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    if ip.is_loopback:
        return ""
    if (ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved
            or any(ip in net for net in _METADATA if net.version == ip.version)):
        return "a link-local, metadata or otherwise reserved address"
    return ""


async def _default_resolver(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=0)
    return list(dict.fromkeys(info[4][0].split("%")[0] for info in infos))


RESOLVER = _default_resolver  # tests replace this


async def _request(client: httpx.AsyncClient, method: str, url: str, **kwargs) -> httpx.Response:
    """Resolve the host, refuse blocked addresses, then connect to the checked IP (no second lookup, so DNS
    rebinding cannot swap in another address). Redirects are never followed."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not host:
        raise httpx.InvalidURL("invalid URL")
    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        try:
            addresses = await RESOLVER(host)
        except OSError:
            raise BlockedTarget(f"cannot resolve host {host!r}") from None
    if not addresses:
        raise BlockedTarget(f"cannot resolve host {host!r}")
    for address in addresses:
        if reason := blocked_reason(address):
            log.warning("probe blocked host=%s reason=%s", host, reason)
            raise BlockedTarget(f"refused: {host} is {reason}" if host == address else f"refused: {host} resolves to {address}, {reason}")
    pinned = addresses[0]
    netloc = (f"[{pinned}]" if ":" in pinned else pinned) + (f":{parts.port}" if parts.port else "")
    headers = dict(kwargs.pop("headers", None) or {})
    headers["Host"] = parts.netloc.rpartition("@")[2]
    extensions = {"sni_hostname": host} if parts.scheme == "https" else {}
    pinned_url = parts._replace(netloc=netloc).geturl()
    return await client.request(method, pinned_url, headers=headers, extensions=extensions, **kwargs)


def _result(status: str, started: float | None, detail: str, **extra) -> dict:
    latency = round((time.perf_counter() - started) * 1000) if started is not None else None
    return {"status": status, "latency_ms": latency, "detail": detail, **extra}


def _skipped(detail: str) -> dict:
    return _result("skipped", None, detail)


def _explain(exc: Exception) -> str:
    if isinstance(exc, BlockedTarget):
        return str(exc)
    if isinstance(exc, httpx.ConnectError):
        return "cannot connect (is the server running? inside Docker use host.docker.internal instead of localhost)"
    if isinstance(exc, httpx.TimeoutException):
        return f"timed out after {TIMEOUT:g}s"
    if isinstance(exc, httpx.InvalidURL | httpx.UnsupportedProtocol):
        return "invalid URL"
    return type(exc).__name__


def _http_error(response: httpx.Response) -> str:
    if 300 <= response.status_code < 400:
        return f"HTTP {response.status_code}: redirects are not followed; use the final URL"
    hint = {401: "key rejected", 403: "forbidden", 404: "not found (check the base URL path, usually ends in /v1)"}
    return f"HTTP {response.status_code}: {hint.get(response.status_code, response.reason_phrase)}"


def _headers(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"} if key else {}


async def _models(client, base: str, key: str, model: str, what: str) -> dict:
    started = time.perf_counter()
    try:
        response = await _request(client, "GET", base.rstrip("/") + "/models", headers=_headers(key))
    except Exception as exc:
        log.warning("probe %s GET /models failed: %s", what, type(exc).__name__)
        return _result("error", started, _explain(exc))
    if response.status_code >= 300:
        return _result("error", started, _http_error(response))
    try:
        data = response.json()
        items = data.get("data", data.get("models", [])) if isinstance(data, dict) else []
        ids = sorted({str(m.get("id") or m.get("name")) for m in items if isinstance(m, dict)})
    except ValueError:
        return _result("error", started, "reachable, but /models did not return JSON (is this an OpenAI-compatible URL?)")
    # Ollama lists "qwen3:8b" and also accepts "qwen3" for "qwen3:latest".
    found = bool(model) and any(i == model or i.split(":")[0] == model or i == model + ":latest" for i in ids)
    if model and ids and not found:
        return _result("warning", started, f"reachable, but model {model!r} is not listed (Ollama: ollama pull {model})",
                       models=ids[:30])
    return _result("ok", started, f"{len(ids)} models available", models=ids[:30])


async def _llm(client, r: Resolved) -> dict:
    base = r.get("LLM_BASE_URL")
    if r.preset == "demo" or r.app_mode.value == "demo":
        return _skipped("demo mode: no model calls")
    if not base:
        return _result("error", None, "no base URL configured")
    result = await _models(client, base, r.get("LLM_API_KEY"), r.get("LLM_TEXT_MODEL"), "llm")
    result["model"] = r.get("LLM_TEXT_MODEL")
    return result


async def _embedding(client, r: Resolved) -> dict:
    base, model = r.get("EMBEDDING_BASE_URL"), r.get("EMBEDDING_MODEL")
    if not base:
        return _skipped("no embedding server configured: keyword (BM25) search is used")
    started = time.perf_counter()
    try:
        response = await _request(client, "POST", base.rstrip("/") + "/embeddings", headers=_headers(r.get("EMBEDDING_API_KEY")),
                                      json={"model": model, "input": "ping"})
    except Exception as exc:
        log.warning("probe embedding failed: %s", type(exc).__name__)
        return _result("error", started, _explain(exc))
    if response.status_code >= 300:
        return _result("error", started, _http_error(response) + f" (model {model!r})")
    try:
        dims = len(response.json()["data"][0]["embedding"])
    except (ValueError, KeyError, IndexError, TypeError):
        return _result("error", started, "reachable, but /embeddings returned an unexpected body")
    return _result("ok", started, f"{dims}-dimensional vectors from {model}", model=model, dimensions=dims)


async def _image(client, r: Resolved) -> dict:
    if r.preset == "demo" or r.app_mode.value == "demo":
        return _skipped("demo mode: placeholder art")
    provider = r.get("IMAGE_PROVIDER") or "openai"
    if provider == "comfyui":
        url = r.get("COMFYUI_URL")
        if not url:
            return _result("error", None, "no ComfyUI URL configured")
        started = time.perf_counter()
        try:
            response = await _request(client, "GET", url.rstrip("/") + "/system_stats")
        except Exception as exc:
            log.warning("probe comfyui failed: %s", type(exc).__name__)
            return _result("error", started, _explain(exc))
        if response.status_code >= 300:
            return _result("error", started, _http_error(response))
        try:
            stats = response.json()
            devices = [d.get("name", "?") for d in stats.get("devices", [])]
            version = stats.get("system", {}).get("comfyui_version")
        except (ValueError, AttributeError):
            return _result("error", started, "reachable, but /system_stats did not return JSON (is this ComfyUI?)")
        return _result("ok", started, "ComfyUI " + (version or "reachable") + (f", device: {', '.join(devices)}" if devices else ""),
                       provider="comfyui")
    base = r.get("LLM_BASE_URL")
    if not base:
        return _result("error", None, "no base URL configured (images use the LLM endpoint)")
    result = await _models(client, base, r.get("LLM_API_KEY"), r.get("OPENAI_IMAGE_MODEL"), "image")
    result["provider"] = "openai"
    return result


def _tesseract_info() -> tuple[str | None, list[str], str]:
    """(path, installed language codes, error). Separate function so tests can replace it."""
    exe = shutil.which("tesseract")
    if not exe:
        return None, [], ""
    try:
        out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=TIMEOUT, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        return exe, [], type(exc).__name__
    return exe, [line.strip() for line in out.stdout.splitlines()[1:] if line.strip()], ""


async def _ocr(client, r: Resolved) -> dict:
    engine = r.get("OCR_PROVIDER") or "off"
    if engine == "off":
        return _skipped("OCR is off: scanned pages are not read")
    if engine == "llm":
        model = r.get("OCR_MODEL")
        if not r.get("LLM_API_KEY") or not r.get("LLM_BASE_URL"):
            return _result("error", None, "the llm engine needs the LLM base URL and key")
        if not model:
            return _result("error", None, "the llm engine needs OCR_MODEL (a vision-capable model)")
        result = await _models(client, r.get("LLM_BASE_URL"), r.get("LLM_API_KEY"), model, "ocr")
        result["engine"] = "llm"
        return result
    if engine != "tesseract":
        return _result("error", None, f"unknown OCR engine {engine!r}")
    started = time.perf_counter()
    exe, langs, error = await asyncio.to_thread(_tesseract_info)
    if not exe:
        return _result("error", started, "the tesseract command is not installed (macOS: brew install tesseract; Debian/Ubuntu: apt install tesseract-ocr; the Docker image includes it)")
    if error:
        return _result("error", started, f"tesseract found at {exe} but --list-langs failed ({error})")
    wanted = [x for x in (r.get("OCR_LANG") or "eng").split("+") if x]
    missing = [x for x in wanted if x not in langs]
    if missing:
        return _result("warning", started, f"language pack missing: {', '.join(missing)} (installed: {', '.join(langs) or 'none'})",
                       engine="tesseract", languages=langs)
    return _result("ok", started, f"tesseract with {len(langs)} languages ({', '.join(langs[:8])}{'...' if len(langs) > 8 else ''})",
                   engine="tesseract", languages=langs)


async def run(resolved: Resolved, targets=("llm", "embedding", "image", "ocr")) -> dict:
    """Probe each requested provider concurrently; one failure never hides the others."""
    probes = {"llm": _llm, "embedding": _embedding, "image": _image, "ocr": _ocr}
    async with httpx.AsyncClient(timeout=TIMEOUT, transport=TRANSPORT, follow_redirects=False, trust_env=False) as client:
        names = [t for t in probes if t in targets]
        outcomes = await asyncio.gather(*(probes[n](client, resolved) for n in names), return_exceptions=True)
    results = {}
    for name, outcome in zip(names, outcomes):
        if isinstance(outcome, Exception):
            log.error("probe %s crashed: %s", name, type(outcome).__name__)
            outcome = _result("error", None, "probe failed: " + type(outcome).__name__)
        results[name] = outcome
        log.info("probe %s status=%s latency_ms=%s", name, outcome["status"], outcome["latency_ms"])
    return results
