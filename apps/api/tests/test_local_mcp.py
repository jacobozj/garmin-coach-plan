import asyncio
from contextlib import asynccontextmanager
import json
from types import SimpleNamespace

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
            assert "get_activity_series_fit" in names
            assert capabilities["get_activity_series_fit"] == "read"
            assert "upload_workout" not in names
            status = gateway.connection_status()
            assert status["mcp_state"] == "ready"
            assert status["mcp_ready"] is True
            assert status["garmin_auth_status"] == "unverified"
            assert status["garmin_tokens_present"] is False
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
        assert gateway.connection_status()["mcp_state"] == "stopped"

    asyncio.run(check())


def test_mcp_start_failure_exposes_only_safe_diagnostic_code(tmp_path, monkeypatch):
    token_dir = tmp_path / "private-token-path"

    @asynccontextmanager
    async def fake_stdio(_params):
        yield object(), object()

    class FailedSession:
        def __init__(self, _read, _write):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

        async def initialize(self):
            raise RuntimeError(f"secret response {token_dir} activity-123 token=secret-value")

    monkeypatch.setattr(mcp_client, "stdio_client", fake_stdio)
    monkeypatch.setattr(mcp_client, "ClientSession", FailedSession)

    async def check():
        gateway = LocalMcpGarminGateway(token_dir)
        with pytest.raises(mcp_client.GarminUnavailable):
            await gateway.start()
        status = gateway.connection_status()
        assert status["mcp_state"] == "unavailable"
        assert status["mcp_ready"] is False
        assert status["mcp_last_operation"] == "initialize"
        assert status["mcp_last_error_code"] == "startup_failed"
        assert status["mcp_last_failure_at"] is not None
        serialized = json.dumps(status)
        for private_value in (str(token_dir), "secret response", "activity-123", "secret-value"):
            assert private_value not in serialized

    asyncio.run(check())


def test_successful_mcp_request_records_allowlisted_label_and_duration(tmp_path, monkeypatch):
    token_dir = tmp_path / "tokens"
    token_dir.mkdir()
    (token_dir / "garmin_tokens.json").write_text("synthetic marker; not a credential", encoding="utf-8")

    @asynccontextmanager
    async def fake_stdio(_params):
        yield object(), object()

    class SlowSession:
        def __init__(self, _read, _write):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

        async def initialize(self):
            await asyncio.sleep(0.005)

        async def list_tools(self):
            await asyncio.sleep(0.01)
            return SimpleNamespace(tools=[])

    monkeypatch.setattr(mcp_client, "stdio_client", fake_stdio)
    monkeypatch.setattr(mcp_client, "ClientSession", SlowSession)

    async def check():
        gateway = LocalMcpGarminGateway(token_dir)
        await gateway.start()
        try:
            await gateway.capabilities()
            status = gateway.connection_status()
            assert status["mcp_state"] == "ready"
            assert status["mcp_last_operation"] == "tools_list"
            assert status["mcp_last_duration_ms"] >= 5
            assert status["mcp_last_success_at"] is not None
            assert status["garmin_tokens_present"] is True
            assert status["garmin_auth_status"] == "unverified"
            serialized = json.dumps(status)
            assert str(token_dir) not in serialized
            assert "synthetic marker" not in serialized
        finally:
            await gateway.close()

    asyncio.run(check())


def test_mcp_runtime_transport_failure_clears_readiness_and_redacts(tmp_path, monkeypatch):
    token_dir = tmp_path / "private-token-dir"
    events = []

    @asynccontextmanager
    async def fake_stdio(_params):
        try:
            yield object(), object()
        finally:
            events.append("stdio_closed")

    class FailingSession:
        def __init__(self, _read, _write):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            events.append("session_closed")

        async def initialize(self):
            return None

        async def list_tools(self):
            raise RuntimeError(f"raw secret response {token_dir} activity-999 token=private")

    monkeypatch.setattr(mcp_client, "stdio_client", fake_stdio)
    monkeypatch.setattr(mcp_client, "ClientSession", FailingSession)

    async def check():
        gateway = LocalMcpGarminGateway(token_dir)
        await gateway.start()
        assert gateway.connection_status()["mcp_ready"] is True
        with pytest.raises(mcp_client.GarminUnavailable):
            await gateway.capabilities()
        status = gateway.connection_status()
        assert status["mcp_state"] == "unavailable"
        assert status["mcp_ready"] is False
        assert status["mcp_last_operation"] == "tools_list"
        assert status["mcp_last_error_code"] == "request_failed"
        assert status["mcp_last_failure_at"] is not None
        assert events == ["session_closed", "stdio_closed"]
        serialized = json.dumps(status)
        for private_value in (str(token_dir), "raw secret response", "activity-999", "private"):
            assert private_value not in serialized

    asyncio.run(check())


def test_unknown_mcp_tool_name_is_redacted_to_other_label(tmp_path, monkeypatch):
    @asynccontextmanager
    async def fake_stdio(_params):
        yield object(), object()

    class FakeSession:
        def __init__(self, _read, _write):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

        async def initialize(self):
            return None

        async def call_tool(self, *_args):
            return SimpleNamespace(isError=False, content=[SimpleNamespace(text="private response")])

    monkeypatch.setattr(mcp_client, "stdio_client", fake_stdio)
    monkeypatch.setattr(mcp_client, "ClientSession", FakeSession)

    async def check():
        gateway = LocalMcpGarminGateway(tmp_path / "secret-path")
        await gateway.start()
        try:
            await gateway._request("call_tool", "secret-tool-name", {
                "activity_id": "activity-private", "token": "credential-private",
            })
            status = gateway.connection_status()
            assert status["mcp_last_operation"] == "other"
            serialized = json.dumps(status)
            for private_value in (
                str(tmp_path / "secret-path"), "secret-tool-name", "activity-private", "credential-private",
                "private response",
            ):
                assert private_value not in serialized
        finally:
            await gateway.close()

    asyncio.run(check())


def test_mcp_tool_error_keeps_transport_ready_and_auth_unverified(tmp_path, monkeypatch):
    @asynccontextmanager
    async def fake_stdio(_params):
        yield object(), object()

    class ToolErrorSession:
        def __init__(self, _read, _write):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

        async def initialize(self):
            return None

        async def call_tool(self, *_args):
            return SimpleNamespace(isError=True, content=[SimpleNamespace(text="private Garmin tool error")])

    monkeypatch.setattr(mcp_client, "stdio_client", fake_stdio)
    monkeypatch.setattr(mcp_client, "ClientSession", ToolErrorSession)

    async def check():
        gateway = LocalMcpGarminGateway(tmp_path / "tokens")
        await gateway.start()
        try:
            await gateway._request("call_tool", "get_activities", {"start": 0})
            status = gateway.connection_status()
            assert status["mcp_state"] == "ready"
            assert status["mcp_ready"] is True
            assert status["mcp_last_operation"] == "activities"
            assert status["mcp_last_error_code"] == "tool_error"
            assert status["garmin_auth_status"] == "unverified"
            assert "private Garmin tool error" not in json.dumps(status)
        finally:
            await gateway.close()

    asyncio.run(check())
