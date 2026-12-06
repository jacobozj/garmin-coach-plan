"""Reproducible reports built exclusively from the local cache."""
from __future__ import annotations

import csv
import io
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from statistics import median
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .activity_analytics import compare_activities, power_duration_curve
from .persistence.models import (Activity, DailyMetric, GarminMetricSnapshot, GarminMetricsSyncJob,
                                 RecoverySyncJob, ReportSnapshot, SyncJob)
from .training_metrics import DISCIPLINE_SPORTS, training_metrics

SCHEMA_VERSION = 1
CALCULATION_VERSION = "f4.3"
RECOVERY_LABELS = {
    "sleep_seconds": ("sleep_duration", "s", "mean_daily_value"),
    "sleep_score": ("sleep_score", "score", "mean_daily_value"),
    "resting_heart_rate_bpm": ("resting_heart_rate", "bpm", "mean_daily_value"),
}
POWER_SPORTS = {"road_biking", "mountain_biking"}
POWER_CURVE_BASIS = "maximum_of_per_activity_time_weighted_max_average; no cross-activity averaging"
GARMIN_ADDITIVE_FIELDS = {
    "total_steps", "distance_meters", "total_calories", "active_calories", "bmr_calories",
    "highly_active_seconds", "active_seconds", "sedentary_seconds",
    "moderate_intensity_minutes", "vigorous_intensity_minutes", "floors_ascended", "floors_descended",
}
GARMIN_LATEST_FIELDS = {
    "body_battery_current", "last_7_days_avg_resting_hr", "vo2_max", "cycling_vo2_max",
    "training_status", "training_status_feedback", "training_balance_feedback", "fitness_trend",
    "level", "feedback", "date", "score", "recovery_time_hours", "acute_load", "chronic_load",
    "load_ratio", "acwr", "acwr_percent", "atl", "ctl", "tsb", "optimal_chronic_load_min",
    "optimal_chronic_load_max", "monthly_load_aerobic_low", "monthly_load_aerobic_high",
    "monthly_load_anaerobic", "load", "target_min", "target_max", "status",
    "daily_step_goal", "intensity_minutes_goal",
}


def _overlapping_batches(rows: list[Activity]) -> list[list[Activity]]:
    """Cover every row in batches accepted by #47, with a one-row overlap."""
    if len(rows) < 2:
        return []
    batches = []
    start = 0
    while start < len(rows) - 1:
        end = min(start + 4, len(rows))
        batches.append(rows[start:end])
        if end == len(rows):
            break
        start += 3
    return batches


def aggregate_activity_comparison(rows: list[Activity], activity_source: str) -> dict[str, Any]:
    """Aggregate #47 values while dropping identity fields before serialization."""
    output: dict[str, Any] = {}
    for discipline, accepted_sports in DISCIPLINE_SPORTS.items():
        selected = sorted((row for row in rows if row.sport in accepted_sports),
                          key=lambda row: (row.local_date or date.min, row.external_id))
        eligible = len(selected)
        if eligible < 2:
            output[discipline] = {
                "available": False, "reason": "Se requieren al menos dos actividades compatibles.",
                "eligible_activity_count": eligible, "metrics": [],
            }
            continue

        per_metric: dict[str, dict[str, Any]] = {}
        for batch in _overlapping_batches(selected):
            comparison = compare_activities(batch, "synthetic_fixture" if activity_source == "synthetic" else "garmin_activity_cache")
            for metric in comparison["metrics"]:
                aggregate = per_metric.setdefault(metric["key"], {
                    "label": metric["label"], "unit": metric["unit"], "values_by_activity": {},
                })
                for observation in metric["values"]:
                    # IDs exist only transiently to deduplicate overlap. They never enter output.
                    aggregate["values_by_activity"][observation["activity_id"]] = (
                        observation["value"], observation["source"]
                    )

        metrics = []
        for key, aggregate in per_metric.items():
            observations = list(aggregate["values_by_activity"].values())
            observed = [(value, source) for value, source in observations if value is not None]
            values = [value for value, _source in observed]
            sources = sorted({source for _value, source in observed if source})
            metrics.append({
                "key": key, "label": aggregate["label"], "value": median(values) if values else None,
                "unit": aggregate["unit"], "numerator": len(values), "denominator": eligible,
                "coverage_percent": round(100 * len(values) / eligible, 1),
                "source": "+".join(sources) if sources else "not_collected",
                "basis": "median_of_per_activity_recorded_values",
            })
        output[discipline] = {
            "available": True, "sport": discipline, "eligible_activity_count": eligible,
            "aggregation": "Per-activity median; overlaps deduplicated by activity before output.",
            "metrics": metrics,
        }
    return {"available": any(item["available"] for item in output.values()), "disciplines": output}


def aggregate_power_curves(rows: list[Activity], activity_source: str) -> dict[str, Any]:
    """Aggregate cached individual curves as the best result, never as a mean."""
    provenance = "synthetic_fixture" if activity_source == "synthetic" else "garmin_fit_original"
    disciplines: dict[str, Any] = {}
    for discipline in sorted(POWER_SPORTS):
        selected = sorted((row for row in rows if row.sport in DISCIPLINE_SPORTS[discipline]),
                          key=lambda row: (row.local_date or date.min, row.external_id))
        curves = [power_duration_curve(row.power_json, provenance) for row in selected]
        durations = (curves[0]["points"] if curves else
                     power_duration_curve(None, provenance)["points"])
        points = []
        for template in durations:
            duration = template["duration_seconds"]
            contributing_curves = [curve for curve in curves if next(
                point for point in curve["points"] if point["duration_seconds"] == duration
            )["max_average_watts"] is not None]
            candidates = [next(point["max_average_watts"] for point in curve["points"]
                               if point["duration_seconds"] == duration)
                          for curve in contributing_curves]
            field_sources = sorted({curve["selected_field_source"] for curve in contributing_curves
                                    if curve["selected_field_source"]})
            contributor_count = len(candidates)
            points.append({
                "duration_seconds": duration,
                "max_average_watts": max(candidates) if candidates else None,
                "contributing_activity_count": contributor_count,
                "eligible_activity_count": len(selected),
                "coverage_percent": round(100 * contributor_count / len(selected), 1) if selected else 0.0,
                "unit": "W", "source": provenance if candidates else "not_collected",
                "selected_field_sources": field_sources,
                "basis": POWER_CURVE_BASIS,
            })
        methods = sorted({curve["method"] for curve in curves})
        disciplines[discipline] = {
            "available": any(point["max_average_watts"] is not None for point in points),
            "eligible_activity_count": len(selected), "unit": "W",
            "source": provenance if any(point["max_average_watts"] is not None for point in points) else "not_collected",
            "method": methods[0] if methods else "Ventanas temporales ponderadas; no se cruzan huecos detectados.",
            "aggregation": "Máximo entre los mejores promedios temporales de cada actividad; nunca se promedian curvas.",
            "points": points,
        }
    return {"available": any(item["available"] for item in disciplines.values()), "disciplines": disciplines}


def resolve_period(period_type: str, reference_date: date | None = None,
                   start_date: date | None = None, end_date: date | None = None) -> tuple[date, date]:
    if period_type == "week":
        if reference_date is None:
            raise ValueError("reference_date es obligatorio para semana")
        start = reference_date - timedelta(days=reference_date.weekday())
        return start, start + timedelta(days=6)
    if period_type == "month":
        if reference_date is None:
            raise ValueError("reference_date es obligatorio para mes")
        return date(reference_date.year, reference_date.month, 1), date(
            reference_date.year, reference_date.month,
            monthrange(reference_date.year, reference_date.month)[1])
    if period_type == "custom" and start_date is not None and end_date is not None:
        if start_date > end_date or (end_date - start_date).days > 365:
            raise ValueError("El rango personalizado debe ser inclusivo y máximo de 366 días")
        return start_date, end_date
    raise ValueError("period_type debe ser week, month o custom con fechas válidas")


def _latest_watermark(db: Session, model: type, account_id: str) -> str | None:
    row = db.scalar(select(model).where(model.account_id == account_id, model.status == "succeeded")
                    .order_by(model.updated_at.desc()).limit(1))
    if row is None:
        return None
    value = row.updated_at
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def aggregate_garmin_metric_snapshots(rows: list[GarminMetricSnapshot], eligible_days: int) -> list[dict[str, Any]]:
    """Summarize cached Garmin daily snapshots without mixing their data domains."""
    observations: dict[str, list[tuple[date, Any, str, str]]] = {}
    for row in rows:
        payload = row.payload_json or {}
        for group in ("daily", "readiness", "training", "hrv"):
            fields = payload.get(group)
            if not isinstance(fields, dict):
                continue
            for name, field in fields.items():
                if isinstance(field, dict) and "value" in field:
                    observations.setdefault(f"{group}.{name}", []).append(
                        (row.local_date, field["value"], str(field.get("unit", "")),
                         str(field.get("source", row.source)))
                    )
        fields = payload.get("load_balance")
        if isinstance(fields, dict):
            for band, field in fields.items():
                value = field.get("value") if isinstance(field, dict) else None
                if not isinstance(value, dict):
                    continue
                for subname, subvalue in value.items():
                    observations.setdefault(f"load_balance.{band}.{subname}", []).append(
                        (row.local_date, subvalue, str(field.get("unit", "")),
                         str(field.get("source", row.source)))
                    )
    metrics = []
    for key, values in sorted(observations.items()):
        present = [(day, value, unit, source) for day, value, unit, source in values if value is not None]
        if not present:
            continue
        latest = max(present, key=lambda item: item[0])
        numeric = [value for _day, value, _unit, _source in present
                   if isinstance(value, (int, float)) and not isinstance(value, bool)]
        field_name = key.rsplit(".", 1)[-1]
        if field_name in GARMIN_ADDITIVE_FIELDS and len(numeric) == len(present):
            value = round(sum(numeric), 2)
            basis = "sum_of_recorded_local_daily_values"
        elif field_name in GARMIN_LATEST_FIELDS or len(numeric) != len(present):
            value = latest[1]
            basis = "latest_non_missing_garmin_snapshot"
        elif len(numeric) == len(present):
            value = round(sum(numeric) / len(numeric), 2)
            basis = "mean_of_recorded_local_daily_values"
        else:
            value = latest[1]
            basis = "latest_non_missing_garmin_snapshot"
        sources = sorted({source for _day, _value, _unit, source in present})
        metrics.append({
            "metric": key, "value": value, "unit": latest[2], "numerator": len(present),
            "denominator": eligible_days,
            "coverage": round(100 * len(present) / eligible_days, 1) if eligible_days else 0.0,
            "source": "+".join(sources), "basis": basis,
        })
    return metrics


def build_report(db: Session, account_id: str, period_type: str, start: date, end: date,
                 zone: ZoneInfo, activity_source: str = "garmin") -> dict[str, Any]:
    metrics = training_metrics(db, account_id, start, end, activity_source)
    days = (end - start).days + 1
    recovery: list[dict[str, Any]] = []
    rows = db.scalars(select(DailyMetric).where(
        DailyMetric.account_id == account_id,
        DailyMetric.local_date >= start, DailyMetric.local_date <= end,
    )).all()
    for raw_type, (metric_name, expected_unit, basis) in RECOVERY_LABELS.items():
        selected = [row for row in rows if row.metric_type == raw_type and row.unit == expected_unit]
        sources = sorted({row.source for row in selected})
        recovery.append({
            "metric": metric_name,
            "value": round(sum(row.value for row in selected) / len(selected), 2) if selected else None,
            "unit": expected_unit,
            "numerator": len(selected), "denominator": days,
            "coverage": round(100 * len(selected) / days, 1) if days else 0,
            "source": "+".join(sources) if sources else "not_collected",
            "basis": basis,
        })
    garmin_metric_rows = db.scalars(select(GarminMetricSnapshot).where(
        GarminMetricSnapshot.account_id == account_id,
        GarminMetricSnapshot.local_date >= start, GarminMetricSnapshot.local_date <= end,
    ).order_by(GarminMetricSnapshot.local_date)).all()
    garmin_metrics = aggregate_garmin_metric_snapshots(garmin_metric_rows, days)
    activity_rows = db.scalars(select(Activity).where(
        Activity.account_id == account_id, Activity.local_date >= start,
        Activity.local_date <= end).order_by(Activity.local_date, Activity.external_id)).all()
    activity_dates = [row.local_date for row in activity_rows if row.local_date is not None]
    recovery_dates = [row for row in db.scalars(select(DailyMetric.local_date).where(
        DailyMetric.account_id == account_id, DailyMetric.local_date >= start,
        DailyMetric.local_date <= end)).all() if row is not None]
    garmin_metric_dates = [row.local_date for row in garmin_metric_rows]
    now = datetime.now(timezone.utc)
    return {
        "schema_version": SCHEMA_VERSION,
        "calculation_version": CALCULATION_VERSION,
        "generated_at": now.isoformat(),
        "period": {"type": period_type, "from": start.isoformat(), "to": end.isoformat(),
                   "timezone": zone.key, "inclusive": True},
        "source": {"mode": "cached_only", "activity": "synthetic_fixture" if activity_source == "synthetic" else "garmin_activity_summary",
                   "watermarks": {"activity_sync_completed_at": _latest_watermark(db, SyncJob, account_id),
                                  "activity_latest_local_date": max(activity_dates).isoformat() if activity_dates else None,
                                  "recovery_sync_completed_at": _latest_watermark(db, RecoverySyncJob, account_id),
                                  "recovery_latest_local_date": max(recovery_dates).isoformat() if recovery_dates else None,
                                  "garmin_metrics_sync_completed_at": _latest_watermark(db, GarminMetricsSyncJob, account_id),
                                  "garmin_metrics_latest_local_date": max(garmin_metric_dates).isoformat() if garmin_metric_dates else None}},
        "sections": {
            "activities": metrics,
            "recovery": {"metrics": recovery, "eligible_days": days},
            "garmin_metrics": {"metrics": garmin_metrics, "eligible_days": days,
                               "days_with_data": len({row.local_date for row in garmin_metric_rows})},
            "comparison": aggregate_activity_comparison(activity_rows, activity_source),
            "power_duration": aggregate_power_curves(activity_rows, activity_source),
        },
    }


def flatten_metrics(content: dict[str, Any]) -> list[dict[str, Any]]:
    period = content["period"]
    records: list[dict[str, Any]] = []
    for discipline, values in content["sections"]["activities"]["disciplines"].items():
        for metric_name, metric in values.items():
            if metric_name == "activity_count":
                value, unit, num, denom = metric, "activities", metric, metric
                coverage, source, basis = (100.0 if metric else 0.0), content["source"]["activity"], "count_of_cached_activities"
            elif isinstance(metric, dict) and "value" in metric:
                value, unit = metric["value"], metric["unit"]
                num, denom = metric.get("sample_count", 0), metric.get("eligible_count", 0)
                coverage, source, basis = metric.get("coverage_percent", 0), metric.get("source", "unknown"), metric.get("basis", "sum_of_recorded_values")
            elif isinstance(metric, dict) and "percent" in metric:
                value, unit = metric["percent"], metric["unit"]
                num, denom = metric["completed_sessions"], metric["eligible_sessions"]
                coverage, source, basis = (100.0 if denom else 0.0), metric["source"], "completed_over_eligible_planned_sessions"
            else:
                continue
            records.append({"period_type": period["type"], "period_start": period["from"], "period_end": period["to"],
                            "timezone": period["timezone"], "section": "activities", "sport": discipline,
                            "metric": metric_name, "value": value, "unit": unit, "numerator": num,
                            "denominator": denom, "coverage": coverage, "source": source, "basis": basis})
    for metric in content["sections"]["recovery"]["metrics"]:
        records.append({"period_type": period["type"], "period_start": period["from"], "period_end": period["to"],
                        "timezone": period["timezone"], "section": "recovery", "sport": "all",
                        **metric})
    for metric in content["sections"].get("garmin_metrics", {}).get("metrics", []):
        records.append({"period_type": period["type"], "period_start": period["from"], "period_end": period["to"],
                        "timezone": period["timezone"], "section": "garmin_metrics", "sport": "all",
                        **metric})
    for discipline, comparison in content["sections"]["comparison"]["disciplines"].items():
        for metric in comparison["metrics"]:
            records.append({"period_type": period["type"], "period_start": period["from"], "period_end": period["to"],
                "timezone": period["timezone"], "section": "comparison", "sport": discipline,
                "metric": metric["key"], "value": metric["value"], "unit": metric["unit"],
                "numerator": metric["numerator"], "denominator": metric["denominator"],
                "coverage": metric["coverage_percent"], "source": metric["source"], "basis": metric["basis"]})
    for discipline, curve in content["sections"]["power_duration"]["disciplines"].items():
        for point in curve["points"]:
            records.append({"period_type": period["type"], "period_start": period["from"], "period_end": period["to"],
                "timezone": period["timezone"], "section": "power_duration", "sport": discipline,
                "metric": f"best_average_{point['duration_seconds']}s", "value": point["max_average_watts"],
                "unit": point["unit"], "numerator": point["contributing_activity_count"],
                "denominator": point["eligible_activity_count"], "coverage": point["coverage_percent"],
                "source": (point["source"] + (":" + "+".join(point["selected_field_sources"])
                            if point["selected_field_sources"] else "")), "basis": point["basis"]})
    return records


def create_reports_router(sessions: sessionmaker[Session], account_id: str, zone: ZoneInfo,
                          activity_source: str):
    router = APIRouter(prefix="/api/reports", tags=["reports"])

    def payload(period_type: str, reference_date: date | None, start_date: date | None, end_date: date | None):
        try:
            start, end = resolve_period(period_type, reference_date, start_date, end_date)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        with sessions() as db:
            return build_report(db, account_id, period_type, start, end, zone, activity_source)

    @router.get("/preview")
    def preview(period_type: str = Query(), reference_date: date | None = None,
                start_date: date | None = None, end_date: date | None = None):
        return payload(period_type, reference_date, start_date, end_date)

    @router.post("/snapshots", status_code=201)
    def create_snapshot(period_type: str = Query(), reference_date: date | None = None,
                        start_date: date | None = None, end_date: date | None = None):
        content = payload(period_type, reference_date, start_date, end_date)
        period = content["period"]
        with sessions() as db:
            row = ReportSnapshot(id=str(uuid4()), account_id=account_id, period_type=period_type,
                start_date=date.fromisoformat(period["from"]), end_date=date.fromisoformat(period["to"]),
                timezone=zone.key, schema_version=SCHEMA_VERSION, calculation_version=CALCULATION_VERSION,
                generated_at=datetime.fromisoformat(content["generated_at"]),
                source_watermarks=content["source"]["watermarks"], content_json=content)
            db.add(row); db.commit()
            return {"id": row.id, "content": row.content_json}

    @router.get("/snapshots")
    def list_snapshots(limit: int = Query(default=50, ge=1, le=200)):
        with sessions() as db:
            rows = db.scalars(select(ReportSnapshot).where(ReportSnapshot.account_id == account_id)
                .order_by(ReportSnapshot.generated_at.desc()).limit(limit)).all()
            return {"snapshots": [{"id": r.id, "period_type": r.period_type,
                "start_date": r.start_date.isoformat(), "end_date": r.end_date.isoformat(),
                "timezone": r.timezone, "generated_at": r.generated_at.isoformat(),
                "calculation_version": r.calculation_version} for r in rows]}

    @router.get("/snapshots/{snapshot_id}")
    def get_snapshot(snapshot_id: str):
        with sessions() as db:
            row = db.get(ReportSnapshot, snapshot_id)
            if row is None or row.account_id != account_id:
                raise HTTPException(status_code=404, detail="Reporte no encontrado")
            return {"id": row.id, "content": row.content_json}

    @router.get("/snapshots/{snapshot_id}/export")
    def export_snapshot(snapshot_id: str, format: str = Query(default="json", pattern="^(json|csv)$")):
        with sessions() as db:
            row = db.get(ReportSnapshot, snapshot_id)
            if row is None or row.account_id != account_id:
                raise HTTPException(status_code=404, detail="Reporte no encontrado")
            if format == "json":
                import json
                return Response(json.dumps({"id": row.id, **row.content_json}, ensure_ascii=False),
                                media_type="application/json", headers={"Content-Disposition": f'attachment; filename="report-{row.id}.json"'})
            output = io.StringIO(newline="")
            columns = ["period_type", "period_start", "period_end", "timezone", "section", "sport", "metric", "value", "unit", "numerator", "denominator", "coverage", "source", "basis"]
            writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
            writer.writeheader(); writer.writerows(flatten_metrics(row.content_json))
            return Response(output.getvalue(), media_type="text/csv; charset=utf-8",
                            headers={"Content-Disposition": f'attachment; filename="report-{row.id}.csv"'})

    return router
