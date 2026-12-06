"""Transparent local estimates for recovery signals and heart-rate training load.

These calculations are deliberately separate from Garmin's proprietary metrics.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo


READINESS_BASELINE_DAYS = 28
MIN_BASELINE_SAMPLES = 14
MAX_SAMPLE_GAP_SECONDS = 10
MIN_SERIES_COVERAGE = 0.5
HR_ZONE_WEIGHTS = ((0.50, 0.60, 1), (0.60, 0.70, 2), (0.70, 0.80, 3),
                   (0.80, 0.90, 4), (0.90, 1.01, 5))


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _field(snapshot: dict | None, group: str, key: str) -> float | None:
    value = (((snapshot or {}).get(group) or {}).get(key) or {}).get("value")
    return _finite(value)


def _estimate_score(current: float, baseline: float, signal: str) -> float:
    if signal == "hrv":
        # A lower overnight HRV than the person's own baseline lowers the signal.
        return round(max(0.0, min(100.0, 100 + 200 * (current / baseline - 1))), 1)
    if signal == "resting_hr":
        # Each bpm above the personal median reduces this heuristic signal by 5 points.
        return round(max(0.0, min(100.0, 100 - 5 * (current - baseline))), 1)
    return round(max(0.0, min(100.0, current)), 1)


def estimate_recovery(target: date, snapshots: list[dict], sleep_scores: dict[date, float],
                      resting_heart_rates: dict[date, float] | None = None) -> dict:
    """Combine available nightly sleep, HRV and resting-HR signals against personal baselines."""
    baseline_start = target - timedelta(days=READINESS_BASELINE_DAYS)
    prior = [row for row in snapshots if baseline_start <= row["date"] < target]
    current_row = next((row for row in snapshots if row["date"] == target), None)
    resting_heart_rates = resting_heart_rates or {}
    current_values = {
        "hrv": _field((current_row or {}).get("metrics"), "hrv", "last_night_avg_hrv_ms"),
        "resting_hr": _field((current_row or {}).get("metrics"), "daily", "resting_heart_rate_bpm")
                      or resting_heart_rates.get(target),
        "sleep": sleep_scores.get(target),
    }
    prior_values = {
        "hrv": [_field(row.get("metrics"), "hrv", "last_night_avg_hrv_ms") for row in prior],
        "resting_hr": [
            _field(row.get("metrics"), "daily", "resting_heart_rate_bpm")
            or resting_heart_rates.get(row["date"])
            for row in prior
        ],
        "sleep": [sleep_scores.get(row["date"]) for row in prior],
    }
    baselines: dict[str, float] = {}
    components: dict[str, dict] = {}
    for name, label in (("hrv", "HRV nocturna"), ("resting_hr", "Pulso en reposo"), ("sleep", "Puntuación de sueño")):
        values = [value for value in prior_values[name] if value is not None]
        current = current_values[name]
        if current is None:
            continue
        if name != "sleep" and len(values) < MIN_BASELINE_SAMPLES:
            components[name] = {"label": label, "score": None, "current": current,
                                "baseline": None, "samples": len(values),
                                "reason": f"Se requieren {MIN_BASELINE_SAMPLES} de {READINESS_BASELINE_DAYS} días previos para la referencia personal."}
            continue
        reference = median(values) if values else None
        if name != "sleep" and (reference is None or reference <= 0):
            continue
        score = _estimate_score(current, reference if reference is not None else current, name)
        components[name] = {"label": label, "score": score, "current": current,
                            "baseline": round(reference, 1) if reference is not None else None,
                            "samples": len(values), "reason": None}
        if reference is not None:
            baselines[name] = reference

    available = [part["score"] for part in components.values() if part["score"] is not None]
    score = round(sum(available) / len(available), 1) if len(available) >= 2 else None
    return {
        "score": score,
        "unit": "heuristic_points_0_100",
        "status": "estimated" if score is not None else "insufficient_data",
        "as_of": target.isoformat(),
        "available_signals": len(available),
        "total_signals": 3,
        "components": components,
        "baseline_days": READINESS_BASELINE_DAYS,
        "method": "Promedio simple de señales disponibles: sueño Garmin 0–100, HRV nocturna respecto a mediana personal y pulso en reposo respecto a mediana personal. HRV y pulso necesitan al menos 14 muestras en los 28 días anteriores.",
        "source": "local_estimate",
    }


def _zone(hr: float, max_hr: float) -> tuple[int, int] | None:
    fraction = hr / max_hr
    for index, (lower, upper, weight) in enumerate(HR_ZONE_WEIGHTS, start=1):
        if lower <= fraction < upper:
            return index, weight
    return None


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed


def _average_hr(source: dict, detail: dict | None) -> float | None:
    return _finite((detail or {}).get("avg_hr_bpm")) or _finite(source.get("avg_hr_bpm"))


def _activity_zone_minutes(activity, max_hr: float, zone: ZoneInfo) -> tuple[dict[int, float], str] | None:
    duration = _finite(activity.duration_s)
    if duration is None or duration <= 0:
        return None
    series = activity.series_json or {}
    hr_block = ((series.get("metrics") or {}).get("heart_rate") or {})
    samples = hr_block.get("samples") if isinstance(hr_block, dict) else None
    zone_seconds = {index: 0.0 for index in range(1, 6)}
    observed_seconds = 0.0
    if isinstance(samples, list):
        valid = []
        for sample in samples:
            if not isinstance(sample, dict):
                continue
            timestamp = _timestamp(sample.get("timestamp"))
            value = _finite(sample.get("value"))
            if timestamp is None or value is None or not 30 <= value <= 240:
                continue
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=ZoneInfo("UTC"))
            valid.append((timestamp, value))
        valid.sort(key=lambda item: item[0])
        for (start, hr), (end, _) in zip(valid, valid[1:]):
            seconds = (end - start).total_seconds()
            if seconds <= 0 or seconds > MAX_SAMPLE_GAP_SECONDS:
                continue
            observed_seconds += seconds
            local_day = start.astimezone(zone).date()
            if local_day != activity.local_date:
                continue
            classified = _zone(hr, max_hr)
            if classified:
                zone_seconds[classified[0]] += seconds
        coverage = min(1.0, observed_seconds / duration)
        if coverage >= MIN_SERIES_COVERAGE:
            return {key: value / 60 for key, value in zone_seconds.items()}, "heart_rate_series"

    avg_hr = _average_hr(activity.source_json or {}, activity.detail_json)
    classified = _zone(avg_hr, max_hr) if avg_hr is not None else None
    if classified is None:
        return None
    # Coarse fallback: all session time is assigned to its average-HR zone.
    zone_seconds[classified[0]] = duration
    return {key: value / 60 for key, value in zone_seconds.items()}, "activity_average_heart_rate"


def estimate_training_load(target: date, activities: list, max_hr: int | None, zone: ZoneInfo) -> dict:
    """Estimate weighted HR-zone minutes; do not label it Garmin load or predict injury."""
    if not isinstance(max_hr, int) or isinstance(max_hr, bool) or not 30 <= max_hr <= 260:
        return {"status": "needs_max_heart_rate", "as_of": target.isoformat(), "source": "local_estimate",
                "reason": "Declara tu frecuencia cardíaca máxima en Perfil para estimar las zonas."}
    start = target - timedelta(days=6)
    zone_totals = {index: 0.0 for index in range(1, 6)}
    eligible = used = series_used = 0
    for activity in activities:
        if activity.local_date is None or not start <= activity.local_date <= target:
            continue
        eligible += 1
        result = _activity_zone_minutes(activity, float(max_hr), zone)
        if result is None:
            continue
        zones, basis = result
        used += 1
        series_used += basis == "heart_rate_series"
        for index, minutes in zones.items():
            zone_totals[index] += minutes
    weighted_points = sum(minutes * HR_ZONE_WEIGHTS[index - 1][2]
                          for index, minutes in zone_totals.items())
    has_data = used > 0
    return {
        "status": "estimated" if has_data else "insufficient_data",
        "as_of": target.isoformat(),
        "window_days": 7,
        "weighted_points": round(weighted_points, 1) if has_data else None,
        "zone_minutes": {f"zone_{index}": round(minutes, 1) for index, minutes in zone_totals.items()},
        "zones": [{"zone": index, "range_percent_max_hr": f"{int(lower * 100)}–{min(100, int(upper * 100))}%",
                   "weight": weight, "minutes": round(zone_totals[index], 1)}
                  for index, (lower, upper, weight) in enumerate(HR_ZONE_WEIGHTS, start=1)],
        "eligible_activities": eligible,
        "activities_with_estimate": used,
        "activities_using_hr_series": series_used,
        "activities_using_average_hr": used - series_used,
        "method": "Minutos en zonas de 50–60/60–70/70–80/80–90/90–100% de FC máxima, ponderados 1–5 (Edwards TRIMP). Usa series FIT locales cuando hay ≥50% de cobertura temporal; si no, asigna la duración completa a la zona del pulso medio, una aproximación menos precisa.",
        "source": "local_estimate",
        "reason": None if has_data else "Faltan actividades con duración y pulso medio o serie de pulso en este período.",
    }


def build_training_estimates(target: date, snapshot_rows: list, wellness_rows: list, activities: list,
                             profile: dict | None, zone: ZoneInfo) -> dict:
    snapshots = [{"date": row.local_date, "metrics": row.payload_json} for row in snapshot_rows]
    sleep_scores = {row.local_date: row.value for row in wellness_rows if row.metric_type == "sleep_score"}
    resting_hr = {row.local_date: row.value for row in wellness_rows
                  if row.metric_type == "resting_heart_rate_bpm"}
    max_hr = (profile or {}).get("max_heart_rate_bpm")
    return {
        "recovery": estimate_recovery(target, snapshots, sleep_scores, resting_hr),
        "load": estimate_training_load(target, activities, max_hr, zone),
    }
