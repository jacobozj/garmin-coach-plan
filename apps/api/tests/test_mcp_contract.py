import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from apps.api.app.garmin.gateway import GarminUnavailable
from apps.api.app.garmin.mcp_client import LocalMcpGarminGateway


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
