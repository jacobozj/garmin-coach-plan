"""Synthetic data for development without Garmin credentials."""

import json
from datetime import date
from pathlib import Path

from .gateway import Capability


_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "demo_activities.json"
_SLEEP_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "demo_sleep.json"


class DemoGarminGateway:
    async def capabilities(self) -> list[Capability]:
        return [
            Capability(
                name="get_activities",
                effect="read",
                input_schema={
                    "type": "object",
                    "properties": {"start": {"type": "integer"}, "limit": {"type": "integer"}},
                },
            ),
            Capability(
                name="get_sleep_summary",
                effect="read",
                input_schema={"type": "object", "properties": {"date": {"type": "string"}}},
            ),
        ]

    async def list_activities(self, start: int, limit: int) -> dict:
        activities = json.loads(_FIXTURE.read_text(encoding="utf-8"))["activities"]
        page = activities[start:start + limit]
        next_start = start + limit if start + limit < len(activities) else None
        return {
            "start": start,
            "limit": limit,
            "count": len(page),
            "has_more": next_start is not None,
            "next_start": next_start,
            "activities": page,
        }

    async def get_sleep_summary(self, day: date) -> dict | None:
        summaries = json.loads(_SLEEP_FIXTURE.read_text(encoding="utf-8"))
        return summaries.get(day.isoformat())
