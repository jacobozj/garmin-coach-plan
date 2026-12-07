"""Durable weekly plan review proposals with explicit approval."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only, sessionmaker

from .persistence.models import (
    Activity, AthleteProfile, ExerciseExecutionLog, PlanReviewJob, PlanReviewSchedule,
    PlannedSession, PlannedSessionRevision, TrainingPlan,
)
from .plan_engine import preview_plan_proposal


class StalePlanRevision(Exception):
    pass


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return aware.isoformat()


def _job_dict(row: PlanReviewJob) -> dict:
    return {
        "id": row.id, "plan_id": row.plan_id, "week_start": row.week_start.isoformat(),
        "state": row.state, "baseline_revision": row.baseline_revision,
        "input_fingerprint": row.input_fingerprint, "proposal": row.proposal_json,
        "last_error_code": row.last_error_code,
        "created_at": _utc_iso(row.created_at), "updated_at": _utc_iso(row.updated_at),
        "started_at": _utc_iso(row.started_at), "finished_at": _utc_iso(row.finished_at),
        "decided_at": _utc_iso(row.decided_at),
    }


def _monday(value: date) -> date:
    return value - timedelta(days=value.weekday())


class PlanReviewService:
    def __init__(self, sessions: sessionmaker[Session], account_id: str, activity_source: str):
        self.sessions = sessions
        self.account_id = account_id
        self.activity_source = activity_source

    def create_job(self, plan_id: str, week_start: date, dedupe_key: str) -> tuple[dict, bool]:
        if week_start.weekday() != 0:
            raise ValueError("La semana debe iniciar un lunes")
        now = _utc_now()
        with self.sessions.begin() as db:
            plan = db.scalar(select(TrainingPlan).where(
                TrainingPlan.id == plan_id, TrainingPlan.account_id == self.account_id,
            ))
            if plan is None:
                raise LookupError("plan_not_found")
            existing = db.scalar(select(PlanReviewJob).where(
                PlanReviewJob.account_id == self.account_id,
                PlanReviewJob.dedupe_key == dedupe_key,
            ))
            if existing is not None:
                if existing.plan_id != plan_id:
                    raise ValueError("La clave de revisión ya pertenece a otro plan")
                return _job_dict(existing), False
            week_end = week_start + timedelta(days=6)
            if week_start < plan.start_date or week_end > plan.end_date:
                raise ValueError("La semana de revisión debe quedar dentro del rango del plan")
            row = PlanReviewJob(
                id=str(uuid4()), account_id=self.account_id, plan_id=plan_id,
                week_start=week_start, dedupe_key=dedupe_key, state="queued",
                baseline_revision=plan.revision, input_fingerprint=None, proposal_json=None,
                last_error_code=None, created_at=now, updated_at=now,
                started_at=None, finished_at=None, decided_at=None,
            )
            db.add(row)
            db.flush()
            return _job_dict(row), True

    def queued_ids(self) -> list[str]:
        with self.sessions() as db:
            return list(db.scalars(select(PlanReviewJob.id).where(
                PlanReviewJob.account_id == self.account_id,
                PlanReviewJob.state == "queued",
            ).order_by(PlanReviewJob.created_at)))

    def recover_interrupted(self) -> list[str]:
        now = _utc_now()
        with self.sessions.begin() as db:
            rows = db.scalars(select(PlanReviewJob).where(
                PlanReviewJob.account_id == self.account_id,
                PlanReviewJob.state == "running",
            )).all()
            for row in rows:
                row.state = "queued"
                row.updated_at = now
        return [row.id for row in rows]

    def queue_due_scheduled(self, now_utc: datetime | None = None) -> list[str]:
        instant = now_utc or _utc_now()
        queued = []
        with self.sessions() as db:
            schedules = db.scalars(select(PlanReviewSchedule).where(
                PlanReviewSchedule.account_id == self.account_id,
                PlanReviewSchedule.enabled.is_(True), PlanReviewSchedule.paused.is_(False),
            )).all()
            config = [(row.plan_id, row.weekday, row.local_time, row.timezone) for row in schedules]
        for plan_id, weekday, local_time, timezone_name in config:
            local_now = instant.astimezone(ZoneInfo(timezone_name))
            if local_now.weekday() != weekday or local_now.time().replace(tzinfo=None) < local_time:
                continue
            week_start = _monday(local_now.date()) + timedelta(days=7)
            key = f"scheduled:{plan_id}:{week_start.isoformat()}"
            try:
                job, created = self.create_job(plan_id, week_start, key)
            except (LookupError, ValueError):
                continue  # A plan ending before the target week has no review to schedule.
            if created:
                queued.append(job["id"])
        return queued

    def run_job(self, job_id: str) -> dict | None:
        now = _utc_now()
        with self.sessions.begin() as db:
            job = db.scalar(select(PlanReviewJob).where(
                PlanReviewJob.id == job_id, PlanReviewJob.account_id == self.account_id,
            ))
            if job is None or job.state != "queued":
                return _job_dict(job) if job else None
            job.state = "running"
            job.started_at = now
            job.updated_at = now
            plan_id, week_start, baseline_revision = job.plan_id, job.week_start, job.baseline_revision

        try:
            proposal = self._build_proposal(plan_id, week_start, baseline_revision)
            with self.sessions.begin() as db:
                job = db.scalar(select(PlanReviewJob).where(
                    PlanReviewJob.id == job_id, PlanReviewJob.account_id == self.account_id,
                ))
                if job is None or job.state != "running":
                    return _job_dict(job) if job else None
                job.proposal_json = proposal
                job.input_fingerprint = proposal["input_fingerprint"]
                has_changes = any(item["action"] in {"add", "update"} for item in proposal["changes"])
                job.state = "pending_approval" if has_changes else (
                    "needs_input" if proposal["plan_engine"]["status"] == "needs_input" else "no_changes"
                )
                job.finished_at = _utc_now()
                job.updated_at = job.finished_at
                return _job_dict(job)
        except StalePlanRevision:
            with self.sessions.begin() as db:
                job = db.get(PlanReviewJob, job_id)
                if job and job.state == "running":
                    job.state = "stale"
                    job.last_error_code = "plan_changed_before_review"
                    job.finished_at = _utc_now()
                    job.updated_at = job.finished_at
                    return _job_dict(job)
            return None
        except Exception:
            with self.sessions.begin() as db:
                job = db.get(PlanReviewJob, job_id)
                if job and job.state == "running":
                    job.state = "failed"
                    job.last_error_code = "proposal_generation_failed"
                    job.finished_at = _utc_now()
                    job.updated_at = job.finished_at
                    return _job_dict(job)
            return None

    def _build_proposal(self, plan_id: str, week_start: date, baseline_revision: int) -> dict:
        history_start = week_start - timedelta(days=28)
        history_end = week_start - timedelta(days=1)
        week_end = week_start + timedelta(days=6)
        with self.sessions() as db:
            plan = db.scalar(select(TrainingPlan).where(
                TrainingPlan.id == plan_id, TrainingPlan.account_id == self.account_id,
            ))
            if plan is None:
                raise LookupError("plan_not_found")
            profile = db.get(AthleteProfile, self.account_id)
            activities = db.scalars(select(Activity).where(
                Activity.account_id == self.account_id,
                Activity.local_date >= history_start, Activity.local_date <= history_end,
            ).options(load_only(Activity.local_date, Activity.sport, Activity.duration_s))).all()
            executions = db.scalars(select(ExerciseExecutionLog).where(
                ExerciseExecutionLog.account_id == self.account_id,
                ExerciseExecutionLog.local_date >= history_start, ExerciseExecutionLog.local_date <= history_end,
                ExerciseExecutionLog.activity_external_id.is_(None),
            ).options(load_only(ExerciseExecutionLog.local_date, ExerciseExecutionLog.sport))).all()
            current_sessions = db.scalars(select(PlannedSession).where(
                PlannedSession.account_id == self.account_id,
                PlannedSession.plan_id == plan_id,
                PlannedSession.local_date >= week_start, PlannedSession.local_date <= week_end,
            ).order_by(PlannedSession.local_date, PlannedSession.created_at)).all()
            plan_revision = plan.revision
        engine = preview_plan_proposal(
            start_date=week_start, weeks=1,
            profile=profile.profile_json if profile else None,
            profile_updated_at=profile.updated_at.isoformat() if profile else None,
            activities=[{"local_date": row.local_date, "sport": row.sport, "duration_seconds": row.duration_s,
                         "source": self.activity_source} for row in activities] + [
                             {"local_date": row.local_date, "sport": row.sport, "duration_seconds": None,
                              "source": "manual_execution_log"} for row in executions],
        )
        if plan_revision != baseline_revision:
            raise StalePlanRevision
        by_date: dict[date, list[PlannedSession]] = {}
        for row in current_sessions:
            by_date.setdefault(row.local_date, []).append(row)
        changes = []
        for proposed in engine["calendar"]:
            if proposed["kind"] != "session":
                continue
            day = date.fromisoformat(proposed["date"])
            existing = by_date.get(day, [])
            if len(existing) > 1:
                changes.append({"action": "unchanged", "date": day.isoformat(),
                                "reason_code": "multiple_existing_sessions",
                                "reason": "Hay varias sesiones este día; revísalas manualmente antes de cambiarlo."})
                continue
            if existing and existing[0].status in {"completed", "rest", "postponed"}:
                changes.append({"action": "unchanged", "date": day.isoformat(),
                                "session_id": existing[0].id, "reason_code": "protected_session_status",
                                "reason": f"La sesión está en estado {existing[0].status} y se conserva."})
                continue
            before = existing[0] if existing else None
            if before is not None and before.sport != proposed["sport"]:
                changes.append({"action": "unchanged", "date": day.isoformat(),
                                "session_id": before.id, "reason_code": "discipline_change_requires_manual_review",
                                "reason": "La disciplina propuesta es distinta; se conserva la sesión y sus ejercicios/workout vinculados."})
                continue
            if before is not None and before.workout_id and before.duration_minutes != proposed["duration_minutes"]:
                changes.append({"action": "unchanged", "date": day.isoformat(),
                                "session_id": before.id,
                                "current": {"local_date": before.local_date.isoformat(), "sport": before.sport,
                                            "duration_minutes": before.duration_minutes, "workout_id": before.workout_id,
                                            "status": before.status},
                                "proposed": {"local_date": day.isoformat(), "sport": proposed["sport"],
                                             "duration_minutes": proposed["duration_minutes"],
                                             "workout_id": before.workout_id},
                                "workout_change": {"before": before.workout_id, "after": before.workout_id,
                                                   "reason": "La sesión tiene un workout vinculado; ambos se conservan para revisión manual."},
                                "reason_code": "linked_workout_requires_manual_review",
                                "reason": "La duración sugerida difiere, pero no se cambia una sesión con workout vinculado automáticamente."})
                continue
            proposed_workout_id = before.workout_id if before and before.sport == proposed["sport"] else None
            after = {
                "local_date": day.isoformat(), "sport": proposed["sport"],
                "duration_minutes": proposed["duration_minutes"],
                "workout_id": proposed_workout_id,
            }
            if before is None:
                action = "add"
            elif (before.sport, before.duration_minutes) == (after["sport"], after["duration_minutes"]):
                continue
            else:
                action = "update"
            changes.append({
                "action": action, "session_id": before.id if before else None,
                "current": ({"local_date": before.local_date.isoformat(), "sport": before.sport,
                             "duration_minutes": before.duration_minutes, "workout_id": before.workout_id,
                             "status": before.status} if before else None),
                "proposed": after,
                "workout_change": {
                    "before": before.workout_id if before else None,
                    "after": proposed_workout_id,
                    "reason": ("Workout mantenido porque la disciplina no cambia." if proposed_workout_id
                               else "No se genera ni publica un workout; cualquier vínculo incompatible se quitaría al aceptar."),
                },
                "reason": proposed["reason"], "reason_code": proposed["reason_code"],
                "evidence": proposed["evidence"],
            })
        return {
            "week_start": week_start.isoformat(), "week_end": week_end.isoformat(),
            "baseline_revision": baseline_revision, "engine_version": engine["engine_version"],
            "input_fingerprint": engine["input_fingerprint"], "plan_engine": engine,
            "changes": changes,
            "summary": {"adds": sum(item["action"] == "add" for item in changes),
                        "updates": sum(item["action"] == "update" for item in changes),
                        "unchanged": sum(item["action"] == "unchanged" for item in changes)},
            "approval_required": True, "external_effect": False,
        }

    def decide(self, job_id: str, decision: str) -> dict:
        if decision not in {"accept", "reject", "cancel"}:
            raise ValueError("Decisión desconocida")
        now = _utc_now()
        stale = False
        with self.sessions.begin() as db:
            job = db.scalar(select(PlanReviewJob).where(
                PlanReviewJob.id == job_id, PlanReviewJob.account_id == self.account_id,
            ))
            if job is None:
                raise LookupError("job_not_found")
            if decision == "cancel":
                if job.state not in {"queued", "running", "pending_approval"}:
                    raise ValueError("Esta revisión ya no se puede cancelar")
                job.state = "cancelled"
                job.decided_at = now
            else:
                if job.state != "pending_approval" or job.proposal_json is None:
                    raise ValueError("Esta propuesta no está pendiente de aprobación")
                if decision == "reject":
                    job.state = "rejected"
                    job.decided_at = now
                else:
                    plan = db.scalar(select(TrainingPlan).where(
                        TrainingPlan.id == job.plan_id, TrainingPlan.account_id == self.account_id,
                    ))
                    if plan is None:
                        raise LookupError("plan_not_found")
                    if plan.revision != job.baseline_revision:
                        job.state = "stale"
                        job.decided_at = now
                        job.updated_at = now
                        stale = True
                    else:
                        self._apply_changes(db, job, plan, now)
                        job.state = "accepted"
                        job.decided_at = now
            job.updated_at = now
            result = _job_dict(job)
        if stale:
            raise ValueError("El plan cambió desde que se creó la propuesta; genera una revisión nueva")
        return result

    def _apply_changes(self, db: Session, job: PlanReviewJob, plan: TrainingPlan, now: datetime) -> None:
        for change in job.proposal_json["changes"]:
            action = change["action"]
            if action == "add":
                proposed = change["proposed"]
                db.add(PlannedSession(
                    id=str(uuid4()), plan_id=plan.id, account_id=self.account_id,
                    title=f"Propuesta: {proposed['sport']}", sport=proposed["sport"],
                    local_date=date.fromisoformat(proposed["local_date"]), start_time=None,
                    duration_minutes=proposed["duration_minutes"], status="planned",
                    notes=change["reason"], matched_activity_id=None, workout_id=None,
                    source="plan_engine", revision=1, created_at=now, updated_at=now,
                ))
            elif action == "update":
                session = db.scalar(select(PlannedSession).where(
                    PlannedSession.id == change["session_id"],
                    PlannedSession.plan_id == plan.id,
                    PlannedSession.account_id == self.account_id,
                ))
                if session is None or session.status not in {"draft", "planned"}:
                    raise ValueError("Una sesión cambió y ya no se puede actualizar con esta propuesta")
                db.add(PlannedSessionRevision(
                    session_id=session.id, plan_id=session.plan_id, account_id=self.account_id,
                    revision=session.revision,
                    snapshot_json={
                        "id": session.id, "plan_id": session.plan_id, "title": session.title,
                        "sport": session.sport, "local_date": session.local_date.isoformat(),
                        "start_time": session.start_time.isoformat(timespec="minutes") if session.start_time else None,
                        "duration_minutes": session.duration_minutes, "status": session.status,
                        "notes": session.notes, "matched_activity_id": session.matched_activity_id,
                        "workout_id": session.workout_id, "source": session.source,
                        "revision": session.revision, "created_at": _utc_iso(session.created_at),
                        "updated_at": _utc_iso(session.updated_at),
                    }, changed_at=now,
                ))
                proposed = change["proposed"]
                session.sport = proposed["sport"]
                session.local_date = date.fromisoformat(proposed["local_date"])
                session.duration_minutes = proposed["duration_minutes"]
                session.workout_id = proposed["workout_id"]
                session.source = "plan_engine"
                session.revision += 1
                session.updated_at = now
        plan.revision += 1
        plan.updated_at = now
