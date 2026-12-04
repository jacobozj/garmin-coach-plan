"""Read-only comparisons over cached activity summaries and FIT power samples."""

from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timezone
from math import isfinite
from statistics import median
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .persistence.models import Activity


POWER_CURVE_DURATIONS_SECONDS = (1, 5, 15, 30, 60, 300, 600, 1200)
MAX_POWER_SAMPLES = 30_000
POWER_GAP_MULTIPLIER = 2.0

_SPORT_GROUPS = {
    "road_biking": "road_cycling",
    "cycling": "road_cycling",
    "mountain_biking": "mountain_biking",
    "running": "running",
    "trail_running": "running",
    "treadmill_running": "running",
    "strength": "strength_training",
    "strength_training": "strength_training",
    "mobility": "mobility",
    "stretching": "mobility",
}

_FIELDS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("duration_seconds", "Duración registrada", "s", ("duration_seconds", "duration_s")),
    ("distance_meters", "Distancia registrada", "m", ("distance_meters", "distance_m")),
    ("moving_duration_seconds", "Tiempo en movimiento", "s", ("moving_duration_seconds",)),
    ("avg_speed_mps", "Velocidad media", "m/s", ("avg_speed_mps",)),
    ("avg_hr_bpm", "Frecuencia cardiaca media", "lpm", ("avg_hr_bpm",)),
    ("max_hr_bpm", "Frecuencia cardiaca máxima", "lpm", ("max_hr_bpm",)),
    ("avg_power_watts", "Potencia media registrada", "W", ("avg_power_watts",)),
    ("max_power_watts", "Potencia máxima registrada", "W", ("max_power_watts",)),
    ("normalized_power_watts", "Potencia normalizada registrada", "W", ("normalized_power_watts",)),
    ("calories", "Calorías registradas", "kcal", ("calories",)),
    ("elevation_gain_meters", "Ascenso registrado", "m", ("elevation_gain_meters",)),
    ("training_load", "Carga Garmin registrada", "", ("training_load",)),
)


class ActivityComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_ids: list[str] = Field(min_length=2, max_length=4)

    @field_validator("activity_ids")
    @classmethod
    def validate_activity_ids(cls, value: list[str]) -> list[str]:
        if any(not item or len(item) > 128 or item != item.strip() for item in value):
            raise ValueError("Los IDs de actividad deben ser válidos")
        if len(set(value)) != len(value):
            raise ValueError("No repitas actividades en la comparación")
        return value


def _finite_nonnegative(value: Any) -> bool:
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool)
        and isfinite(value) and value >= 0
    )


def _activity_value(activity: Activity, keys: tuple[str, ...]) -> tuple[float | None, str | None, str | None]:
    if keys == ("duration_seconds", "duration_s"):
        return (activity.duration_s, "activity_summary", None) if _finite_nonnegative(activity.duration_s) else (None, None, "not_recorded")
    if keys == ("distance_meters", "distance_m"):
        return (activity.distance_m, "activity_summary", None) if _finite_nonnegative(activity.distance_m) else (None, None, "not_recorded")

    detail = activity.detail_json if isinstance(activity.detail_json, dict) else {}
    summary = activity.source_json if isinstance(activity.source_json, dict) else {}
    for key in keys:
        if _finite_nonnegative(detail.get(key)):
            return float(detail[key]), "activity_detail", None
        if _finite_nonnegative(summary.get(key)):
            return float(summary[key]), "activity_summary", None
    if activity.detail_loaded_at is None:
        return None, None, "detail_not_loaded"
    return None, None, "not_recorded"


def compare_activities(activities: list[Activity], source: str) -> dict[str, Any]:
    """Build a comparison without fetching or deriving missing sensor fields."""
    if len(activities) < 2 or len(activities) > 4:
        raise ValueError("Selecciona entre dos y cuatro actividades")
    groups = {_SPORT_GROUPS.get(activity.sport or "") for activity in activities}
    if None in groups or len(groups) != 1:
        raise ValueError("Solo se pueden comparar actividades del mismo deporte compatible")

    activity_views = []
    for activity in activities:
        activity_views.append({
            "id": activity.external_id,
            "name": activity.name,
            "sport": activity.sport,
            "local_date": activity.local_date.isoformat() if activity.local_date else None,
            "duration_seconds": activity.duration_s if _finite_nonnegative(activity.duration_s) else None,
            "distance_meters": activity.distance_m if _finite_nonnegative(activity.distance_m) else None,
        })

    metric_rows = []
    for key, label, unit, aliases in _FIELDS:
        values = []
        for activity in activities:
            value, value_source, reason = _activity_value(activity, aliases)
            values.append({
                "activity_id": activity.external_id,
                "value": value,
                "source": value_source,
                "missing_reason": reason,
            })
        count = sum(value["value"] is not None for value in values)
        metric_rows.append({
            "key": key,
            "label": label,
            "unit": unit,
            "available_count": count,
            "eligible_count": len(activities),
            "coverage_percent": round(100 * count / len(activities), 1),
            "values": values,
        })

    dates = sorted(activity.local_date for activity in activities if activity.local_date is not None)
    durations = [activity.duration_s for activity in activities if _finite_nonnegative(activity.duration_s)]
    spread = max(durations) - min(durations) if len(durations) >= 2 else None
    warnings = []
    if spread is not None and spread > 0:
        warnings.append("Las duraciones difieren; los totales no se normalizaron por tiempo.")
    if any(activity.detail_loaded_at is None for activity in activities):
        warnings.append("Algún detalle opcional no está cargado; sus campos aparecen sin datos y no se consultó Garmin.")
    return {
        "source": source,
        "sport_group": next(iter(groups)),
        "window": {
            "start_date": dates[0].isoformat() if dates else None,
            "end_date": dates[-1].isoformat() if dates else None,
            "activity_count": len(activities),
        },
        "duration_comparison": {
            "minimum_seconds": min(durations) if durations else None,
            "maximum_seconds": max(durations) if durations else None,
            "spread_seconds": spread,
            "normalized": False,
        },
        "activities": activity_views,
        "metrics": metric_rows,
        "warnings": warnings,
    }


def _parse_timestamp(value: Any) -> float | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _segment_area(times: list[float], watts: list[float], prefix: list[float], instant: float) -> float:
    index = min(len(times) - 2, max(0, bisect_right(times, instant) - 1))
    return prefix[index] + (instant - times[index]) * watts[index]


def power_duration_curve(
    power_cache: dict[str, Any] | None,
    provenance: str = "garmin_fit_original",
) -> dict[str, Any]:
    """Compute time-weighted best averages without crossing detected sample gaps.

    Each valid sample represents its value until the next timestamp. Windows are
    only evaluated inside contiguous segments; a gap larger than twice the lower
    median sample interval starts a new segment. No value is filled across a gap.
    """
    power_cache = power_cache if isinstance(power_cache, dict) else {}
    provenance = provenance if provenance in {"synthetic_fixture", "garmin_fit_original"} else "garmin_fit_original"
    raw_samples = power_cache.get("samples")
    raw_samples = raw_samples if isinstance(raw_samples, list) else []
    if len(raw_samples) > MAX_POWER_SAMPLES:
        return {
            "status": "invalid_cache", "source": provenance, "selected_field_source": None,
            "excluded_source_sample_count": 0, "unit": "W",
            "record_count": power_cache.get("record_count", 0), "sample_count": 0,
            "coverage_percent": 0.0, "invalid_sample_count": len(raw_samples),
            "duplicate_timestamp_count": 0, "gap_count": 0,
            "median_interval_seconds": None,
            "method": "Ventanas temporales ponderadas; no se cruzan huecos detectados.",
            "points": [{"duration_seconds": duration, "max_average_watts": None, "qualifying_windows": 0}
                       for duration in POWER_CURVE_DURATIONS_SECONDS],
        }

    valid_samples: list[tuple[float, float, str]] = []
    invalid_count = 0
    for sample in raw_samples:
        if not isinstance(sample, dict):
            invalid_count += 1
            continue
        timestamp = _parse_timestamp(sample.get("timestamp"))
        watts, unit = sample.get("watts"), sample.get("unit")
        sample_source = sample.get("source")
        if (timestamp is None or not _finite_nonnegative(watts)
                or not isinstance(unit, str) or unit.strip().casefold() not in {"w", "watt", "watts"}):
            invalid_count += 1
            continue
        if sample_source not in {"fit_standard", "connect_iq"}:
            invalid_count += 1
            continue
        valid_samples.append((timestamp, float(watts), sample_source))

    selected_source = (
        "fit_standard" if any(sample[2] == "fit_standard" for sample in valid_samples)
        else "connect_iq" if valid_samples else None
    )
    excluded_source_count = sum(sample[2] != selected_source for sample in valid_samples) if selected_source else 0
    buckets: dict[float, list[float]] = defaultdict(list)
    for timestamp, watts, sample_source in valid_samples:
        if sample_source == selected_source:
            buckets[timestamp].append(watts)

    duplicate_count = sum(len(values) - 1 for values in buckets.values() if len(values) > 1)
    unique = sorted((instant, values[0]) for instant, values in buckets.items() if len(values) == 1)
    times = [item[0] for item in unique]
    values = [item[1] for item in unique]
    intervals = [right - left for left, right in zip(times, times[1:]) if right > left]
    sorted_intervals = sorted(intervals)
    interval_reference = sorted_intervals[(len(sorted_intervals) - 1) // 2] if sorted_intervals else None
    gap_threshold = interval_reference * POWER_GAP_MULTIPLIER if interval_reference else None

    segments: list[tuple[list[float], list[float]]] = []
    current_times: list[float] = []
    current_values: list[float] = []
    gaps = 0
    for index, (instant, watts) in enumerate(unique):
        if (index > 0 and gap_threshold is not None
                and instant - unique[index - 1][0] > gap_threshold):
            gaps += 1
            if current_times:
                segments.append((current_times, current_values))
            current_times, current_values = [], []
        current_times.append(instant)
        current_values.append(watts)
    if current_times:
        segments.append((current_times, current_values))

    points = []
    for duration in POWER_CURVE_DURATIONS_SECONDS:
        best: float | None = None
        windows = 0
        for segment_times, segment_values in segments:
            if len(segment_times) < 2 or segment_times[-1] - segment_times[0] < duration:
                continue
            prefix = [0.0]
            for index, interval in enumerate(zip(segment_times, segment_times[1:])):
                prefix.append(prefix[-1] + (interval[1] - interval[0]) * segment_values[index])
            for end_index in range(1, len(segment_times)):
                end = segment_times[end_index]
                start = end - duration
                if start < segment_times[0]:
                    continue
                average = (
                    _segment_area(segment_times, segment_values, prefix, end)
                    - _segment_area(segment_times, segment_values, prefix, start)
                ) / duration
                windows += 1
                if best is None or average > best:
                    best = average
        points.append({
            "duration_seconds": duration,
            "max_average_watts": round(best, 1) if best is not None else None,
            "qualifying_windows": windows,
        })

    try:
        record_count = int(power_cache.get("record_count", len(raw_samples)))
    except (TypeError, ValueError, OverflowError):
        record_count = len(raw_samples)
    if record_count < 0:
        record_count = 0
    sample_count = len(unique)
    return {
        "status": "loaded" if sample_count else "empty",
        "source": provenance,
        "selected_field_source": selected_source,
        "excluded_source_sample_count": excluded_source_count,
        "unit": "W",
        "record_count": record_count,
        "sample_count": sample_count,
        "coverage_percent": round(100 * sample_count / record_count, 1) if record_count else 0.0,
        "invalid_sample_count": invalid_count,
        "duplicate_timestamp_count": duplicate_count,
        "gap_count": gaps,
        "median_interval_seconds": median(intervals) if intervals else None,
        "method": "Promedio temporal ponderado entre timestamps contiguos; no cruza huecos >2× la mediana inferior de intervalos.",
        "points": points,
    }
