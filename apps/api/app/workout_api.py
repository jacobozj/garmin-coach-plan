"""Local structured workout authoring and deterministic preview; no Garmin calls."""

from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from .athlete_profile import Sport
from .persistence.models import AthleteProfile, PlannedSession, PlannedSessionRevision, TrainingPlan, Workout, WorkoutRevision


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
    duration_type: Literal["seconds", "meters", "repetitions"] | None = None
    duration_value: float | None = Field(default=None, gt=0)
    repeat_count: int | None = Field(default=None, ge=2, le=100)
    steps: list["WorkoutStep"] = Field(default_factory=list, max_length=100)
    target: WorkoutTarget | None = None
    notes: str | None = Field(default=None, max_length=500)
    category: str | None = Field(default=None, min_length=1, max_length=40)
    exercise_name: str | None = Field(default=None, min_length=1, max_length=80)

    @model_validator(mode="after")
    def valid_step(self):
        if self.kind == "repeat":
            if self.repeat_count is None or not self.steps:
                raise ValueError("Un bloque repeat requiere repeat_count y al menos un paso")
            if (self.duration_type is not None or self.duration_value is not None or self.target is not None
                    or self.category is not None or self.exercise_name is not None):
                raise ValueError("El bloque repeat no lleva duración ni objetivo propios")
        else:
            if self.repeat_count is not None or self.steps:
                raise ValueError("Solo repeat puede contener repeticiones o pasos anidados")
            if (self.duration_type is None) != (self.duration_value is None):
                raise ValueError("duration_type y duration_value deben indicarse juntos")
            if self.kind != "open" and self.duration_type is None:
                raise ValueError("Este paso requiere duración en segundos, metros o repeticiones")
            if self.kind == "open" and self.duration_type is None and self.target is None and not self.notes:
                raise ValueError("Un paso abierto requiere objetivo, duración o nota")
        return self


WorkoutStep.model_rebuild()


class WorkoutInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    sport: Sport
    steps: list[WorkoutStep] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_strength_metadata(self):
        def visit(steps: list[WorkoutStep], path: str = "steps") -> list[str]:
            errors = []
            for index, step in enumerate(steps):
                step_path = f"{path}[{index}]"
                if step.kind == "repeat":
                    errors.extend(visit(step.steps, f"{step_path}.steps"))
                    continue
                for field, value in (("category", step.category), ("exercise_name", step.exercise_name)):
                    if value is not None and not re.fullmatch(r"[A-Z][A-Z0-9_]*", value):
                        errors.append(f"{step_path}.{field} debe usar MAYÚSCULAS_Y_GUIONES_BAJOS")
                if self.sport == "strength" and step.kind == "interval" and (not step.category or not step.exercise_name):
                    errors.append(f"{step_path} requiere category y exercise_name para fuerza")
                elif self.sport != "strength" and (step.category or step.exercise_name):
                    errors.append(f"{step_path} solo admite category y exercise_name en fuerza")
            return errors
        errors = visit(self.steps)
        if errors:
            raise ValueError("; ".join(errors))
        return self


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
        if target["type"] == "heart_rate_zone":
            matching = [zone for zone in athlete.get("zones", []) if zone.get("sport") == sport
                        and zone.get("metric") == "heart_rate_bpm" and zone.get("name") == target.get("zone_name")]
            if not matching:
                reason = f"Falta la zona de FC '{target.get('zone_name')}' para {sport}; no se puede resolver el objetivo."
        if reason:
            issues.append({"code": "missing_target_basis", "path": step_path + ".target", "target": target, "message": reason})
    return issues


SPORT_TYPES = {
    "running": (1, "running"), "road_cycling": (2, "cycling"),
    "mountain_biking": (2, "cycling"), "strength": (5, "strength_training"),
    "mobility": (11, "mobility"),
}
STEP_TYPES = {"warmup": (1, "warmup"), "cooldown": (2, "cooldown"),
              "interval": (3, "interval"), "recovery": (4, "recovery")}


def _garmin_preview(name: str, sport: str, steps: list[dict]) -> tuple[dict | None, list[dict]]:
    """Build a local Garmin DTO preview for the audited subset; never call MCP."""
    issues: list[dict] = []
    sport_id, sport_key = SPORT_TYPES[sport]
    order = 0

    def map_steps(nodes: list[dict], path: str) -> list[dict]:
        nonlocal order
        mapped: list[dict] = []
        for index, step in enumerate(nodes):
            step_path = f"{path}[{index}]"
            order += 1
            if step["kind"] == "repeat":
                mapped.append({"type": "RepeatGroupDTO", "stepOrder": order,
                    "stepType": {"stepTypeId": 6, "stepTypeKey": "repeat"},
                    "numberOfIterations": step["repeat_count"], "smartRepeat": False,
                    "endCondition": {"conditionTypeId": 7, "conditionTypeKey": "iterations"},
                    "endConditionValue": float(step["repeat_count"]),
                    "workoutSteps": map_steps(step["steps"], f"{step_path}.steps")})
                continue
            if step["kind"] == "open":
                issues.append({"code": "unsupported_open_step", "path": step_path,
                               "message": "El contrato auditado no define un paso abierto sin condición final."})
                continue
            step_id, step_key = STEP_TYPES[step["kind"]]
            condition = {"seconds": (2, "time"), "meters": (3, "distance"),
                         "repetitions": (10, "reps")}[step["duration_type"]]
            if sport == "strength" and step["kind"] == "recovery":
                step_id, step_key = 5, "rest"
            dto = {"type": "ExecutableStepDTO", "stepOrder": order,
                   "stepType": {"stepTypeId": step_id, "stepTypeKey": step_key},
                   "endCondition": {"conditionTypeId": condition[0], "conditionTypeKey": condition[1]},
                   "endConditionValue": float(step["duration_value"])}
            if step.get("notes"):
                dto["description"] = step["notes"]
            if sport == "strength" and step["kind"] == "interval":
                if not step.get("category") or not step.get("exercise_name"):
                    issues.append({"code": "missing_strength_exercise", "path": step_path,
                                   "message": "Garmin requiere category y exercise_name en cada ejercicio de fuerza."})
                    continue
                dto["category"] = step["category"]
                dto["exerciseName"] = step["exercise_name"]
            target = step.get("target")
            if not target:
                dto["targetType"] = {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target"}
            elif target["type"] == "heart_rate_bpm":
                dto["targetType"] = {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone"}
                dto["targetValueOne"], dto["targetValueTwo"] = target["minimum"], target["maximum"]
            elif target["type"] == "heart_rate_zone":
                match = re.fullmatch(r"(?:z|zone\s*)?([1-5])", target["zone_name"].strip(), re.IGNORECASE)
                if not match:
                    issues.append({"code": "unsupported_zone_name", "path": step_path + ".target.zone_name",
                                   "message": "Garmin requiere el número de zona 1–5; usa un nombre como Z2/Zone 2 y decláralo en el perfil."})
                else:
                    dto["targetType"] = {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone"}
                    dto["zoneNumber"] = int(match.group(1))
            elif target["type"] == "power_watts" and sport in ("road_cycling", "mountain_biking"):
                dto["targetType"] = {"workoutTargetTypeId": 6, "workoutTargetTypeKey": "power.between"}
                dto["targetValueOne"], dto["targetValueTwo"] = target["minimum"], target["maximum"]
            elif target["type"] == "power_percent_ftp" and sport in ("road_cycling", "mountain_biking"):
                dto["targetType"] = {"workoutTargetTypeId": 2, "workoutTargetTypeKey": "power.zone"}
                dto["targetValueOne"], dto["targetValueTwo"] = target["minimum"], target["maximum"]
                dto["targetValueUnit"] = {"unitKey": "percent"}
            elif target["type"] == "pace_seconds_per_km" and sport == "running":
                dto["targetType"] = {"workoutTargetTypeId": 6, "workoutTargetTypeKey": "pace.zone"}
                dto["targetValueOne"] = 1000 / target["maximum"]
                dto["targetValueTwo"] = 1000 / target["minimum"]
            else:
                issues.append({"code": "unsupported_target", "path": step_path + ".target",
                               "message": f"El objetivo {target['type']} no tiene mapping auditado para {sport}."})
                continue
            mapped.append(dto)
        return mapped

    mapped_steps = map_steps(steps, "steps")
    if issues:
        return None, issues
    sport_dto = {"sportTypeId": sport_id, "sportTypeKey": sport_key}
    return {"workoutName": name, "sportType": sport_dto,
            "workoutSegments": [{"segmentOrder": 1, "sportType": sport_dto,
                                 "workoutSteps": mapped_steps}]}, []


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
        elif step.get("duration_type") == "repetitions":
            flags.append({"code": "duration_unknown", "path": step_path,
                          "message": "Las repeticiones están definidas, pero no la duración de cada una."})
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
            incompatible = db.scalar(select(PlannedSession.id).where(
                PlannedSession.workout_id == workout_id,
                PlannedSession.account_id == account_id,
                PlannedSession.sport != payload.sport,
            ))
            if incompatible is not None:
                raise HTTPException(status_code=409, detail="Desvincula las sesiones incompatibles antes de cambiar la disciplina")
            db.add(WorkoutRevision(workout_id=row.id, account_id=account_id, revision=row.revision,
                                   snapshot_json=_snapshot(row), changed_at=now))
            row.name, row.sport = payload.name, payload.sport
            row.definition_json = {"steps": [step.model_dump(mode="json") for step in payload.steps]}
            row.revision += 1
            row.updated_at = now
        return {"workout": _as_dict(row), "external_effect": False}

    @router.delete("/{workout_id}")
    def delete_workout(workout_id: str) -> dict:
        now = datetime.now(timezone.utc)
        with sessions.begin() as db:
            row = _owned(db, account_id, workout_id)
            linked_sessions = db.scalars(select(PlannedSession).where(
                PlannedSession.workout_id == workout_id, PlannedSession.account_id == account_id,
            )).all()
            for planned in linked_sessions:
                db.add(PlannedSessionRevision(
                    session_id=planned.id, plan_id=planned.plan_id, account_id=account_id,
                    revision=planned.revision,
                    snapshot_json={
                        "id": planned.id, "plan_id": planned.plan_id, "title": planned.title,
                        "sport": planned.sport, "local_date": planned.local_date.isoformat(),
                        "start_time": planned.start_time.isoformat(timespec="minutes") if planned.start_time else None,
                        "duration_minutes": planned.duration_minutes, "status": planned.status,
                        "notes": planned.notes, "matched_activity_id": planned.matched_activity_id,
                        "workout_id": planned.workout_id, "source": planned.source,
                        "revision": planned.revision,
                        "created_at": planned.created_at.isoformat(), "updated_at": planned.updated_at.isoformat(),
                    },
                    changed_at=now,
                ))
                planned.workout_id = None
                planned.revision += 1
                planned.updated_at = now
                plan = db.get(TrainingPlan, planned.plan_id)
                if plan is not None:
                    plan.revision += 1
                    plan.updated_at = now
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
            garmin_dto, translation_issues = _garmin_preview(row.name, row.sport, steps)
            issues.extend(translation_issues)
            duration_seconds, flags = _duration_preview(steps)
            preview_dto = garmin_dto if not issues else None
            preview_hash = None
            if preview_dto is not None:
                canonical = json.dumps(preview_dto, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                preview_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            return {"workout_id": row.id, "revision": row.revision, "valid": not issues,
                    "issues": issues, "flags": flags, "known_duration_seconds": duration_seconds,
                    "duration_complete": not flags, "steps": steps,
                    "garmin_translation": "preview_ready" if preview_dto else "blocked",
                    "garmin_dto_preview": preview_dto, "preview_hash": preview_hash,
                    "external_effect": False}

    return router
