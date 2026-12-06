"""Bounded, resumable synchronization and presentation of Garmin health/training metrics."""

import asyncio
import math
import random
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .garmin.gateway import GarminGateway, GarminUnavailable
from .persistence.models import GarminMetricSnapshot, GarminMetricsSyncJob
from .sync import ACTIVE_STATES, MAX_READ_ATTEMPTS, needs_auth, utc_now

MAX_METRIC_RANGE_DAYS = 30  # HRV range contract is capped at 30 days upstream.

DAILY_FIELDS: dict[str, str] = {
    "total_steps": "steps", "daily_step_goal": "steps", "distance_meters": "m",
    "floors_ascended": "floors", "floors_descended": "floors",
    "total_calories": "kcal", "active_calories": "kcal", "bmr_calories": "kcal",
    "highly_active_seconds": "s", "active_seconds": "s", "sedentary_seconds": "s",
    "moderate_intensity_minutes": "min",
    "vigorous_intensity_minutes": "min", "intensity_minutes_goal": "min",
    "min_heart_rate_bpm": "bpm", "max_heart_rate_bpm": "bpm",
    "resting_heart_rate_bpm": "bpm", "last_7_days_avg_resting_hr": "bpm",
    "avg_stress_level": "Garmin stress level", "max_stress_level": "Garmin stress level",
    "body_battery_charged": "points", "body_battery_drained": "points",
    "body_battery_highest": "points", "body_battery_lowest": "points",
    "body_battery_current": "points", "avg_spo2_percent": "%",
    "lowest_spo2_percent": "%", "avg_waking_respiration": "breaths/min",
    "highest_respiration": "breaths/min", "lowest_respiration": "breaths/min",
}
TRAINING_FIELDS: dict[str, str] = {
    "vo2_max": "ml/kg/min", "cycling_vo2_max": "ml/kg/min",
    "acute_load": "Garmin load", "chronic_load": "Garmin load",
    "load_ratio": "ratio", "acwr_percent": "%",
    "optimal_chronic_load_min": "Garmin load", "optimal_chronic_load_max": "Garmin load",
    "monthly_load_aerobic_low": "Garmin load", "monthly_load_aerobic_high": "Garmin load",
    "monthly_load_anaerobic": "Garmin load",
}
READINESS_FIELDS: dict[str, str] = {
    "score": "score", "sleep_score": "score", "recovery_time_hours": "h",
    "acute_load": "Garmin load", "hrv_weekly_avg": "ms",
    "training_load_factor_percent": "%", "hrv_factor_percent": "%",
    "stress_history_factor_percent": "%", "sleep_history_factor_percent": "%",
}


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value


def _metric_fields(payload: dict | None, units: dict[str, str], source: str) -> dict:
    result = {}
    if not isinstance(payload, dict):
        return result
    for key, unit in units.items():
        value = _number(payload.get(key))
        if value is not None:
            result[key] = {"value": value, "unit": unit, "source": source}
    return result


def _latest_readiness(items: list[dict] | None) -> dict | None:
    if not items:
        return None
    valid = [item for item in items if isinstance(item, dict)]
    return max(valid, key=lambda item: str(item.get("timestamp") or ""), default=None)


def _safe_training_status(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        return {}
    result = _metric_fields(payload, TRAINING_FIELDS, "garmin_training_status")
    for key in ("training_status", "training_status_feedback", "training_balance_feedback", "fitness_trend"):
        value = payload.get(key)
        if isinstance(value, str) and len(value) <= 120:
            result[key] = {"value": value, "unit": "label", "source": "garmin_training_status"}
    return result


def _safe_load_balance(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        return {}
    result = {}
    for band in ("aerobic_low", "aerobic_high", "anaerobic"):
        raw = payload.get(band)
        if not isinstance(raw, dict):
            continue
        fields = {}
        for key in ("load", "target_min", "target_max"):
            value = _number(raw.get(key))
            if value is not None:
                fields[key] = value
        status = raw.get("status")
        if isinstance(status, str):
            fields["status"] = status
        if fields:
            result[band] = {"value": fields, "unit": "Garmin load", "source": "garmin_training_load_balance"}
    feedback = payload.get("feedback")
    if isinstance(feedback, str) and len(feedback) <= 120:
        result["feedback"] = {"value": feedback, "unit": "label", "source": "garmin_training_load_balance"}
    return result


def _dated_trend(payload: dict | None) -> dict[str, dict]:
    if not isinstance(payload, dict) or not isinstance(payload.get("trend"), list):
        return {}
    return {entry["date"]: entry for entry in payload["trend"]
            if isinstance(entry, dict) and isinstance(entry.get("date"), str)}


def _trend_metrics(entry: dict | None, units: dict[str, str], source: str) -> dict:
    return _metric_fields(entry, units, source)


def metric_snapshot_payload(day: date, *, source: str, daily: dict | None,
                            readiness: list[dict] | None, training: dict | None,
                            load_balance: dict | None, hrv: dict | None,
                            load: dict | None, vo2: dict | None) -> dict:
    """Keep only compact allowlisted fields; discard device IDs and raw time series."""
    readiness_row = _latest_readiness(readiness)
    hrv_row = (hrv or {}).get(day.isoformat())
    load_row = (load or {}).get(day.isoformat())
    vo2_trend = (vo2 or {}).get("trend", {})
    vo2_rows = [row for row in vo2_trend.values() if row.get("date") == day.isoformat()]
    vo2_fields = {}
    for row in vo2_rows:
        sport = row.get("sport")
        key = "cycling_vo2_max" if sport == "cycling" else "vo2_max"
        val = _number(row.get("vo2_max"))
        if val is not None:
            vo2_fields[key] = {"value": val, "unit": "ml/kg/min", "source": "garmin_vo2max_trend",
                               "carried_forward": bool(row.get("carried_forward", False))}
    readiness_fields = _metric_fields(readiness_row, READINESS_FIELDS, "garmin_training_readiness")
    for key in ("level", "feedback", "date"):
        val = readiness_row.get(key) if readiness_row else None
        if isinstance(val, str) and len(val) <= 120:
            readiness_fields[key] = {"value": val, "unit": "label", "source": "garmin_training_readiness"}
    training_fields = _safe_training_status(training)
    # Trend sources are authoritative for historical values and preserve provider labels.
    training_fields.update(_trend_metrics(load_row, {
        "atl": "Garmin load", "ctl": "Garmin load", "tsb": "Garmin load",
        "acwr": "ratio", "acwr_percent": "%",
    }, "garmin_training_load_trend"))
    training_fields.update(vo2_fields)
    result = {
        "daily": _metric_fields(daily, DAILY_FIELDS, "garmin_daily_stats"),
        "readiness": readiness_fields,
        "training": training_fields,
        "load_balance": _safe_load_balance(load_balance),
        "hrv": _trend_metrics(hrv_row, {
            "last_night_avg_hrv_ms": "ms", "weekly_avg_hrv_ms": "ms",
            "last_night_5min_high_hrv_ms": "ms",
        }, "garmin_hrv_trend") | ({"status": {"value": hrv_row["status"], "unit": "label", "source": "garmin_hrv_trend"}}
           if hrv_row and isinstance(hrv_row.get("status"), str) else {}),
        "source": "synthetic_fixture" if source == "synthetic" else "garmin",
    }
    if source == "synthetic":
        for group in ("daily", "readiness", "training", "load_balance", "hrv"):
            for field in result[group].values():
                if isinstance(field, dict):
                    field["source"] = "synthetic_fixture"
    return result


def metric_coverage(days: list[dict]) -> dict[str, dict]:
    eligible = len(days)
    groups = {}
    for group in ("daily", "readiness", "training", "load_balance", "hrv"):
        keys = {key for day in days for key in ((day.get("metrics") or {}).get(group) or {})}
        groups[group] = {}
        for key in sorted(keys):
            count = sum(key in ((day.get("metrics") or {}).get(group) or {}) for day in days)
            groups[group][key] = {"sample_count": count, "eligible_days": eligible,
                                  "coverage_percent": round(100 * count / eligible, 1) if eligible else 0.0}
    return groups


class GarminMetricsSyncService:
    def __init__(self, sessions: sessionmaker[Session], gateway: GarminGateway,
                 account_id: str = "primary", source: str = "garmin"):
        self.sessions = sessions
        self.gateway = gateway
        self.account_id = account_id
        self.source = source

    def create_or_resume(self, start_date: date, end_date: date) -> str:
        days = (end_date - start_date).days + 1
        if days < 1 or days > MAX_METRIC_RANGE_DAYS:
            raise ValueError(f"El rango de métricas Garmin debe tener entre 1 y {MAX_METRIC_RANGE_DAYS} días")
        with self.sessions.begin() as db:
            active = db.scalar(select(GarminMetricsSyncJob).where(
                GarminMetricsSyncJob.account_id == self.account_id,
                GarminMetricsSyncJob.status.in_(ACTIVE_STATES),
            ).order_by(GarminMetricsSyncJob.created_at.desc()))
            if active is not None:
                return active.id
            partial = db.scalar(select(GarminMetricsSyncJob).where(
                GarminMetricsSyncJob.account_id == self.account_id,
                GarminMetricsSyncJob.status.in_(("partial", "needs_auth")),
                GarminMetricsSyncJob.start_date == start_date,
                GarminMetricsSyncJob.end_date == end_date,
            ).order_by(GarminMetricsSyncJob.created_at.desc()))
            if partial is not None:
                partial.status = "queued"
                partial.last_error = None
                partial.updated_at = utc_now()
                return partial.id
            now = utc_now()
            job = GarminMetricsSyncJob(
                id=str(uuid4()), account_id=self.account_id, status="queued",
                start_date=start_date, end_date=end_date, next_date=start_date,
                processed_days=0, last_error=None, created_at=now, updated_at=now,
            )
            db.add(job)
            return job.id

    def recover_interrupted(self) -> list[str]:
        with self.sessions.begin() as db:
            jobs = db.scalars(select(GarminMetricsSyncJob).where(
                GarminMetricsSyncJob.account_id == self.account_id,
                GarminMetricsSyncJob.status.in_(ACTIVE_STATES),
            )).all()
            for job in jobs:
                job.status = "queued"
                job.updated_at = utc_now()
            return [job.id for job in jobs]

    async def _retry(self, awaitable):
        for attempt in range(MAX_READ_ATTEMPTS):
            try:
                return await awaitable()
            except GarminUnavailable as exc:
                if needs_auth(exc) or attempt == MAX_READ_ATTEMPTS - 1:
                    raise
                await asyncio.sleep(0.1 * (2 ** attempt) + random.uniform(0, 0.05))

    async def run_job(self, job_id: str) -> None:
        # Range endpoints are called with bounded windows and are safe to repeat after interruption.
        with self.sessions() as db:
            job = db.get(GarminMetricsSyncJob, job_id)
            if job is None or job.account_id != self.account_id:
                return
            start_date, end_date = job.start_date, job.end_date
        try:
            hrv_payload = await self._retry(lambda: self.gateway.get_hrv_trend(start_date, end_date))
            load_payload = await self._retry(lambda: self.gateway.get_training_load_trend(start_date, end_date))
            vo2_payload = await self._retry(lambda: self.gateway.get_vo2max_trend(start_date, end_date))
        except GarminUnavailable as exc:
            with self.sessions.begin() as db:
                job = db.get(GarminMetricsSyncJob, job_id)
                if job:
                    job.status = "needs_auth" if needs_auth(exc) else "partial"
                    job.last_error = str(exc)[:255]
                    job.updated_at = utc_now()
            return
        hrv_by_date = _dated_trend(hrv_payload)
        load_by_date = _dated_trend(load_payload)
        vo2_by_date = {"trend": _dated_trend(vo2_payload)}
        while True:
            with self.sessions.begin() as db:
                job = db.get(GarminMetricsSyncJob, job_id)
                if job is None or job.account_id != self.account_id or job.status not in ACTIVE_STATES:
                    return
                if job.next_date > job.end_date:
                    job.status = "succeeded"
                    job.updated_at = utc_now()
                    return
                day = job.next_date
                job.status = "running"
                job.updated_at = utc_now()
            try:
                # Keep provider load bounded: the upstream request lock also serializes these.
                daily = await self._retry(lambda: self.gateway.get_daily_metrics(day))
                readiness = await self._retry(lambda: self.gateway.get_training_readiness(day))
                training = await self._retry(lambda: self.gateway.get_training_status(day))
                balance = await self._retry(lambda: self.gateway.get_training_load_balance(day))
            except GarminUnavailable as exc:
                with self.sessions.begin() as db:
                    job = db.get(GarminMetricsSyncJob, job_id)
                    if job:
                        job.status = "needs_auth" if needs_auth(exc) else "partial"
                        job.last_error = str(exc)[:255]
                        job.updated_at = utc_now()
                return
            payload = metric_snapshot_payload(
                day, source=self.source, daily=daily, readiness=readiness, training=training,
                load_balance=balance, hrv=hrv_by_date, load=load_by_date, vo2=vo2_by_date,
            )
            with self.sessions.begin() as db:
                job = db.get(GarminMetricsSyncJob, job_id)
                if job is None or job.account_id != self.account_id or job.status not in ACTIVE_STATES or job.next_date != day:
                    return
                row = db.scalar(select(GarminMetricSnapshot).where(
                    GarminMetricSnapshot.account_id == self.account_id,
                    GarminMetricSnapshot.local_date == day,
                ))
                if row is None:
                    db.add(GarminMetricSnapshot(
                        account_id=self.account_id, local_date=day, payload_json=payload,
                        source=payload["source"], updated_at=utc_now(),
                    ))
                else:
                    row.payload_json = payload
                    row.source = payload["source"]
                    row.updated_at = utc_now()
                job.processed_days += 1
                job.next_date = day + timedelta(days=1)
                job.status = "succeeded" if job.next_date > job.end_date else "running"
                job.last_error = None
                job.updated_at = utc_now()
                if job.status == "succeeded":
                    return


def metrics_job_dict(job: GarminMetricsSyncJob) -> dict:
    return {"id": job.id, "status": job.status, "start_date": job.start_date.isoformat(),
            "end_date": job.end_date.isoformat(), "next_date": job.next_date.isoformat(),
            "processed_days": job.processed_days, "last_error": job.last_error,
            "updated_at": job.updated_at.isoformat()}
