import asyncio
from contextlib import asynccontextmanager

import pytest

from apps.api.app.garmin import mcp_client
from apps.api.app.garmin.mcp_client import LocalMcpGarminGateway, LocalMcpWorkoutPublicationGateway


def test_local_mcp_lists_read_tools_without_garmin_login(tmp_path):
    async def check():
        gateway = LocalMcpGarminGateway(tmp_path / "empty-tokens")
        await gateway.start()
        try:
            capabilities = {tool.name: tool.effect for tool in await gateway.capabilities()}
            names = set(capabilities)
            assert "get_activities" in names
            assert "get_activity_power_fit" in names
            assert capabilities["get_activity_power_fit"] == "read"
            assert "upload_workout" not in names
            assert gateway.connection_status() == {"mcp_ready": True, "garmin_tokens_present": False}
        finally:
            await gateway.close()

    asyncio.run(check())


def test_publication_mcp_allowlist_excludes_device_push(tmp_path):
    async def check():
        gateway = LocalMcpWorkoutPublicationGateway(tmp_path / "empty-publication-tokens")
        await gateway.start()
        try:
            names = {tool.name for tool in await gateway.capabilities()}
            assert names == {
                "get_workouts", "get_workout_by_id", "get_scheduled_workouts",
                "upload_workout", "schedule_workout",
            }
            assert gateway.external_effect is True
            assert gateway.supports_device_delivery is False
        finally:
            await gateway.close()

    asyncio.run(check())


def test_cancelled_mcp_start_closes_stdio_context(tmp_path, monkeypatch):
    events = []
    entered_initialize = asyncio.Event()

    @asynccontextmanager
    async def fake_stdio(_params):
        events.append("stdio_enter")
        try:
            yield object(), object()
        finally:
            events.append("stdio_exit")

    class SlowSession:
        def __init__(self, _read, _write):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            events.append("session_exit")

        async def initialize(self):
            entered_initialize.set()
            await asyncio.Event().wait()

    monkeypatch.setattr(mcp_client, "stdio_client", fake_stdio)
    monkeypatch.setattr(mcp_client, "ClientSession", SlowSession)

    async def check():
        gateway = LocalMcpGarminGateway(tmp_path / "tokens")
        task = asyncio.create_task(gateway.start())
        await entered_initialize.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert events == ["stdio_enter", "session_exit", "stdio_exit"]
        assert gateway.connection_status()["mcp_ready"] is False

    asyncio.run(check())
