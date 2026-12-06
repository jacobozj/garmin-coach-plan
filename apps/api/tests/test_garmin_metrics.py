import asyncio
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.garmin_metrics_sync import GarminMetricsSyncService
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Base, GarminMetricSnapshot, GarminMetricsSyncJob
from apps.api.app.reporting import aggregate_garmin_metric_snapshots


def sessions_for(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'metrics.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    return sessions


def test_demo_sync_resumes_upserts_and_marks_every_field_synthetic(tmp_path):
    sessions = sessions_for(tmp_path)
    day = date(2026, 11, 20)
    gateway = DemoGarminGateway()
    service = GarminMetricsSyncService(sessions, gateway, "demo", "synthetic")
    job_id = service.create_or_resume(day, day + timedelta(days=1))
    asyncio.run(service.run_job(job_id))
    with sessions() as db:
        job = db.get(GarminMetricsSyncJob, job_id)
        rows = db.scalars(select(GarminMetricSnapshot).order_by(GarminMetricSnapshot.local_date)).all()
        assert job.status == "succeeded" and job.processed_days == 2
        assert len(rows) == 2
        assert rows[0].source == "synthetic_fixture"
        for group in ("daily", "readiness", "training", "load_balance", "hrv"):
            for field in rows[0].payload_json[group].values():
                assert field["source"] == "synthetic_fixture"

    rerun_id = service.create_or_resume(day, day + timedelta(days=1))
    asyncio.run(service.run_job(rerun_id))
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(GarminMetricSnapshot)) == 2


def test_metric_range_is_limited_to_hrv_contract(tmp_path):
    service = GarminMetricsSyncService(sessions_for(tmp_path), object(), "demo", "synthetic")
    start = date(2026, 1, 1)
    with __import__("pytest").raises(ValueError, match="30 días"):
        service.create_or_resume(start, start + timedelta(days=30))


def test_report_uses_sum_mean_and_latest_bases(tmp_path):
    sessions = sessions_for(tmp_path)
    snapshots = []
    for offset, steps, stress, body_battery, vo2 in (
        (0, 1000, 20, 45, 40), (1, 2000, 40, 70, 42),
    ):
        snapshots.append(GarminMetricSnapshot(
            account_id="demo", local_date=date(2026, 11, 20) + timedelta(days=offset), source="synthetic_fixture",
            updated_at=datetime.now(timezone.utc),
            payload_json={"daily": {
                "total_steps": {"value": steps, "unit": "steps", "source": "synthetic_fixture"},
                "daily_step_goal": {"value": 10000, "unit": "steps", "source": "synthetic_fixture"},
                "total_calories": {"value": 2000 + 100 * offset, "unit": "kcal", "source": "synthetic_fixture"},
                "avg_stress_level": {"value": stress, "unit": "level", "source": "synthetic_fixture"},
                "body_battery_current": {"value": body_battery, "unit": "points", "source": "synthetic_fixture"},
            }, "training": {
                "vo2_max": {"value": vo2, "unit": "ml/kg/min", "source": "synthetic_fixture"},
            }},
        ))
    with sessions.begin() as db:
        db.add_all(snapshots)
    metrics = {row["metric"]: row for row in aggregate_garmin_metric_snapshots(snapshots, 2)}
    assert (metrics["daily.total_steps"]["value"], metrics["daily.total_steps"]["basis"]) == (3000, "sum_of_recorded_local_daily_values")
    assert metrics["daily.daily_step_goal"]["basis"] == "latest_non_missing_garmin_snapshot"
    assert metrics["daily.total_calories"]["value"] == 4100
    assert (metrics["daily.avg_stress_level"]["value"], metrics["daily.avg_stress_level"]["basis"]) == (30, "mean_of_recorded_local_daily_values")
    assert (metrics["daily.body_battery_current"]["value"], metrics["daily.body_battery_current"]["basis"]) == (70, "latest_non_missing_garmin_snapshot")
    assert (metrics["training.vo2_max"]["value"], metrics["training.vo2_max"]["basis"]) == (42, "latest_non_missing_garmin_snapshot")


def test_metrics_api_requires_explicit_sync_and_reports_coverage(tmp_path, monkeypatch):
    monkeypatch.setenv("GARMIN_MODE", "demo")
    sessions = sessions_for(tmp_path)
    client = TestClient(create_app(DemoGarminGateway(), sessions))
    day = datetime.now(ZoneInfo("America/Bogota")).date().isoformat()
    before = client.get(f"/api/garmin-metrics?start_date={day}&end_date={day}").json()
    assert before["days_with_data"] == 0 and before["eligible_days"] == 1
    assert before["estimates"]["recovery"]["status"] == "insufficient_data"
    assert before["estimates"]["load"]["status"] == "needs_max_heart_rate"
    started = client.post(f"/api/garmin-metrics/sync?start_date={day}&end_date={day}")
    assert started.status_code == 202
    after = client.get(f"/api/garmin-metrics?start_date={day}&end_date={day}").json()
    assert after["eligible_days"] == 1
    assert "latest_sync" in after
    assert after["days_with_data"] == 1
    assert after["estimates"]["recovery"]["source"] == "local_estimate"
