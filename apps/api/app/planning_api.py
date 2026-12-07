"""Local planning API, intentionally isolated from GarminGateway and activities."""

from datetime import date, datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from pydantic import ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, load_only, sessionmaker

from .persistence.models import (
    Activity, AthleteProfile, ExerciseExecutionLog, PlannedExercise, PlannedSession,
    PlannedSessionRevision, TrainingPlan, Workout,
)
from .plan_engine import PlanProposalPreviewRequest, preview_plan_proposal
from .planned_exercises import ExerciseCreate, ExerciseReorder, ExerciseUpdate
from .training_plan import PlanCreate, PlannedSessionCreate, PlannedSessionUpdate, PlanUpdate


def _utc_iso(value: datetime) -> str:
    aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return aware.isoformat()


def _session_dict(row: PlannedSession) -> dict:
    return {
        "id": row.id,
        "plan_id": row.plan_id,
        "title": row.title,
        "sport": row.sport,
        "local_date": row.local_date.isoformat(),
        "start_time": row.start_time.isoformat(timespec="minutes") if row.start_time else None,
        "duration_minutes": row.duration_minutes,
        "status": row.status,
        "notes": row.notes,
        "matched_activity_id": row.matched_activity_id,
        "workout_id": row.workout_id,
        "source": row.source,
        "revision": row.revision,
        "created_at": _utc_iso(row.created_at),
        "updated_at": _utc_iso(row.updated_at),
    }


def _exercise_dict(row: PlannedExercise) -> dict:
    return {
        "id": row.id, "session_id": row.session_id, "ordinal": row.ordinal,
        "name": row.name, "body_region": row.body_region, "instructions": row.instructions,
        "sets": row.sets, "repetitions": row.repetitions, "load_kg": row.load_kg,
        "duration_seconds": row.duration_seconds, "rest_seconds": row.rest_seconds,
        "source": row.source, "created_at": _utc_iso(row.created_at), "updated_at": _utc_iso(row.updated_at),
    }


def _exercise_session(db: Session, account_id: str, plan_id: str, session_id: str) -> PlannedSession:
    session = _owned_session(db, account_id, plan_id, session_id)
    if session.sport not in {"strength", "mobility"}:
        raise HTTPException(status_code=409, detail="Los ejercicios locales solo aplican a fuerza y movilidad")
    return session


def _plan_dict(row: TrainingPlan, session_count: int | None = None) -> dict:
    result = {
        "id": row.id,
        "name": row.name,
        "goal": row.goal,
        "start_date": row.start_date.isoformat(),
        "end_date": row.end_date.isoformat(),
        "status": row.status,
        "source": row.source,
        "revision": row.revision,
        "created_at": _utc_iso(row.created_at),
        "updated_at": _utc_iso(row.updated_at),
    }
    if session_count is not None:
        result["session_count"] = session_count
    return result


def _owned_plan(db: Session, account_id: str, plan_id: str) -> TrainingPlan:
    row = db.scalar(select(TrainingPlan).where(
        TrainingPlan.id == plan_id, TrainingPlan.account_id == account_id,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="Plan no encontrado")
    return row


def _owned_session(db: Session, account_id: str, plan_id: str, session_id: str) -> PlannedSession:
    row = db.scalar(select(PlannedSession).where(
        PlannedSession.id == session_id,
        PlannedSession.plan_id == plan_id,
        PlannedSession.account_id == account_id,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="Sesión planificada no encontrada")
    return row


def _validate_session(payload: dict) -> PlannedSessionCreate:
    try:
        return PlannedSessionCreate.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=exc.errors(include_url=False, include_input=False, include_context=False),
        ) from exc


def _ensure_activity(db: Session, account_id: str, activity_id: str | None) -> None:
    if activity_id is None:
        return
    exists = db.scalar(select(Activity.id).where(
        Activity.account_id == account_id, Activity.external_id == activity_id,
    ))
    if exists is None:
        raise HTTPException(status_code=422, detail="La actividad vinculada no pertenece a la cuenta")


def _ensure_workout(db: Session, account_id: str, workout_id: str | None, sport: str | None) -> None:
    if workout_id is None:
        return
    workout = db.scalar(select(Workout).where(
        Workout.id == workout_id, Workout.account_id == account_id,
    ))
    if workout is None:
        raise HTTPException(status_code=422, detail="El workout vinculado no pertenece a la cuenta")
    if sport is None or workout.sport != sport:
        raise HTTPException(status_code=422, detail="La disciplina del workout debe coincidir con la sesión")


def _ensure_in_plan(plan: TrainingPlan, local_date: date) -> None:
    if local_date < plan.start_date or local_date > plan.end_date:
        raise HTTPException(status_code=422, detail="La sesión debe quedar dentro del rango del plan")


def _snapshot(row: PlannedSession) -> dict:
    return _session_dict(row)


def _record_revision(db: Session, row: PlannedSession, changed_at: datetime) -> None:
    db.add(PlannedSessionRevision(
        session_id=row.id,
        plan_id=row.plan_id,
        account_id=row.account_id,
        revision=row.revision,
        snapshot_json=_snapshot(row),
        changed_at=changed_at,
    ))


def create_planning_router(
    sessions: sessionmaker[Session], account_id: str, zone: ZoneInfo,
    activity_source: str = "garmin_activity_summary",
) -> APIRouter:
    router = APIRouter(prefix="/api/plans", tags=["planning"])

    @router.post("/proposals/preview")
    def preview_proposal(payload: PlanProposalPreviewRequest) -> dict:
        history_start = payload.start_date - timedelta(days=28)
        history_end = payload.start_date - timedelta(days=1)
        end_date = payload.start_date + timedelta(days=payload.weeks * 7 - 1)
        with sessions() as db:
            profile = db.get(AthleteProfile, account_id)
            activity_rows = db.scalars(select(Activity).where(
                Activity.account_id == account_id,
                Activity.local_date >= history_start,
                Activity.local_date <= history_end,
            ).options(load_only(Activity.local_date, Activity.sport, Activity.duration_s))).all()
            execution_rows = db.scalars(select(ExerciseExecutionLog).where(
                ExerciseExecutionLog.account_id == account_id,
                ExerciseExecutionLog.local_date >= history_start,
                ExerciseExecutionLog.local_date <= history_end,
                ExerciseExecutionLog.activity_external_id.is_(None),
            ).options(load_only(ExerciseExecutionLog.local_date, ExerciseExecutionLog.sport))).all()
            occupied_dates = set(db.scalars(select(PlannedSession.local_date).where(
                PlannedSession.account_id == account_id,
                PlannedSession.local_date >= payload.start_date,
                PlannedSession.local_date <= end_date,
            )).all())
            result = preview_plan_proposal(
                start_date=payload.start_date,
                weeks=payload.weeks,
                profile=profile.profile_json if profile else None,
                profile_updated_at=profile.updated_at.isoformat() if profile else None,
                activities=[{"local_date": row.local_date, "sport": row.sport,
                             "duration_seconds": row.duration_s, "source": activity_source} for row in activity_rows] + [
                                 {"local_date": row.local_date, "sport": row.sport,
                                  "duration_seconds": None, "source": "manual_execution_log"}
                                 for row in execution_rows],
                occupied_dates=occupied_dates,
                recovery_rest_dates=set(payload.recovery_rest_dates),
            )
        return {"timezone": zone.key, **result}

    @router.get("")
    def list_plans(
        from_date: date | None = None,
        to_date: date | None = None,
        limit: int = Query(default=50, ge=1, le=100),
    ) -> dict:
        if from_date and to_date and from_date > to_date:
            raise HTTPException(status_code=422, detail="La fecha inicial supera la fecha final")
        with sessions() as db:
            filters = [TrainingPlan.account_id == account_id]
            if from_date:
                filters.append(TrainingPlan.end_date >= from_date)
            if to_date:
                filters.append(TrainingPlan.start_date <= to_date)
            rows = db.scalars(select(TrainingPlan).where(*filters).order_by(
                TrainingPlan.start_date, TrainingPlan.created_at,
            ).limit(limit)).all()
            counts = dict(db.execute(select(
                PlannedSession.plan_id, func.count(PlannedSession.id),
            ).where(
                PlannedSession.account_id == account_id,
                PlannedSession.plan_id.in_([row.id for row in rows]),
            ).group_by(PlannedSession.plan_id)).all()) if rows else {}
            return {"timezone": zone.key, "plans": [_plan_dict(row, counts.get(row.id, 0)) for row in rows]}

    @router.post("", status_code=201)
    def create_plan(payload: PlanCreate) -> dict:
        now = datetime.now(timezone.utc)
        row = TrainingPlan(
            id=str(uuid4()), account_id=account_id, source="manual", revision=1,
            created_at=now, updated_at=now, **payload.model_dump(),
        )
        with sessions.begin() as db:
            db.add(row)
        return {"timezone": zone.key, "plan": _plan_dict(row, 0)}

    @router.get("/{plan_id}")
    def get_plan(plan_id: str) -> dict:
        with sessions() as db:
            row = _owned_plan(db, account_id, plan_id)
            planned = db.scalars(select(PlannedSession).where(
                PlannedSession.plan_id == plan_id, PlannedSession.account_id == account_id,
            ).order_by(PlannedSession.local_date, PlannedSession.start_time, PlannedSession.created_at)).all()
            return {"timezone": zone.key, "plan": _plan_dict(row, len(planned)), "sessions": [_session_dict(item) for item in planned]}

    @router.patch("/{plan_id}")
    def update_plan(plan_id: str, payload: PlanUpdate) -> dict:
        changes = payload.model_dump(exclude_unset=True)
        with sessions.begin() as db:
            row = _owned_plan(db, account_id, plan_id)
            merged = {
                "name": changes.get("name", row.name), "goal": changes.get("goal", row.goal),
                "start_date": changes.get("start_date", row.start_date),
                "end_date": changes.get("end_date", row.end_date),
                "status": changes.get("status", row.status),
            }
            try:
                validated = PlanCreate.model_validate(merged)
            except ValidationError as exc:
                raise HTTPException(
                    status_code=422,
                    detail=exc.errors(include_url=False, include_input=False, include_context=False),
                ) from exc
            outside = db.scalar(select(PlannedSession.id).where(
                PlannedSession.plan_id == plan_id,
                PlannedSession.account_id == account_id,
                (PlannedSession.local_date < validated.start_date) | (PlannedSession.local_date > validated.end_date),
            ))
            if outside is not None:
                raise HTTPException(status_code=409, detail="Mueve las sesiones antes de reducir el rango del plan")
            for field, value in validated.model_dump().items():
                setattr(row, field, value)
            row.revision += 1
            row.updated_at = datetime.now(timezone.utc)
        return get_plan(plan_id)

    @router.delete("/{plan_id}")
    def delete_plan(plan_id: str) -> dict:
        with sessions.begin() as db:
            _owned_plan(db, account_id, plan_id)
            session_ids = select(PlannedSession.id).where(
                PlannedSession.plan_id == plan_id, PlannedSession.account_id == account_id,
            )
            db.execute(update(ExerciseExecutionLog).where(
                ExerciseExecutionLog.account_id == account_id,
                ExerciseExecutionLog.planned_session_id.in_(session_ids),
            ).values(planned_session_id=None))
            db.execute(delete(PlannedSessionRevision).where(
                PlannedSessionRevision.plan_id == plan_id, PlannedSessionRevision.account_id == account_id,
            ))
            db.execute(delete(PlannedSession).where(
                PlannedSession.plan_id == plan_id, PlannedSession.account_id == account_id,
            ))
            db.execute(delete(TrainingPlan).where(
                TrainingPlan.id == plan_id, TrainingPlan.account_id == account_id,
            ))
        return {"deleted": plan_id, "external_effect": False}

    @router.post("/{plan_id}/sessions", status_code=201)
    def create_session(plan_id: str, payload: PlannedSessionCreate) -> dict:
        now = datetime.now(timezone.utc)
        with sessions.begin() as db:
            plan = _owned_plan(db, account_id, plan_id)
            _ensure_in_plan(plan, payload.local_date)
            _ensure_activity(db, account_id, payload.matched_activity_id)
            _ensure_workout(db, account_id, payload.workout_id, payload.sport)
            row = PlannedSession(
                id=str(uuid4()), plan_id=plan_id, account_id=account_id,
                source="manual", revision=1, created_at=now, updated_at=now,
                **payload.model_dump(),
            )
            db.add(row)
            plan.revision += 1
            plan.updated_at = now
        return {"timezone": zone.key, "session": _session_dict(row)}

    @router.patch("/{plan_id}/sessions/{session_id}")
    def update_session(plan_id: str, session_id: str, payload: PlannedSessionUpdate) -> dict:
        changes = payload.model_dump(exclude_unset=True)
        now = datetime.now(timezone.utc)
        with sessions.begin() as db:
            plan = _owned_plan(db, account_id, plan_id)
            row = _owned_session(db, account_id, plan_id, session_id)
            merged = {
                "title": changes.get("title", row.title), "sport": changes.get("sport", row.sport),
                "local_date": changes.get("local_date", row.local_date),
                "start_time": changes.get("start_time", row.start_time),
                "duration_minutes": changes.get("duration_minutes", row.duration_minutes),
                "status": changes.get("status", row.status), "notes": changes.get("notes", row.notes),
                "matched_activity_id": changes.get("matched_activity_id", row.matched_activity_id),
                "workout_id": changes.get("workout_id", row.workout_id),
            }
            validated = _validate_session(merged)
            _ensure_in_plan(plan, validated.local_date)
            _ensure_activity(db, account_id, validated.matched_activity_id)
            _ensure_workout(db, account_id, validated.workout_id, validated.sport)
            if validated.sport != row.sport or validated.status != "completed":
                db.execute(update(ExerciseExecutionLog).where(
                    ExerciseExecutionLog.account_id == account_id,
                    ExerciseExecutionLog.planned_session_id == session_id,
                ).values(planned_session_id=None))
            _record_revision(db, row, now)
            for field, value in validated.model_dump().items():
                setattr(row, field, value)
            row.revision += 1
            row.updated_at = now
            plan.revision += 1
            plan.updated_at = now
        return {"timezone": zone.key, "session": _session_dict(row)}

    @router.delete("/{plan_id}/sessions/{session_id}")
    def delete_session(plan_id: str, session_id: str) -> dict:
        now = datetime.now(timezone.utc)
        with sessions.begin() as db:
            plan = _owned_plan(db, account_id, plan_id)
            row = _owned_session(db, account_id, plan_id, session_id)
            _record_revision(db, row, now)
            db.execute(update(ExerciseExecutionLog).where(
                ExerciseExecutionLog.account_id == account_id,
                ExerciseExecutionLog.planned_session_id == session_id,
            ).values(planned_session_id=None))
            db.delete(row)
            plan.revision += 1
            plan.updated_at = now
        return {"deleted": session_id, "external_effect": False}

    @router.get("/{plan_id}/sessions/{session_id}/revisions")
    def session_revisions(plan_id: str, session_id: str) -> dict:
        with sessions() as db:
            _owned_plan(db, account_id, plan_id)
            rows = db.scalars(select(PlannedSessionRevision).where(
                PlannedSessionRevision.plan_id == plan_id,
                PlannedSessionRevision.session_id == session_id,
                PlannedSessionRevision.account_id == account_id,
            ).order_by(PlannedSessionRevision.revision)).all()
            current = db.scalar(select(PlannedSession).where(
                PlannedSession.id == session_id,
                PlannedSession.plan_id == plan_id,
                PlannedSession.account_id == account_id,
            ))
            if not rows and current is None:
                raise HTTPException(status_code=404, detail="Sesión planificada no encontrada")
            return {
                "session_id": session_id,
                "revisions": [{"revision": row.revision, "changed_at": _utc_iso(row.changed_at), "snapshot": row.snapshot_json} for row in rows],
                "current": _session_dict(current) if current else None,
            }

    @router.get("/{plan_id}/sessions/{session_id}/exercises")
    def list_exercises(plan_id: str, session_id: str) -> dict:
        with sessions() as db:
            _exercise_session(db, account_id, plan_id, session_id)
            rows = db.scalars(select(PlannedExercise).where(
                PlannedExercise.account_id == account_id,
                PlannedExercise.session_id == session_id,
            ).order_by(PlannedExercise.ordinal, PlannedExercise.created_at, PlannedExercise.id)).all()
            return {"timezone": zone.key, "session_id": session_id, "exercises": [_exercise_dict(row) for row in rows]}

    @router.post("/{plan_id}/sessions/{session_id}/exercises", status_code=201)
    def create_exercise(plan_id: str, session_id: str, payload: ExerciseCreate) -> dict:
        now = datetime.now(timezone.utc)
        values = payload.model_dump(exclude={"ordinal"})
        with sessions.begin() as db:
            _exercise_session(db, account_id, plan_id, session_id)
            count = db.scalar(select(func.count(PlannedExercise.id)).where(
                PlannedExercise.account_id == account_id, PlannedExercise.session_id == session_id,
            )) or 0
            ordinal = payload.ordinal if payload.ordinal is not None else count
            duplicate = db.scalar(select(PlannedExercise.id).where(
                PlannedExercise.account_id == account_id, PlannedExercise.session_id == session_id,
                PlannedExercise.ordinal == ordinal,
            ))
            if duplicate is not None:
                raise HTTPException(status_code=409, detail="Ya existe un ejercicio en esa posición")
            row = PlannedExercise(
                id=str(uuid4()), account_id=account_id, session_id=session_id, ordinal=ordinal,
                source="manual", created_at=now, updated_at=now, **values,
            )
            db.add(row)
        return {"timezone": zone.key, "exercise": _exercise_dict(row)}

    @router.get("/{plan_id}/sessions/{session_id}/exercises/{exercise_id}")
    def get_exercise(plan_id: str, session_id: str, exercise_id: str) -> dict:
        with sessions() as db:
            _exercise_session(db, account_id, plan_id, session_id)
            row = db.scalar(select(PlannedExercise).where(
                PlannedExercise.id == exercise_id, PlannedExercise.account_id == account_id,
                PlannedExercise.session_id == session_id,
            ))
            if row is None:
                raise HTTPException(status_code=404, detail="Ejercicio no encontrado")
            return {"timezone": zone.key, "exercise": _exercise_dict(row)}

    @router.patch("/{plan_id}/sessions/{session_id}/exercises/{exercise_id}")
    def update_exercise(plan_id: str, session_id: str, exercise_id: str, payload: ExerciseUpdate) -> dict:
        with sessions.begin() as db:
            _exercise_session(db, account_id, plan_id, session_id)
            row = db.scalar(select(PlannedExercise).where(
                PlannedExercise.id == exercise_id, PlannedExercise.account_id == account_id,
                PlannedExercise.session_id == session_id,
            ))
            if row is None:
                raise HTTPException(status_code=404, detail="Ejercicio no encontrado")
            changes = payload.model_dump(exclude_unset=True)
            if "ordinal" in changes and changes["ordinal"] is not None:
                duplicate = db.scalar(select(PlannedExercise.id).where(
                    PlannedExercise.account_id == account_id, PlannedExercise.session_id == session_id,
                    PlannedExercise.ordinal == changes["ordinal"], PlannedExercise.id != exercise_id,
                ))
                if duplicate is not None:
                    raise HTTPException(status_code=409, detail="Ya existe un ejercicio en esa posición")
            for field, value in changes.items():
                setattr(row, field, value)
            row.updated_at = datetime.now(timezone.utc)
        return {"timezone": zone.key, "exercise": _exercise_dict(row)}

    @router.delete("/{plan_id}/sessions/{session_id}/exercises/{exercise_id}")
    def delete_exercise(plan_id: str, session_id: str, exercise_id: str) -> dict:
        with sessions.begin() as db:
            _exercise_session(db, account_id, plan_id, session_id)
            row = db.scalar(select(PlannedExercise).where(
                PlannedExercise.id == exercise_id, PlannedExercise.account_id == account_id,
                PlannedExercise.session_id == session_id,
            ))
            if row is None:
                raise HTTPException(status_code=404, detail="Ejercicio no encontrado")
            db.delete(row)
        return {"deleted": exercise_id, "external_effect": False}

    @router.put("/{plan_id}/sessions/{session_id}/exercises/reorder")
    def reorder_exercises(plan_id: str, session_id: str, payload: ExerciseReorder) -> dict:
        with sessions.begin() as db:
            _exercise_session(db, account_id, plan_id, session_id)
            rows = db.scalars(select(PlannedExercise).where(
                PlannedExercise.account_id == account_id, PlannedExercise.session_id == session_id,
            )).all()
            by_id = {row.id: row for row in rows}
            if set(payload.exercise_ids) != set(by_id):
                raise HTTPException(status_code=422, detail="Incluye cada ejercicio de la sesión exactamente una vez")
            now = datetime.now(timezone.utc)
            for ordinal, exercise_id in enumerate(payload.exercise_ids):
                by_id[exercise_id].ordinal = ordinal
                by_id[exercise_id].updated_at = now
            ordered = [by_id[exercise_id] for exercise_id in payload.exercise_ids]
        return {"timezone": zone.key, "session_id": session_id, "exercises": [_exercise_dict(row) for row in ordered]}

    return router
