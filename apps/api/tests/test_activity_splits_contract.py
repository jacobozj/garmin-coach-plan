import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from apps.api.app.garmin.activity_splits import MAX_LAPS, curate_activity_splits
from apps.api.app.garmin.gateway import GarminUnavailable


ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = ROOT / "fixtures" / "activity_splits_examples.json"
ACTIVITIES = ROOT / "fixtures" / "demo_activities.json"


def test_split_fixture_is_synthetic_utc_and_contains_no_location():
    fixture = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    assert fixture["synthetic"] is True
    assert fixture["text_outcomes"] == {
        "missing": "No splits found for activity with ID 910003",
        "failure": "Error retrieving activity splits: synthetic connection failure",
    }
    case = fixture["cases"]["demo-101"]
    activities = json.loads(ACTIVITIES.read_text(encoding="utf-8"))["activities"]
    activity = next(item for item in activities if item["id"] == "demo-101")
    activity_start = datetime.strptime(activity["start_time"], "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=timezone(timedelta(hours=-5))
    ).astimezone(timezone.utc)
    assert fixture["cases"]["demo-102"] is None
    assert case["lap_count"] == len(case["laps"]) == 2
    assert all(lap["start_time_gmt"].endswith("Z") for lap in case["laps"])
    assert all(
        activity_start <= datetime.fromisoformat(lap["start_time_gmt"].replace("Z", "+00:00"))
        <= activity_start + timedelta(seconds=activity["duration_seconds"])
        for lap in case["laps"]
    )
    assert all(
        not any(word in key.casefold() for word in ("latitude", "longitude", "route", "polyline"))
        for lap in case["laps"] for key in lap
    )


def test_split_curator_keeps_only_typed_documented_fields():
    result = curate_activity_splits({
        "activity_id": "123", "lap_count": 99, "secret_route": [[1, 2]],
        "laps": [{
            "lap_number": 1, "start_time_gmt": "2026-01-02T03:04:05+00:00",
            "distance_meters": 1000.0, "avg_hr_bpm": True, "latitude": 4.5,
            "lengths": [{"length_number": 1, "distance_meters": 25.0, "longitude": -74.0}],
        }],
    }, "123")
    assert result == {
        "activity_id": "123", "lap_count": 1,
        "laps": [{
            "lap_number": 1, "start_time_gmt": "2026-01-02T03:04:05+00:00",
            "distance_meters": 1000.0, "lengths": [{"length_number": 1, "distance_meters": 25.0}],
        }],
    }


@pytest.mark.parametrize("payload", [
    {"activity_id": "999", "laps": []},
    {"activity_id": "123", "laps": "bad"},
    {"activity_id": "123", "laps": [{}] * (MAX_LAPS + 1)},
])
def test_split_curator_rejects_identity_shape_and_limits(payload):
    with pytest.raises(GarminUnavailable):
        curate_activity_splits(payload, "123")


def test_split_curator_ignores_oversized_numbers():
    result = curate_activity_splits({
        "activity_id": "123", "laps": [{"duration_seconds": 10**400}],
    }, "123")
    assert result["laps"] == [{}]
