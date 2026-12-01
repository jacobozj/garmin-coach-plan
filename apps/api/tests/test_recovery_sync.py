import asyncio
from datetime import date, timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select

from apps.api.app.garmin.gateway import GarminUnavailable
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Base, DailyMetric, RecoverySyncJob
from apps.api.app.recovery_sync import RecoverySyncService, recovery_job_dict, sleep_metrics
from apps.api.app.sync import utc_now


def sessions_for(tmp_path, name="recovery.db"):
    sessions = make_session_factory(f"sqlite:///{tmp_path / name}")
    Base.metadata.create_all(sessions.kw["bind"])
    return sessions


def completed_window(sessions, start, end, account_id="demo"):
    now = utc_now()
    with sessions.begin() as db:
        db.add(RecoverySyncJob(
            id=f"completed-{start.isoformat()}", account_id=account_id,
            status="succeeded", start_date=start, end_date=end,
            next_date=end + timedelta(days=1),
            processed_days=(end - start).days + 1, last_error=None,
            created_at=now, updated_at=now,
        ))


def test_missing_and_invalid_sleep_fields_do_not_become_zero():
    assert sleep_metrics(None) == {}
    assert sleep_metrics({"sleep_seconds": None, "sleep_score": True, "resting_heart_rate_bpm": "62"}) == {}
    assert sleep_metrics({"sleep_seconds": 0, "sleep_score": 88, "resting_heart_rate_bpm": 61}) == {
        "sleep_seconds": (0.0, "s"), "sleep_score": (88.0, "score"),
        "resting_heart_rate_bpm": (61.0, "bpm"),
    }
    assert sleep_metrics({"sleep_score": 101, "sleep_seconds": -1}) == {}


def test_recovery_checkpoint_resumes_and_upserts_without_duplicates(tmp_path, monkeypatch):
    class FakeGateway:
        def __init__(self):
            self.calls = []
            self.fail_on_second = True
            self.score = 85

        async def get_sleep_summary(self, day):
            self.calls.append(day)
            if day == date(2026, 11, 2) and self.fail_on_second:
                raise GarminUnavailable("Garmin temporalmente no disponible")
            if day == date(2026, 11, 3):
                return None
            return {"sleep_seconds": 27000, "sleep_score": self.score}

    async def no_sleep(_delay):
        pass

    monkeypatch.setattr("apps.api.app.recovery_sync.asyncio.sleep", no_sleep)
    sessions = sessions_for(tmp_path)
    gateway = FakeGateway()
    sync = RecoverySyncService(sessions, gateway, "demo")
    start, end = date(2026, 11, 1), date(2026, 11, 3)
    job_id = sync.create_or_resume(start, end)
    asyncio.run(sync.run_job(job_id))
    with sessions() as db:
        job = db.get(RecoverySyncJob, job_id)
        assert (job.status, job.next_date, job.processed_days) == ("partial", date(2026, 11, 2), 1)
        assert db.scalar(select(func.count()).select_from(DailyMetric)) == 2

    gateway.fail_on_second = False
    restarted = RecoverySyncService(sessions, gateway, "demo")
    assert restarted.create_or_resume(start, end) == job_id
    asyncio.run(restarted.run_job(job_id))
    with sessions() as db:
        assert recovery_job_dict(db.get(RecoverySyncJob, job_id))["status"] == "succeeded"
        assert db.get(RecoverySyncJob, job_id).processed_days == 3
        assert db.scalar(select(func.count()).select_from(DailyMetric)) == 4
        assert db.scalar(select(func.count()).select_from(DailyMetric).where(DailyMetric.local_date == end)) == 0

    gateway.score = 90
    second_job = restarted.create_or_resume(start, end)
    assert second_job != job_id
    asyncio.run(restarted.run_job(second_job))
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(DailyMetric)) == 4
        assert db.scalar(select(DailyMetric.value).where(
            DailyMetric.local_date == start, DailyMetric.metric_type == "sleep_score",
        )) == 90
        assert db.scalar(select(DailyMetric.source).limit(1)) == "synthetic"


def test_recovery_running_job_requeues_after_restart(tmp_path):
    sessions = sessions_for(tmp_path)
    sync = RecoverySyncService(sessions, object(), "demo")
    job_id = sync.create_or_resume(date(2026, 11, 1), date(2026, 11, 2))
    with sessions.begin() as db:
        db.get(RecoverySyncJob, job_id).status = "running"
    assert RecoverySyncService(sessions, object(), "demo").recover_interrupted() == [job_id]
    with sessions() as db:
        assert db.get(RecoverySyncJob, job_id).status == "queued"


def test_recovery_range_is_bounded(tmp_path):
    sync = RecoverySyncService(sessions_for(tmp_path), object(), "demo")
    with pytest.raises(ValueError):
        sync.create_or_resume(date(2026, 11, 2), date(2026, 11, 1))
    start = date(2026, 9, 1)
    assert sync.create_or_resume(start, start + timedelta(days=89))
    with pytest.raises(ValueError, match="90 días"):
        sync.create_or_resume(start, start + timedelta(days=90))


def test_ninety_day_history_resumes_and_upserts(tmp_path, monkeypatch):
    start = date(2026, 7, 1)
    fail_day = start + timedelta(days=45)

    class HistoricalGateway:
        def __init__(self):
            self.fail = True
            self.value = 70
            self.calls = []

        async def get_sleep_summary(self, day):
            self.calls.append(day)
            if day == fail_day and self.fail:
                raise GarminUnavailable("Garmin temporalmente no disponible")
            return {"sleep_score": self.value}

    async def no_sleep(_delay):
        pass

    monkeypatch.setattr("apps.api.app.recovery_sync.asyncio.sleep", no_sleep)
    sessions = sessions_for(tmp_path, "history.db")
    gateway = HistoricalGateway()
    sync = RecoverySyncService(sessions, gateway, "demo")
    end = start + timedelta(days=89)
    job_id = sync.create_or_resume(start, end)
    asyncio.run(sync.run_job(job_id))
    with sessions() as db:
        job = db.get(RecoverySyncJob, job_id)
        assert (job.status, job.processed_days, job.next_date) == ("partial", 45, fail_day)
        assert db.scalar(select(func.count()).select_from(DailyMetric)) == 45

    gateway.fail = False
    restarted = RecoverySyncService(sessions, gateway, "demo")
    assert restarted.create_or_resume(start, end) == job_id
    asyncio.run(restarted.run_job(job_id))
    with sessions() as db:
        job = db.get(RecoverySyncJob, job_id)
        assert (job.status, job.processed_days) == ("succeeded", 90)
        assert db.scalar(select(func.count()).select_from(DailyMetric)) == 90

    gateway.value = 75
    asyncio.run(restarted.run_job(restarted.create_or_resume(start, end)))
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(DailyMetric)) == 90
        assert db.scalar(select(DailyMetric.value).where(DailyMetric.local_date == start)) == 75


def test_daily_recovery_migration_preserves_existing_activity_jobs(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0003")
    command.upgrade(config, "head")
    sessions = make_session_factory(url)
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(RecoverySyncJob)) == 0
        assert db.scalar(select(func.count()).select_from(DailyMetric)) == 0


def test_older_window_requires_finished_initial_sync_and_stops_at_floor(tmp_path):
    sessions = sessions_for(tmp_path, "older_floor.db")
    sync = RecoverySyncService(sessions, object(), "demo")
    with pytest.raises(ValueError, match="inicial"):
        sync.create_older_window(date(2026, 1, 1))
    sync.create_or_resume(date(2026, 9, 1), date(2026, 11, 29))
    with pytest.raises(ValueError, match="inicial"):
        sync.create_older_window(date(2026, 1, 1))

    with sessions.begin() as db:
        db.scalar(select(RecoverySyncJob)).status = "succeeded"
    assert sync.create_older_window(date(2026, 9, 1)) is None


def test_older_window_is_bounded_and_resumes_partial_checkpoint(tmp_path):
    sessions = sessions_for(tmp_path, "older_resume.db")
    completed_window(sessions, date(2026, 9, 1), date(2026, 11, 29))
    sync = RecoverySyncService(sessions, object(), "demo")
    job_id = sync.create_older_window(date(2026, 6, 1))
    with sessions() as db:
        job = db.get(RecoverySyncJob, job_id)
        assert (job.start_date, job.end_date) == (date(2026, 6, 3), date(2026, 8, 31))
    assert sync.create_older_window(date(2026, 6, 1)) == job_id

    with sessions.begin() as db:
        job = db.get(RecoverySyncJob, job_id)
        job.status = "partial"
        job.next_date = date(2026, 7, 1)
        job.processed_days = 28
        job.last_error = "interrumpida"
    restarted = RecoverySyncService(sessions, object(), "demo")
    assert restarted.create_older_window(date(2026, 6, 1)) == job_id
    with sessions() as db:
        job = db.get(RecoverySyncJob, job_id)
        assert (job.status, job.next_date, job.processed_days, job.last_error) == (
            "queued", date(2026, 7, 1), 28, None,
        )


def test_older_window_fills_gap_before_disjoint_completed_range(tmp_path):
    sessions = sessions_for(tmp_path, "older_gap.db")
    completed_window(sessions, date(2026, 9, 1), date(2026, 11, 29))
    completed_window(sessions, date(2026, 5, 1), date(2026, 5, 31))
    sync = RecoverySyncService(sessions, object(), "demo")
    job_id = sync.create_older_window(date(2026, 1, 1))
    with sessions() as db:
        job = db.get(RecoverySyncJob, job_id)
        assert (job.start_date, job.end_date) == (date(2026, 6, 3), date(2026, 8, 31))
    with sessions.begin() as db:
        job = db.get(RecoverySyncJob, job_id)
        job.status = "succeeded"
    next_id = sync.create_older_window(date(2026, 1, 1))
    with sessions() as db:
        job = db.get(RecoverySyncJob, next_id)
        assert (job.start_date, job.end_date) == (date(2026, 6, 1), date(2026, 6, 2))
