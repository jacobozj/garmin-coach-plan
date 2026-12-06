from datetime import date, datetime, timezone

from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base, PlannedExercise


def make_client(tmp_path, monkeypatch, mode="demo"):
    monkeypatch.setenv("GARMIN_MODE", mode)
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("GARMIN_WORKOUT_WRITES_ENABLED", "false")
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'executions.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    return TestClient(create_app(DemoGarminGateway(), sessions)), sessions


def strength_payload(**changes):
    payload = {
        "local_date": "2026-12-03",
        "sport": "strength",
        "title": "Fuerza torso",
        "notes": None,
        "planned_session_id": None,
        "activity_external_id": None,
        "exercises": [
            {"name": "Press banca", "body_region": "Pecho", "sets": [
                {"repetitions": 8, "load_kg": 40},
                {"repetitions": 7, "load_kg": 40},
            ]},
            {"name": "Plancha", "body_region": "Core", "sets": [{"repetitions": None, "load_kg": None}]},
        ],
    }
    return payload | changes


def test_manual_execution_crud_is_separate_from_plan_and_activity(tmp_path, monkeypatch):
    client, sessions = make_client(tmp_path, monkeypatch)
    plan = client.post("/api/plans", json={
        "name": "Rutina", "start_date": "2026-12-01", "end_date": "2026-12-31",
    }).json()["plan"]
    planned = client.post(f"/api/plans/{plan['id']}/sessions", json={
        "title": "Sentadilla prescrita", "sport": "strength", "local_date": "2026-12-03",
    }).json()["session"]
    with sessions.begin() as db:
        db.add(PlannedExercise(
            id="planned-1", account_id="demo", session_id=planned["id"],
            ordinal=0, name="Sentadilla", body_region=None, instructions=None,
            sets=3, repetitions=10, load_kg=20, duration_seconds=None, rest_seconds=60,
            source="manual", created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc),
        ))

    created = client.post("/api/executions", json=strength_payload())
    assert created.status_code == 201
    execution = created.json()["execution"]
    assert execution["source"] == "manual"
    assert [exercise["ordinal"] for exercise in execution["exercises"]] == [0, 1]
    assert execution["exercises"][0]["sets"][1] == {"repetitions": 7, "load_kg": 40.0, "notes": None}
    assert execution["exercises"][1]["sets"][0]["load_kg"] is None
    assert created.json()["external_effect"] is False
    assert client.get("/api/executions?sport=strength").json()["executions"][0]["id"] == execution["id"]

    edited = strength_payload(title="Fuerza modificada", exercises=[{"name": "Remo", "sets": [{"repetitions": 12}]}])
    assert client.put(f"/api/executions/{execution['id']}", json=edited).json()["execution"]["title"] == "Fuerza modificada"
    with sessions() as db:
        planned = db.get(PlannedExercise, "planned-1")
        assert planned.name == "Sentadilla" and planned.sets == 3
    assert client.delete(f"/api/executions/{execution['id']}").json()["external_effect"] is False
    assert client.get(f"/api/executions/{execution['id']}").status_code == 404


def test_execution_links_must_be_explicit_owned_and_completed(tmp_path, monkeypatch):
    client, sessions = make_client(tmp_path, monkeypatch)
    plan = client.post("/api/plans", json={
        "name": "Plan fuerza", "start_date": "2026-12-01", "end_date": "2026-12-31",
    }).json()["plan"]
    planned = client.post(f"/api/plans/{plan['id']}/sessions", json={
        "title": "Torso", "sport": "strength", "local_date": "2026-12-03", "status": "planned",
    }).json()["session"]
    invalid = strength_payload(planned_session_id=planned["id"])
    assert client.post("/api/executions", json=invalid).status_code == 422

    completed = client.patch(f"/api/plans/{plan['id']}/sessions/{planned['id']}", json={"status": "completed"})
    assert completed.status_code == 200
    linked = client.post("/api/executions", json=strength_payload(planned_session_id=planned["id"]))
    assert linked.status_code == 201

    with sessions.begin() as db:
        db.add(Activity(
            account_id="demo", external_id="strength-activity", name="Fuerza", sport="strength",
            start_utc=datetime.now(timezone.utc), local_date=date(2026, 12, 3), duration_s=1200,
            distance_m=None, source_json={"synthetic": True}, updated_at=datetime.now(timezone.utc),
        ))
    by_activity = client.post("/api/executions", json=strength_payload(
        activity_external_id="strength-activity",
    ))
    assert by_activity.status_code == 201
    assert client.post("/api/executions", json=strength_payload(
        planned_session_id=planned["id"], activity_external_id="strength-activity",
    )).status_code == 422

    real, _ = make_client(tmp_path / "other", monkeypatch, "real")
    assert real.get(f"/api/executions/{linked.json()['execution']['id']}").status_code == 404
    assert real.post("/api/executions", json=strength_payload(planned_session_id=planned["id"])).status_code == 422


def test_mobility_exec_records_duration_and_rejects_strength_sets(tmp_path, monkeypatch):
    client, _ = make_client(tmp_path, monkeypatch)
    payload = {
        "local_date": "2026-12-04", "sport": "mobility", "title": "Cadera",
        "exercises": [
            {"name": "Flexor de cadera", "body_region": "Cadera", "duration_seconds": 60},
            {"name": "Respiración", "duration_seconds": None},
        ],
    }
    result = client.post("/api/executions", json=payload)
    assert result.status_code == 201
    assert result.json()["execution"]["exercises"][0]["duration_seconds"] == 60
    invalid = payload | {"exercises": [{"name": "Estiramiento", "sets": [{"repetitions": 1}]}]}
    assert client.post("/api/executions", json=invalid).status_code == 422
    assert client.post("/api/executions", json=strength_payload(exercises=[{"name": "Sentadilla", "sets": []}])).status_code == 422
    assert client.post("/api/executions", json=strength_payload(units="lbs")).status_code == 422
