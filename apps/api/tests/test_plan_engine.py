from datetime import date, datetime, time, timedelta

from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, AthleteProfile, Base, PlannedSession, TrainingPlan
from apps.api.app.plan_engine import PlanProposalPreviewRequest, preview_plan_proposal


def sample_profile():
    return {
        "goal": "Preparar recorridos de ruta",
        "availability": [
            {"weekday": 0, "available_minutes": 60, "preferred_sports": ["running"]},
            {"weekday": 5, "available_minutes": 150, "preferred_sports": ["road_cycling"]},
        ],
    }


def sufficient_activities(start_date):
    return [
        {"local_date": start_date - timedelta(days=21), "sport": "running", "duration_seconds": 2400},
        {"local_date": start_date - timedelta(days=16), "sport": "running", "duration_seconds": 3600},
        {"local_date": start_date - timedelta(days=9), "sport": "road_biking", "duration_seconds": 7200},
        {"local_date": start_date - timedelta(days=2), "sport": "cycling", "duration_seconds": 10800},
    ]


def test_plan_engine_is_deterministic_evidence_based_and_caps_by_availability():
    start = date(2026, 12, 7)
    kwargs = {
        "start_date": start,
        "weeks": 1,
        "profile": sample_profile(),
        "activities": sufficient_activities(start),
        "profile_updated_at": "2026-12-01T10:00:00+00:00",
    }
    first = preview_plan_proposal(**kwargs)
    second = preview_plan_proposal(**kwargs)

    assert first == second
    assert first["engine_version"] == "1.0.0"
    assert first["status"] == "ready_for_review"
    assert first["external_effect"] is False and first["persisted"] is False
    sessions = [entry for entry in first["calendar"] if entry["kind"] == "session"]
    assert [(row["sport"], row["duration_minutes"]) for row in sessions] == [
        ("running", 25), ("road_cycling", 75),
    ]
    assert sessions[0]["evidence"]["recent_samples"] == 2
    assert sessions[0]["evidence"]["sources"] == ["activity_summary"]
    assert sessions[0]["evidence"]["recent_weekly_minutes"] == 25
    assert first["history"]["sufficient"] is True
    assert len(first["input_fingerprint"]) == 64


def test_plan_engine_requests_goal_history_and_sport_data_instead_of_inventing():
    start = date(2026, 12, 7)
    profile = sample_profile() | {"goal": None}
    result = preview_plan_proposal(
        start_date=start, weeks=1, profile=profile,
        activities=sufficient_activities(start)[:2],
    )
    monday = next(row for row in result["calendar"] if row["date"] == start.isoformat())
    saturday = next(row for row in result["calendar"] if row["date"] == (start + timedelta(days=5)).isoformat())

    assert result["status"] == "needs_input"
    assert {"declared_goal", "recent_activity_history"} <= set(result["missing_inputs"])
    assert monday["kind"] == saturday["kind"] == "needs_input"
    assert monday["duration_minutes"] is None


def test_plan_engine_flags_preferred_sport_without_matching_history():
    start = date(2026, 12, 7)
    profile = sample_profile() | {"availability": [
        {"weekday": 0, "available_minutes": 60, "preferred_sports": ["running"]},
    ]}
    cycling_history = [row | {"sport": "road_cycling"} for row in sufficient_activities(start)]
    result = preview_plan_proposal(start_date=start, weeks=1, profile=profile, activities=cycling_history)

    assert result["status"] == "needs_input"
    assert "sport_specific_history" in result["missing_inputs"]
    assert result["calendar"][0]["reason_code"] == "sport_history_missing"
    assert result["calendar"][0]["duration_minutes"] is None


def test_plan_engine_applies_recovery_and_existing_session_constraints():
    start = date(2026, 12, 7)
    occupied = start + timedelta(days=5)
    result = preview_plan_proposal(
        start_date=start, weeks=1, profile=sample_profile(),
        activities=sufficient_activities(start), occupied_dates={occupied},
        recovery_rest_dates={start},
    )
    by_date = {row["date"]: row for row in result["calendar"]}

    assert by_date[start.isoformat()]["reason_code"] == "user_recovery_constraint"
    assert by_date[occupied.isoformat()]["reason_code"] == "existing_session"
    assert by_date[occupied.isoformat()]["kind"] == "unchanged"


def test_manual_execution_history_counts_but_does_not_invent_duration():
    start = date(2026, 12, 7)
    profile = {
        "goal": "Retomar fuerza",
        "availability": [{"weekday": 0, "available_minutes": 45, "preferred_sports": ["strength"]}],
    }
    executions = [
        {"local_date": start - timedelta(days=days), "sport": "strength", "duration_seconds": None}
        for days in (21, 16, 9, 2)
    ]
    result = preview_plan_proposal(start_date=start, weeks=1, profile=profile, activities=executions)
    monday = result["calendar"][0]

    assert result["history"]["sufficient"] is True
    assert result["history"]["session_count"] == 4
    assert monday["reason_code"] == "duration_history_missing"
    assert monday["duration_minutes"] is None
    assert "duration_history_missing" in result["missing_inputs"]


def test_plan_proposal_preview_rejects_recovery_dates_outside_horizon():
    try:
        PlanProposalPreviewRequest(
            start_date=date(2026, 12, 7), weeks=1,
            recovery_rest_dates=[date(2026, 12, 14)],
        )
    except ValueError as exc:
        assert "dentro del período" in str(exc)
    else:
        raise AssertionError("expected out-of-range recovery date to be rejected")


def test_preview_api_is_account_scoped_and_does_not_persist_a_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("GARMIN_MODE", "demo")
    monkeypatch.setenv("GARMIN_WORKOUT_WRITES_ENABLED", "false")
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'plan-engine.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    start = date(2026, 12, 7)
    with sessions.begin() as db:
        db.add(AthleteProfile(account_id="demo", profile_json=sample_profile(), source="user_declared",
                              updated_at=datetime(2026, 12, 1)))
        db.add_all([Activity(
            account_id="demo", external_id=f"engine-{i}", name="Fixture", sport=row["sport"],
            start_utc=datetime.combine(row["local_date"], time()),
            local_date=row["local_date"], duration_s=row["duration_seconds"], distance_m=None,
            source_json={}, updated_at=datetime(2026, 12, 1),
        ) for i, row in enumerate(sufficient_activities(start))])
        plan = TrainingPlan(
            id="existing-plan", account_id="demo", name="Manual", goal=None,
            start_date=start, end_date=start + timedelta(days=6), status="draft", source="manual",
            revision=1, created_at=datetime(2026, 12, 1),
            updated_at=datetime(2026, 12, 1),
        )
        db.add(plan)
        db.add(PlannedSession(
            id="existing-session", plan_id=plan.id, account_id="demo", title="Preservar", sport="running",
            local_date=start, start_time=None, duration_minutes=30, status="planned", notes=None,
            matched_activity_id=None, workout_id=None, source="manual", revision=1,
            created_at=datetime(2026, 12, 1),
            updated_at=datetime(2026, 12, 1),
        ))

    client = TestClient(create_app(DemoGarminGateway(), sessions))
    response = client.post("/api/plans/proposals/preview", json={
        "start_date": start.isoformat(), "weeks": 1,
        "recovery_rest_dates": [(start + timedelta(days=1)).isoformat()],
    })
    assert response.status_code == 200
    payload = response.json()
    assert payload["timezone"] == "America/Bogota"
    assert payload["status"] == "ready_for_review"
    assert payload["history"]["sources"] == ["synthetic_fixture"]
    assert payload["profile_evidence"]["source"] == "user_declared"
    assert payload["calendar"][0]["reason_code"] == "existing_session"
    assert payload["calendar"][1]["reason_code"] == "user_recovery_constraint"
    with sessions() as db:
        assert db.query(TrainingPlan).count() == 1
        assert db.query(PlannedSession).count() == 1


def test_preview_api_requires_profile_data_without_creating_records(tmp_path, monkeypatch):
    monkeypatch.setenv("GARMIN_MODE", "demo")
    monkeypatch.setenv("GARMIN_WORKOUT_WRITES_ENABLED", "false")
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'plan-engine-empty.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    client = TestClient(create_app(DemoGarminGateway(), sessions))
    response = client.post("/api/plans/proposals/preview", json={
        "start_date": "2026-12-07", "weeks": 1,
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "needs_input"
    assert {"declared_goal", "weekly_availability", "recent_activity_history"} <= set(payload["missing_inputs"])
    assert all(item["kind"] == "rest" for item in payload["calendar"])
    with sessions() as db:
        assert db.query(TrainingPlan).count() == 0
        assert db.query(PlannedSession).count() == 0
