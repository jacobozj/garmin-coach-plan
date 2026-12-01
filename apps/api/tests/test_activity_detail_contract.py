"""Pinned upstream input and synthetic output examples for activity detail."""

import json
from pathlib import Path

from apps.api.app.garmin.activity_detail import curate_activity_detail


ROOT = Path(__file__).resolve().parents[3]
SNAPSHOT = ROOT / "docs/contracts/garmin_read_tools.json"
EXAMPLES = ROOT / "fixtures/activity_detail_examples.json"
PINNED_SHA = "a2ca5fcac34524b83814fe2fcf3d479f8a75983f"


def test_pinned_get_activity_accepts_one_numeric_id():
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert snapshot["upstream_sha"] == PINNED_SHA
    tools = {item["name"]: item["input_schema"] for item in snapshot["tools"]}
    schema = tools["get_activity"]
    assert schema["required"] == ["activity_id"]
    assert set(schema["properties"]) == {"activity_id"}
    assert schema["properties"]["activity_id"]["anyOf"] == [
        {"type": "integer"},
        {"type": "string"},
    ]


def test_activity_detail_examples_are_synthetic_and_keep_missing_metrics_missing():
    examples = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    assert examples["synthetic"] is True
    assert examples["upstream_sha"] == PINNED_SHA
    assert examples["text_outcomes"] == {
        "missing": "No activity found with ID 910003",
        "failure": "Error retrieving activity: synthetic connection failure",
    }
    cases = {case["label"]: case["payload"] for case in examples["cases"]}
    assert set(cases) == {"cycling_with_sensors", "strength_without_sensors"}
    assert cases["cycling_with_sensors"]["distance_meters"] == 42000.0
    assert cases["cycling_with_sensors"]["avg_speed_mps"] == 7.12
    assert cases["strength_without_sensors"]["duration_seconds"] == 2700.0
    assert "avg_hr_bpm" not in cases["strength_without_sensors"]
    assert "distance_meters" not in cases["strength_without_sensors"]
    assert all(value is not None for payload in cases.values() for value in payload.values())
    assert all(
        not any(word in key.lower() for word in ("latitude", "longitude", "polyline", "route"))
        for payload in cases.values()
        for key in payload
    )


def test_activity_detail_ignores_numeric_values_outside_float_range():
    detail = curate_activity_detail({"id": 910003, "avg_hr_bpm": 10**400}, "910003")
    assert detail == {"id": 910003}
