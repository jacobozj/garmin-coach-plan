import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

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
