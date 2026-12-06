"""Local API for cached Garmin health and training metrics."""

from datetime import date, datetime, timedelta
from typing import Callable

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, load_only, sessionmaker

from .garmin_metrics_sync import GarminMetricsSyncService, MAX_METRIC_RANGE_DAYS, metric_coverage, metrics_job_dict
from .persistence.models import Activity, AthleteProfile, DailyMetric, GarminMetricSnapshot, GarminMetricsSyncJob
from .training_estimates import build_training_estimates


def create_garmin_metrics_router(sessions: sessionmaker[Session], account_id: str,
                                zone, service: GarminMetricsSyncService,
                                launch_job: Callable[[str], None]):
    router = APIRouter(prefix="/api/garmin-metrics", tags=["garmin-metrics"])

    @router.post("/sync", status_code=202)
    async def start_sync(start_date: date, end_date: date) -> dict:
        if end_date > datetime.now(zone).date():
            raise HTTPException(status_code=422, detail="La fecha final no puede estar en el futuro")
        try:
            job_id = service.create_or_resume(start_date, end_date)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        launch_job(job_id)
        with sessions() as db:
            job = db.get(GarminMetricsSyncJob, job_id)
            return metrics_job_dict(job)

    @router.get("/sync/{job_id}")
    def sync_status(job_id: str) -> dict:
        with sessions() as db:
            job = db.get(GarminMetricsSyncJob, job_id)
            if job is None or job.account_id != account_id:
                raise HTTPException(status_code=404, detail="Sincronización de métricas no encontrada")
            return metrics_job_dict(job)

    @router.get("")
    def metrics(start_date: date, end_date: date) -> dict:
        days_requested = (end_date - start_date).days + 1
        if days_requested < 1 or days_requested > MAX_METRIC_RANGE_DAYS:
            raise HTTPException(status_code=422, detail=f"El rango debe cubrir entre 1 y {MAX_METRIC_RANGE_DAYS} días")
        with sessions() as db:
            rows = db.scalars(select(GarminMetricSnapshot).where(
                GarminMetricSnapshot.account_id == account_id,
                GarminMetricSnapshot.local_date >= start_date,
                GarminMetricSnapshot.local_date <= end_date,
            ).order_by(GarminMetricSnapshot.local_date)).all()
            by_date = {row.local_date: row for row in rows}
            days = []
            for offset in range(days_requested):
                day = start_date + timedelta(days=offset)
                row = by_date.get(day)
                days.append({"date": day.isoformat(), "metrics": row.payload_json if row else None,
                             "updated_at": row.updated_at.isoformat() if row else None})
            latest_job = db.scalar(select(GarminMetricsSyncJob).where(
                GarminMetricsSyncJob.account_id == account_id,
            ).order_by(GarminMetricsSyncJob.updated_at.desc()).limit(1))
            job = metrics_job_dict(latest_job) if latest_job else None
            baseline_start = end_date - timedelta(days=28)
            baseline_rows = db.scalars(select(GarminMetricSnapshot).where(
                GarminMetricSnapshot.account_id == account_id,
                GarminMetricSnapshot.local_date >= baseline_start,
                GarminMetricSnapshot.local_date <= end_date,
            )).all()
            wellness_rows = db.scalars(select(DailyMetric).where(
                DailyMetric.account_id == account_id,
                DailyMetric.metric_type.in_(("sleep_score", "resting_heart_rate_bpm")),
                DailyMetric.local_date >= baseline_start,
                DailyMetric.local_date <= end_date,
            )).all()
            activities = db.scalars(select(Activity).where(
                Activity.account_id == account_id,
                Activity.local_date >= end_date - timedelta(days=6),
                Activity.local_date <= end_date,
            ).options(load_only(
                Activity.id, Activity.local_date, Activity.duration_s,
                Activity.source_json, Activity.detail_json, Activity.series_json,
            ))).all()
            athlete = db.get(AthleteProfile, account_id)
            estimates = build_training_estimates(
                end_date, baseline_rows, wellness_rows, activities,
                athlete.profile_json if athlete else None, zone,
            )
            groups = ("daily", "readiness", "training", "load_balance", "hrv")
            populated = [day for day in days if day["metrics"] and any(
                day["metrics"].get(group) for group in groups
            )]
            return {
                "mode": "synthetic" if account_id == "demo" else "garmin",
                "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
                "timezone": zone.key, "days_with_data": len(populated), "eligible_days": days_requested,
                "coverage": metric_coverage(days), "days": days, "latest_sync": job,
                "estimates": estimates,
            }

    @router.get("/recent")
    def recent(days: int = Query(default=7, ge=1, le=MAX_METRIC_RANGE_DAYS)) -> dict:
        today = datetime.now(zone).date()
        return metrics(today - timedelta(days=days - 1), today)

    return router
