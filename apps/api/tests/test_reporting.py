from datetime import date, datetime, timezone

from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base, DailyMetric, ReportSnapshot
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
