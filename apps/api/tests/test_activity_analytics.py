from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from apps.api.app.activity_analytics import (
    ActivityComparisonRequest,
    compare_activities,
    power_duration_curve,
)
from apps.api.app.garmin.demo import DemoGarminGateway, SYNTHETIC_CONNECT_IQ_APP_ID
from apps.api.app.garmin.activity_power import PowerField, configured_fields, mapping_hash
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base


def make_activity(
    external_id: str,
    sport: str = "road_biking",
    offset: int = 0,
    duration: float | None = 3600,
    distance: float | None = 20_000,
    detail: dict | None = None,
    detail_loaded: bool = True,
) -> Activity:
    started = datetime(2026, 11, 1, tzinfo=timezone.utc) + timedelta(days=offset)
    return Activity(
        account_id="demo", external_id=external_id, name=f"Synthetic {external_id}",
        sport=sport, start_utc=started, local_date=started.date(), duration_s=duration,
        distance_m=distance, source_json={}, detail_json=detail,
        detail_loaded_at=started if detail_loaded else None,
        splits_json=None, splits_loaded_at=None, power_json=None, power_loaded_at=None,
        updated_at=started,
    )


def test_comparison_accepts_road_aliases_and_marks_missing_fields():
    first = make_activity("synthetic-1", "road_biking", detail={"avg_hr_bpm": 145})
    second = make_activity("synthetic-2", "cycling", offset=5, duration=3300, detail_loaded=False)

    result = compare_activities([first, second], "synthetic_fixture")
    assert result["sport_group"] == "road_cycling"
    assert result["source"] == "synthetic_fixture"
    assert result["window"] == {
        "start_date": "2026-11-01", "end_date": "2026-11-06", "activity_count": 2,
    }
    assert result["duration_comparison"]["normalized"] is False
    hr = next(metric for metric in result["metrics"] if metric["key"] == "avg_hr_bpm")
    assert hr["available_count"] == 1
    assert hr["values"][1]["missing_reason"] == "detail_not_loaded"
    assert any("duraciones difieren" in warning for warning in result["warnings"])


def test_comparison_rejects_incompatible_sports():
    with pytest.raises(ValueError, match="mismo deporte"):
        compare_activities([
            make_activity("synthetic-bike", "road_biking"),
            make_activity("synthetic-run", "running"),
        ], "synthetic_fixture")


def test_comparison_request_requires_two_to_four_distinct_ids():
    with pytest.raises(ValueError):
        ActivityComparisonRequest(activity_ids=["one", "one"])
    with pytest.raises(ValueError):
        ActivityComparisonRequest(activity_ids=["one"])
    with pytest.raises(ValueError):
        ActivityComparisonRequest(activity_ids=["one", "two", "three", "four", "five"])


def synthetic_sample(seconds: int, watts: float, unit: str = "watts") -> dict:
    return {
        "timestamp": (datetime(2026, 11, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)).isoformat(),
        "watts": watts, "unit": unit, "source": "fit_standard",
    }


def test_power_curve_calculates_weighted_windows_from_contiguous_samples():
    result = power_duration_curve({
        "record_count": 20,
        "samples": [synthetic_sample(index, 180) for index in range(20)],
    })
    points = {point["duration_seconds"]: point for point in result["points"]}
    assert result["status"] == "loaded"
    assert result["source"] == "garmin_fit_original"
    assert result["selected_field_source"] == "fit_standard"
    assert points[1]["max_average_watts"] == 180
    assert points[5]["max_average_watts"] == 180
    assert points[15]["max_average_watts"] == 180
    assert points[30]["max_average_watts"] is None
    assert points[15]["qualifying_windows"] > 0


def test_power_curve_drops_invalid_and_duplicate_samples_and_never_crosses_gaps():
    samples = [
        synthetic_sample(0, 100),
        synthetic_sample(1, 101),
        synthetic_sample(1, 999),
        synthetic_sample(2, -4),
        synthetic_sample(2, 102, "bpm"),
        synthetic_sample(2, 102),
        synthetic_sample(20, 300),
        synthetic_sample(21, 301),
        synthetic_sample(22, 302),
    ]
    result = power_duration_curve({"record_count": len(samples), "samples": samples})
    points = {point["duration_seconds"]: point for point in result["points"]}
    assert result["sample_count"] == 5
    assert result["duplicate_timestamp_count"] == 1
    assert result["invalid_sample_count"] == 2
    assert result["gap_count"] == 1
    assert points[1]["qualifying_windows"] == 3
    assert points[5]["max_average_watts"] is None
    assert result["coverage_percent"] == 55.6


def test_power_curve_reports_empty_and_rejects_unbounded_cache():
    empty = power_duration_curve({"record_count": 0, "samples": []})
    assert empty["status"] == "empty"
    oversized = power_duration_curve({"record_count": 30_001, "samples": [{}] * 30_001})
    assert oversized["status"] == "invalid_cache"
    assert all(point["max_average_watts"] is None for point in oversized["points"])


def test_power_curve_uses_one_global_field_source_with_connect_iq_fallback():
    standard = [synthetic_sample(index, 100) for index in range(8)]
    connect_iq = [dict(synthetic_sample(index, 900), source="connect_iq") for index in range(8)]
    result = power_duration_curve({"record_count": 16, "samples": standard + connect_iq})
    assert result["selected_field_source"] == "fit_standard"
    assert result["excluded_source_sample_count"] == 8
    assert result["sample_count"] == 8
    assert result["coverage_percent"] == 50
    assert result["points"][0]["max_average_watts"] == 100

    fallback = power_duration_curve({"record_count": 8, "samples": connect_iq})
    assert fallback["selected_field_source"] == "connect_iq"
    assert fallback["excluded_source_sample_count"] == 0
    assert fallback["points"][0]["max_average_watts"] == 900


def test_comparison_api_and_power_curve_read_only_cached_rows(monkeypatch, tmp_path):
    monkeypatch.setenv("GARMIN_MODE", "demo")
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("GARMIN_WORKOUT_WRITES_ENABLED", "false")
    fields = configured_fields(None) + (
        PowerField("synthetic_ci_power", 42, "watts", "connect_iq", SYNTHETIC_CONNECT_IQ_APP_ID, 7),
    )
    cache = {
        "mapping_hash": mapping_hash(fields), "record_count": 6, "sample_count": 6,
        "coverage_percent": 100.0, "samples": [synthetic_sample(index, 200) for index in range(6)],
    }
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'activity-analytics.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    with sessions.begin() as db:
        first = make_activity("synthetic-bike-1", detail={"avg_hr_bpm": 140})
        second = make_activity("synthetic-bike-2", "cycling", offset=1, detail={"avg_hr_bpm": 150})
        run = make_activity("synthetic-run", "running", offset=2)
        first.power_json = cache
        first.power_loaded_at = first.updated_at
        db.add_all([first, second, run])

    client = TestClient(create_app(DemoGarminGateway(), sessions))
    compared = client.post("/api/analytics/compare", json={
        "activity_ids": ["synthetic-bike-1", "synthetic-bike-2"],
    })
    assert compared.status_code == 200
    assert compared.json()["source"] == "synthetic_fixture"
    assert [item["id"] for item in compared.json()["activities"]] == [
        "synthetic-bike-1", "synthetic-bike-2",
    ]
    missing = client.post("/api/analytics/compare", json={
        "activity_ids": ["synthetic-bike-1", "missing"],
    })
    assert missing.status_code == 404
    incompatible = client.post("/api/analytics/compare", json={
        "activity_ids": ["synthetic-bike-1", "synthetic-run"],
    })
    assert incompatible.status_code == 409
    power = client.get("/api/activities/synthetic-bike-1/power")
    assert power.status_code == 200
    assert power.json()["power_curve"]["status"] == "loaded"
    assert power.json()["power_curve"]["source"] == "synthetic_fixture"
    assert power.json()["power_curve"]["selected_field_source"] == "fit_standard"
    assert power.json()["power_curve"]["points"][0]["max_average_watts"] == 200
