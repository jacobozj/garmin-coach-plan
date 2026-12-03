from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Base


def make_client(tmp_path, monkeypatch):
    monkeypatch.setenv("GARMIN_MODE", "demo")
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'workouts.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    return TestClient(create_app(DemoGarminGateway(), sessions))


def test_workout_crud_revision_and_preview_flags_missing_ftp_and_hr_zone(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    created = client.post("/api/workouts", json={"name": "Umbral", "sport": "road_cycling", "steps": [
        {"kind": "warmup", "duration_type": "seconds", "duration_value": 600},
        {"kind": "repeat", "repeat_count": 4, "steps": [
            {"kind": "interval", "duration_type": "seconds", "duration_value": 180,
             "target": {"type": "power_percent_ftp", "minimum": 95, "maximum": 105}},
            {"kind": "recovery", "duration_type": "seconds", "duration_value": 120,
             "target": {"type": "heart_rate_zone", "zone_name": "Z2", "minimum": 1, "maximum": 1}},
        ]},
        {"kind": "cooldown", "duration_type": "meters", "duration_value": 1000},
    ]})
    assert created.status_code == 201
    workout = created.json()["workout"]
    assert workout["revision"] == 1
    preview = client.get(f"/api/workouts/{workout['id']}/preview").json()
    assert preview["valid"] is False
    assert preview["garmin_translation"] == "not_attempted"
    assert preview["external_effect"] is False
    assert preview["known_duration_seconds"] == 1800
    assert preview["duration_complete"] is False
    assert [item["code"] for item in preview["flags"]] == ["duration_unknown"]
    assert [item["code"] for item in preview["issues"]] == ["missing_target_basis", "missing_target_basis"]
    assert preview["issues"][0]["path"] == "steps[1].steps[0].target"

    changed = client.put(f"/api/workouts/{workout['id']}", json={"name": "Fondo", "sport": "running", "steps": [
        {"kind": "open", "notes": "Suave, a sensaciones"},
    ]})
    assert changed.json()["workout"]["revision"] == 2
    open_preview = client.get(f"/api/workouts/{workout['id']}/preview").json()
    assert open_preview["flags"][0]["code"] == "open_step"
    assert open_preview["known_duration_seconds"] == 0
    revisions = client.get(f"/api/workouts/{workout['id']}/revisions").json()["revisions"]
    assert [item["revision"] for item in revisions] == [1]
    assert revisions[0]["snapshot"]["name"] == "Umbral"
    assert client.get("/api/workouts").json()["workouts"][0]["name"] == "Fondo"
    assert client.delete(f"/api/workouts/{workout['id']}").json()["external_effect"] is False
    assert client.get(f"/api/workouts/{workout['id']}").status_code == 404


def test_workout_rejects_implicit_units_and_invalid_repeat_tree(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    root = {"name": "Prueba", "sport": "running"}
    assert client.post("/api/workouts", json={**root, "steps": [{"kind": "interval", "duration_value": 60}]}).status_code == 422
    assert client.post("/api/workouts", json={**root, "steps": [{"kind": "repeat", "repeat_count": 3, "steps": []}]}).status_code == 422
    assert client.post("/api/workouts", json={**root, "steps": [{"kind": "interval", "duration_type": "seconds", "duration_value": 60, "duration_unit": "seconds"}]}).status_code == 422
