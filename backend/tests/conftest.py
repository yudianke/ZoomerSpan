import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Never read or write a developer's real data/settings.json while testing.
os.environ.setdefault("SETTINGS_FILE", str(Path(tempfile.mkdtemp(prefix="zs-test-settings-")) / "settings.json"))

from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    return Settings(database_url=f"sqlite:///{tmp_path / 'app.db'}", media_dir=tmp_path / "media",
                    agent_cache_dir=tmp_path / "cache", agent_cache_enabled=False,
                    assets_dir=tmp_path / "assets",
                    extract_subprocess=False)  # in-process keeps the suite fast; test_extract_proc.py covers the child process


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def lesson():
    return (Path(__file__).parent / "fixtures/renewable_energy.txt").read_bytes()
