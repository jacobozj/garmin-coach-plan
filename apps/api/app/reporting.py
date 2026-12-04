"""Reproducible reports built exclusively from the local cache."""
from __future__ import annotations

import csv
import io
from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .persistence.models import Activity, DailyMetric, RecoverySyncJob, ReportSnapshot, SyncJob
from .training_metrics import training_metrics

SCHEMA_VERSION = 1
CALCULATION_VERSION = "f4.1"
RECOVERY_LABELS = {
    "sleep_seconds": ("sleep_duration", "s", "mean_daily_value"),
    "sleep_score": ("sleep_score", "score", "mean_daily_value"),
    "resting_heart_rate_bpm": ("resting_heart_rate", "bpm", "mean_daily_value"),
}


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


def build_report(db: Session, account_id: str, period_type: str, start: date, end: date,
                 zone: ZoneInfo, activity_source: str = "garmin",
                 comparison_provider: Callable[..., dict[str, Any] | None] | None = None) -> dict[str, Any]:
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
    comparison = comparison_provider(db=db, account_id=account_id, start_date=start,
                                     end_date=end) if comparison_provider else None
    activity_dates = [row for row in db.scalars(select(Activity.local_date).where(
        Activity.account_id == account_id, Activity.local_date >= start,
        Activity.local_date <= end, Activity.local_date.is_not(None))).all() if row is not None]
    recovery_dates = [row for row in db.scalars(select(DailyMetric.local_date).where(
        DailyMetric.account_id == account_id, DailyMetric.local_date >= start,
        DailyMetric.local_date <= end)).all() if row is not None]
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
                                  "recovery_latest_local_date": max(recovery_dates).isoformat() if recovery_dates else None}},
        "sections": {
            "activities": metrics,
            "recovery": {"metrics": recovery, "eligible_days": days},
            "comparison": comparison if comparison is not None else {
                "available": False, "reason": "El análisis comparativo de #47 aún no está integrado."},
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
