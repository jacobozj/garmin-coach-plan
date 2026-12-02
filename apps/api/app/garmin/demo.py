"""Synthetic data for development without Garmin credentials."""

import json
from datetime import date
from pathlib import Path

from .gateway import Capability


_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "demo_activities.json"
_SLEEP_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "demo_sleep.json"
_SPLITS_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "activity_splits_examples.json"
_POWER_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "activity_fit_power_examples.json"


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
                name="get_activity_fit_messages", effect="read",
                input_schema={"type": "object", "required": ["activity_id"],
                              "properties": {"activity_id": {"type": "string"}}},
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

    async def get_activity_fit_records(self, activity_id: str, offset: int, limit: int) -> dict | None:
        cases = json.loads(_POWER_FIXTURE.read_text(encoding="utf-8"))["cases"]
        records = cases.get(activity_id)
        if records is None:
            return None
        selected = records[offset:offset + limit]
        messages = []
        for index, record in enumerate(selected, start=offset):
            messages.append({
                "message_index": index, "type_index": index, "type": "record",
                "fields": [
                    {"name": "timestamp", "value": record["timestamp"]},
                    {"name": record["name"], "definition_number": record["definition_number"],
                     "units": record["units"], "value": record["watts"]},
                    {"name": "position_lat", "value": 4.67, "units": "semicircles"},
                    {"name": "position_long", "value": -74.1, "units": "semicircles"},
                ],
            })
        pagination = {"total_eligible_count": len(records), "returned_count": len(messages),
                      "offset": offset, "limit": limit}
        if offset + len(messages) < len(records):
            pagination["next_offset"] = offset + len(messages)
        return {"activity_id": activity_id, "source": "garmin_original_fit",
                "fit_size_bytes": 512, "record_stream": {"included": True,
                "total_count": len(records), "returned_count": len(messages)},
                "pagination": pagination, "messages": messages}
