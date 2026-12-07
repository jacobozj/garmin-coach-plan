"""API for durable, manually approved weekly plan reviews."""

from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .persistence.models import PlanReviewJob, PlanReviewSchedule, TrainingPlan
from .plan_reviews import PlanReviewService, _job_dict


class PlanReviewScheduleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    paused: bool = False
    weekday: int = Field(default=0, ge=0, le=6)
    local_time: time = time(9, 0)
    timezone: str = Field(default="America/Bogota", min_length=1, max_length=100)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Zona horaria desconocida") from exc
        return value

    @field_validator("local_time")
    @classmethod
    def validate_local_time(cls, value: time) -> time:
        if value.tzinfo is not None:
            raise ValueError("La hora debe ser local y no incluir offset")
        return value


class PlanReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    week_start: date
    request_key: str = Field(default="weekly", min_length=1, max_length=64)


def _schedule_dict(row: PlanReviewSchedule | None, plan_id: str, timezone_default: str) -> dict:
    if row is None:
        return {"plan_id": plan_id, "enabled": False, "paused": False, "weekday": 0,
                "local_time": "09:00", "timezone": timezone_default, "updated_at": None}
    return {"plan_id": row.plan_id, "enabled": row.enabled, "paused": row.paused,
            "weekday": row.weekday, "local_time": row.local_time.isoformat(timespec="minutes"),
            "timezone": row.timezone, "updated_at": row.updated_at.isoformat()}


def create_plan_review_router(
    sessions: sessionmaker[Session], account_id: str, default_timezone: str,
    service: PlanReviewService,
) -> APIRouter:
    router = APIRouter(prefix="/api/plans", tags=["plan-reviews"])

    def require_plan(db: Session, plan_id: str) -> TrainingPlan:
        row = db.scalar(select(TrainingPlan).where(
            TrainingPlan.id == plan_id, TrainingPlan.account_id == account_id,
        ))
        if row is None:
            raise HTTPException(status_code=404, detail="Plan no encontrado")
        return row

    @router.get("/{plan_id}/review-schedule")
    def get_schedule(plan_id: str) -> dict:
        with sessions() as db:
            require_plan(db, plan_id)
            row = db.get(PlanReviewSchedule, account_id)
            if row is not None and row.plan_id != plan_id:
                row = None
            return {"schedule": _schedule_dict(row, plan_id, default_timezone)}

    @router.put("/{plan_id}/review-schedule")
    def save_schedule(plan_id: str, payload: PlanReviewScheduleInput) -> dict:
        now = datetime.now(timezone.utc)
        with sessions.begin() as db:
            require_plan(db, plan_id)
            row = db.get(PlanReviewSchedule, account_id)
            if row is None:
                row = PlanReviewSchedule(account_id=account_id, plan_id=plan_id,
                                         enabled=payload.enabled, paused=payload.paused,
                                         weekday=payload.weekday, local_time=payload.local_time,
                                         timezone=payload.timezone, updated_at=now)
                db.add(row)
            else:
                row.plan_id = plan_id
                row.enabled = payload.enabled
                row.paused = payload.paused
                row.weekday = payload.weekday
                row.local_time = payload.local_time
                row.timezone = payload.timezone
                row.updated_at = now
            db.flush()
            return {"schedule": _schedule_dict(row, plan_id, default_timezone)}

    @router.get("/{plan_id}/reviews")
    def list_reviews(plan_id: str, limit: int = Query(default=10, ge=1, le=50)) -> dict:
        with sessions() as db:
            require_plan(db, plan_id)
            rows = db.scalars(select(PlanReviewJob).where(
                PlanReviewJob.account_id == account_id, PlanReviewJob.plan_id == plan_id,
            ).order_by(PlanReviewJob.created_at.desc()).limit(limit)).all()
            return {"reviews": [_job_dict(row) for row in rows]}

    @router.post("/{plan_id}/reviews", status_code=202)
    def create_review(plan_id: str, payload: PlanReviewRequest, background: BackgroundTasks) -> dict:
        dedupe_key = f"manual:{plan_id}:{payload.week_start.isoformat()}:{payload.request_key}"
        try:
            job, created = service.create_job(plan_id, payload.week_start, dedupe_key)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail="Plan no encontrado") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if created or job["state"] == "queued":
            background.add_task(service.run_job, job["id"])
        return {"review": job, "created": created}

    @router.get("/{plan_id}/reviews/{job_id}")
    def get_review(plan_id: str, job_id: str) -> dict:
        with sessions() as db:
            require_plan(db, plan_id)
            row = db.scalar(select(PlanReviewJob).where(
                PlanReviewJob.id == job_id, PlanReviewJob.plan_id == plan_id,
                PlanReviewJob.account_id == account_id,
            ))
            if row is None:
                raise HTTPException(status_code=404, detail="Revisión no encontrada")
            return {"review": _job_dict(row)}

    def decide(plan_id: str, job_id: str, decision: str) -> dict:
        with sessions() as db:
            require_plan(db, plan_id)
            exists = db.scalar(select(PlanReviewJob.id).where(
                PlanReviewJob.id == job_id, PlanReviewJob.plan_id == plan_id,
                PlanReviewJob.account_id == account_id,
            ))
            if exists is None:
                raise HTTPException(status_code=404, detail="Revisión no encontrada")
        try:
            result = service.decide(job_id, decision)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except LookupError as exc:
            raise HTTPException(status_code=404, detail="Revisión o plan no encontrado") from exc
        return {"review": result}

    @router.post("/{plan_id}/reviews/{job_id}/accept")
    def accept_review(plan_id: str, job_id: str) -> dict:
        return decide(plan_id, job_id, "accept")

    @router.post("/{plan_id}/reviews/{job_id}/reject")
    def reject_review(plan_id: str, job_id: str) -> dict:
        return decide(plan_id, job_id, "reject")

    @router.post("/{plan_id}/reviews/{job_id}/cancel")
    def cancel_review(plan_id: str, job_id: str) -> dict:
        return decide(plan_id, job_id, "cancel")

    return router
