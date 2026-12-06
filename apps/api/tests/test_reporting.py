from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base, DailyMetric, ExerciseExecutionLog, ReportSnapshot
from apps.api.app.reporting import resolve_period


def client_for(tmp_path, monkeypatch, account_mode="demo"):
    monkeypatch.setenv("GARMIN_MODE", account_mode)
    monkeypatch.setenv("APP_TIMEZONE", "America/Bogota")
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'reports.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    return TestClient(create_app(DemoGarminGateway(), sessions)), sessions


def test_period_resolution_iso_boundaries_leap_month_and_custom():
    assert resolve_period("week", date(2026, 1, 1)) == (date(2025, 12, 29), date(2026, 1, 4))
    assert resolve_period("month", date(2024, 2, 14)) == (date(2024, 2, 1), date(2024, 2, 29))
    assert resolve_period("custom", start_date=date(2026, 2, 1), end_date=date(2026, 2, 3)) == (
        date(2026, 2, 1), date(2026, 2, 3))


def test_snapshot_is_frozen_private_and_exports_coverage(tmp_path, monkeypatch):
    client, sessions = client_for(tmp_path, monkeypatch)
    with sessions.begin() as db:
        db.add(Activity(account_id="demo", external_id="private-activity-id", name="Private activity name",
            sport="running", start_utc=datetime.now(timezone.utc), local_date=date(2026, 2, 3),
            duration_s=1200, distance_m=5000, source_json={"synthetic": True}, updated_at=datetime.now(timezone.utc)))
        db.add(DailyMetric(account_id="demo", local_date=date(2026, 2, 2),
            metric_type="sleep_score", value=80, unit="score", source="synthetic_fixture",
            updated_at=datetime.now(timezone.utc)))
        db.add(DailyMetric(account_id="other", local_date=date(2026, 2, 2),
            metric_type="sleep_score", value=10, unit="score", source="private",
            updated_at=datetime.now(timezone.utc)))

    response = client.post("/api/reports/snapshots?period_type=week&reference_date=2026-02-04")
    assert response.status_code == 201
    snapshot = response.json()
    snap_id, content = snapshot["id"], snapshot["content"]
    assert content["period"]["timezone"] == "America/Bogota"
    assert content["period"]["from"] == "2026-02-02"
    recovery = next(m for m in content["sections"]["recovery"]["metrics"] if m["metric"] == "sleep_score")
    assert (recovery["value"], recovery["numerator"], recovery["denominator"], recovery["coverage"]) == (80, 1, 7, 14.3)
    assert content["sections"]["comparison"]["available"] is False
    assert "private" not in str(content)
    assert "private-activity-id" not in str(snapshot)
    assert "Private activity name" not in str(snapshot)

    with sessions.begin() as db:
        row = db.scalar(__import__("sqlalchemy").select(DailyMetric).where(
            DailyMetric.account_id == "demo", DailyMetric.metric_type == "sleep_score"))
        row.value = 20
    assert client.get(f"/api/reports/snapshots/{snap_id}").json()["content"] == content
    assert client.get("/api/reports/snapshots/not-owned").status_code == 404
    csv_export = client.get(f"/api/reports/snapshots/{snap_id}/export?format=csv")
    assert csv_export.status_code == 200
    assert "coverage" in csv_export.text and "sleep_score" in csv_export.text
    assert "private-activity-id" not in csv_export.text
    assert "Private activity name" not in csv_export.text
    json_export = client.get(f"/api/reports/snapshots/{snap_id}/export?format=json")
    assert json_export.json()["id"] == snap_id
    assert "private-activity-id" not in json_export.text
    assert "Private activity name" not in json_export.text

    with sessions.begin() as db:
        db.add(ReportSnapshot(id="other-snapshot", account_id="other", period_type="week",
            start_date=date(2026, 2, 2), end_date=date(2026, 2, 8), timezone="America/Bogota",
            schema_version=1, calculation_version="f4.1", generated_at=datetime.now(timezone.utc),
            source_watermarks={}, content_json={"private": "other account report"}))
    listed = client.get("/api/reports/snapshots").json()["snapshots"]
    assert [item["id"] for item in listed] == [snap_id]
    assert client.get("/api/reports/snapshots/other-snapshot").status_code == 404
    assert client.get("/api/reports/snapshots/other-snapshot/export?format=json").status_code == 404


def test_empty_custom_preview_and_invalid_period(tmp_path, monkeypatch):
    client, _ = client_for(tmp_path, monkeypatch)
    empty = client.get("/api/reports/preview?period_type=month&reference_date=2024-02-12").json()
    sleep = next(m for m in empty["sections"]["recovery"]["metrics"] if m["metric"] == "sleep_duration")
    assert sleep["value"] is None and sleep["numerator"] == 0 and sleep["denominator"] == 29
    assert client.get("/api/reports/preview?period_type=week").status_code == 422
    assert client.post("/api/reports/snapshots?period_type=custom&start_date=2026-02-03&end_date=2026-02-01").status_code == 422


def test_report_snapshot_includes_local_execution_metrics_and_exports_them_frozen(tmp_path, monkeypatch):
    client, sessions = client_for(tmp_path, monkeypatch)
    stamp = datetime(2026, 2, 3, tzinfo=timezone.utc)
    with sessions.begin() as db:
        db.add(ExerciseExecutionLog(
            id="manual-strength-private-id", account_id="demo", local_date=date(2026, 2, 3),
            sport="strength", title="Private workout title", notes=None,
            exercises_json=[{"name": "Squat private", "sets": [{"repetitions": 5, "load_kg": 40}]}],
            planned_session_id=None, activity_external_id=None, source="manual",
            created_at=stamp, updated_at=stamp,
        ))
    response = client.post("/api/reports/snapshots?period_type=week&reference_date=2026-02-04")
    content = response.json()["content"]
    strength = content["sections"]["activities"]["disciplines"]["strength_training"]
    assert strength["activity_count"] == 0
    assert strength["execution_session_count"]["value"] == 1
    assert strength["executed_set_volume"]["value"] == 200
    assert strength["executed_set_volume"]["basis"] == "sum_of_load_kg_times_repetitions_for_sets_with_both_values"
    assert content["calculation_version"] == "f4.3"
    exported = client.get(f"/api/reports/snapshots/{response.json()['id']}/export?format=csv").text
    assert "executed_set_volume" in exported and "manual_execution_log" in exported
    assert "manual-strength-private-id" not in exported and "Squat private" not in exported
    with sessions.begin() as db:
        row = db.get(ExerciseExecutionLog, "manual-strength-private-id")
        row.exercises_json = [{"name": "Changed", "sets": [{"repetitions": 1, "load_kg": 1}]}]
    reread = client.get(f"/api/reports/snapshots/{response.json()['id']}").json()["content"]
    assert reread == content


def test_snapshot_aggregates_all_activities_in_batches_by_discipline(tmp_path, monkeypatch):
    client, sessions = client_for(tmp_path, monkeypatch)
    now = datetime(2026, 2, 3, tzinfo=timezone.utc)
    with sessions.begin() as db:
        for i, hr in enumerate((100, 110, None, 130, 140)):
            db.add(Activity(account_id="demo", external_id=f"private-run-{i}", name=f"Private name {i}",
                sport="running", start_utc=now, local_date=date(2026, 2, 3), duration_s=1000 + i,
                distance_m=5000, source_json={}, detail_json={"avg_hr_bpm": hr} if hr is not None else {},
                detail_loaded_at=now, power_json=None, updated_at=now))
        for i in range(2):
            db.add(Activity(account_id="demo", external_id=f"private-mtb-{i}", name=f"MTB private {i}",
                sport="mountain_biking", start_utc=now, local_date=date(2026, 2, 4), duration_s=2000,
                distance_m=10000, source_json={}, detail_json={"avg_hr_bpm": 150 + i},
                detail_loaded_at=now, power_json=None, updated_at=now))
    snapshot = client.post("/api/reports/snapshots?period_type=week&reference_date=2026-02-04").json()
    content = snapshot["content"]
    running = content["sections"]["comparison"]["disciplines"]["running"]
    hr = next(metric for metric in running["metrics"] if metric["key"] == "avg_hr_bpm")
    assert (running["eligible_activity_count"], hr["value"], hr["numerator"], hr["denominator"], hr["coverage_percent"]) == (5, 120, 4, 5, 80.0)
    mtb = content["sections"]["comparison"]["disciplines"]["mountain_biking"]
    assert mtb["eligible_activity_count"] == 2
    serialized = str(content)
    assert "private-run-" not in serialized and "private-mtb-" not in serialized
    assert "Private name" not in serialized and "MTB private" not in serialized


def _curve_samples(seconds: int, watts: float, sample_source: str = "fit_standard"):
    return [{"timestamp": (datetime(2026, 2, 3, tzinfo=timezone.utc) + timedelta(seconds=i)).isoformat(),
             "watts": watts, "unit": "watts", "source": sample_source} for i in range(seconds)]


def test_snapshot_power_curve_uses_period_best_covers_eligible_and_preserves_missing(tmp_path, monkeypatch):
    client, sessions = client_for(tmp_path, monkeypatch)
    now = datetime(2026, 2, 3, tzinfo=timezone.utc)
    with sessions.begin() as db:
        for i, cache in enumerate((
            {"record_count": 20, "samples": _curve_samples(20, 200)},
            {"record_count": 20, "samples": _curve_samples(20, 300, "connect_iq")},
            None,
        )):
            db.add(Activity(account_id="demo", external_id=f"private-bike-{i}", name=f"Private bike {i}",
                sport="road_biking", start_utc=now, local_date=date(2026, 2, 3), duration_s=1000,
                distance_m=5000, source_json={}, detail_json={}, detail_loaded_at=now,
                power_json=cache, updated_at=now))
    response = client.post("/api/reports/snapshots?period_type=week&reference_date=2026-02-04")
    assert response.status_code == 201
    content = response.json()["content"]
    road = content["sections"]["power_duration"]["disciplines"]["road_biking"]
    p1 = next(point for point in road["points"] if point["duration_seconds"] == 1)
    p30 = next(point for point in road["points"] if point["duration_seconds"] == 30)
    assert (p1["max_average_watts"], p1["contributing_activity_count"], p1["eligible_activity_count"], p1["coverage_percent"]) == (300, 2, 3, 66.7)
    assert p1["selected_field_sources"] == ["connect_iq", "fit_standard"]
    assert p30["max_average_watts"] is None and p30["coverage_percent"] == 0.0
    mtb = content["sections"]["power_duration"]["disciplines"]["mountain_biking"]
    assert mtb["source"] == "not_collected"
    assert all(point["max_average_watts"] is None for point in mtb["points"])
    exported = client.get(f"/api/reports/snapshots/{response.json()['id']}/export?format=csv").text
    assert "power_duration" in exported and "max_of_per_activity" not in exported
    assert "connect_iq+fit_standard" in exported
    assert "private-bike-" not in exported and "Private bike" not in exported


def test_report_snapshot_comparison_uses_account_scoped_rows(tmp_path, monkeypatch):
    client, sessions = client_for(tmp_path, monkeypatch)
    now = datetime(2026, 2, 3, tzinfo=timezone.utc)
    with sessions.begin() as db:
        for account, index in (("demo", 1), ("other", 900)):
            db.add(Activity(account_id=account, external_id=f"private-{index}", name=f"Private {index}",
                sport="running", start_utc=now, local_date=date(2026, 2, 3), duration_s=index,
                distance_m=100, source_json={"avg_hr_bpm": index}, detail_json={}, updated_at=now))
            db.add(Activity(account_id=account, external_id=f"private-{index + 1}", name=f"Private {index + 1}",
                sport="running", start_utc=now, local_date=date(2026, 2, 3), duration_s=index + 1,
                distance_m=100, source_json={"avg_hr_bpm": index + 1}, detail_json={}, updated_at=now))
    content = client.get("/api/reports/preview?period_type=week&reference_date=2026-02-04").json()
    hr = next(metric for metric in content["sections"]["comparison"]["disciplines"]["running"]["metrics"] if metric["key"] == "avg_hr_bpm")
    assert hr["value"] == 1.5
    assert "900" not in str(content)
