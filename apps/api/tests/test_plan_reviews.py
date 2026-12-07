from datetime import date, datetime, time, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import (
    Activity, AthleteProfile, Base, PlanReviewJob, PlanReviewSchedule,
    PlannedSession, PlannedSessionRevision, TrainingPlan,
)
from apps.api.app.plan_reviews import PlanReviewService


def setup_review_data(tmp_path, include_history=True):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'plan-review.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    plan = TrainingPlan(
        id="review-plan", account_id="demo", name="Plan de prueba", goal="Preparar recorridos",
        start_date=date(2026, 12, 7), end_date=date(2026, 12, 27), status="planned", source="manual",
        revision=1, created_at=datetime(2026, 12, 1), updated_at=datetime(2026, 12, 1),
    )
    with sessions.begin() as db:
        db.add(plan)
        db.add(AthleteProfile(
            account_id="demo", source="user_declared", updated_at=datetime(2026, 12, 1),
            profile_json={
                "goal": "Preparar recorridos",
                "timezone": "America/Bogota",
                "availability": [
                    {"weekday": 0, "available_minutes": 60, "preferred_sports": ["running"]},
                    {"weekday": 5, "available_minutes": 150, "preferred_sports": ["road_cycling"]},
                ],
            },
        ))
        if include_history:
            for index, (offset, sport, duration) in enumerate((
                (28, "running", 2400), (23, "running", 3600),
                (16, "road_biking", 7200), (9, "cycling", 10800),
            )):
                day = date(2026, 12, 14) - timedelta(days=offset)
                db.add(Activity(
                    account_id="demo", external_id=f"review-{index}", name="Sintética",
                    sport=sport, start_utc=datetime.combine(day, time(8)), local_date=day,
                    duration_s=duration, distance_m=None, source_json={}, updated_at=datetime(2026, 12, 1),
                ))
    return sessions


def review_service(sessions):
    return PlanReviewService(sessions, "demo", "synthetic_fixture")


def queue_and_run(service, plan_id="review-plan", key="manual:week-2026-12-14"):
    job, created = service.create_job(plan_id, date(2026, 12, 14), key)
    assert created
    return service.run_job(job["id"])


def test_review_job_handles_empty_week_and_deduplicates(tmp_path):
    sessions = setup_review_data(tmp_path, include_history=False)
    service = review_service(sessions)
    first, created = service.create_job("review-plan", date(2026, 12, 14), "manual:empty-week")
    duplicate, was_created = service.create_job("review-plan", date(2026, 12, 14), "manual:empty-week")

    assert created is True and was_created is False
    assert duplicate["id"] == first["id"]
    result = service.run_job(first["id"])
    assert result["state"] == "needs_input"
    assert result["proposal"]["changes"] == []
    assert result["proposal"]["plan_engine"]["history"]["sufficient"] is False
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(PlanReviewJob)) == 1
        assert db.scalar(select(func.count()).select_from(PlannedSession)) == 0


def test_interrupted_review_job_is_requeued_and_resumed(tmp_path):
    sessions = setup_review_data(tmp_path)
    service = review_service(sessions)
    job, _ = service.create_job("review-plan", date(2026, 12, 14), "manual:resume")
    with sessions.begin() as db:
        row = db.get(PlanReviewJob, job["id"])
        row.state = "running"
    assert service.recover_interrupted() == [job["id"]]
    assert service.run_job(job["id"])["state"] == "pending_approval"


def test_accept_applies_only_reviewed_diff_and_preserves_revision_history(tmp_path):
    sessions = setup_review_data(tmp_path)
    with sessions.begin() as db:
        db.add(PlannedSession(
            id="existing-monday", plan_id="review-plan", account_id="demo", title="Rodaje actual",
            sport="running", local_date=date(2026, 12, 14), start_time=None, duration_minutes=30,
            status="planned", notes="Nota del usuario", matched_activity_id=None, workout_id=None,
            source="manual", revision=1, created_at=datetime(2026, 12, 1), updated_at=datetime(2026, 12, 1),
        ))
    service = review_service(sessions)
    job = queue_and_run(service)
    assert job["state"] == "pending_approval"
    assert job["proposal"]["summary"] == {"adds": 1, "updates": 1, "unchanged": 0}
    assert job["proposal"]["changes"][0]["workout_change"]["after"] is None

    accepted = service.decide(job["id"], "accept")
    assert accepted["state"] == "accepted"
    with sessions() as db:
        rows = db.scalars(select(PlannedSession).order_by(PlannedSession.local_date)).all()
        assert len(rows) == 2
        monday = next(row for row in rows if row.local_date == date(2026, 12, 14))
        saturday = next(row for row in rows if row.local_date == date(2026, 12, 19))
        assert monday.duration_minutes == 25 and monday.revision == 2
        assert monday.notes == "Nota del usuario" and monday.source == "plan_engine"
        assert saturday.duration_minutes == 75 and saturday.source == "plan_engine"
        assert db.scalar(select(func.count()).select_from(PlannedSessionRevision)) == 1
        assert db.get(TrainingPlan, "review-plan").revision == 2


def test_reject_and_cancel_never_change_the_plan(tmp_path):
    sessions = setup_review_data(tmp_path)
    service = review_service(sessions)
    proposal = queue_and_run(service, key="manual:reject")
    rejected = service.decide(proposal["id"], "reject")
    assert rejected["state"] == "rejected"

    queued, _ = service.create_job("review-plan", date(2026, 12, 14), "manual:cancel")
    cancelled = service.decide(queued["id"], "cancel")
    assert cancelled["state"] == "cancelled"
    assert service.run_job(queued["id"])["state"] == "cancelled"
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(PlannedSession)) == 0
        assert db.get(TrainingPlan, "review-plan").revision == 1


def test_review_never_changes_a_session_with_linked_workout(tmp_path):
    sessions = setup_review_data(tmp_path)
    with sessions.begin() as db:
        db.add(PlannedSession(
            id="linked-session", plan_id="review-plan", account_id="demo", title="Workout ya vinculado",
            sport="running", local_date=date(2026, 12, 14), start_time=None, duration_minutes=30,
            status="planned", notes=None, matched_activity_id=None, workout_id="workout-reference",
            source="manual", revision=1, created_at=datetime(2026, 12, 1), updated_at=datetime(2026, 12, 1),
        ))
    service = review_service(sessions)
    job = queue_and_run(service, key="manual:linked")
    change = next(item for item in job["proposal"]["changes"] if item.get("session_id") == "linked-session")

    assert change["action"] == "unchanged"
    assert change["reason_code"] == "linked_workout_requires_manual_review"
    assert change["workout_change"]["before"] == change["workout_change"]["after"] == "workout-reference"


def test_schedule_respects_timezone_pause_and_creates_one_job(tmp_path):
    sessions = setup_review_data(tmp_path)
    service = review_service(sessions)
    with sessions.begin() as db:
        db.add(PlanReviewSchedule(
            account_id="demo", plan_id="review-plan", enabled=True, paused=False,
            weekday=0, local_time=time(9), timezone="America/Bogota",
            updated_at=datetime(2026, 12, 1),
        ))
    now = datetime(2026, 12, 7, 15, 5, tzinfo=timezone.utc)  # Monday 10:05 in Bogotá.
    queued = service.queue_due_scheduled(now)
    assert len(queued) == 1
    assert service.queue_due_scheduled(now) == []
    with sessions.begin() as db:
        schedule = db.get(PlanReviewSchedule, "demo")
        schedule.paused = True
    assert service.queue_due_scheduled(now + timedelta(days=7)) == []


def test_stale_plan_cannot_be_accepted(tmp_path):
    sessions = setup_review_data(tmp_path)
    service = review_service(sessions)
    proposal = queue_and_run(service, key="manual:stale")
    with sessions.begin() as db:
        db.get(TrainingPlan, "review-plan").revision += 1
    with pytest.raises(ValueError, match="El plan cambió"):
        service.decide(proposal["id"], "accept")
    with sessions() as db:
        assert db.get(PlanReviewJob, proposal["id"]).state == "stale"
        assert db.scalar(select(func.count()).select_from(PlannedSession)) == 0


def test_review_schedule_and_manual_approval_api(tmp_path, monkeypatch):
    monkeypatch.setenv("GARMIN_MODE", "demo")
    monkeypatch.setenv("GARMIN_WORKOUT_WRITES_ENABLED", "false")
    sessions = setup_review_data(tmp_path)
    client = TestClient(create_app(DemoGarminGateway(), sessions))
    plan_id = "review-plan"
    schedule = client.put(f"/api/plans/{plan_id}/review-schedule", json={
        "enabled": True, "paused": False, "weekday": 1,
        "local_time": "08:30", "timezone": "America/Bogota",
    })
    assert schedule.status_code == 200
    assert schedule.json()["schedule"]["enabled"] is True

    response = client.post(f"/api/plans/{plan_id}/reviews", json={"week_start": "2026-12-14"})
    assert response.status_code == 202
    job_id = response.json()["review"]["id"]
    job = client.get(f"/api/plans/{plan_id}/reviews/{job_id}").json()["review"]
    assert job["state"] == "pending_approval"
    assert client.post(f"/api/plans/{plan_id}/reviews/{job_id}/reject").json()["review"]["state"] == "rejected"
    assert client.get("/api/plans/another-plan/reviews").status_code == 404
