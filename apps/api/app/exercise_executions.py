"""Manual records of completed strength and mobility work.

These records are kept separate from prescribed exercises, planned sessions,
and Garmin activities. The router never calls GarminGateway.
"""

from datetime import date, datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .persistence.models import Activity, ExerciseExecutionLog, PlannedSession


class PerformedSetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repetitions: int | None = Field(default=None, ge=1, le=1000)
    load_kg: float | None = Field(default=None, ge=0, le=1000)
    notes: str | None = Field(default=None, max_length=500)


class ExecutedExerciseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ordinal: int | None = Field(default=None, ge=0, le=499)
    name: str = Field(min_length=1, max_length=120)
    body_region: str | None = Field(default=None, max_length=80)
    duration_seconds: int | None = Field(default=None, ge=1, le=86400)
    notes: str | None = Field(default=None, max_length=1000)
    sets: list[PerformedSetInput] = Field(default_factory=list, max_length=100)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("El ejercicio requiere un nombre")
        return value


class ExerciseExecutionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    local_date: date
    sport: str
    title: str = Field(min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    planned_session_id: str | None = Field(default=None, min_length=1, max_length=36)
    activity_external_id: str | None = Field(default=None, min_length=1, max_length=128)
    exercises: list[ExecutedExerciseInput] = Field(min_length=1, max_length=100)

    @field_validator("sport")
    @classmethod
    def supported_sport(cls, value: str) -> str:
        if value not in {"strength", "mobility"}:
            raise ValueError("Solo se registran ejecuciones de fuerza o movilidad")
        return value

    @field_validator("title")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("La sesión requiere un nombre")
        return value

    @model_validator(mode="after")
    def validate_exercises_and_links(self):
        if self.planned_session_id and self.activity_external_id:
            raise ValueError("Vincula la ejecución a una sesión o actividad, no a ambas")
        if self.sport == "strength" and any(not exercise.sets for exercise in self.exercises):
            raise ValueError("Cada ejercicio de fuerza requiere al menos una serie ejecutada")
        if self.sport == "mobility" and any(exercise.sets for exercise in self.exercises):
            raise ValueError("La movilidad se registra por duración, no como series de fuerza")
        ordinals = [exercise.ordinal for exercise in self.exercises if exercise.ordinal is not None]
        if len(ordinals) != len(set(ordinals)):
            raise ValueError("El orden de los ejercicios no puede repetirse")
        return self


def _log_dict(row: ExerciseExecutionLog) -> dict:
    def utc_iso(value: datetime) -> str:
        aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        return aware.isoformat()

    return {
        "id": row.id,
        "local_date": row.local_date.isoformat(),
        "sport": row.sport,
        "title": row.title,
        "notes": row.notes,
        "planned_session_id": row.planned_session_id,
        "activity_external_id": row.activity_external_id,
        "source": row.source,
        "exercises": row.exercises_json,
        "created_at": utc_iso(row.created_at),
        "updated_at": utc_iso(row.updated_at),
    }


def _validate_links(db: Session, account_id: str, payload: ExerciseExecutionInput) -> None:
    if payload.planned_session_id:
        session = db.scalar(select(PlannedSession).where(
            PlannedSession.id == payload.planned_session_id,
            PlannedSession.account_id == account_id,
        ))
        if session is None:
            raise HTTPException(status_code=422, detail="La sesión vinculada no pertenece a la cuenta")
        if session.status != "completed" or session.sport != payload.sport:
            raise HTTPException(status_code=422, detail="Vincula solo una sesión realizada de la misma disciplina")
    if payload.activity_external_id:
        activity = db.scalar(select(Activity).where(
            Activity.external_id == payload.activity_external_id,
            Activity.account_id == account_id,
        ))
        allowed = {"strength": {"strength", "strength_training"}, "mobility": {"mobility", "stretching"}}
        if activity is None or activity.sport not in allowed[payload.sport]:
            raise HTTPException(status_code=422, detail="La actividad debe pertenecer a la cuenta y coincidir con la disciplina")


def _stored_exercises(payload: ExerciseExecutionInput) -> list[dict]:
    return [
        exercise.model_copy(update={"ordinal": exercise.ordinal if exercise.ordinal is not None else index}).model_dump()
        for index, exercise in enumerate(payload.exercises)
    ]


def create_exercise_execution_router(sessions: sessionmaker[Session], account_id: str) -> APIRouter:
    router = APIRouter(prefix="/api/executions", tags=["exercise executions"])

    @router.get("")
    def list_executions(
        from_date: date | None = None,
        to_date: date | None = None,
        sport: str | None = None,
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict:
        if from_date and to_date and from_date > to_date:
            raise HTTPException(status_code=422, detail="La fecha inicial supera la fecha final")
        if sport is not None and sport not in {"strength", "mobility"}:
            raise HTTPException(status_code=422, detail="Disciplina no admitida")
        filters = [ExerciseExecutionLog.account_id == account_id]
        if from_date:
            filters.append(ExerciseExecutionLog.local_date >= from_date)
        if to_date:
            filters.append(ExerciseExecutionLog.local_date <= to_date)
        if sport:
            filters.append(ExerciseExecutionLog.sport == sport)
        with sessions() as db:
            rows = db.scalars(select(ExerciseExecutionLog).where(*filters).order_by(
                ExerciseExecutionLog.local_date.desc(), ExerciseExecutionLog.created_at.desc(),
            ).limit(limit)).all()
            return {"executions": [_log_dict(row) for row in rows]}

    @router.post("", status_code=201)
    def create_execution(payload: ExerciseExecutionInput) -> dict:
        now = datetime.now(timezone.utc)
        with sessions.begin() as db:
            _validate_links(db, account_id, payload)
            row = ExerciseExecutionLog(
                id=str(uuid4()), account_id=account_id, local_date=payload.local_date,
                sport=payload.sport, title=payload.title, notes=payload.notes,
                exercises_json=_stored_exercises(payload),
                planned_session_id=payload.planned_session_id,
                activity_external_id=payload.activity_external_id,
                source="manual", created_at=now, updated_at=now,
            )
            db.add(row)
        return {"execution": _log_dict(row), "external_effect": False}

    @router.get("/{execution_id}")
    def get_execution(execution_id: str) -> dict:
        with sessions() as db:
            row = db.scalar(select(ExerciseExecutionLog).where(
                ExerciseExecutionLog.id == execution_id,
                ExerciseExecutionLog.account_id == account_id,
            ))
            if row is None:
                raise HTTPException(status_code=404, detail="Registro de ejecución no encontrado")
            return {"execution": _log_dict(row)}

    @router.put("/{execution_id}")
    def update_execution(execution_id: str, payload: ExerciseExecutionInput) -> dict:
        now = datetime.now(timezone.utc)
        with sessions.begin() as db:
            row = db.scalar(select(ExerciseExecutionLog).where(
                ExerciseExecutionLog.id == execution_id,
                ExerciseExecutionLog.account_id == account_id,
            ))
            if row is None:
                raise HTTPException(status_code=404, detail="Registro de ejecución no encontrado")
            _validate_links(db, account_id, payload)
            row.local_date, row.sport, row.title, row.notes = payload.local_date, payload.sport, payload.title, payload.notes
            row.exercises_json = _stored_exercises(payload)
            row.planned_session_id = payload.planned_session_id
            row.activity_external_id = payload.activity_external_id
            row.updated_at = now
        return {"execution": _log_dict(row), "external_effect": False}

    @router.delete("/{execution_id}")
    def delete_execution(execution_id: str) -> dict:
        with sessions.begin() as db:
            row = db.scalar(select(ExerciseExecutionLog).where(
                ExerciseExecutionLog.id == execution_id,
                ExerciseExecutionLog.account_id == account_id,
            ))
            if row is None:
                raise HTTPException(status_code=404, detail="Registro de ejecución no encontrado")
            db.delete(row)
        return {"deleted": execution_id, "external_effect": False}

    return router
