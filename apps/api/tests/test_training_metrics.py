import asyncio
from datetime import date, datetime, timezone

from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base, ExerciseExecutionLog, PlannedSession, TrainingPlan
from apps.api.app.sync import SyncService


def demo_client(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'metrics.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = DemoGarminGateway()
    client = TestClient(create_app(gateway, sessions))
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    return client, sessions, sync


def test_metrics_summary_aggregates_synthetic_activity_with_coverage(tmp_path):
    client, _, sync = demo_client(tmp_path)
    asyncio.run(sync.run_job(sync.create_or_resume()))

    response = client.get("/api/analytics/summary?from_date=2026-11-19&to_date=2026-11-25")

    assert response.status_code == 200
    body = response.json()
    assert (body["mode"], body["source"], body["timezone"]) == ("demo", "synthetic", "America/Bogota")
    assert (body["start_date"], body["end_date"], body["activity_count"]) == (
        "2026-11-19", "2026-11-25", 5,
    )
    assert set(body["disciplines"]) == {
        "road_biking", "mountain_biking", "running", "strength_training", "stretching",
    }

    running = body["disciplines"]["running"]
    assert running["distance_meters"] == {
        "value": 8000, "unit": "m", "sample_count": 1,
        "eligible_count": 1, "coverage_percent": 100.0, "source": "synthetic_fixture",
    }
    assert running["recorded_duration_pace_seconds_per_km"] == {
        "value": 362.5, "unit": "s/km", "sample_count": 1,
        "eligible_count": 1, "coverage_percent": 100.0,
        "source": "derived_from_synthetic_fixture",
        "basis": "recorded_duration_over_recorded_distance",
        "interpretation": "Ritmo derivado de la duración registrada; no representa ritmo en movimiento.",
    }
    assert body["disciplines"]["strength_training"]["executed_set_volume"]["value"] is None
    assert body["disciplines"]["strength_training"]["executed_set_volume"]["available"] is False
    assert body["disciplines"]["stretching"]["plan_adherence"]["percent"] is None


def test_metrics_summary_reports_missing_data_and_manual_mobility_adherence(tmp_path):
    client, sessions, sync = demo_client(tmp_path)
    asyncio.run(sync.run_job(sync.create_or_resume()))

    now = datetime.now(timezone.utc)
    with sessions.begin() as db:
        db.add(Activity(
            account_id="demo", external_id="synthetic-run-without-distance", name="Synthetic run",
            sport="running", start_utc=now, local_date=date(2026, 11, 24), duration_s=1000,
            distance_m=None, source_json={"synthetic": True}, updated_at=now,
        ))
        db.add(Activity(
            account_id="other-account", external_id="other-run", name="Other account",
            sport="running", start_utc=now, local_date=date(2026, 11, 24), duration_s=200,
            distance_m=1000, source_json={"synthetic": True}, updated_at=now,
        ))
        db.add(TrainingPlan(
            id="plan-demo", account_id="demo", name="Plan", goal=None,
            start_date=date(2026, 11, 19), end_date=date(2026, 11, 25), status="planned",
            source="manual", revision=1, created_at=now, updated_at=now,
        ))
        for suffix, status in (("done", "completed"), ("upcoming", "planned"),
                               ("postponed", "postponed"), ("draft", "draft")):
            db.add(PlannedSession(
                id=f"mobility-{suffix}", plan_id="plan-demo", account_id="demo",
                title=suffix, sport="mobility", local_date=date(2026, 11, 24), start_time=None,
                duration_minutes=20, status=status, notes=None, matched_activity_id=None, workout_id=None,
                source="manual", revision=1, created_at=now, updated_at=now,
            ))

    body = client.get("/api/analytics/summary?from_date=2026-11-19&to_date=2026-11-25").json()
    running = body["disciplines"]["running"]
    assert running["activity_count"] == 2
    assert running["duration_seconds"]["sample_count"] == 2
    assert running["distance_meters"]["sample_count"] == 1
    assert running["recorded_duration_pace_seconds_per_km"]["sample_count"] == 1
    assert running["recorded_duration_pace_seconds_per_km"]["eligible_count"] == 2
    assert running["recorded_duration_pace_seconds_per_km"]["coverage_percent"] == 50.0
    assert body["disciplines"]["stretching"]["plan_adherence"] == {
        "completed_sessions": 1,
        "eligible_sessions": 2,
        "percent": 50.0,
        "unit": "percent",
        "source": "manually_marked_planned_sessions",
    }


def test_metrics_summary_defaults_period_and_rejects_incomplete_or_reversed_ranges(tmp_path):
    client, _, sync = demo_client(tmp_path)
    asyncio.run(sync.run_job(sync.create_or_resume()))

    default = client.get("/api/analytics/summary").json()
    assert default["end_date"] == "2026-11-25"
    assert default["start_date"] == "2026-10-29"
    assert client.get("/api/analytics/summary?from_date=2026-11-20").status_code == 422
    assert client.get("/api/analytics/summary?from_date=2026-11-25&to_date=2026-11-19").status_code == 422

    empty = client.get("/api/analytics/summary?from_date=2027-01-01&to_date=2027-01-07").json()
    assert empty["activity_count"] == 0
    assert empty["disciplines"]["running"]["distance_meters"]["value"] is None
    assert empty["disciplines"]["running"]["distance_meters"]["coverage_percent"] == 0.0


def test_manual_strength_and_mobility_metrics_are_separate_partial_and_account_scoped(tmp_path):
    client, sessions, _ = demo_client(tmp_path)
    stamp = datetime(2026, 11, 24, tzinfo=timezone.utc)
    with sessions.begin() as db:
        db.add_all([
            ExerciseExecutionLog(
                id="strength-partial", account_id="demo", local_date=date(2026, 11, 24),
                sport="strength", title="Fuerza", notes=None,
                exercises_json=[{"name": "Sentadilla", "sets": [
                    {"repetitions": 10, "load_kg": 0},
                    {"repetitions": 8, "load_kg": 20},
                    {"repetitions": None, "load_kg": 30},
                    {"repetitions": 8, "load_kg": None},
                ]}], planned_session_id=None, activity_external_id=None,
                source="manual", created_at=stamp, updated_at=stamp,
            ),
            ExerciseExecutionLog(
                id="mobility-partial", account_id="demo", local_date=date(2026, 11, 24),
                sport="mobility", title="Movilidad", notes=None,
                exercises_json=[{"name": "Cadera", "duration_seconds": 90},
                                {"name": "Tobillo", "duration_seconds": None}],
                planned_session_id=None, activity_external_id=None,
                source="manual", created_at=stamp, updated_at=stamp,
            ),
            ExerciseExecutionLog(
                id="other-account-strength", account_id="other", local_date=date(2026, 11, 24),
                sport="strength", title="Privado", notes=None,
                exercises_json=[{"name": "Prensa", "sets": [{"repetitions": 10, "load_kg": 100}]}],
                planned_session_id=None, activity_external_id=None,
                source="manual", created_at=stamp, updated_at=stamp,
            ),
            ExerciseExecutionLog(
                id="outside-period", account_id="demo", local_date=date(2026, 11, 26),
                sport="strength", title="Fuera", notes=None,
                exercises_json=[{"name": "Prensa", "sets": [{"repetitions": 10, "load_kg": 100}]}],
                planned_session_id=None, activity_external_id=None,
                source="manual", created_at=stamp, updated_at=stamp,
            ),
        ])

    result = client.get("/api/analytics/summary?from_date=2026-11-24&to_date=2026-11-24").json()
    strength = result["disciplines"]["strength_training"]
    assert strength["activity_count"] == 0  # Manual records do not become Garmin activities.
    assert strength["execution_session_count"]["value"] == 1
    assert strength["executed_set_count"]["value"] == 4
    assert strength["executed_set_volume"] == {
        "value": 160, "unit": "kg_repetitions", "sample_count": 2,
        "eligible_count": 4, "coverage_percent": 50.0,
        "source": "manual_execution_log", "available": True,
        "basis": "sum_of_load_kg_times_repetitions_for_sets_with_both_values",
    }
    mobility = result["disciplines"]["stretching"]
    assert mobility["execution_session_count"]["value"] == 1
    assert mobility["execution_exercise_count"]["value"] == 2
    assert mobility["execution_duration_seconds"]["value"] == 90
    assert mobility["execution_duration_seconds"]["sample_count"] == 1
    assert mobility["execution_duration_seconds"]["eligible_count"] == 2
    assert mobility["execution_duration_seconds"]["source"] == "manual_execution_log"


def test_manual_execution_empty_period_has_null_tonnage_and_default_range_includes_logs(tmp_path):
    client, sessions, _ = demo_client(tmp_path)
    stamp = datetime(2026, 12, 2, tzinfo=timezone.utc)
    with sessions.begin() as db:
        db.add(ExerciseExecutionLog(
            id="zero-load", account_id="demo", local_date=date(2026, 12, 2),
            sport="strength", title="Sin carga", notes=None,
            exercises_json=[{"name": "Flexión", "sets": [{"repetitions": 12, "load_kg": 0}]}],
            planned_session_id=None, activity_external_id=None, source="manual",
            created_at=stamp, updated_at=stamp,
        ))
    default = client.get("/api/analytics/summary").json()
    assert default["end_date"] == "2026-12-02"
    assert default["disciplines"]["strength_training"]["executed_set_volume"]["value"] == 0
    assert default["disciplines"]["strength_training"]["executed_set_volume"]["available"] is True
    empty = client.get("/api/analytics/summary?from_date=2027-01-01&to_date=2027-01-07").json()
    assert empty["disciplines"]["strength_training"]["executed_set_volume"]["value"] is None
    assert empty["disciplines"]["strength_training"]["executed_set_volume"]["coverage_percent"] == 0.0
    assert empty["disciplines"]["stretching"]["execution_duration_seconds"]["value"] is None
