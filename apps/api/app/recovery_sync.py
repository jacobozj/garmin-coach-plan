"""Durable daily sleep summary sync with one committed date per checkpoint."""

import asyncio
import math
import random
from datetime import date, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .garmin.gateway import GarminGateway, GarminUnavailable
from .persistence.models import DailyMetric, RecoverySyncJob
from .sync import ACTIVE_STATES, MAX_READ_ATTEMPTS, needs_auth, utc_now


SLEEP_METRICS = {
    "sleep_seconds": ("s", 0, None),
    "sleep_score": ("score", 0, 100),
    "resting_heart_rate_bpm": ("bpm", 0, None),
}
MAX_RANGE_DAYS = 31
MAX_SYNC_RANGE_DAYS = 90


def sleep_metrics(summary: dict | None) -> dict[str, tuple[float, str]]:
    if summary is None:
        return {}
    if not isinstance(summary, dict):
        raise GarminUnavailable("Resumen diario de sueño inválido")
    metrics = {}
    for key, (unit, minimum, maximum) in SLEEP_METRICS.items():
        value = summary.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        number = float(value)
        if not math.isfinite(number) or number < minimum or (maximum is not None and number > maximum):
            continue
        metrics[key] = (number, unit)
    return metrics


class RecoverySyncService:
    def __init__(self, sessions: sessionmaker[Session], gateway: GarminGateway, account_id: str = "primary"):
        self.sessions = sessions
        self.gateway = gateway
        self.account_id = account_id

    def create_or_resume(self, start_date: date, end_date: date) -> str:
        if start_date > end_date or (end_date - start_date).days >= MAX_SYNC_RANGE_DAYS:
            raise ValueError("La sincronización de recuperación debe cubrir entre 1 y 90 días")
        with self.sessions.begin() as db:
            active = db.scalar(select(RecoverySyncJob).where(
                RecoverySyncJob.account_id == self.account_id,
                RecoverySyncJob.status.in_(ACTIVE_STATES),
            ).order_by(RecoverySyncJob.created_at.desc()))
            if active is not None:
                return active.id
            partial = db.scalar(select(RecoverySyncJob).where(
                RecoverySyncJob.account_id == self.account_id,
                RecoverySyncJob.status.in_(("partial", "needs_auth")),
                RecoverySyncJob.start_date == start_date,
                RecoverySyncJob.end_date == end_date,
            ).order_by(RecoverySyncJob.created_at.desc()))
            if partial is not None:
                partial.status = "queued"
                partial.last_error = None
                partial.updated_at = utc_now()
                return partial.id
            now = utc_now()
            job = RecoverySyncJob(
                id=str(uuid4()), account_id=self.account_id, status="queued",
                start_date=start_date, end_date=end_date, next_date=start_date,
                processed_days=0, last_error=None, created_at=now, updated_at=now,
            )
            db.add(job)
            return job.id

    def create_older_window(self, earliest_date: date) -> str | None:
        """Queue the next unvisited historical window above a caller-chosen floor."""
        with self.sessions.begin() as db:
            completed = db.scalars(select(RecoverySyncJob).where(
                RecoverySyncJob.account_id == self.account_id,
                RecoverySyncJob.status == "succeeded",
            ).order_by(RecoverySyncJob.end_date.desc(), RecoverySyncJob.start_date.asc())).all()
            if not completed:
                raise ValueError("Completa primero la sincronización inicial de recuperación")

            coverage_start = completed[0].start_date
            older_segment = None
            for job in completed[1:]:
                if coverage_start <= earliest_date:
                    return None
                if job.end_date >= coverage_start - timedelta(days=1):
                    coverage_start = min(coverage_start, job.start_date)
                else:
                    older_segment = job
                    break
            if coverage_start <= earliest_date:
                return None

            end_date = coverage_start - timedelta(days=1)
            start_date = max(earliest_date, end_date - timedelta(days=MAX_SYNC_RANGE_DAYS - 1))
            if older_segment is not None:
                start_date = max(start_date, older_segment.end_date + timedelta(days=1))

            unfinished = db.scalar(select(RecoverySyncJob).where(
                RecoverySyncJob.account_id == self.account_id,
                RecoverySyncJob.status.in_((*ACTIVE_STATES, "partial", "needs_auth")),
            ).order_by(RecoverySyncJob.created_at.desc()))
            if unfinished is not None:
                if unfinished.start_date != start_date or unfinished.end_date != end_date:
                    raise ValueError("Termina la sincronización de recuperación pendiente antes de otro tramo")
                if unfinished.status in ("partial", "needs_auth"):
                    unfinished.status = "queued"
                    unfinished.last_error = None
                    unfinished.updated_at = utc_now()
                return unfinished.id

            now = utc_now()
            job = RecoverySyncJob(
                id=str(uuid4()), account_id=self.account_id, status="queued",
                start_date=start_date, end_date=end_date, next_date=start_date,
                processed_days=0, last_error=None, created_at=now, updated_at=now,
            )
            db.add(job)
            return job.id

    def recover_interrupted(self) -> list[str]:
        with self.sessions.begin() as db:
            jobs = db.scalars(select(RecoverySyncJob).where(
                RecoverySyncJob.account_id == self.account_id,
                RecoverySyncJob.status.in_(ACTIVE_STATES),
            )).all()
            for job in jobs:
                job.status = "queued"
                job.updated_at = utc_now()
            return [job.id for job in jobs]

    async def run_job(self, job_id: str) -> None:
        while True:
            with self.sessions.begin() as db:
                job = db.get(RecoverySyncJob, job_id)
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
                for attempt in range(MAX_READ_ATTEMPTS):
                    try:
                        summary = await self.gateway.get_sleep_summary(day)
                        metrics = sleep_metrics(summary)
                        break
                    except GarminUnavailable as exc:
                        if needs_auth(exc) or attempt == MAX_READ_ATTEMPTS - 1:
                            raise
                        await asyncio.sleep(0.1 * (2 ** attempt) + random.uniform(0, 0.05))
            except GarminUnavailable as exc:
                with self.sessions.begin() as db:
                    job = db.get(RecoverySyncJob, job_id)
                    job.status = "needs_auth" if needs_auth(exc) else "partial"
                    job.last_error = str(exc)[:255]
                    job.updated_at = utc_now()
                return
            with self.sessions.begin() as db:
                job = db.get(RecoverySyncJob, job_id)
                if job is None or job.account_id != self.account_id or job.status not in ACTIVE_STATES or job.next_date != day:
                    return
                now = utc_now()
                for metric_type, (value, unit) in metrics.items():
                    row = db.scalar(select(DailyMetric).where(
                        DailyMetric.account_id == self.account_id,
                        DailyMetric.local_date == day,
                        DailyMetric.metric_type == metric_type,
                    ))
                    if row is None:
                        db.add(DailyMetric(
                            account_id=self.account_id, local_date=day, metric_type=metric_type,
                            value=value, unit=unit, source="synthetic" if self.account_id == "demo" else "garmin",
                            updated_at=now,
                        ))
                    else:
                        row.value = value
                        row.unit = unit
                        row.updated_at = now
                job.processed_days += 1
                job.next_date = day + timedelta(days=1)
                job.status = "succeeded" if job.next_date > job.end_date else "running"
                job.last_error = None
                job.updated_at = now
                if job.status == "succeeded":
                    return


def recovery_job_dict(job: RecoverySyncJob) -> dict:
    return {
        "id": job.id, "status": job.status,
        "start_date": job.start_date.isoformat(), "end_date": job.end_date.isoformat(),
        "next_date": job.next_date.isoformat(), "processed_days": job.processed_days,
        "last_error": job.last_error, "updated_at": job.updated_at.isoformat(),
    }
