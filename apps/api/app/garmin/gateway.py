"""Small application boundary around Garmin MCP. No Garmin code is vendored here."""

from dataclasses import dataclass
from datetime import date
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

    async def get_activity(self, activity_id: str) -> dict[str, Any] | None: ...

    async def get_activity_splits(self, activity_id: str) -> dict[str, Any] | None: ...

    async def get_activity_fit_records(self, activity_id: str, offset: int, limit: int) -> dict[str, Any] | None: ...

    async def get_activity_fit_messages(self, activity_id: str, offset: int, limit: int) -> dict[str, Any] | None: ...

    async def get_sleep_summary(self, day: date) -> dict[str, Any] | None: ...


class WorkoutPublicationGateway(Protocol):
    """Publication boundary for simulated or explicitly enabled Garmin writes."""

    async def create_workout(self, dto: dict[str, Any], idempotency_key: str) -> dict[str, Any]: ...

    async def find_created_workout(self, dto: dict[str, Any],
                                   idempotency_key: str) -> dict[str, Any] | None: ...

    async def schedule_workout(self, external_workout_id: str, calendar_date: date,
                               idempotency_key: str) -> dict[str, Any]: ...

    async def find_scheduled_workout(self, external_workout_id: str, calendar_date: date,
                                     idempotency_key: str) -> dict[str, Any] | None: ...

    async def send_workout_to_device(self, external_workout_id: str, device_id: str,
                                     idempotency_key: str) -> dict[str, Any]: ...

    async def find_device_request(self, idempotency_key: str) -> dict[str, Any] | None: ...


READ_TOOLS = frozenset({
    "get_activities", "get_activity", "get_full_name", "get_user_profile",
    "get_unit_system", "get_heart_rate_zones", "get_sleep_summary", "get_activity_splits",
    "get_activity_fit_messages", "get_activity_power_fit", "get_activity_series_fit",
})


def classify(name: str) -> str:
    # Unknown tools must never be presented as safe reads.
    return "read" if name in READ_TOOLS else "unavailable"
