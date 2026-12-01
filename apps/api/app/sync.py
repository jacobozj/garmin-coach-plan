"""Durable, page-at-a-time activity sync for a single Garmin account."""

import asyncio
import random
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .garmin.gateway import GarminGateway, GarminUnavailable
from .persistence.models import Activity, SyncJob


ACTIVE_STATES = ("queued", "running")
MAX_READ_ATTEMPTS = 3
RECENT_OVERLAP_DAYS = 30


def needs_auth(error: GarminUnavailable) -> bool:
    message = str(error).lower()
    return "autenticación" in message or "autenticado" in message


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_activity(source: dict, zone: ZoneInfo) -> dict | None:
    external_id = source.get("id")
    if external_id is None:
        return None
    raw_start = source.get("start_time")
    start_utc = local_date = None
    if isinstance(raw_start, str):
        try:
            parsed = datetime.fromisoformat(raw_start)
            aware = parsed.replace(tzinfo=zone) if parsed.tzinfo is None else parsed
            start_utc = aware.astimezone(timezone.utc)
            local_date = aware.astimezone(zone).date()
        except ValueError:
            pass
    return {
        "external_id": str(external_id),
        "name": str(source.get("name") or "Actividad sin nombre")[:255],
        "sport": str(source["type"])[:100] if source.get("type") else None,
        "start_utc": start_utc,
        "local_date": local_date,
        "duration_s": source.get("duration_seconds"),
        "distance_m": source.get("distance_meters"),
        "source_json": source,
        "updated_at": utc_now(),
    }


class SyncService:
    def __init__(self, sessions: sessionmaker[Session], gateway: GarminGateway, timezone_name: str, account_id: str = "primary"):
        self.sessions = sessions
        self.gateway = gateway
        self.zone = ZoneInfo(timezone_name)
        self.account_id = account_id

    def create_or_resume(self, full_history: bool = False) -> str:
        with self.sessions.begin() as db:
            active = db.scalar(
                select(SyncJob).where(SyncJob.account_id == self.account_id, SyncJob.status.in_(ACTIVE_STATES))
                .order_by(SyncJob.created_at.desc())
            )
            if active:
                if active.full_history != full_history:
                    raise ValueError("Ya hay una sincronización de actividades de otro tipo en curso")
                return active.id
            partial = db.scalar(
                select(SyncJob).where(SyncJob.account_id == self.account_id, SyncJob.status.in_(("partial", "needs_auth")))
                .order_by(SyncJob.created_at.desc())
            )
            if partial:
                if partial.full_history != full_history:
                    raise ValueError("Reanuda la sincronización de actividades pendiente antes de cambiar de tipo")
                partial.status = "queued"
                partial.last_error = None
                partial.updated_at = utc_now()
                return partial.id
            job = SyncJob(
                id=str(uuid4()), account_id=self.account_id, status="queued", full_history=full_history, next_start=0,
                page_count=0, processed_count=0, oldest_date_reached=None, last_error=None,
                created_at=utc_now(), updated_at=utc_now(),
            )
            db.add(job)
            return job.id

    def recover_interrupted(self) -> list[str]:
        with self.sessions.begin() as db:
            jobs = db.scalars(select(SyncJob).where(SyncJob.account_id == self.account_id, SyncJob.status.in_(ACTIVE_STATES))).all()
            for job in jobs:
                job.status = "queued"
                job.updated_at = utc_now()
            return [job.id for job in jobs]

    async def run_job(self, job_id: str, page_size: int = 100) -> None:
        with self.sessions() as db:
            job = db.get(SyncJob, job_id)
            incremental = bool(
                job and not job.full_history and job.next_start == 0 and job.processed_count == 0
                and db.scalar(select(SyncJob.id).where(
                    SyncJob.account_id == self.account_id,
                    SyncJob.status == "succeeded",
                    SyncJob.id != job_id,
                ).limit(1))
            )
            latest_date = db.scalar(select(func.max(Activity.local_date)).where(
                Activity.account_id == self.account_id,
            )) if incremental else None
            overlap_start = latest_date - timedelta(days=RECENT_OVERLAP_DAYS) if latest_date else None
        all_pages_dated = True
        while True:
            with self.sessions.begin() as db:
                job = db.get(SyncJob, job_id)
                if job is None or job.status not in ACTIVE_STATES:
                    return
                job.status = "running"
                job.updated_at = utc_now()
                cursor = job.next_start
            try:
                for attempt in range(MAX_READ_ATTEMPTS):
                    try:
                        page = await self.gateway.list_activities(cursor, page_size)
                        break
                    except GarminUnavailable as exc:
                        if needs_auth(exc) or attempt == MAX_READ_ATTEMPTS - 1:
                            raise
                        await asyncio.sleep(0.1 * (2 ** attempt) + random.uniform(0, 0.05))
                if not isinstance(page, dict):
                    raise GarminUnavailable("Página de actividades inválida")
                items = page.get("activities")
                if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
                    raise GarminUnavailable("Página de actividades inválida")
                if any(item.get("id") is None for item in items):
                    raise GarminUnavailable("Actividad de Garmin sin identificador")
                has_more = page.get("has_more")
                next_start = page.get("next_start")
                if not isinstance(has_more, bool):
                    raise GarminUnavailable("Paginación de Garmin inválida")
                if has_more and (not items or type(next_start) is not int or next_start <= cursor):
                    raise GarminUnavailable("Cursor de Garmin no avanza")
                if "start" in page and (type(page["start"]) is not int or page["start"] != cursor):
                    raise GarminUnavailable("Página de Garmin fuera de secuencia")
                if "count" in page and (type(page["count"]) is not int or page["count"] != len(items)):
                    raise GarminUnavailable("Conteo de actividades inconsistente")
            except GarminUnavailable as exc:
                with self.sessions.begin() as db:
                    job = db.get(SyncJob, job_id)
                    job.status = "needs_auth" if needs_auth(exc) else "partial"
                    job.last_error = str(exc)[:255]
                    job.updated_at = utc_now()
                return
            with self.sessions.begin() as db:
                job = db.get(SyncJob, job_id)
                normalized_items = [normalize_activity(item, self.zone) for item in items]
                page_dates = [item["local_date"] for item in normalized_items]
                all_pages_dated = all_pages_dated and all(day is not None for day in page_dates)
                known_ids = set(db.scalars(select(Activity.external_id).where(
                    Activity.account_id == self.account_id,
                    Activity.external_id.in_(str(item["id"]) for item in items if item.get("id") is not None),
                )).all())
                for normalized in normalized_items:
                    if normalized is None:
                        continue
                    existing = db.scalar(select(Activity).where(
                        Activity.account_id == self.account_id,
                        Activity.external_id == normalized["external_id"],
                    ))
                    if existing is None:
                        db.add(Activity(account_id=self.account_id, **normalized))
                    else:
                        for key, value in normalized.items():
                            setattr(existing, key, value)
                dated = [day for day in page_dates if day is not None]
                if dated:
                    page_oldest = min(dated)
                    if job.oldest_date_reached is None or page_oldest < job.oldest_date_reached:
                        job.oldest_date_reached = page_oldest
                job.page_count += 1
                job.processed_count += len(items)
                job.next_start = next_start if next_start is not None else cursor + len(items)
                # Garmin lists newest first. Scan through the recent date window
                # and one entirely older, known page before stopping early.
                # Missing dates disable the shortcut, so no unknown pages are skipped.
                reached_known_page = overlap_start is not None and all_pages_dated and bool(items) and all(
                    str(item.get("id")) in known_ids for item in items
                ) and all(day < overlap_start for day in page_dates)
                job.status = "running" if has_more and not reached_known_page else "succeeded"
                job.last_error = None
                job.updated_at = utc_now()
                done = job.status == "succeeded"
            if done:
                return


def job_dict(job: SyncJob) -> dict:
    return {
        "id": job.id, "status": job.status, "full_history": job.full_history, "next_start": job.next_start,
        "page_count": job.page_count, "processed_count": job.processed_count,
        "oldest_date_reached": job.oldest_date_reached.isoformat() if job.oldest_date_reached else None,
        "last_error": job.last_error, "updated_at": job.updated_at.isoformat(),
    }
