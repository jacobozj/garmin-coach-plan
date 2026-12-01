"""Validate and bound the curated split response from the pinned Garmin MCP."""

import math
from datetime import datetime, timezone
from typing import Any

from .gateway import GarminUnavailable


MAX_LAPS = 1000
MAX_LENGTHS = 5000
LAP_TEXT_FIELDS = frozenset({"start_time_gmt", "intensity_type"})
LAP_NUMBER_FIELDS = frozenset({
    "lap_number", "distance_meters", "duration_seconds", "moving_duration_seconds",
    "elapsed_duration_seconds", "avg_speed_mps", "avg_moving_speed_mps", "max_speed_mps",
    "avg_hr_bpm", "max_hr_bpm", "calories", "bmr_calories", "avg_cadence",
    "avg_power_watts", "avg_swim_cadence", "active_length_count", "total_strokes",
    "avg_strokes", "avg_swolf", "avg_stroke_distance", "elevation_gain_meters",
    "elevation_loss_meters", "workout_step_index",
})
LENGTH_TEXT_FIELDS = frozenset({"start_time_gmt", "stroke"})
LENGTH_NUMBER_FIELDS = frozenset({
    "length_number", "distance_meters", "duration_seconds", "avg_speed_mps", "max_speed_mps",
    "calories", "avg_hr_bpm", "max_hr_bpm", "total_strokes", "avg_swolf",
})


def _finite_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _curate_object(payload: dict[str, Any], text_fields: frozenset[str], number_fields: frozenset[str]) -> dict[str, Any]:
    result = {
        key: payload[key] for key in text_fields
        if key != "start_time_gmt" and isinstance(payload.get(key), str) and len(payload[key]) <= 100
    }
    timestamp = payload.get("start_time_gmt")
    if isinstance(timestamp, str) and len(timestamp) <= 40:
        try:
            parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            parsed = parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
            result["start_time_gmt"] = parsed.isoformat()
        except ValueError:
            pass
    result.update({key: payload[key] for key in number_fields if _finite_number(payload.get(key))})
    return result


def curate_activity_splits(payload: dict[str, Any], external_id: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise GarminUnavailable("Respuesta de vueltas inválida")
    upstream_id = payload.get("activity_id")
    if not isinstance(upstream_id, (str, int)) or isinstance(upstream_id, bool) or str(upstream_id) != str(external_id):
        raise GarminUnavailable("Las vueltas no corresponden a la actividad solicitada")
    laps = payload.get("laps")
    if not isinstance(laps, list) or len(laps) > MAX_LAPS:
        raise GarminUnavailable("Respuesta de vueltas fuera de límites")

    curated_laps: list[dict[str, Any]] = []
    total_lengths = 0
    for lap in laps:
        if not isinstance(lap, dict):
            raise GarminUnavailable("Respuesta de vueltas inválida")
        curated = _curate_object(lap, LAP_TEXT_FIELDS, LAP_NUMBER_FIELDS)
        if isinstance(lap.get("distance_invalid"), bool):
            curated["distance_invalid"] = lap["distance_invalid"]
        lengths = lap.get("lengths")
        if lengths is not None:
            if not isinstance(lengths, list):
                raise GarminUnavailable("Respuesta de largos inválida")
            total_lengths += len(lengths)
            if total_lengths > MAX_LENGTHS:
                raise GarminUnavailable("Respuesta de largos fuera de límites")
            curated["lengths"] = []
            for length in lengths:
                if not isinstance(length, dict):
                    raise GarminUnavailable("Respuesta de largos inválida")
                curated["lengths"].append(_curate_object(length, LENGTH_TEXT_FIELDS, LENGTH_NUMBER_FIELDS))
        curated_laps.append(curated)

    return {"activity_id": upstream_id, "lap_count": len(curated_laps), "laps": curated_laps}
