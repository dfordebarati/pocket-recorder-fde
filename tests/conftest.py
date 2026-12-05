"""Shared test setup: each test gets an empty data folder and no background worker,
so tests never touch the real database, the speech model or the LLM."""

import pytest
from fastapi.testclient import TestClient

from app import config, main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIO_DIR", tmp_path / "audio")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "app.db")
    monkeypatch.setattr(config, "RUN_WORKER", False)
    with TestClient(main.app) as test_client:
        yield test_client
