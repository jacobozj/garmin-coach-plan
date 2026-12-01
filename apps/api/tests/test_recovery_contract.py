"""Snapshot of the pinned upstream read contract for one daily recovery source."""

import json
import asyncio
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from apps.api.app.garmin.gateway import GarminUnavailable
from apps.api.app.garmin.mcp_client import LocalMcpGarminGateway


SNAPSHOT = Path(__file__).resolve().parents[3] / "docs/contracts/garmin_read_tools.json"


def test_pinned_sleep_summary_requires_one_date_and_exposes_no_writes():
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert snapshot["upstream_sha"] == "a2ca5fcac34524b83814fe2fcf3d479f8a75983f"
    tools = {item["name"]: item["input_schema"] for item in snapshot["tools"]}
    assert tools["get_sleep_summary"]["required"] == ["date"]
    assert tools["get_sleep_summary"]["properties"]["date"]["type"] == "string"
    assert all(name.startswith("get_") for name in tools)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ('{"sleep_seconds": 27000, "sleep_score": 78}', {"sleep_seconds": 27000, "sleep_score": 78}),
        ("No sleep summary found for 2026-11-25", None),
    ],
)
def test_sleep_summary_maps_upstream_text_result(tmp_path, body, expected):
    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            assert (method, args) == ("call_tool", ("get_sleep_summary", {"date": "2026-11-25"}))
            return SimpleNamespace(isError=False, content=[SimpleNamespace(type="text", text=body)])

    assert asyncio.run(FakeGateway(tmp_path).get_sleep_summary(date(2026, 11, 25))) == expected


def test_sleep_summary_rejects_upstream_error_even_without_mcp_error_flag(tmp_path):
    class FailedGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text="Error retrieving sleep summary: private token expired")],
            )

    with pytest.raises(GarminUnavailable) as error:
        asyncio.run(FailedGateway(tmp_path).get_sleep_summary(date(2026, 11, 25)))
    assert "private token expired" not in str(error.value)
