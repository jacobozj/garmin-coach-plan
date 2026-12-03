"""Local structured workout authoring and deterministic preview; no Garmin calls."""

from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from .athlete_profile import Sport
from .persistence.models import AthleteProfile, Workout, WorkoutRevision


class WorkoutTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["power_watts", "power_percent_ftp", "heart_rate_bpm", "heart_rate_zone", "pace_seconds_per_km", "cadence_rpm"]
    minimum: float = Field(gt=0)
    maximum: float = Field(gt=0)
    zone_name: str | None = Field(default=None, min_length=1, max_length=40)

    @model_validator(mode="after")
    def valid_target(self):
        if self.maximum < self.minimum:
            raise ValueError("El máximo del objetivo debe ser igual o superior al mínimo")
        if (self.type == "heart_rate_zone") != (self.zone_name is not None):
            raise ValueError("heart_rate_zone requiere zone_name; los demás objetivos no lo admiten")
        if self.type == "power_percent_ftp" and self.maximum > 500:
            raise ValueError("El porcentaje FTP no puede superar 500")
        return self


class WorkoutStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["warmup", "interval", "recovery", "cooldown", "open", "repeat"]
    duration_type: Literal["seconds", "meters"] | None = None
    duration_value: float | None = Field(default=None, gt=0)
    repeat_count: int | None = Field(default=None, ge=2, le=100)
    steps: list["WorkoutStep"] = Field(default_factory=list, max_length=100)
    target: WorkoutTarget | None = None
    notes: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def valid_step(self):
        if self.kind == "repeat":
            if self.repeat_count is None or not self.steps:
                raise ValueError("Un bloque repeat requiere repeat_count y al menos un paso")
            if self.duration_type is not None or self.duration_value is not None or self.target is not None:
                raise ValueError("El bloque repeat no lleva duración ni objetivo propios")
        else:
            if self.repeat_count is not None or self.steps:
                raise ValueError("Solo repeat puede contener repeticiones o pasos anidados")
            if (self.duration_type is None) != (self.duration_value is None):
                raise ValueError("duration_type y duration_value deben indicarse juntos")
            if self.kind != "open" and self.duration_type is None:
                raise ValueError("Este paso requiere duración en segundos o metros")
            if self.kind == "open" and self.duration_type is None and self.target is None and not self.notes:
                raise ValueError("Un paso abierto requiere objetivo, duración o nota")
        return self


WorkoutStep.model_rebuild()


class WorkoutInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    sport: Sport
    steps: list[WorkoutStep] = Field(min_length=1, max_length=100)


def _snapshot(row: Workout) -> dict:
    return {"id": row.id, "name": row.name, "sport": row.sport, "steps": row.definition_json["steps"], "revision": row.revision}


def _as_dict(row: Workout) -> dict:
    return {"id": row.id, "name": row.name, "sport": row.sport, "steps": row.definition_json["steps"],
            "revision": row.revision, "source": row.source,
            "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat()}


def _owned(db: Session, account_id: str, workout_id: str) -> Workout:
    row = db.scalar(select(Workout).where(Workout.id == workout_id, Workout.account_id == account_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Entrenamiento no encontrado")
    return row


def _basis_issues(db: Session, account_id: str, sport: str, steps: list[dict], path: str = "steps") -> list[dict]:
    profile = db.get(AthleteProfile, account_id)
    athlete = (profile.profile_json if profile else {}) or {}
    issues: list[dict] = []
    for index, step in enumerate(steps):
        step_path = f"{path}[{index}]"
        if step["kind"] == "repeat":
            issues.extend(_basis_issues(db, account_id, sport, step["steps"], f"{step_path}.steps"))
        target = step.get("target")
        if not target:
            continue
        reason = None
        if target["type"] == "power_percent_ftp" and athlete.get("ftp_watts") is None:
            reason = "Falta FTP declarado; no se puede convertir el objetivo en vatios."
        elif target["type"] == "heart_rate_zone":
            matching = [zone for zone in athlete.get("zones", []) if zone.get("sport") == sport
                        and zone.get("metric") == "heart_rate_bpm" and zone.get("name") == target.get("zone_name")]
            if not matching:
                reason = f"Falta la zona de FC '{target.get('zone_name')}' para {sport}; no se puede resolver el objetivo."
        if reason:
            issues.append({"code": "missing_target_basis", "path": step_path + ".target", "target": target, "message": reason})
    return issues


def _duration_preview(steps: list[dict], path: str = "steps") -> tuple[int, list[dict]]:
    """Sum only explicit time durations; never infer time from distance or targets."""
    seconds = 0
    flags: list[dict] = []
    for index, step in enumerate(steps):
        step_path = f"{path}[{index}]"
        if step["kind"] == "repeat":
            nested_seconds, nested_flags = _duration_preview(step["steps"], f"{step_path}.steps")
            seconds += nested_seconds * step["repeat_count"]
            flags.extend(nested_flags)
        elif step.get("duration_type") == "seconds":
            seconds += round(step["duration_value"])
        elif step.get("duration_type") == "meters":
            flags.append({"code": "duration_unknown", "path": step_path,
                          "message": "La distancia está definida, pero falta ritmo/velocidad para estimar el tiempo."})
        if step["kind"] == "open":
            flags.append({"code": "open_step", "path": step_path,
                          "message": "Paso abierto: su duración real depende del usuario."})
    return seconds, flags


def create_workout_router(sessions: sessionmaker[Session], account_id: str) -> APIRouter:
    router = APIRouter(prefix="/api/workouts", tags=["workouts"])

    @router.get("")
    def list_workouts() -> dict:
        with sessions() as db:
            rows = db.scalars(select(Workout).where(Workout.account_id == account_id).order_by(Workout.updated_at.desc())).all()
            return {"workouts": [_as_dict(row) for row in rows]}

    @router.post("", status_code=201)
    def create_workout(payload: WorkoutInput) -> dict:
        now = datetime.now(timezone.utc)
        row = Workout(id=str(uuid4()), account_id=account_id, name=payload.name, sport=payload.sport,
                      definition_json={"steps": [step.model_dump(mode="json") for step in payload.steps]},
                      revision=1, source="manual", created_at=now, updated_at=now)
        with sessions.begin() as db:
            db.add(row)
        return {"workout": _as_dict(row), "external_effect": False}

    @router.get("/{workout_id}")
    def get_workout(workout_id: str) -> dict:
        with sessions() as db:
            return {"workout": _as_dict(_owned(db, account_id, workout_id))}

    @router.put("/{workout_id}")
    def update_workout(workout_id: str, payload: WorkoutInput) -> dict:
        now = datetime.now(timezone.utc)
        with sessions.begin() as db:
            row = _owned(db, account_id, workout_id)
            db.add(WorkoutRevision(workout_id=row.id, account_id=account_id, revision=row.revision,
                                   snapshot_json=_snapshot(row), changed_at=now))
            row.name, row.sport = payload.name, payload.sport
            row.definition_json = {"steps": [step.model_dump(mode="json") for step in payload.steps]}
            row.revision += 1
            row.updated_at = now
        return {"workout": _as_dict(row), "external_effect": False}

    @router.delete("/{workout_id}")
    def delete_workout(workout_id: str) -> dict:
        with sessions.begin() as db:
            row = _owned(db, account_id, workout_id)
            db.execute(delete(WorkoutRevision).where(WorkoutRevision.workout_id == workout_id,
                                                     WorkoutRevision.account_id == account_id))
            db.delete(row)
        return {"deleted": workout_id, "external_effect": False}

    @router.get("/{workout_id}/revisions")
    def revisions(workout_id: str) -> dict:
        with sessions() as db:
            _owned(db, account_id, workout_id)
            rows = db.scalars(select(WorkoutRevision).where(WorkoutRevision.workout_id == workout_id,
                                                             WorkoutRevision.account_id == account_id).order_by(WorkoutRevision.revision)).all()
            return {"revisions": [{"revision": row.revision, "snapshot": row.snapshot_json,
                                    "changed_at": row.changed_at.isoformat()} for row in rows]}

    @router.get("/{workout_id}/preview")
    def preview(workout_id: str) -> dict:
        with sessions() as db:
            row = _owned(db, account_id, workout_id)
            steps = row.definition_json["steps"]
            issues = _basis_issues(db, account_id, row.sport, steps)
            duration_seconds, flags = _duration_preview(steps)
            return {"workout_id": row.id, "revision": row.revision, "valid": not issues,
                    "issues": issues, "flags": flags, "known_duration_seconds": duration_seconds,
                    "duration_complete": not flags, "steps": steps, "garmin_translation": "not_attempted",
                    "external_effect": False}

    return router
