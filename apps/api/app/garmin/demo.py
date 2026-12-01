"""Synthetic data for development without Garmin credentials."""

import json
from datetime import date
from pathlib import Path

from .gateway import Capability


_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "demo_activities.json"
_SLEEP_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "demo_sleep.json"
_SPLITS_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "activity_splits_examples.json"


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
                name="get_activity",
                effect="read",
                input_schema={
                    "type": "object", "properties": {"activity_id": {"type": "string"}},
                    "required": ["activity_id"],
                },
            ),
            Capability(
                name="get_activity_splits",
                effect="read",
                input_schema={
                    "type": "object", "properties": {"activity_id": {"type": "string"}},
                    "required": ["activity_id"],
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

    async def get_activity(self, activity_id: str) -> dict | None:
        activities = json.loads(_FIXTURE.read_text(encoding="utf-8"))["activities"]
        for activity in activities:
            if str(activity.get("id")) == activity_id:
                return {
                    "id": activity_id,
                    "name": activity.get("name", "Actividad sintética"),
                    "description": "Detalle sintético de demostración",
                    "duration_seconds": activity.get("duration_seconds"),
                    "distance_meters": activity.get("distance_meters"),
                    "avg_hr_bpm": activity.get("avg_hr_bpm"),
                }
        return None

    async def get_activity_splits(self, activity_id: str) -> dict | None:
        cases = json.loads(_SPLITS_FIXTURE.read_text(encoding="utf-8"))["cases"]
        return cases.get(activity_id)
