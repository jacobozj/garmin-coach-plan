import asyncio

from apps.api.app.garmin.mcp_client import LocalMcpGarminGateway


def test_local_mcp_lists_read_tools_without_garmin_login(tmp_path):
    async def check():
        gateway = LocalMcpGarminGateway(tmp_path / "empty-tokens")
        await gateway.start()
        try:
            names = {tool.name for tool in await gateway.capabilities()}
            assert "get_activities" in names
            assert "upload_workout" not in names
            assert gateway.connection_status() == {"mcp_ready": True, "garmin_tokens_present": False}
        finally:
            await gateway.close()

    asyncio.run(check())
