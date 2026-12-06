import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from apps.api.app.garmin.gateway import GarminUnavailable
from apps.api.app.garmin.mcp_client import (
    LocalMcpGarminGateway,
    LocalMcpWorkoutPublicationGateway,
    PUBLICATION_ALLOWLIST,
)


SNAPSHOT = Path(__file__).resolve().parents[3] / "docs/contracts/garmin_read_tools.json"


def test_pinned_upstream_read_schema():
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert snapshot["upstream_sha"] == "a2ca5fcac34524b83814fe2fcf3d479f8a75983f"
    schemas = {tool["name"]: tool["input_schema"] for tool in snapshot["tools"]}
    assert schemas["get_activities"]["properties"]["start"]["type"] == "integer"
    assert schemas["get_activities"]["properties"]["limit"]["type"] == "integer"
    assert schemas["get_activity"]["required"] == ["activity_id"]
    assert schemas["get_activity_splits"]["required"] == ["activity_id"]
    fit = schemas["get_activity_fit_messages"]
    assert fit["required"] == ["activity_id"]
    assert fit["properties"]["message_offset"]["type"] == "integer"
    assert fit["properties"]["message_limit"]["type"] == "integer"
    assert "upload_workout" not in schemas
    expected = {
        "get_stats": ["date"], "get_training_readiness": ["date"],
        "get_training_status": ["date"], "get_training_load_balance": ["date"],
        "get_hrv_trend": ["start_date", "end_date"],
        "get_training_load_trend": ["start_date", "end_date"],
        "get_vo2max_trend": ["start_date", "end_date"],
    }
    for name, required in expected.items():
        assert schemas[name]["required"] == required


METRIC_READ_CASES = [
    ("get_daily_metrics", "get_stats", {"date": "2026-12-01"}, {"total_steps": 7400}),
    ("get_training_readiness", "get_training_readiness", {"date": "2026-12-01"}, [{"score": 82}]),
    ("get_training_status", "get_training_status", {"date": "2026-12-01"}, {"training_status": "PRODUCTIVE"}),
    ("get_training_load_balance", "get_training_load_balance", {"date": "2026-12-01"}, {"aerobic_low": {"load": 800}}),
    ("get_hrv_trend", "get_hrv_trend", {"start_date": "2026-12-01", "end_date": "2026-12-02"}, {"trend": []}),
    ("get_training_load_trend", "get_training_load_trend", {"start_date": "2026-12-01", "end_date": "2026-12-02"}, {"trend": []}),
    ("get_vo2max_trend", "get_vo2max_trend", {"start_date": "2026-12-01", "end_date": "2026-12-02"}, {"trend": []}),
]


def _invoke_metric_wrapper(gateway, method_name, arguments):
    from datetime import date
    method = getattr(gateway, method_name)
    if "start_date" in arguments:
        return asyncio.run(method(date(2026, 12, 1), date(2026, 12, 2)))
    return asyncio.run(method(date(2026, 12, 1)))


@pytest.mark.parametrize("method_name,tool_name,arguments,payload", METRIC_READ_CASES)
def test_health_metric_wrappers_call_exact_tool_args_and_parse_json(
    tmp_path, method_name, tool_name, arguments, payload,
):
    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            assert method == "call_tool" and args == (tool_name, arguments)
            return SimpleNamespace(isError=False, content=[SimpleNamespace(type="text", text=json.dumps(payload))])

    assert _invoke_metric_wrapper(FakeGateway(tmp_path), method_name, arguments) == payload


@pytest.mark.parametrize("method_name,tool_name,arguments,_payload", METRIC_READ_CASES)
def test_health_metric_wrappers_treat_upstream_missing_as_absent(
    tmp_path, method_name, tool_name, arguments, _payload,
):
    missing = {
        "get_daily_metrics": "No stats found for 2026-12-01",
        "get_training_readiness": "No training readiness data found for 2026-12-01",
        "get_training_status": "No training status data found for 2026-12-01.",
        "get_training_load_balance": "No training load balance data found for 2026-12-01.",
        "get_hrv_trend": "No HRV data found",
        "get_training_load_trend": "No training load data found",
        "get_vo2max_trend": "No VO2 max data found",
    }[method_name]

    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            assert method == "call_tool" and args == (tool_name, arguments)
            return SimpleNamespace(isError=False, content=[SimpleNamespace(type="text", text=missing)])

    assert _invoke_metric_wrapper(FakeGateway(tmp_path), method_name, arguments) is None


@pytest.mark.parametrize("method_name,tool_name,arguments,_payload", METRIC_READ_CASES)
def test_health_metric_wrapper_errors_are_redacted(tmp_path, method_name, tool_name, arguments, _payload):
    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            assert method == "call_tool" and args == (tool_name, arguments)
            return SimpleNamespace(isError=True, content=[SimpleNamespace(
                type="text", text="Error retrieving metrics: private token details",
            )])

    with pytest.raises(GarminUnavailable) as error:
        _invoke_metric_wrapper(FakeGateway(tmp_path), method_name, arguments)
    assert "private token details" not in str(error.value)


@pytest.mark.parametrize("method_name,tool_name,arguments,_payload", METRIC_READ_CASES)
def test_health_metric_wrappers_reject_upstream_text_error_without_error_flag(
    tmp_path, method_name, tool_name, arguments, _payload,
):
    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            assert method == "call_tool" and args == (tool_name, arguments)
            return SimpleNamespace(isError=False, content=[SimpleNamespace(
                type="text", text="Error retrieving metrics: private token details",
            )])

    with pytest.raises(GarminUnavailable) as error:
        _invoke_metric_wrapper(FakeGateway(tmp_path), method_name, arguments)
    assert "private token details" not in str(error.value)


def test_pinned_upstream_publication_schema_is_snapshotted():
    snapshot = json.loads((SNAPSHOT.parent / "garmin_publication_tools.json").read_text(encoding="utf-8"))
    assert snapshot["upstream_sha"] == "a2ca5fcac34524b83814fe2fcf3d479f8a75983f"
    schemas = {tool["name"]: tool["input_schema"] for tool in snapshot["tools"]}
    assert schemas["upload_workout"]["required"] == ["workout_data"]
    assert schemas["schedule_workout"]["required"] == ["workout_id", "calendar_date"]
    assert schemas["get_scheduled_workouts"]["required"] == ["start_date", "end_date"]
    assert "push_workout_to_device" in schemas  # audited, intentionally not enabled by the adapter
    assert "push_workout_to_device" not in PUBLICATION_ALLOWLIST


def test_gateway_maps_real_tool_result_without_exposing_mutations(tmp_path):
    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            if method == "list_tools":
                return SimpleNamespace(tools=[SimpleNamespace(name="get_activities", inputSchema={})])
            assert method == "call_tool"
            assert args == ("get_activities", {"start": 0, "limit": 1})
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text=json.dumps({"activities": [], "count": 0}))],
            )

    gateway = FakeGateway(tmp_path)
    assert asyncio.run(gateway.capabilities())[0].effect == "read"
    assert asyncio.run(gateway.list_activities(0, 1))["count"] == 0


def test_upstream_plain_text_failure_is_not_treated_as_success(tmp_path):
    class FailedGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text="Error retrieving activities: login failed")],
            )

    try:
        asyncio.run(FailedGateway(tmp_path).list_activities(0, 1))
    except GarminUnavailable as exc:
        assert "autenticación" in str(exc)
    else:
        raise AssertionError("An upstream text error must fail the read")


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Error retrieving activities: 429 Too Many Requests", "limitó las solicitudes"),
        ("Error retrieving activities: login failed", "autenticación"),
        ("Error retrieving activities: connection timed out", "reanudar la sincronización"),
    ],
)
def test_upstream_text_errors_are_classified_without_exposing_details(tmp_path, message, expected):
    class FailedGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text=message)],
            )

    with pytest.raises(GarminUnavailable, match=expected) as error:
        asyncio.run(FailedGateway(tmp_path).list_activities(0, 1))
    assert message not in str(error.value)


def test_mcp_error_flag_uses_same_safe_error_mapping(tmp_path):
    class FailedGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            return SimpleNamespace(
                isError=True,
                content=[SimpleNamespace(type="text", text="Too many requests: private details")],
            )

    with pytest.raises(GarminUnavailable, match="limitó las solicitudes") as error:
        asyncio.run(FailedGateway(tmp_path).list_activities(0, 1))
    assert "private details" not in str(error.value)


def test_publication_gateway_verifies_created_workout_before_success(tmp_path):
    dto = {
        "workoutName": "Run test",
        "sportType": {"sportTypeId": 1, "sportTypeKey": "running"},
        "workoutSegments": [{"segmentOrder": 1, "workoutSteps": [
            {"type": "ExecutableStepDTO", "stepOrder": 1,
             "endCondition": {"conditionTypeId": 2, "conditionTypeKey": "time"},
             "endConditionValue": 300.0},
        ]}],
    }

    class FakePublicationGateway(LocalMcpWorkoutPublicationGateway):
        def __init__(self):
            super().__init__(tmp_path)
            self.calls = []

        async def _publication_text(self, tool_name, arguments):
            self.calls.append((tool_name, arguments))
            if tool_name == "get_workouts":
                return "No workouts found."
            if tool_name == "upload_workout":
                return json.dumps({"status": "success", "workout_id": 12345})
            if tool_name == "get_workout_by_id":
                return json.dumps({**dto, "workoutId": 12345, "ownerId": "server metadata"})
            raise AssertionError(f"Unexpected tool call: {tool_name}")

    gateway = FakePublicationGateway()
    result = asyncio.run(gateway.create_workout(dto, "stable-key"))
    assert result == {"status": "success", "workout_id": "12345"}
    assert [name for name, _ in gateway.calls] == ["get_workouts", "upload_workout", "get_workout_by_id"]
    assert gateway.calls[1][1] == {"workout_data": dto}


def test_publication_gateway_reconciles_only_an_exact_matching_workout(tmp_path):
    dto = {"workoutName": "Run test", "workoutSegments": [{"workoutSteps": []}]}

    class FakePublicationGateway(LocalMcpWorkoutPublicationGateway):
        def __init__(self):
            super().__init__(tmp_path)
            self.calls = []

        async def _publication_text(self, tool_name, arguments):
            self.calls.append((tool_name, arguments))
            if tool_name == "get_workouts":
                return json.dumps({"workouts": [{"id": 345, "name": dto["workoutName"]}]})
            if tool_name == "get_workout_by_id":
                return json.dumps({**dto, "workoutId": 345})
            raise AssertionError(f"Unexpected tool call: {tool_name}")

    gateway = FakePublicationGateway()
    result = asyncio.run(gateway.find_created_workout(dto, "key"))
    assert result == {"status": "success", "workout_id": "345"}
    assert all(name != "upload_workout" for name, _ in gateway.calls)


def test_workout_reconciliation_tolerates_garmin_float32_rounding(tmp_path):
    dto = {
        "workoutName": "Run pace target",
        "workoutSegments": [{"workoutSteps": [{
            "targetValueOne": 3.5714285714285716,
            "targetValueTwo": 4.166666666666667,
        }]}],
    }

    class FakePublicationGateway(LocalMcpWorkoutPublicationGateway):
        def __init__(self):
            super().__init__(tmp_path)

        async def _publication_text(self, tool_name, arguments):
            if tool_name == "get_workouts":
                return json.dumps({"workouts": [{"id": 456, "name": dto["workoutName"]}]})
            if tool_name == "get_workout_by_id":
                persisted = {
                    "workoutName": dto["workoutName"],
                    "workoutSegments": [{"workoutSteps": [{
                        "targetValueOne": 3.5714286,
                        "targetValueTwo": 4.1666667,
                    }]}],
                }
                return json.dumps(persisted)
            raise AssertionError(f"Unexpected tool call: {tool_name}")

    gateway = FakePublicationGateway()
    result = asyncio.run(gateway.find_created_workout(dto, "float-rounding-key"))
    assert result == {"status": "success", "workout_id": "456"}


def test_publication_gateway_verifies_calendar_entry_after_scheduling(tmp_path):
    from datetime import date

    class FakePublicationGateway(LocalMcpWorkoutPublicationGateway):
        def __init__(self):
            super().__init__(tmp_path)
            self.calls = []

        async def _publication_text(self, tool_name, arguments):
            self.calls.append((tool_name, arguments))
            if tool_name == "get_scheduled_workouts" and len(self.calls) == 1:
                return "No workouts scheduled between 2026-12-10 and 2026-12-10."
            if tool_name == "schedule_workout":
                return json.dumps({"status": "success", "workout_id": 123, "scheduled_date": "2026-12-10"})
            if tool_name == "get_scheduled_workouts":
                return json.dumps({"scheduled_workouts": [{
                    "workout_id": 123, "scheduled_workout_id": 456, "date": "2026-12-10",
                }]})
            raise AssertionError(f"Unexpected tool call: {tool_name}")

    gateway = FakePublicationGateway()
    result = asyncio.run(gateway.schedule_workout("123", date(2026, 12, 10), "schedule-key"))
    assert result == {"status": "success", "scheduled_workout_id": "456"}
    assert [name for name, _ in gateway.calls] == [
        "get_scheduled_workouts", "schedule_workout", "get_scheduled_workouts",
    ]


def test_empty_page_text_must_match_requested_cursor(tmp_path):
    class WrongPageGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text="No activities found at index 100")],
            )

    with pytest.raises(GarminUnavailable, match="no estructurada"):
        asyncio.run(WrongPageGateway(tmp_path).list_activities(0, 1))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"id": 123, "avg_hr_bpm": 142}', {"id": 123, "avg_hr_bpm": 142}),
        ("No activity found with ID 123", None),
    ],
)
def test_get_activity_parses_pinned_text_contract(tmp_path, text, expected):
    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            assert (method, args) == ("call_tool", ("get_activity", {"activity_id": "123"}))
            return SimpleNamespace(isError=False, content=[SimpleNamespace(type="text", text=text)])

    assert asyncio.run(FakeGateway(tmp_path).get_activity("123")) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Error retrieving activity: login failed; private account",
        "No activity found with ID 999",
        '{"id": 999}',
        "not json",
        "[]",
        "{}",
        '{"id": true}',
    ],
)
def test_get_activity_rejects_errors_and_wrong_payloads(tmp_path, text):
    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            return SimpleNamespace(isError=False, content=[SimpleNamespace(type="text", text=text)])

    with pytest.raises(GarminUnavailable) as error:
        asyncio.run(FakeGateway(tmp_path).get_activity("123"))
    assert "private account" not in str(error.value)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"activity_id": 123, "lap_count": 1, "laps": [{"lap_number": 1}]}',
         {"activity_id": 123, "lap_count": 1, "laps": [{"lap_number": 1}]}),
        ("No splits found for activity with ID 123", None),
    ],
)
def test_get_activity_splits_parses_pinned_text_contract(tmp_path, text, expected):
    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            assert (method, args) == ("call_tool", ("get_activity_splits", {"activity_id": "123"}))
            return SimpleNamespace(isError=False, content=[SimpleNamespace(type="text", text=text)])

    assert asyncio.run(FakeGateway(tmp_path).get_activity_splits("123")) == expected


@pytest.mark.parametrize("text", [
    "Error retrieving activity splits: login failed; private account",
    "No splits found for activity with ID 999",
    '{"activity_id": 999, "laps": []}',
    '{"activity_id": 123}',
    "not json",
])
def test_get_activity_splits_rejects_errors_and_wrong_payloads(tmp_path, text):
    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            return SimpleNamespace(isError=False, content=[SimpleNamespace(type="text", text=text)])

    with pytest.raises(GarminUnavailable) as error:
        asyncio.run(FakeGateway(tmp_path).get_activity_splits("123"))
    assert "private account" not in str(error.value)
