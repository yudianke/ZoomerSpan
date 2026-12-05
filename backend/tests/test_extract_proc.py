import os
import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services import extract_proc
from app.services.errors import ServiceError
from pdf_factory import build_textbook
from test_api import upload
import slow_worker


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def test_hung_child_is_killed_at_the_hard_timeout(settings, tmp_path):
    marker = tmp_path / "pid.txt"
    started = time.monotonic()
    with pytest.raises(ServiceError) as caught:
        extract_proc.run_extraction(str(marker).encode(), settings, "x", worker=slow_worker.hang, timeout=1.5)
    assert caught.value.status_code == 422 and "too long" in caught.value.detail
    assert time.monotonic() - started < 10
    pid = int(marker.read_text())
    for _ in range(40):  # SIGKILL has been sent; give the OS a moment to reap it
        if not alive(pid):
            break
        time.sleep(0.1)
    assert not alive(pid), "the hung extraction process must be killed"


def test_crashed_and_failing_children_give_clear_errors(settings):
    with pytest.raises(ServiceError) as caught:
        extract_proc.run_extraction(b"x", settings, "x", worker=slow_worker.crash, timeout=20)
    assert caught.value.status_code == 422 and "stopped unexpectedly" in caught.value.detail
    with pytest.raises(ServiceError) as caught:
        extract_proc.run_extraction(b"x", settings, "x", worker=slow_worker.boom, timeout=20)
    assert caught.value.status_code == 422


def test_upload_through_the_subprocess_matches_in_process(settings):
    settings.extract_subprocess = True
    content = build_textbook(pages=4, outline=True)
    with TestClient(create_app(settings)) as client:
        sub = client.post("/api/documents", files={"file": ("book.pdf", content)})
        assert sub.status_code == 200, sub.text
        sub = sub.json()
        settings.extract_subprocess = False
        settings.assets_dir = settings.assets_dir.parent / "assets2"
        inproc = client.post("/api/documents", files={"file": ("book.pdf", content)}).json()
    assert [f["label"] for f in sub["figures"]] == [f["label"] for f in inproc["figures"]] == ["Figure 1.1", "Table 1", "Figure 1.2"]
    assert [s["title"] for s in sub["sections"]] == [s["title"] for s in inproc["sections"]]
    assert sub["title"] == inproc["title"] and sub["page_count"] == 4


def test_upload_returns_422_when_the_parser_hangs(settings, monkeypatch):
    settings.extract_subprocess = True
    settings.extract_hard_timeout_seconds = 1.5
    monkeypatch.setattr(extract_proc, "extract_worker", slow_worker.hang)
    with TestClient(create_app(settings)) as client:
        marker = settings.assets_dir.parent / "pid.txt"
        content = b"%PDF-1.4\n" + str(marker).encode()  # the fake worker treats the whole body as a path
        response = client.post("/api/documents", files={"file": ("hostile.pdf", content)})
    assert response.status_code == 422 and "too long" in response.json()["detail"]
    pid = int(marker.read_text())
    for _ in range(40):
        if not alive(pid):
            break
        time.sleep(0.1)
    assert not alive(pid)


def test_encrypted_and_corrupt_pdfs_still_get_clear_422s_via_subprocess(settings):
    settings.extract_subprocess = True
    with TestClient(create_app(settings)) as client:
        assert upload(client, b"%PDF-1.7\nnot really a pdf", "x.pdf").status_code == 422
