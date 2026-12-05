import json
import os

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers import probe, store
from app.providers.resolve import _applied, apply_environment, mask_secret, reset_applied, resolve

SECRET = "sk-test-0123456789abcdef"
MANAGED = ["APP_MODE", "PROVIDER_PRESET", "VISUAL_MODE", "ADMIN_TOKEN", "SETTINGS_ALLOW_PRIVATE", "LLM_BASE_URL", "LLM_API_KEY", "LLM_TEXT_MODEL",
           "LLM_RESPONSE_FORMAT", "OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_TEXT_MODEL", "LLM_API_STYLE", "EMBEDDING_BASE_URL", "EMBEDDING_API_KEY", "EMBEDDING_MODEL",
           "IMAGE_PROVIDER", "OPENAI_IMAGE_MODEL", "COMFYUI_URL", "OCR_PROVIDER", "OCR_MODEL", "OCR_LANG", "OCR_MAX_PAGES"]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    for name in MANAGED:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SETTINGS_FILE", str(tmp_path / "settings.json"))
    reset_applied()
    yield
    for name in list(_applied):  # leave os.environ as it was for other test modules
        os.environ.pop(name, None)
    reset_applied()


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    """Hostnames resolve to a public documentation address unless a test says otherwise (no real DNS in tests)."""
    table = {"localhost": ["127.0.0.1"], "rebind.example": ["93.184.216.34", "169.254.169.254"], "meta.example": ["169.254.169.254"]}

    async def resolve_host(host):
        return table.get(host, ["93.184.216.34"])

    monkeypatch.setattr(probe, "RESOLVER", resolve_host)


@pytest.fixture
def api(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'app.db'}", media_dir=tmp_path / "media",
                        agent_cache_dir=tmp_path / "cache", agent_cache_enabled=False)
    with TestClient(create_app(settings)) as client:
        client.settings = settings
        yield client


def field(view, provider, key):
    return next(f for f in view["providers"][provider]["fields"] if f["key"] == key)


# --- precedence -----------------------------------------------------------------------------------

def test_default_is_demo_without_models():
    r = resolve({}, {})
    assert (r.preset, r.app_mode.value) == ("demo", "demo")
    assert r.get("LLM_BASE_URL") == "" and r.get("EMBEDDING_BASE_URL") == ""


def test_preset_defaults_then_file_then_env():
    assert resolve({}, {"preset": "local"}).get("LLM_BASE_URL") == "http://localhost:11434/v1"
    file_data = {"preset": "local", "llm": {"base_url": "http://box:1234/v1", "model": "from-file"}}
    r = resolve({"LLM_TEXT_MODEL": "from-env"}, file_data)
    assert (r.fields["LLM_BASE_URL"].value, r.fields["LLM_BASE_URL"].source) == ("http://box:1234/v1", "file")
    assert (r.fields["LLM_TEXT_MODEL"].value, r.fields["LLM_TEXT_MODEL"].source) == ("from-env", "env")
    assert r.fields["LLM_API_STYLE"].source == "preset"


def test_env_preset_beats_file_and_empty_env_counts_as_unset():
    r = resolve({"PROVIDER_PRESET": "gateway", "LLM_API_KEY": ""}, {"preset": "local", "llm": {"api_key": "k"}})
    assert (r.preset, r.preset_source) == ("gateway", "env")
    assert r.fields["LLM_API_KEY"].source == "file"


def test_legacy_app_mode_live_means_cloud_and_explicit_app_mode_wins():
    r = resolve({"APP_MODE": "live"}, {})
    assert (r.preset, r.app_mode.value) == ("cloud", "live")
    r = resolve({"APP_MODE": "demo"}, {"preset": "local"})
    assert (r.preset, r.app_mode.value, r.app_mode.source) == ("local", "demo", "env")


def test_embedding_inherits_llm_in_hosted_presets_but_local_defaults_to_bm25():
    cloud = resolve({"LLM_API_KEY": SECRET}, {"preset": "cloud"})
    assert cloud.fields["EMBEDDING_BASE_URL"].source == "inherited"
    assert cloud.get("EMBEDDING_API_KEY") == SECRET
    assert resolve({}, {"preset": "local"}).get("EMBEDDING_BASE_URL") == ""
    explicit_off = resolve({"LLM_API_KEY": SECRET}, {"preset": "cloud", "embedding": {"base_url": ""}})
    assert explicit_off.get("EMBEDDING_BASE_URL") == ""


def test_apply_environment_sets_missing_vars_only_and_cleans_up(monkeypatch):
    monkeypatch.setenv("LLM_TEXT_MODEL", "real-env-model")
    apply_environment({"preset": "local"})
    import os
    assert os.environ["LLM_TEXT_MODEL"] == "real-env-model"
    assert os.environ["LLM_BASE_URL"] == "http://localhost:11434/v1" and os.environ["APP_MODE"] == "live"
    apply_environment({"preset": "demo"})
    assert "LLM_BASE_URL" not in os.environ and os.environ["APP_MODE"] == "demo"
    assert os.environ["LLM_TEXT_MODEL"] == "real-env-model"


def test_settings_from_env_uses_settings_file(monkeypatch, tmp_path):
    store.save({"preset": "local"})
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'x.db'}")
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    assert Settings.from_env().app_mode == "live"


def test_corrupt_settings_file_is_ignored(tmp_path):
    (tmp_path / "settings.json").write_text("{not json")
    assert store.load() == {}
    (tmp_path / "settings.json").write_text(json.dumps({"preset": "bogus", "llm": {"nope": "x", "model": "m"}}))
    assert store.load() == {"llm": {"model": "m"}}


# --- masking --------------------------------------------------------------------------------------

def test_mask_secret():
    assert mask_secret("") == {"configured": False, "last4": None}
    assert mask_secret("short") == {"configured": True, "last4": None}
    assert mask_secret(SECRET) == {"configured": True, "last4": "cdef"}


def test_api_never_returns_plaintext_key(api):
    response = api.put("/api/settings", json={"preset": "gateway", "llm": {"api_key": SECRET, "base_url": "https://gw.example/v1"}})
    assert response.status_code == 200
    assert SECRET not in response.text and SECRET not in api.get("/api/settings").text
    key = field(response.json(), "llm", "api_key")
    assert key["configured"] is True and key["last4"] == "cdef" and "value" not in key
    saved = json.loads(store.settings_path().read_text())
    assert saved["llm"]["api_key"] == SECRET  # persisted for the server, 0600
    assert oct(store.settings_path().stat().st_mode & 0o777) == "0o600"


# --- settings API ---------------------------------------------------------------------------------

def test_get_lists_presets_and_fields(api):
    view = api.get("/api/settings").json()
    assert view["preset"] == "demo" and view["app_mode"] == "demo" and view["access"] == "local"
    assert [p["id"] for p in view["presets"]] == ["cloud", "gateway", "local", "demo"]
    assert field(view, "image", "comfyui_url")["env"] == "COMFYUI_URL"
    assert all("LLM_API_KEY" not in p["defaults"] for p in view["presets"])


def test_put_switches_preset_updates_runtime_mode_and_env(api):
    import os
    view = api.put("/api/settings", json={"preset": "local", "llm": {"model": "qwen3:4b"}}).json()
    assert view["app_mode"] == "live" and api.app.state.settings.app_mode == "live"
    assert field(view, "llm", "model")["value"] == "qwen3:4b" and field(view, "llm", "model")["saved"]
    assert os.environ["LLM_TEXT_MODEL"] == "qwen3:4b"
    view = api.put("/api/settings", json={"llm": {"model": None}}).json()
    assert field(view, "llm", "model")["value"] == "qwen3:8b" and not field(view, "llm", "model")["saved"]
    view = api.put("/api/settings", json={"preset": "demo"}).json()
    assert api.app.state.settings.app_mode == "demo"


def test_env_locked_field_is_reported(api, monkeypatch):
    monkeypatch.setenv("LLM_TEXT_MODEL", "pinned")
    api.put("/api/settings", json={"preset": "local", "llm": {"model": "ignored"}})
    model = field(api.get("/api/settings").json(), "llm", "model")
    assert (model["value"], model["source"], model["locked"]) == ("pinned", "env", True)


@pytest.mark.parametrize("body", [
    {"preset": "nope"}, {"llm": {"base_url": "ftp://x"}}, {"llm": {"base_url": "javascript:alert(1)"}},
    {"llm": {"api_style": "soap"}}, {"image": {"provider": "dalle"}}, {"llm": {"bogus": "x"}},
    {"llm": {"model": "a\nb"}}, {"unknown": {}}, {"llm": {"model": "x" * 2001}},
])
def test_put_rejects_invalid_values(api, body):
    assert api.put("/api/settings", json=body).status_code == 422
    assert not store.settings_path().exists()


# --- access control -------------------------------------------------------------------------------

def test_remote_clients_are_refused_without_token(api):
    remote = TestClient(api.app, client=("203.0.113.9", 5000))
    for call in (lambda c: c.get("/api/settings"), lambda c: c.put("/api/settings", json={"preset": "local"}),
                 lambda c: c.post("/api/settings/test")):
        assert call(remote).status_code == 403
    assert not store.settings_path().exists()


def test_proxied_and_cross_site_requests_are_refused(api):
    assert api.get("/api/settings", headers={"X-Forwarded-For": "8.8.8.8"}).status_code == 403
    assert api.put("/api/settings", json={"preset": "local"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert api.get("/api/settings", headers={"Origin": "http://localhost:3000"}).status_code == 200


def test_private_network_requires_opt_in(api, monkeypatch):
    docker = TestClient(api.app, client=("172.18.0.1", 5000))
    assert docker.get("/api/settings").status_code == 403
    monkeypatch.setenv("SETTINGS_ALLOW_PRIVATE", "true")
    assert docker.get("/api/settings").status_code == 200


def test_admin_token_gates_everything(api, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret-token")
    remote = TestClient(api.app, client=("203.0.113.9", 5000))
    assert remote.get("/api/settings").status_code == 401
    assert remote.get("/api/settings", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert api.get("/api/settings").status_code == 401  # local is not special once a token exists
    ok = remote.put("/api/settings", json={"preset": "gateway"}, headers={"Authorization": "Bearer s3cret-token"})
    assert ok.status_code == 200 and ok.json()["access"] == "token"
    assert remote.get("/api/settings", headers={"X-Admin-Token": "s3cret-token"}).status_code == 200
    assert "s3cret-token" not in ok.text


# --- connectivity test (mocked transport) ---------------------------------------------------------

def mock_transport(handler):
    return httpx.MockTransport(handler)


def test_test_endpoint_probes_each_provider(api, monkeypatch):
    seen = []

    def handler(request: httpx.Request):
        seen.append((request.method, str(request.url), request.headers.get("authorization")))
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen3:8b"}, {"id": "other"}]})
        if request.url.path == "/v1/embeddings":
            return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2, 0.3]}]})
        if request.url.path == "/system_stats":
            return httpx.Response(200, json={"system": {"comfyui_version": "0.9"}, "devices": [{"name": "cuda:0 RTX"}]})
        return httpx.Response(404)

    monkeypatch.setattr(probe, "TRANSPORT", mock_transport(handler))
    api.put("/api/settings", json={"preset": "local", "embedding": {"base_url": "http://localhost:11434/v1"}})
    body = api.post("/api/settings/test").json()
    results = body["results"]
    assert results["llm"]["status"] == "ok" and results["llm"]["latency_ms"] is not None and "qwen3:8b" in results["llm"]["models"]
    assert results["embedding"]["status"] == "ok" and results["embedding"]["dimensions"] == 3
    assert results["image"]["status"] == "ok" and "0.9" in results["image"]["detail"]
    assert ("GET", "http://127.0.0.1:8188/system_stats", None) in seen
    assert SECRET not in json.dumps(body)


def test_test_endpoint_reports_failures_and_skips(api, monkeypatch):
    def handler(request: httpx.Request):
        if request.url.path.endswith("/models"):
            return httpx.Response(401)
        raise httpx.ConnectError("boom", request=request)

    monkeypatch.setattr(probe, "TRANSPORT", mock_transport(handler))
    api.put("/api/settings", json={"preset": "local", "llm": {"api_key": SECRET}})
    results = api.post("/api/settings/test").json()["results"]
    assert results["llm"]["status"] == "error" and "key rejected" in results["llm"]["detail"]
    assert results["embedding"]["status"] == "skipped"
    assert results["image"]["status"] == "error" and "cannot connect" in results["image"]["detail"]
    assert SECRET not in json.dumps(results)


def test_test_endpoint_warns_when_model_missing_and_demo_skips(api, monkeypatch):
    monkeypatch.setattr(probe, "TRANSPORT", mock_transport(lambda r: httpx.Response(200, json={"data": [{"id": "llama3.2:3b"}]})))
    assert all(r["status"] == "skipped" for r in api.post("/api/settings/test").json()["results"].values())
    api.put("/api/settings", json={"preset": "local", "image": {"provider": "openai"}})
    results = api.post("/api/settings/test", json={"targets": ["llm", "image"]}).json()["results"]
    assert results["llm"]["status"] == "warning" and "ollama pull qwen3:8b" in results["llm"]["detail"]
    assert set(results) == {"llm", "image"}
    assert api.post("/api/settings/test", json={"targets": ["x"]}).status_code == 422


# --- older variable names and the image endpoint ---------------------------------------------------

def test_legacy_openai_variables_are_honoured_as_environment():
    r = resolve({"OPENAI_API_KEY": SECRET, "OPENAI_TEXT_MODEL": "old-model", "OPENAI_BASE_URL": "http://old/v1"},
                {"preset": "gateway", "llm": {"model": "ignored"}})
    assert (r.get("LLM_API_KEY"), r.fields["LLM_API_KEY"].source) == (SECRET, "env")
    assert (r.get("LLM_TEXT_MODEL"), r.fields["LLM_TEXT_MODEL"].source) == ("old-model", "env")
    assert r.get("LLM_BASE_URL") == "http://old/v1"
    assert resolve({"LLM_TEXT_MODEL": "new", "OPENAI_TEXT_MODEL": "old"}, {}).get("LLM_TEXT_MODEL") == "new"


def test_image_module_gets_the_llm_endpoint_in_hosted_presets_only():
    import os
    r = resolve({}, {"preset": "gateway", "llm": {"base_url": "https://gw/v1", "api_key": SECRET}})
    assert r.derived["OPENAI_BASE_URL"].value == "https://gw/v1" and r.derived["OPENAI_API_KEY"].value == SECRET
    assert resolve({}, {"preset": "local"}).derived == {}  # ComfyUI: nothing leaks into OPENAI_*
    assert resolve({"OPENAI_API_KEY": "real"}, {"preset": "cloud"}).derived["OPENAI_API_KEY"].source == "env"
    own = resolve({"OPENAI_API_KEY": "mine"}, {"preset": "local", "image": {"provider": "openai"}})
    assert own.derived["OPENAI_API_KEY"].value == "mine" and "OPENAI_BASE_URL" not in own.derived
    assert own.get("LLM_API_KEY") == "local"  # the OpenAI key is never sent to the local text server
    apply_environment({"preset": "gateway", "llm": {"api_key": SECRET}})
    assert os.environ["OPENAI_API_KEY"] == SECRET
    apply_environment({"preset": "local"})
    assert "OPENAI_API_KEY" not in os.environ and os.environ["LLM_API_KEY"] == "local"


# --- CORS -----------------------------------------------------------------------------------------

def test_dev_cors_allows_any_localhost_port_but_not_other_hosts(api):
    for origin, allowed in [("http://localhost:3001", True), ("http://127.0.0.1:5173", True),
                            ("http://localhost.evil.example", False), ("https://evil.example", False)]:
        header = api.get("/api/health", headers={"Origin": origin}).headers.get("access-control-allow-origin")
        assert (header == origin) is allowed, origin


def test_production_cors_uses_the_whitelist_only(tmp_path, monkeypatch):
    monkeypatch.setenv("ENV", "production")
    settings = Settings(app_mode="live", database_url=f"sqlite:///{tmp_path / 'p.db'}", media_dir=tmp_path / "media",
                        agent_cache_dir=tmp_path / "cache", cors_origins=("https://app.example",))
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health", headers={"Origin": "http://localhost:3001"}).headers.get("access-control-allow-origin") is None
        assert client.get("/api/health", headers={"Origin": "https://app.example"}).headers["access-control-allow-origin"] == "https://app.example"


# --- OCR ------------------------------------------------------------------------------------------

def test_local_preset_defaults_to_tesseract_and_others_to_off():
    assert resolve({}, {"preset": "local"}).get("OCR_PROVIDER") == "tesseract"
    assert resolve({}, {"preset": "gateway"}).get("OCR_PROVIDER") == ""  # unset = off
    assert resolve({}, {"preset": "gateway", "ocr": {"provider": "llm", "model": "vision-x"}}).get("OCR_MODEL") == "vision-x"


def test_ocr_settings_refresh_the_running_settings_and_validate_numbers(api):
    assert api.put("/api/settings", json={"preset": "local", "ocr": {"max_pages": "40", "lang": "eng+deu"}}).status_code == 200
    assert (api.app.state.settings.ocr_provider, api.app.state.settings.ocr_max_pages, api.app.state.settings.ocr_lang) == ("tesseract", 40, "eng+deu")
    api.put("/api/settings", json={"preset": "demo", "ocr": {"max_pages": None, "lang": None}})
    assert (api.app.state.settings.ocr_provider, api.app.state.settings.ocr_max_pages) == ("off", None)
    for bad in ({"max_pages": "abc"}, {"max_pages": "0"}, {"dpi": "1.5"}, {"provider": "magic"}):
        assert api.put("/api/settings", json={"ocr": bad}).status_code == 422


@pytest.mark.parametrize("info,status,text", [
    ((None, [], ""), "error", "not installed"),
    (("/usr/bin/tesseract", ["eng", "osd"], ""), "ok", "2 languages"),
    (("/usr/bin/tesseract", ["eng"], ""), "warning", "deu"),
    (("/usr/bin/tesseract", [], "CalledProcessError"), "error", "--list-langs failed"),
])
def test_ocr_probe_checks_tesseract_and_language_packs(api, monkeypatch, info, status, text):
    monkeypatch.setattr(probe, "_tesseract_info", lambda: info)
    lang = {"lang": "eng+deu"} if status == "warning" else {}
    api.put("/api/settings", json={"preset": "local", "ocr": lang})
    result = api.post("/api/settings/test", json={"targets": ["ocr"]}).json()["results"]["ocr"]
    assert result["status"] == status and text in result["detail"]


def test_ocr_probe_llm_engine_needs_a_vision_model_and_skips_when_off(api, monkeypatch):
    monkeypatch.setattr(probe, "TRANSPORT", mock_transport(lambda r: httpx.Response(200, json={"data": [{"id": "vision-x"}]})))
    assert api.post("/api/settings/test", json={"targets": ["ocr"]}).json()["results"]["ocr"]["status"] == "skipped"
    api.put("/api/settings", json={"preset": "gateway", "llm": {"base_url": "https://gw/v1", "api_key": SECRET}, "ocr": {"provider": "llm"}})
    assert "OCR_MODEL" in api.post("/api/settings/test", json={"targets": ["ocr"]}).json()["results"]["ocr"]["detail"]
    api.put("/api/settings", json={"ocr": {"model": "vision-x"}})
    assert api.post("/api/settings/test", json={"targets": ["ocr"]}).json()["results"]["ocr"]["status"] == "ok"


def test_empty_variables_are_removed_so_module_defaults_apply(monkeypatch):
    monkeypatch.setenv("OCR_MAX_PAGES", "")  # docker compose passes unset variables as empty strings
    monkeypatch.setenv("LLM_API_KEY", "")
    apply_environment({})
    assert "OCR_MAX_PAGES" not in os.environ and "LLM_API_KEY" not in os.environ
    assert Settings.from_env().ocr_max_pages is None


# --- SSRF guard (SEC-13) ----------------------------------------------------------------------------

def blocked_probe(api, monkeypatch, llm_url):
    seen = []
    monkeypatch.setattr(probe, "TRANSPORT", mock_transport(lambda r: seen.append(str(r.url)) or httpx.Response(200, json={"data": []})))
    api.put("/api/settings", json={"preset": "gateway", "llm": {"base_url": llm_url, "api_key": SECRET}})
    result = api.post("/api/settings/test", json={"targets": ["llm"]}).json()["results"]["llm"]
    return result, seen


@pytest.mark.parametrize("url", ["http://meta.example/v1", "http://rebind.example/v1"])
def test_probe_refuses_metadata_addresses_by_resolved_ip(api, monkeypatch, url):
    result, seen = blocked_probe(api, monkeypatch, url)
    assert result["status"] == "error" and "refused" in result["detail"] and seen == []


@pytest.mark.parametrize("url", ["http://169.254.169.254/v1", "http://0.0.0.0:11434/v1", "http://[fe80::1]/v1", "http://[fd00:ec2::254]/v1", "http://[::ffff:169.254.169.254]/v1"])
def test_saving_a_blocked_ip_literal_is_rejected(api, url):
    assert api.put("/api/settings", json={"llm": {"base_url": url}}).status_code == 422


def test_probe_pins_the_checked_address_and_keeps_local_hosts_allowed(api, monkeypatch):
    result, seen = blocked_probe(api, monkeypatch, "https://gw.example/v1")
    assert result["status"] == "ok" and seen == ["https://93.184.216.34/v1/models"]  # connected to the IP that was checked
    for local in ("http://localhost:11434/v1", "http://192.168.1.20:1234/v1", "http://host.docker.internal:11434/v1"):
        result, _ = blocked_probe(api, monkeypatch, local)
        assert result["status"] in ("ok", "warning"), local


def test_probe_does_not_follow_redirects(api, monkeypatch):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})

    monkeypatch.setattr(probe, "TRANSPORT", mock_transport(handler))
    api.put("/api/settings", json={"preset": "gateway", "llm": {"base_url": "https://gw.example/v1", "api_key": SECRET}})
    result = api.post("/api/settings/test", json={"targets": ["llm"]}).json()["results"]["llm"]
    assert result["status"] == "error" and "redirect" in result["detail"] and len(calls) == 1


def test_blocked_reason_classification():
    for ip in ("169.254.169.254", "0.0.0.0", "fe80::1", "fd00:ec2::254", "100.100.100.200", "224.0.0.1", "::ffff:169.254.1.1"):
        assert probe.blocked_reason(ip), ip
    for ip in ("127.0.0.1", "::1", "10.0.0.5", "192.168.0.9", "172.17.0.2", "93.184.216.34"):
        assert probe.blocked_reason(ip) == "", ip
