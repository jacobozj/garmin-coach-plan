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


def test_workout_crud_revision_and_preview_flags_missing_hr_zone(tmp_path, monkeypatch):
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
    assert preview["garmin_translation"] == "blocked"
    assert preview["external_effect"] is False
    assert preview["garmin_dto_preview"] is None
    assert preview["known_duration_seconds"] == 1800
    assert preview["duration_complete"] is False
    assert [item["code"] for item in preview["flags"]] == ["duration_unknown"]
    assert [item["code"] for item in preview["issues"]] == ["missing_target_basis"]
    assert preview["issues"][0]["path"] == "steps[1].steps[1].target"

    changed = client.put(f"/api/workouts/{workout['id']}", json={"name": "Fondo", "sport": "running", "steps": [
        {"kind": "open", "notes": "Suave, a sensaciones"},
    ]})
    assert changed.json()["workout"]["revision"] == 2
    open_preview = client.get(f"/api/workouts/{workout['id']}/preview").json()
    assert open_preview["flags"][0]["code"] == "open_step"
    assert open_preview["known_duration_seconds"] == 0
    assert open_preview["garmin_translation"] == "blocked"
    revisions = client.get(f"/api/workouts/{workout['id']}/revisions").json()["revisions"]
    assert [item["revision"] for item in revisions] == [1]
    assert revisions[0]["snapshot"]["name"] == "Umbral"
    assert client.get("/api/workouts").json()["workouts"][0]["name"] == "Fondo"
    assert client.delete(f"/api/workouts/{workout['id']}").json()["external_effect"] is False
    assert client.get(f"/api/workouts/{workout['id']}").status_code == 404


def test_workout_preview_builds_audited_garmin_dto_without_external_effect(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    created = client.post("/api/workouts", json={"name": "Repeticiones", "sport": "running", "steps": [
        {"kind": "warmup", "duration_type": "seconds", "duration_value": 300},
        {"kind": "repeat", "repeat_count": 3, "steps": [
            {"kind": "interval", "duration_type": "meters", "duration_value": 400,
             "target": {"type": "pace_seconds_per_km", "minimum": 240, "maximum": 300}},
            {"kind": "recovery", "duration_type": "seconds", "duration_value": 90,
             "target": {"type": "heart_rate_bpm", "minimum": 110, "maximum": 140}},
        ]},
    ]}).json()["workout"]
    preview = client.get(f"/api/workouts/{created['id']}/preview").json()
    dto = preview["garmin_dto_preview"]
    assert preview["valid"] is True
    assert preview["garmin_translation"] == "preview_ready"
    assert preview["external_effect"] is False
    assert dto["workoutName"] == "Repeticiones"
    group = dto["workoutSegments"][0]["workoutSteps"][1]
    assert group["type"] == "RepeatGroupDTO"
    assert group["stepOrder"] == 2 and group["numberOfIterations"] == 3
    assert group["workoutSteps"][0]["stepOrder"] == 3
    assert group["workoutSteps"][0]["targetValueOne"] == 1000 / 300
    assert group["workoutSteps"][0]["targetValueTwo"] == 1000 / 240
    assert group["workoutSteps"][1]["targetValueOne"] == 110


def test_workout_preview_marks_unmapped_targets_and_maps_strength_metadata(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    cadence = client.post("/api/workouts", json={"name": "Cadencia", "sport": "road_cycling", "steps": [
        {"kind": "interval", "duration_type": "seconds", "duration_value": 60,
         "target": {"type": "cadence_rpm", "minimum": 80, "maximum": 95}},
    ]}).json()["workout"]
    cadence_preview = client.get(f"/api/workouts/{cadence['id']}/preview").json()
    assert cadence_preview["garmin_translation"] == "blocked"
    assert cadence_preview["issues"][0]["code"] == "unsupported_target"
    assert cadence_preview["garmin_dto_preview"] is None

    assert client.post("/api/workouts", json={"name": "Fuerza sin ejercicio", "sport": "strength", "steps": [
        {"kind": "interval", "duration_type": "repetitions", "duration_value": 10},
    ]}).status_code == 422
    strength_response = client.post("/api/workouts", json={"name": "Sentadillas", "sport": "strength", "steps": [
        {"kind": "interval", "duration_type": "repetitions", "duration_value": 10,
         "category": "SQUAT", "exercise_name": "BARBELL_SQUAT"},
    ]}).json()["workout"]
    strength_preview = client.get(f"/api/workouts/{strength_response['id']}/preview").json()
    strength_dto = strength_preview["garmin_dto_preview"]
    assert strength_preview["garmin_translation"] == "preview_ready"
    assert strength_dto["sportType"] == {"sportTypeId": 5, "sportTypeKey": "strength_training"}
    exercise = strength_dto["workoutSegments"][0]["workoutSteps"][0]
    assert exercise["category"] == "SQUAT" and exercise["exerciseName"] == "BARBELL_SQUAT"
    assert exercise["endCondition"] == {"conditionTypeId": 10, "conditionTypeKey": "reps"}

    mobility = client.post("/api/workouts", json={"name": "Movilidad", "sport": "mobility", "steps": [
        {"kind": "interval", "duration_type": "seconds", "duration_value": 120},
    ]}).json()["workout"]
    mobility_preview = client.get(f"/api/workouts/{mobility['id']}/preview").json()
    assert mobility_preview["garmin_dto_preview"]["sportType"] == {"sportTypeId": 11, "sportTypeKey": "mobility"}


def test_workout_rejects_implicit_units_and_invalid_repeat_tree(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    root = {"name": "Prueba", "sport": "running"}
    assert client.post("/api/workouts", json={**root, "steps": [{"kind": "interval", "duration_value": 60}]}).status_code == 422
    assert client.post("/api/workouts", json={**root, "steps": [{"kind": "repeat", "repeat_count": 3, "steps": []}]}).status_code == 422
    assert client.post("/api/workouts", json={**root, "steps": [{"kind": "interval", "duration_type": "seconds", "duration_value": 60, "duration_unit": "seconds"}]}).status_code == 422
