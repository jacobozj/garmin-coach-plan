"""Durable, idempotent synthetic workout publication workflow."""

import asyncio
import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .garmin.gateway import WorkoutPublicationGateway
from .persistence.models import Workout, WorkoutPublication, WorkoutPublicationEvent
from .workout_api import _basis_issues, _garmin_preview

SAFE_PUBLICATION_ERROR_CODES = frozenset({
    "upload_requires_manual_reconciliation", "upload_unverified", "upload_timeout", "upload_failed",
    "schedule_unverified", "schedule_timeout", "schedule_requires_manual_reconciliation", "schedule_failed",
    "device_requires_manual_reconciliation", "device_rejected", "device_timeout", "device_failed",
})


def canonical_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class PublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool
    revision: int = Field(ge=1)
    preview_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    idempotency_key: str = Field(min_length=8, max_length=128)
    calendar_date: date | None = None
    device_id: str | None = Field(default=None, min_length=1, max_length=120)


def publication_dict(row: WorkoutPublication, external_effect: bool = False) -> dict:
    return {
        "id": row.id, "workout_id": row.workout_id, "revision": row.revision,
        "state": row.state, "idempotency_key": row.idempotency_key,
        "payload_hash": row.dto_hash, "attempts": row.attempts,
        "external_effect": external_effect, "last_error_code": row.last_error_code,
        "steps": {
            "upload": {"status": row.upload_status, "workout_id": row.external_workout_id},
            "schedule": {"status": row.schedule_status, "scheduled_workout_id": row.external_schedule_id,
                         "calendar_date": row.calendar_date.isoformat() if row.calendar_date else None},
            "device": {"status": row.device_status, "request_id": row.device_request_id,
                       "device_id": row.device_id, "delivery_confirmed": False},
        },
        "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat(),
    }


def record_publication_event(db: Session, row: WorkoutPublication, component: str,
                             from_status: str | None, to_status: str,
                             error_code: str | None = None) -> None:
    db.add(WorkoutPublicationEvent(
        account_id=row.account_id, publication_id=row.id,
        component=component, from_status=from_status, to_status=to_status,
        attempt=row.attempts,
        error_code=error_code if error_code in SAFE_PUBLICATION_ERROR_CODES else None,
        occurred_at=datetime.now(timezone.utc),
    ))


def create_publication_router(
    sessions: sessionmaker[Session], account_id: str, gateway: WorkoutPublicationGateway,
    simulation_enabled: bool,
) -> APIRouter:
    router = APIRouter(tags=["workout-publications"])
    keyed_locks: dict[str, asyncio.Lock] = {}
    lock_guard = asyncio.Lock()

    async def lock_for(key: str) -> asyncio.Lock:
        async with lock_guard:
            return keyed_locks.setdefault(key, asyncio.Lock())

    def get_row(operation_id: str) -> WorkoutPublication:
        with sessions() as db:
            row = db.scalar(select(WorkoutPublication).where(
                WorkoutPublication.id == operation_id, WorkoutPublication.account_id == account_id))
            if row is None:
                raise HTTPException(status_code=404, detail="Operación no encontrada")
            db.expunge(row)
            return row

    def update_row(operation_id: str, **changes: Any) -> WorkoutPublication:
        now = datetime.now(timezone.utc)
        with sessions.begin() as db:
            row = db.scalar(select(WorkoutPublication).where(
                WorkoutPublication.id == operation_id, WorkoutPublication.account_id == account_id))
            if row is None:
                raise HTTPException(status_code=404, detail="Operación no encontrada")
            previous_state = row.state
            previous_components = {
                "upload": row.upload_status,
                "schedule": row.schedule_status,
                "device": row.device_status,
            }
            for field, value in changes.items():
                setattr(row, field, value)
            row.updated_at = now
            statuses = (row.upload_status, row.schedule_status, row.device_status)
            if "unknown" in statuses:
                row.state = "unknown"
            elif "failed" in statuses:
                row.state = "failed"
            elif row.device_status == "requested":
                row.state = "device_requested"
            elif row.schedule_status == "scheduled":
                row.state = "scheduled"
            elif row.upload_status == "uploaded":
                row.state = "uploaded"
            for component, field in (("upload", "upload_status"), ("schedule", "schedule_status"),
                                     ("device", "device_status")):
                if field in changes:
                    record_publication_event(
                        db, row, component, previous_components[component], getattr(row, field),
                        row.last_error_code,
                    )
            if row.state != previous_state:
                record_publication_event(db, row, "overall", previous_state, row.state, row.last_error_code)
            return row

    async def advance(operation_id: str) -> WorkoutPublication:
        with sessions.begin() as db:
            row = db.scalar(select(WorkoutPublication).where(
                WorkoutPublication.id == operation_id, WorkoutPublication.account_id == account_id))
            row.attempts += 1
            row.last_error_code = None
        op = get_row(operation_id)
        upload_key = f"{op.workout_id}:{op.revision}:{op.dto_hash}:upload"

        if op.upload_status != "uploaded":
            try:
                result = await gateway.find_created_workout(op.dto_json, upload_key)
                if result is None:
                    previous_attempt_may_have_written = (
                        op.upload_status == "unknown"
                        or (getattr(gateway, "external_effect", False)
                            and op.upload_status == "pending" and op.attempts > 1)
                    )
                    if previous_attempt_may_have_written:
                        return update_row(operation_id, upload_status="unknown",
                                          last_error_code="upload_requires_manual_reconciliation")
                    result = await gateway.create_workout(op.dto_json, upload_key)
                external_id = result.get("workout_id") if result.get("status") == "success" else None
                if not external_id:
                    update_row(operation_id, upload_status="unknown", last_error_code="upload_unverified")
                    return get_row(operation_id)
                op = update_row(operation_id, upload_status="uploaded", external_workout_id=str(external_id))
            except TimeoutError:
                return update_row(operation_id, upload_status="unknown", last_error_code="upload_timeout")
            except Exception:
                if (op.upload_status == "unknown"
                        or (getattr(gateway, "external_effect", False)
                            and op.upload_status == "pending" and op.attempts > 1)):
                    return update_row(operation_id, upload_status="unknown",
                                      last_error_code="upload_requires_manual_reconciliation")
                return update_row(operation_id, upload_status="failed", last_error_code="upload_failed")

        op = get_row(operation_id)
        if op.calendar_date and op.schedule_status != "scheduled":
            schedule_key = f"{op.workout_id}:{op.revision}:{op.dto_hash}:schedule:{op.calendar_date.isoformat()}"
            try:
                result = await gateway.find_scheduled_workout(op.external_workout_id, op.calendar_date, schedule_key)
                if result is None:
                    result = await gateway.schedule_workout(op.external_workout_id, op.calendar_date, schedule_key)
                schedule_id = result.get("scheduled_workout_id") if result.get("status") == "success" else None
                if not schedule_id:
                    return update_row(operation_id, schedule_status="unknown", last_error_code="schedule_unverified")
                update_row(operation_id, schedule_status="scheduled", external_schedule_id=str(schedule_id))
            except TimeoutError:
                return update_row(operation_id, schedule_status="unknown", last_error_code="schedule_timeout")
            except Exception:
                if getattr(gateway, "external_effect", False):
                    return update_row(operation_id, schedule_status="unknown",
                                      last_error_code="schedule_requires_manual_reconciliation")
                return update_row(operation_id, schedule_status="failed", last_error_code="schedule_failed")

        op = get_row(operation_id)
        if op.device_id and op.device_status not in {"requested", "skipped"}:
            device_key = f"{op.workout_id}:{op.revision}:{op.dto_hash}:device:{op.device_id}"
            try:
                result = await gateway.find_device_request(device_key)
                if result is None:
                    if op.device_status == "unknown" and not getattr(gateway, "retry_unknown_device_safe", True):
                        return update_row(operation_id, device_status="unknown",
                                          last_error_code="device_requires_manual_reconciliation")
                    result = await gateway.send_workout_to_device(op.external_workout_id, op.device_id, device_key)
                request_id = result.get("device_request_id") if result.get("status") == "accepted" else None
                if not request_id:
                    return update_row(operation_id, device_status="failed", last_error_code="device_rejected")
                update_row(operation_id, device_status="requested", device_request_id=str(request_id))
            except TimeoutError:
                return update_row(operation_id, device_status="unknown", last_error_code="device_timeout")
            except Exception:
                return update_row(operation_id, device_status="failed", last_error_code="device_failed")
        return get_row(operation_id)

    def publisher_available() -> bool:
        methods = ("create_workout", "find_created_workout", "schedule_workout", "find_scheduled_workout",
                   "send_workout_to_device", "find_device_request")
        return all(callable(getattr(gateway, name, None)) for name in methods)

    def publication_view(row: WorkoutPublication) -> dict:
        return publication_dict(row, bool(getattr(gateway, "external_effect", False)))

    @router.get("/api/publication-mode")
    def get_publication_mode() -> dict:
        external = bool(getattr(gateway, "external_effect", False))
        available = publisher_available()
        if hasattr(gateway, "connection_status"):
            status = gateway.connection_status()
            available = available and bool(status.get("mcp_ready"))
            if external:
                available = available and bool(status.get("garmin_tokens_present"))
        return {
            "mode": "garmin" if external else "simulation",
            "external_effect": external,
            "supports_device_delivery": bool(getattr(gateway, "supports_device_delivery", False)),
            "available": available,
        }

    @router.post("/api/workouts/{workout_id}/publish")
    async def publish(workout_id: str, payload: PublishRequest) -> dict:
        if not simulation_enabled or not publisher_available():
            raise HTTPException(status_code=409, detail="La publicación no está disponible en esta configuración")
        if payload.device_id and not getattr(gateway, "supports_device_delivery", False):
            raise HTTPException(status_code=409, detail="El envío directo al reloj no se puede reconciliar con seguridad; agenda el workout para sincronización automática")
        if not payload.confirm:
            raise HTTPException(status_code=400, detail="Confirma la vista previa antes de continuar")
        with sessions() as db:
            workout = db.scalar(select(Workout).where(
                Workout.id == workout_id, Workout.account_id == account_id))
            if workout is None:
                raise HTTPException(status_code=404, detail="Workout no encontrado")
            if workout.revision != payload.revision:
                raise HTTPException(status_code=409, detail="El workout cambió desde la vista previa")
            dto, issues = _garmin_preview(workout.name, workout.sport, workout.definition_json["steps"])
            issues.extend(_basis_issues(db, account_id, workout.sport, workout.definition_json["steps"]))
            if issues or dto is None:
                raise HTTPException(status_code=409, detail="El preview tiene incompatibilidades o datos faltantes")
            dto_hash = canonical_hash(dto)
            if payload.preview_hash != dto_hash:
                raise HTTPException(status_code=409, detail="El contenido cambió desde la vista previa")
            request_hash = canonical_hash({"workout_id": workout.id, "revision": workout.revision,
                "dto_hash": dto_hash,
                "calendar_date": payload.calendar_date.isoformat() if payload.calendar_date else None,
                "device_id": payload.device_id})
            dto_snapshot = json.loads(json.dumps(dto))

        lock = await lock_for(payload.idempotency_key)
        async with lock:
            with sessions.begin() as db:
                row = db.scalar(select(WorkoutPublication).where(
                    WorkoutPublication.account_id == account_id,
                    WorkoutPublication.idempotency_key == payload.idempotency_key))
                if row is not None:
                    if row.request_hash != request_hash:
                        raise HTTPException(status_code=409, detail="La clave de idempotencia ya se usó con otro preview")
                    operation_id = row.id
                    return publication_view(row)
                else:
                    now = datetime.now(timezone.utc)
                    operation_id = str(uuid4())
                    row = WorkoutPublication(
                        id=operation_id, account_id=account_id, workout_id=workout_id,
                        revision=payload.revision, idempotency_key=payload.idempotency_key,
                        request_hash=request_hash, dto_hash=dto_hash, dto_json=dto_snapshot,
                        calendar_date=payload.calendar_date, device_id=payload.device_id,
                        state="pending_upload", upload_status="pending",
                        schedule_status="pending" if payload.calendar_date else "skipped",
                        device_status="pending" if payload.device_id else "skipped",
                        external_workout_id=None, external_schedule_id=None, device_request_id=None,
                        last_error_code=None, attempts=0, created_at=now, updated_at=now)
                    db.add(row)
                    db.flush()
                    record_publication_event(db, row, "overall", None, row.state)
                    record_publication_event(db, row, "upload", None, row.upload_status)
                    record_publication_event(db, row, "schedule", None, row.schedule_status)
                    record_publication_event(db, row, "device", None, row.device_status)
            return publication_view(await advance(operation_id))

    @router.get("/api/publications/{operation_id}")
    async def get_publication(operation_id: str) -> dict:
        return publication_view(get_row(operation_id))

    @router.get("/api/publications/{operation_id}/history")
    async def publication_history(operation_id: str) -> dict:
        # get_row enforces account scoping before returning the event stream.
        get_row(operation_id)
        with sessions() as db:
            rows = db.scalars(select(WorkoutPublicationEvent).where(
                WorkoutPublicationEvent.publication_id == operation_id,
                WorkoutPublicationEvent.account_id == account_id,
            ).order_by(WorkoutPublicationEvent.id)).all()
            return {"events": [{
                "component": row.component,
                "from_status": row.from_status,
                "to_status": row.to_status,
                "attempt": row.attempt,
                "error_code": row.error_code,
                "occurred_at": (row.occurred_at.replace(tzinfo=timezone.utc)
                                 if row.occurred_at.tzinfo is None else row.occurred_at.astimezone(timezone.utc)).isoformat(),
            } for row in rows]}

    @router.post("/api/publications/{operation_id}/retry")
    async def retry_publication(operation_id: str) -> dict:
        if not simulation_enabled or not publisher_available():
            raise HTTPException(status_code=409, detail="El reintento simulado no está habilitado")
        row = get_row(operation_id)
        if row.state not in {"pending_upload", "unknown", "failed"}:
            return publication_view(row)
        lock = await lock_for(row.idempotency_key)
        async with lock:
            row = get_row(operation_id)
            if row.state not in {"pending_upload", "unknown", "failed"}:
                return publication_view(row)
            return publication_view(await advance(operation_id))

    return router
