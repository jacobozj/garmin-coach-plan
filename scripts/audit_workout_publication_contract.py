"""Capture the pinned MCP publication tool schemas without calling any tool.

Run in an environment with the pinned garmin-mcp extra installed. The process
receives an isolated empty token directory and only performs initialize and
tools/list; this audit never authenticates to Garmin or executes a write.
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
UPSTREAM_SHA = "a2ca5fcac34524b83814fe2fcf3d479f8a75983f"
PUBLICATION_TOOLS = [
    "get_devices",
    "get_workouts",
    "get_workout_by_id",
    "get_scheduled_workouts",
    "upload_workout",
    "schedule_workout",
    "push_workout_to_device",
]


async def capture() -> list[dict]:
    env = os.environ.copy()
    for key in (
        "GARMIN_EMAIL",
        "GARMIN_PASSWORD",
        "GARMIN_EMAIL_FILE",
        "GARMIN_PASSWORD_FILE",
        "GARMINTOKENS",
        "GARMINTOKENS_BASE64",
    ):
        env.pop(key, None)
    env["GARMIN_ENABLED_TOOLS"] = ",".join(PUBLICATION_TOOLS)
    env["GARMIN_MCP_TRANSPORT"] = "stdio"

    with tempfile.TemporaryDirectory(prefix="garmin-publication-contract-") as token_dir:
        env["GARMINTOKENS"] = token_dir
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "apps.api.app.garmin.local_mcp_extension"],
            env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                response = await session.list_tools()

    tools = sorted(
        [
            {"name": tool.name, "input_schema": tool.inputSchema}
            for tool in response.tools
        ],
        key=lambda item: item["name"],
    )
    names = {tool["name"] for tool in tools}
    if names != set(PUBLICATION_TOOLS):
        raise RuntimeError(f"Unexpected publication tools: {sorted(names ^ set(PUBLICATION_TOOLS))}")
    return tools


async def main() -> None:
    tools = await capture()
    output = {
        "upstream_sha": UPSTREAM_SHA,
        "transport": "stdio",
        "authentication": "none; isolated empty token directory",
        "operations_called": ["initialize", "tools/list"],
        "tools": tools,
    }
    path = ROOT / "docs" / "contracts" / "garmin_publication_tools.json"
    path.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(tools)} publication tool schemas to {path}")


if __name__ == "__main__":
    asyncio.run(main())
