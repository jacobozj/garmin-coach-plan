"""Keep only the scalar fields curated by pinned Garmin MCP get_activity.

The upstream response omits absent values. No route, coordinate or raw FIT data is
part of this cache. Names and units follow the pinned MCP response.
"""

import math
from typing import Any

from .gateway import GarminUnavailable


TEXT_FIELDS = frozenset({
    "name", "description", "type", "event_type", "parent_type", "start_time_local",
    "start_time_gmt", "training_effect_label", "workout_feel", "device_manufacturer",
})
NUMBER_FIELDS = frozenset({
    "duration_seconds", "moving_duration_seconds", "elapsed_duration_seconds", "distance_meters",
    "avg_speed_mps", "max_speed_mps", "avg_hr_bpm", "max_hr_bpm", "min_hr_bpm",
    "calories", "bmr_calories", "avg_cadence", "max_cadence", "avg_stride_length_cm",
    "avg_ground_contact_time_ms", "avg_vertical_oscillation_cm", "steps", "avg_power_watts",
    "max_power_watts", "normalized_power_watts", "training_effect", "anaerobic_training_effect",
    "training_load", "moderate_intensity_minutes", "vigorous_intensity_minutes",
    "elevation_gain_meters", "elevation_loss_meters", "max_elevation_meters",
    "min_elevation_meters", "recovery_hr_bpm", "body_battery_impact", "workout_rpe", "lap_count",
})
BOOLEAN_FIELDS = frozenset({"has_splits"})


def curate_activity_detail(payload: dict[str, Any], external_id: str) -> dict[str, Any]:
    """Validate identity and retain typed, documented fields only."""
    if not isinstance(payload, dict):
        raise GarminUnavailable("Respuesta de detalle inválida")
    upstream_id = payload.get("id")
    if not isinstance(upstream_id, (str, int)) or isinstance(upstream_id, bool):
        raise GarminUnavailable("Respuesta de detalle sin ID válido")
    if str(upstream_id) != str(external_id):
        raise GarminUnavailable("El detalle no corresponde a la actividad solicitada")
    result: dict[str, Any] = {"id": upstream_id}
    for key in TEXT_FIELDS:
        if isinstance(payload.get(key), str):
            result[key] = payload[key]
    for key in NUMBER_FIELDS:
        value = payload.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                finite = math.isfinite(value)
            except OverflowError:
                finite = False
            if finite:
                result[key] = value
    for key in BOOLEAN_FIELDS:
        if isinstance(payload.get(key), bool):
            result[key] = payload[key]
    return result
