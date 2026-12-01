from fastapi.testclient import TestClient

from apps.api.app.main import create_app


def test_cloud_rejects_unprotected_api(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_ENV", "cloud")
    monkeypatch.setenv("INTERNAL_API_TOKEN", "a" * 32)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'auth.db'}")
    client = TestClient(create_app())
    assert client.get("/healthz").status_code == 200
    assert client.get("/api/capabilities").status_code == 401
    assert client.get("/api/capabilities", headers={"Authorization": "Bearer " + "a" * 32}).status_code == 200
