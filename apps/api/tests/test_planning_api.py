from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base


def planning_client(tmp_path, monkeypatch, mode="demo", zone="America/Bogota"):
    monkeypatch.setenv("GARMIN_MODE", mode)
    monkeypatch.setenv("APP_TIMEZONE", zone)
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'planning.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    return TestClient(create_app(DemoGarminGateway(), sessions)), sessions


def create_plan(client):
    response = client.post("/api/plans", json={
        "name": "Plan base sintético",
        "goal": "Organizar una semana multideportiva",
        "start_date": "2026-12-07",
        "end_date": "2026-12-20",
        "status": "draft",
    })
    assert response.status_code == 201
    return response.json()["plan"]


def session_payload(sport="running", local_date="2026-12-08"):
    return {
        "title": "Sesión sintética",
        "sport": sport,
        "local_date": local_date,
        "start_time": "06:30",
        "duration_minutes": 45,
        "status": "planned",
        "notes": "Datos de prueba sin información personal",
        "matched_activity_id": None,
    }


def create_workout(client, sport="running"):
    step = {"kind": "interval", "duration_type": "seconds", "duration_value": 600}
    if sport == "strength":
        step.update({"category": "SQUAT", "exercise_name": "BARBELL_SQUAT"})
    response = client.post("/api/workouts", json={
        "name": "Workout sintético", "sport": sport,
        "steps": [step],
    })
    assert response.status_code == 201
    return response.json()["workout"]


@pytest.mark.parametrize("sport", ["road_cycling", "mountain_biking", "running", "strength", "mobility"])
def test_plan_accepts_five_disciplines_and_persists(tmp_path, monkeypatch, sport):
    client, sessions = planning_client(tmp_path, monkeypatch)
    plan = create_plan(client)
    created = client.post(f"/api/plans/{plan['id']}/sessions", json=session_payload(sport))
    assert created.status_code == 201
    assert created.json()["timezone"] == "America/Bogota"
    assert created.json()["session"]["source"] == "manual"
    assert created.json()["session"]["sport"] == sport

    restarted = TestClient(create_app(DemoGarminGateway(), sessions))
    detail = restarted.get(f"/api/plans/{plan['id']}")
    assert detail.status_code == 200
    assert detail.json()["sessions"][0]["sport"] == sport
    assert detail.json()["plan"]["session_count"] == 1


def test_move_postpone_rest_and_revision_history(tmp_path, monkeypatch):
    client, _ = planning_client(tmp_path, monkeypatch)
    plan = create_plan(client)
    session = client.post(f"/api/plans/{plan['id']}/sessions", json=session_payload()).json()["session"]

    moved = client.patch(f"/api/plans/{plan['id']}/sessions/{session['id']}", json={
        "local_date": "2026-12-10", "status": "postponed",
    })
    assert moved.status_code == 200
    assert moved.json()["session"]["revision"] == 2
    assert moved.json()["session"]["local_date"] == "2026-12-10"

    rested = client.patch(f"/api/plans/{plan['id']}/sessions/{session['id']}", json={
        "title": "Descanso", "sport": None, "status": "rest",
        "duration_minutes": None, "start_time": None,
    })
    assert rested.status_code == 200
    assert rested.json()["session"]["sport"] is None
    assert rested.json()["session"]["revision"] == 3

    history = client.get(f"/api/plans/{plan['id']}/sessions/{session['id']}/revisions").json()
    assert [row["revision"] for row in history["revisions"]] == [1, 2]
    assert history["revisions"][0]["snapshot"]["local_date"] == "2026-12-08"
    assert history["current"]["status"] == "rest"


def test_activity_link_is_explicit_completed_and_same_account(tmp_path, monkeypatch):
    client, sessions = planning_client(tmp_path, monkeypatch)
    plan = create_plan(client)
    session = client.post(f"/api/plans/{plan['id']}/sessions", json=session_payload()).json()["session"]

    not_completed = client.patch(f"/api/plans/{plan['id']}/sessions/{session['id']}", json={
        "matched_activity_id": "demo-activity",
    })
    assert not_completed.status_code == 422

    missing = client.patch(f"/api/plans/{plan['id']}/sessions/{session['id']}", json={
        "status": "completed", "matched_activity_id": "demo-activity",
    })
    assert missing.status_code == 422

    with sessions.begin() as db:
        db.add(Activity(
            account_id="demo", external_id="demo-activity", name="Actividad sintética",
            sport="running", start_utc=None, local_date=None, duration_s=None,
            distance_m=None, source_json={}, detail_json=None, detail_loaded_at=None,
            splits_json=None, splits_loaded_at=None, power_json=None, power_loaded_at=None,
            updated_at=datetime.now(timezone.utc),
        ))
    linked = client.patch(f"/api/plans/{plan['id']}/sessions/{session['id']}", json={
        "status": "completed", "matched_activity_id": "demo-activity",
    })
    assert linked.status_code == 200
    assert linked.json()["session"]["matched_activity_id"] == "demo-activity"


def test_date_validation_range_conflict_and_local_delete(tmp_path, monkeypatch):
    client, _ = planning_client(tmp_path, monkeypatch)
    invalid = client.post("/api/plans", json={
        "name": "Inválido", "start_date": "2026-12-20", "end_date": "2026-12-07",
    })
    assert invalid.status_code == 422
    plan = create_plan(client)
    outside = client.post(f"/api/plans/{plan['id']}/sessions", json=session_payload(local_date="2026-12-21"))
    assert outside.status_code == 422
    session = client.post(f"/api/plans/{plan['id']}/sessions", json=session_payload()).json()["session"]

    shrink = client.patch(f"/api/plans/{plan['id']}", json={"start_date": "2026-12-09"})
    assert shrink.status_code == 409
    deleted = client.delete(f"/api/plans/{plan['id']}/sessions/{session['id']}")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": session["id"], "external_effect": False}
    history = client.get(f"/api/plans/{plan['id']}/sessions/{session['id']}/revisions")
    assert history.status_code == 200
    assert history.json()["current"] is None

    removed_plan = client.delete(f"/api/plans/{plan['id']}")
    assert removed_plan.json() == {"deleted": plan["id"], "external_effect": False}
    assert client.get(f"/api/plans/{plan['id']}").status_code == 404


def test_plans_are_isolated_by_account(tmp_path, monkeypatch):
    demo, sessions = planning_client(tmp_path, monkeypatch, "demo")
    plan = create_plan(demo)

    monkeypatch.setenv("GARMIN_MODE", "real")
    real = TestClient(create_app(DemoGarminGateway(), sessions))
    assert real.get("/api/plans").json()["plans"] == []
    assert real.get(f"/api/plans/{plan['id']}").status_code == 404


def test_rest_contract_and_unknown_fields_are_strict(tmp_path, monkeypatch):
    client, _ = planning_client(tmp_path, monkeypatch)
    plan = create_plan(client)
    rest = client.post(f"/api/plans/{plan['id']}/sessions", json={
        "title": "Descanso", "sport": None, "local_date": "2026-12-09", "status": "rest",
    })
    assert rest.status_code == 201
    bad_rest = client.post(f"/api/plans/{plan['id']}/sessions", json={
        "title": "Descanso inválido", "sport": "running", "local_date": "2026-12-09", "status": "rest",
    })
    assert bad_rest.status_code == 422
    extra = client.post(f"/api/plans/{plan['id']}/sessions", json=session_payload() | {"garmin_id": 123})
    assert extra.status_code == 422


def test_calendar_reports_configured_timezone_without_shifting_local_date(tmp_path, monkeypatch):
    client, _ = planning_client(tmp_path, monkeypatch, zone="America/Lima")
    plan = create_plan(client)
    created = client.post(f"/api/plans/{plan['id']}/sessions", json=session_payload())
    assert created.json()["timezone"] == "America/Lima"
    assert created.json()["session"]["local_date"] == "2026-12-08"
    assert created.json()["session"]["start_time"] == "06:30"


def test_session_workout_link_checks_account_sport_and_revision_history(tmp_path, monkeypatch):
    client, sessions = planning_client(tmp_path, monkeypatch)
    plan = create_plan(client)
    workout = create_workout(client)
    foreign_sport = create_workout(client, "strength")
    linked = client.post(f"/api/plans/{plan['id']}/sessions", json=session_payload() | {
        "workout_id": workout["id"],
    })
    assert linked.status_code == 201
    session = linked.json()["session"]
    assert session["workout_id"] == workout["id"]

    mismatch = client.patch(f"/api/plans/{plan['id']}/sessions/{session['id']}", json={
        "workout_id": foreign_sport["id"],
    })
    assert mismatch.status_code == 422

    rest_with_workout = client.post(f"/api/plans/{plan['id']}/sessions", json={
        "title": "Descanso", "sport": None, "local_date": "2026-12-09", "status": "rest",
        "workout_id": workout["id"],
    })
    assert rest_with_workout.status_code == 422

    incompatible_edit = client.put(f"/api/workouts/{workout['id']}", json={
        "name": workout["name"], "sport": "mountain_biking", "steps": workout["steps"],
    })
    assert incompatible_edit.status_code == 409

    updated = client.patch(f"/api/plans/{plan['id']}/sessions/{session['id']}", json={
        "title": "Rodaje con workout",
    })
    assert updated.json()["session"]["workout_id"] == workout["id"]
    history = client.get(f"/api/plans/{plan['id']}/sessions/{session['id']}/revisions").json()
    assert history["revisions"][0]["snapshot"]["workout_id"] == workout["id"]

    unlinked = client.patch(f"/api/plans/{plan['id']}/sessions/{session['id']}", json={"workout_id": None})
    assert unlinked.status_code == 200
    assert unlinked.json()["session"]["workout_id"] is None

    monkeypatch.setenv("GARMIN_MODE", "real")
    real = TestClient(create_app(DemoGarminGateway(), sessions))
    real_plan = create_plan(real)
    foreign = real.post(f"/api/plans/{real_plan['id']}/sessions", json=session_payload() | {
        "workout_id": workout["id"],
    })
    assert foreign.status_code == 422


def test_deleting_workout_unlinks_planned_sessions_and_records_revision(tmp_path, monkeypatch):
    client, _ = planning_client(tmp_path, monkeypatch)
    plan = create_plan(client)
    workout = create_workout(client)
    session = client.post(f"/api/plans/{plan['id']}/sessions", json=session_payload() | {
        "workout_id": workout["id"],
    }).json()["session"]

    deleted = client.delete(f"/api/workouts/{workout['id']}")
    assert deleted.status_code == 200
    current = client.get(f"/api/plans/{plan['id']}").json()["sessions"][0]
    assert current["workout_id"] is None
    assert current["revision"] == session["revision"] + 1
    history = client.get(f"/api/plans/{plan['id']}/sessions/{session['id']}/revisions").json()
    assert history["revisions"][0]["snapshot"]["workout_id"] == workout["id"]
