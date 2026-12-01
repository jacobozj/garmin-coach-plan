"""Small application boundary around Garmin MCP. No Garmin code is vendored here."""

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class Capability:
    name: str
    effect: str
    input_schema: dict[str, Any]


class GarminUnavailable(Exception):
    """MCP or Garmin cannot currently serve a read request."""


class GarminGateway(Protocol):
    async def capabilities(self) -> list[Capability]: ...

    async def list_activities(self, start: int, limit: int) -> dict[str, Any]: ...


READ_TOOLS = frozenset({
    "get_activities", "get_activity", "get_full_name", "get_user_profile",
    "get_unit_system", "get_heart_rate_zones",
})


def classify(name: str) -> str:
    # Unknown tools must never be presented as safe reads.
    return "read" if name in READ_TOOLS else "unavailable"
