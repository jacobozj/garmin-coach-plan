from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Base


def profile_client(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'profile.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    return TestClient(create_app(DemoGarminGateway(), sessions)), sessions


def valid_profile():
    return {
        "display_name": "Atleta",
        "timezone": "America/Bogota",
        "unit_system": "metric",
        "goal": "Preparar una salida de ruta",
        "ftp_watts": None,
        "max_heart_rate_bpm": None,
        "sensors": ["heart_rate", "sleep_tracking"],
        "zones": [
            {"sport": "running", "metric": "heart_rate_bpm", "name": "Z1", "minimum": 100, "maximum": 120, "source": "user_declared", "effective_from": "2026-12-01"},
            {"sport": "running", "metric": "heart_rate_bpm", "name": "Z2", "minimum": 120, "maximum": 140, "source": "user_declared", "effective_from": "2026-12-01"},
        ],
        "availability": [
            {"weekday": 0, "available_minutes": 60, "preferred_sports": ["running"]},
            {"weekday": 6, "available_minutes": 180, "preferred_sports": ["road_cycling"]},
        ],
    }


def test_profile_starts_empty_and_persists_user_declared_values(tmp_path):
    client, sessions = profile_client(tmp_path)
    assert client.get("/api/profile").json() == {"profile": None, "source": None, "updated_at": None}

    saved = client.put("/api/profile", json=valid_profile())
    assert saved.status_code == 200
    assert saved.json()["source"] == "user_declared"
    assert saved.json()["profile"]["ftp_watts"] is None
    assert saved.json()["profile"]["zones"][0]["source"] == "user_declared"

    restarted = TestClient(create_app(DemoGarminGateway(), sessions))
    assert restarted.get("/api/profile").json()["profile"] == saved.json()["profile"]


def test_profile_rejects_unknown_fields_and_invalid_timezone(tmp_path):
    client, _ = profile_client(tmp_path)
    payload = valid_profile() | {"invented_metric": 42, "timezone": "Mars/Bogota"}
    assert client.put("/api/profile", json=payload).status_code == 422


def test_profile_rejects_duplicate_days_and_overlapping_zones(tmp_path):
    client, _ = profile_client(tmp_path)
    duplicate_day = valid_profile()
    duplicate_day["availability"].append({"weekday": 0, "available_minutes": 30, "preferred_sports": []})
    assert client.put("/api/profile", json=duplicate_day).status_code == 422

    overlap = valid_profile()
    overlap["zones"][1]["minimum"] = 119
    assert client.put("/api/profile", json=overlap).status_code == 422
