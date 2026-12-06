"""Capture the registered MCP tool contract without calling Garmin.

Run in an isolated environment with the pinned upstream package installed.
Only a read-only allowlist is exposed to the audit session.
"""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


ROOT = Path(__file__).resolve().parents[1]
READ_TOOLS = [
    "get_activities", "get_activity", "get_activity_splits", "get_full_name", "get_user_profile",
    "get_unit_system", "get_heart_rate_zones", "get_sleep_summary", "get_activity_fit_messages",
    "get_stats", "get_training_readiness", "get_training_status", "get_training_load_balance",
    "get_hrv_trend", "get_training_load_trend", "get_vo2max_trend",
]
SHA = "a2ca5fcac34524b83814fe2fcf3d479f8a75983f"


async def main() -> None:
    env = os.environ.copy()
    for key in (
        "GARMIN_EMAIL", "GARMIN_PASSWORD", "GARMIN_EMAIL_FILE", "GARMIN_PASSWORD_FILE",
        "GARMINTOKENS", "GARMINTOKENS_BASE64",
    ):
        env.pop(key, None)
    env["GARMIN_ENABLED_TOOLS"] = ",".join(READ_TOOLS)
    env["GARMIN_MCP_TRANSPORT"] = "stdio"
    # Isolate token discovery too. Never call a Garmin tool during this audit.
    with tempfile.TemporaryDirectory(prefix="garmin-mcp-contract-") as token_dir:
        env["GARMINTOKENS"] = token_dir
        env["GARMINTOKENS_BASE64"] = str(Path(token_dir) / "missing-base64")
        params = StdioServerParameters(command=sys.executable, args=["-m", "garmin_mcp"], env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                response = await session.list_tools()
    tools = sorted(
        [{"name": tool.name, "input_schema": tool.inputSchema} for tool in response.tools],
        key=lambda tool: tool["name"],
    )
    names = {tool["name"] for tool in tools}
    if names != set(READ_TOOLS):
        raise RuntimeError(f"Unexpected tool names: {sorted(names ^ set(READ_TOOLS))}")
    output = {"upstream_sha": SHA, "transport": "stdio", "tools": tools}
    path = ROOT / "docs" / "contracts" / "garmin_read_tools.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(tools)} tool schemas to {path}")


if __name__ == "__main__":
    asyncio.run(main())
