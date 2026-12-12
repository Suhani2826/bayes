"""Server endpoints that don't need the AI, Manim or voices."""
import pytest
from fastapi.testclient import TestClient

from server import app as app_module, config


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)          # settings write to a throwaway .env
    monkeypatch.setattr(config, "refresh", lambda: None)
    return TestClient(app_module.app)


def test_other_websites_cannot_call_the_server(client):
    r = client.options("/settings", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "PUT"})
    assert "access-control-allow-origin" not in r.headers
    r = client.options("/settings", headers={"Origin": "null", "Access-Control-Request-Method": "PUT"})
    assert r.headers.get("access-control-allow-origin") == "null"


def test_settings_hide_keys(client, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "secret-key-1234")
    v = client.get("/settings").json()["values"]["GEMINI_API_KEY"]
    assert "secret" not in v and v.endswith("1234")


def test_settings_validate(client):
    assert client.put("/settings", json={"MANIM_QUALITY": "ultra"}).status_code == 400
    assert client.put("/settings", json={"STUDENT_LEVEL": "age 10\nEVIL=1"}).status_code == 400
    assert client.put("/settings", json={"LESSON_LENGTH": "short"}).status_code == 200
    assert "LESSON_LENGTH=short" in (config.ROOT / ".env").read_text()


def test_masked_key_is_not_saved(client):
    client.put("/settings", json={"GEMINI_API_KEY": "••••••••1234"})
    assert not (config.ROOT / ".env").exists() or "GEMINI_API_KEY" not in (config.ROOT / ".env").read_text()


def test_unknown_things_are_404(client):
    assert client.get("/jobs/doesnotexist").status_code == 404
    assert client.get("/live/doesnotexist").status_code == 404
    assert client.post("/voices/not-a-voice/download").status_code == 404
