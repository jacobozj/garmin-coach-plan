"""Synthetic data for development without Garmin credentials."""

import json
import hashlib
from datetime import date, timedelta
from pathlib import Path

from .gateway import Capability


_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "demo_activities.json"
_SLEEP_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "demo_sleep.json"
_SPLITS_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "activity_splits_examples.json"
_POWER_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "activity_fit_power_examples.json"
_SERIES_FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "activity_fit_series_examples.json"
SYNTHETIC_CONNECT_IQ_APP_ID = "00000000000000000000000000000001"


class DemoGarminGateway:
    external_effect = False
    supports_device_delivery = True

    def __init__(self):
        self.simulated_workouts: dict[str, dict] = {}
        self.simulated_schedules: dict[str, dict] = {}
        self.simulated_device_requests: dict[str, dict] = {}
        self.write_call_counts = {"upload": 0, "schedule": 0, "device": 0}

    @staticmethod
    def _simulated_id(prefix: str, key: str) -> str:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
        return f"{prefix}-{digest}"

    async def create_workout(self, dto: dict, idempotency_key: str) -> dict:
        self.write_call_counts["upload"] += 1
        if idempotency_key not in self.simulated_workouts:
            self.simulated_workouts[idempotency_key] = {
                "status": "success", "workout_id": self._simulated_id("demo-workout", idempotency_key),
                "name": dto["workoutName"],
            }
        return dict(self.simulated_workouts[idempotency_key])

    async def find_created_workout(self, dto: dict, idempotency_key: str) -> dict | None:
        result = self.simulated_workouts.get(idempotency_key)
        return dict(result) if result else None

    async def schedule_workout(self, external_workout_id: str, calendar_date: date,
                               idempotency_key: str) -> dict:
        self.write_call_counts["schedule"] += 1
        if idempotency_key not in self.simulated_schedules:
            self.simulated_schedules[idempotency_key] = {
                "status": "success", "scheduled_workout_id": self._simulated_id("demo-schedule", idempotency_key),
                "workout_id": external_workout_id, "calendar_date": calendar_date.isoformat(),
            }
        return dict(self.simulated_schedules[idempotency_key])

    async def find_scheduled_workout(self, external_workout_id: str, calendar_date: date,
                                     idempotency_key: str) -> dict | None:
        result = self.simulated_schedules.get(idempotency_key)
        return dict(result) if result else None

    async def send_workout_to_device(self, external_workout_id: str, device_id: str,
                                     idempotency_key: str) -> dict:
        self.write_call_counts["device"] += 1
        if idempotency_key not in self.simulated_device_requests:
            self.simulated_device_requests[idempotency_key] = {
                "status": "accepted", "device_request_id": self._simulated_id("demo-device", idempotency_key),
                "workout_id": external_workout_id, "device_id": device_id,
            }
        return dict(self.simulated_device_requests[idempotency_key])

    async def find_device_request(self, idempotency_key: str) -> dict | None:
        result = self.simulated_device_requests.get(idempotency_key)
        return dict(result) if result else None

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
                name="get_activity_power_fit", effect="read",
                input_schema={
                    "type": "object", "required": ["activity_id"],
                    "properties": {"activity_id": {"type": "string"},
                                   "message_offset": {"type": "integer"},
                                   "message_limit": {"type": "integer"}},
                },
            ),
            Capability(
                name="get_activity_series_fit", effect="read",
                input_schema={
                    "type": "object", "required": ["activity_id"],
                    "properties": {"activity_id": {"type": "string"},
                                   "message_offset": {"type": "integer"},
                                   "message_limit": {"type": "integer"}},
                },
            ),
            Capability(
                name="get_sleep_summary",
                effect="read",
                input_schema={"type": "object", "properties": {"date": {"type": "string"}}},
            ),
            Capability(name="get_stats", effect="read", input_schema={
                "type": "object", "required": ["date"], "properties": {"date": {"type": "string"}},
            }),
            Capability(name="get_training_readiness", effect="read", input_schema={
                "type": "object", "required": ["date"], "properties": {"date": {"type": "string"}},
            }),
            Capability(name="get_training_status", effect="read", input_schema={
                "type": "object", "required": ["date"], "properties": {"date": {"type": "string"}},
            }),
            Capability(name="get_training_load_balance", effect="read", input_schema={
                "type": "object", "required": ["date"], "properties": {"date": {"type": "string"}},
            }),
            Capability(name="get_hrv_trend", effect="read", input_schema={
                "type": "object", "required": ["start_date", "end_date"], "properties": {
                    "start_date": {"type": "string"}, "end_date": {"type": "string"}},
            }),
            Capability(name="get_training_load_trend", effect="read", input_schema={
                "type": "object", "required": ["start_date", "end_date"], "properties": {
                    "start_date": {"type": "string"}, "end_date": {"type": "string"}},
            }),
            Capability(name="get_vo2max_trend", effect="read", input_schema={
                "type": "object", "required": ["start_date", "end_date"], "properties": {
                    "start_date": {"type": "string"}, "end_date": {"type": "string"}},
            }),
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

    @staticmethod
    def _trend_days(start_date: date, end_date: date):
        return (start_date + timedelta(days=offset)
                for offset in range((end_date - start_date).days + 1))

    async def get_daily_metrics(self, day: date) -> dict:
        offset = day.toordinal() % 5
        return {
            "date": day.isoformat(), "total_steps": 7200 + offset * 400,
            "daily_step_goal": 10000, "distance_meters": 5400 + offset * 250,
            "floors_ascended": 8, "total_calories": 2120 + offset * 20,
            "active_calories": 520 + offset * 15, "highly_active_seconds": 3300,
            "active_seconds": 6200, "moderate_intensity_minutes": 42,
            "vigorous_intensity_minutes": 18, "min_heart_rate_bpm": 48,
            "max_heart_rate_bpm": 141 + offset, "resting_heart_rate_bpm": 54 + offset,
            "last_7_days_avg_resting_hr": 55, "avg_stress_level": 27 + offset,
            "max_stress_level": 61, "body_battery_charged": 62,
            "body_battery_drained": 48, "body_battery_highest": 88,
            "body_battery_lowest": 34, "body_battery_current": 70,
            "avg_spo2_percent": 97, "lowest_spo2_percent": 91,
            "avg_waking_respiration": 15.2, "highest_respiration": 24,
            "lowest_respiration": 10,
        }

    async def get_training_readiness(self, day: date) -> list[dict]:
        value = 72 - day.toordinal() % 8
        return [{
            "date": day.isoformat(), "level": "HIGH", "score": value,
            "feedback": "Buen equilibrio sintético", "sleep_score": 78,
            "recovery_time_hours": 14.0, "acute_load": 430.0,
            "hrv_weekly_avg": 48.0, "training_load_factor_percent": 82,
        }]

    async def get_training_status(self, day: date) -> dict:
        offset = day.toordinal() % 6
        return {
            "date": day.isoformat(), "training_status": "PRODUCTIVE",
            "training_status_feedback": "Productivo · dato sintético",
            "vo2_max": 48.2 + offset * 0.1, "cycling_vo2_max": 52.0 + offset * 0.1,
            "acute_load": 430 + offset * 8, "chronic_load": 390 + offset * 5,
            "load_ratio": 1.08, "acwr_status": "OPTIMAL",
            "monthly_load_aerobic_low": 1050, "monthly_load_aerobic_high": 890,
            "monthly_load_anaerobic": 240, "training_balance_feedback": "Equilibrado",
        }

    async def get_training_load_balance(self, day: date) -> dict:
        return {
            "date": day.isoformat(), "feedback": "Equilibrado · dato sintético",
            "aerobic_low": {"load": 1050, "target_min": 800, "target_max": 1700, "status": "within"},
            "aerobic_high": {"load": 890, "target_min": 650, "target_max": 1400, "status": "within"},
            "anaerobic": {"load": 240, "target_min": 200, "target_max": 600, "status": "within"},
        }

    async def get_hrv_trend(self, start_date: date, end_date: date) -> dict:
        trend = [{"date": day.isoformat(), "last_night_avg_hrv_ms": 46 + day.toordinal() % 7,
                  "weekly_avg_hrv_ms": 48, "status": "BALANCED"}
                 for day in self._trend_days(start_date, end_date)]
        values = [row["last_night_avg_hrv_ms"] for row in trend]
        return {"start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
                "days_with_data": len(trend), "period_avg_hrv_ms": round(sum(values) / len(values), 1),
                "trend": trend}

    async def get_training_load_trend(self, start_date: date, end_date: date) -> dict:
        trend = [{"date": day.isoformat(), "atl": 430, "ctl": 390, "tsb": -40,
                  "acwr": 1.08, "acwr_status": "OPTIMAL"}
                 for day in self._trend_days(start_date, end_date)]
        return {"start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
                "days_with_data": len(trend), "trend": trend}

    async def get_vo2max_trend(self, start_date: date, end_date: date) -> dict:
        trend = [{"date": day.isoformat(), "sport": "running", "vo2_max": 48.2,
                  "carried_forward": True}
                 for day in self._trend_days(start_date, end_date)]
        return {"start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
                "data_points": len(trend), "sport": "running", "trend": trend}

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
        candidates = []
        for index, record in enumerate(selected, start=offset):
            field = {"name": record["name"], "definition_number": record["definition_number"],
                     "units": record["units"], "value": record["watts"]}
            if "application_id" in record:
                field["application_id"] = record["application_id"]
                field["developer_data_index"] = record["developer_data_index"]
                candidate = {"application_id": record["application_id"],
                             "developer_data_index": record["developer_data_index"],
                             "field_definition_number": record["definition_number"],
                             "name": record["name"], "units": record["units"],
                             "fit_base_type_id": 4}
                if candidate not in candidates:
                    candidates.append(candidate)
            messages.append({
                "message_index": index, "type_index": index, "type": "record",
                "fields": [
                    {"name": "timestamp", "value": record["timestamp"]},
                    field,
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
                "pagination": pagination, "messages": messages,
                "developer_field_candidates": candidates if offset == 0 else []}

    async def get_activity_fit_messages(self, activity_id: str, offset: int, limit: int) -> dict | None:
        cases = json.loads(_SERIES_FIXTURE.read_text(encoding="utf-8"))["cases"]
        records = cases.get(activity_id)
        if records is None:
            return None
        field_specs = {
            "heart_rate": ("heart_rate", 3, "bpm"),
            "cadence": ("cadence", 4, "rpm"),
            "speed": ("speed", 6, "m/s"),
            "altitude": ("altitude", 2, "m"),
            "distance": ("distance", 5, "m"),
            "power": ("power", 7, "watts"),
        }
        selected = records[offset:offset + limit]
        messages = []
        for index, record in enumerate(selected, start=offset):
            fields = [{"name": "timestamp", "definition_number": 253, "value": record["timestamp"]}]
            # Synthetic coordinates deliberately exercise the API privacy boundary.
            fields += [
                {"name": "position_lat", "definition_number": 0, "units": "semicircles", "value": record.get("position_lat", 123)},
                {"name": "position_long", "definition_number": 1, "units": "semicircles", "value": record.get("position_long", -456)},
            ]
            for key, (name, definition, unit) in field_specs.items():
                value = record.get(key)
                if value is not None:
                    fields.append({"name": name, "definition_number": definition, "units": unit, "value": value})
            messages.append({"message_index": index, "type_index": index, "type": "record", "fields": fields})
        pagination = {"total_eligible_count": len(records), "returned_count": len(messages),
                      "offset": offset, "limit": limit}
        if offset + len(messages) < len(records):
            pagination["next_offset"] = offset + len(messages)
        return {
            "activity_id": activity_id,
            "source": "garmin_original_fit",
            "fit_size_bytes": 512,
            "record_stream": {"included": True, "total_count": len(records), "returned_count": len(messages)},
            "pagination": pagination,
            "messages": messages,
        }
