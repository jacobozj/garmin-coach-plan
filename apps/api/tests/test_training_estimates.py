from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from apps.api.app.persistence.models import Activity
from apps.api.app.training_estimates import build_training_estimates, estimate_recovery, estimate_training_load


def test_recovery_estimate_uses_personal_baselines_and_only_available_signals():
    target = date(2026, 12, 1)
    rows = []
    sleeps = []
    for offset in range(1, 29):
        day = target - timedelta(days=offset)
        rows.append(SimpleNamespace(
            local_date=day,
            payload_json={
                "hrv": {"last_night_avg_hrv_ms": {"value": 50, "unit": "ms"}},
                "daily": {},
            },
        ))
        sleeps.append(SimpleNamespace(local_date=day, metric_type="sleep_score", value=80))
        sleeps.append(SimpleNamespace(local_date=day, metric_type="resting_heart_rate_bpm", value=55))
    rows.append(SimpleNamespace(
        local_date=target,
        payload_json={
            "hrv": {"last_night_avg_hrv_ms": {"value": 40, "unit": "ms"}},
            "daily": {},
        },
    ))
    sleeps.append(SimpleNamespace(local_date=target, metric_type="sleep_score", value=80))
    sleeps.append(SimpleNamespace(local_date=target, metric_type="resting_heart_rate_bpm", value=60))

    estimate = build_training_estimates(target, rows, sleeps, [], None, ZoneInfo("America/Bogota"))["recovery"]

    assert estimate["score"] == 71.7
    assert estimate["available_signals"] == 3
    assert estimate["components"]["hrv"]["score"] == 60
    assert estimate["components"]["resting_hr"]["score"] == 75
    assert estimate["source"] == "local_estimate"


def test_recovery_estimate_with_one_signal_stays_unscored():
    target = date(2026, 12, 1)
    rows = [{"date": target, "metrics": {}}]
    estimate = estimate_recovery(target, rows, {target: 75})
    assert estimate["score"] is None
    assert estimate["status"] == "insufficient_data"


def test_load_estimate_uses_time_in_hr_zones_and_average_hr_fallback():
    target = date(2026, 12, 1)
    activity = Activity(
        local_date=target, duration_s=3600, source_json={"avg_hr_bpm": 150},
        detail_json=None, series_json=None,
    )
    estimate = estimate_training_load(target, [activity], 200, ZoneInfo("America/Bogota"))
    assert estimate["status"] == "estimated"
    assert estimate["weighted_points"] == 180
    assert estimate["zone_minutes"]["zone_3"] == 60
    assert estimate["activities_using_average_hr"] == 1
    assert estimate["activities_using_hr_series"] == 0


def test_load_estimate_requires_personal_max_hr():
    target = date(2026, 12, 1)
    estimate = estimate_training_load(target, [], None, ZoneInfo("America/Bogota"))
    assert estimate["status"] == "needs_max_heart_rate"
    assert "weighted_points" not in estimate


def test_load_estimate_uses_cached_hr_series_when_coverage_is_sufficient():
    target = date(2026, 12, 1)
    start = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    samples = [
        {"timestamp": (start + timedelta(seconds=offset)).isoformat(), "value": 150}
        for offset in range(61)
    ]
    activity = Activity(
        local_date=target, duration_s=60, source_json={}, detail_json=None,
        series_json={"metrics": {"heart_rate": {"samples": samples}}},
    )
    estimate = estimate_training_load(target, [activity], 200, ZoneInfo("America/Bogota"))
    assert estimate["activities_using_hr_series"] == 1
    assert estimate["activities_using_average_hr"] == 0
    assert estimate["weighted_points"] == 3
