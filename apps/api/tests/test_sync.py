import asyncio

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select

from apps.api.app.garmin.gateway import GarminUnavailable
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base, SyncJob
from apps.api.app.sync import SyncService, job_dict


class PagedGateway:
    def __init__(self):
        self.fail_at = 2
        self.calls = []

    async def list_activities(self, start, limit):
        self.calls.append(start)
        if start == self.fail_at:
            raise GarminUnavailable("Garmin temporalmente no disponible")
        items = [
            {"id": 11, "name": "Rodaje", "type": "cycling", "start_time": "2026-11-25 07:00:00", "distance_meters": 1000},
            {"id": 12, "name": "Carrera", "type": "running", "start_time": "2026-11-24 06:00:00", "distance_meters": None},
        ] if start == 0 else [{"id": 11, "name": "Rodaje corregido", "type": "cycling", "start_time": "2026-11-25 07:00:00", "distance_meters": 1200}]
        return {"activities": items, "has_more": start == 0, "next_start": 2 if start == 0 else None}


def test_sync_date_migration_preserves_existing_jobs(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0002")
    sessions = make_session_factory(url)
    with sessions.kw["bind"].begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO sync_jobs (id, account_id, status, next_start, page_count, "
            "processed_count, last_error, created_at, updated_at) VALUES "
            "('old-job', 'primary', 'partial', 2, 1, 2, NULL, "
            "'2026-11-25 12:00:00', '2026-11-25 12:00:00')"
        )

    command.upgrade(config, "head")
    with sessions() as db:
        job = db.get(SyncJob, "old-job")
        assert job.next_start == 2
        assert job.full_history is False
        assert job_dict(job)["oldest_date_reached"] is None


def test_sync_persists_checkpoint_resumes_and_upserts(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'sync.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = PagedGateway()
    first_process = SyncService(sessions, gateway, "America/Bogota")
    job_id = first_process.create_or_resume()
    asyncio.run(first_process.run_job(job_id, page_size=2))
    with sessions() as db:
        job = db.get(SyncJob, job_id)
        assert job.status == "partial"
        assert job.next_start == 2
        assert job_dict(job)["oldest_date_reached"] == "2026-11-24"
        assert db.scalar(select(func.count()).select_from(Activity)) == 2

    gateway.fail_at = None
    restarted = SyncService(sessions, gateway, "America/Bogota")
    assert restarted.create_or_resume() == job_id
    asyncio.run(restarted.run_job(job_id, page_size=2))
    with sessions() as db:
        job = db.get(SyncJob, job_id)
        assert job.status == "succeeded"
        assert job.processed_count == 3
        assert job_dict(job)["oldest_date_reached"] == "2026-11-24"
        assert db.scalar(select(func.count()).select_from(Activity)) == 2
        updated = db.scalar(select(Activity).where(Activity.external_id == "11"))
        assert updated.name == "Rodaje corregido"
        assert updated.distance_m == 1200
        assert updated.local_date.isoformat() == "2026-11-25"
        assert updated.start_utc.isoformat().startswith("2026-11-25T12:00:00")

    second_job = restarted.create_or_resume()
    assert second_job != job_id
    asyncio.run(restarted.run_job(second_job, page_size=2))
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Activity)) == 2


def test_running_job_recovers_after_process_restart(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'restart.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    sync = SyncService(sessions, PagedGateway(), "America/Bogota")
    job_id = sync.create_or_resume()
    with sessions.begin() as db:
        db.get(SyncJob, job_id).status = "running"
    assert SyncService(sessions, PagedGateway(), "America/Bogota").recover_interrupted() == [job_id]
    with sessions() as db:
        assert db.get(SyncJob, job_id).status == "queued"


def test_missing_dates_require_full_incremental_scan(tmp_path):
    class HistoryGateway:
        def __init__(self):
            self.calls = []
            self.ids = [5, 4, 3, 2, 1]

        async def list_activities(self, start, limit):
            self.calls.append(start)
            items = [
                {"id": item, "name": f"Actividad {item}", "type": "running"}
                for item in self.ids[start:start + limit]
            ]
            next_start = start + limit if start + limit < len(self.ids) else None
            return {"activities": items, "has_more": next_start is not None, "next_start": next_start}

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'incremental.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = HistoryGateway()
    sync = SyncService(sessions, gateway, "America/Bogota")
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    assert gateway.calls == [0, 2, 4]

    gateway.calls.clear()
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    assert gateway.calls == [0, 2, 4]

    gateway.ids.insert(0, 6)
    gateway.calls.clear()
    last_job_id = sync.create_or_resume()
    asyncio.run(sync.run_job(last_job_id, page_size=2))
    assert gateway.calls == [0, 2, 4]
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Activity)) == 6
        assert job_dict(db.get(SyncJob, last_job_id))["oldest_date_reached"] is None


def test_incremental_date_overlap_finds_late_activity_after_known_first_page(tmp_path):
    class DatedHistoryGateway:
        def __init__(self):
            self.calls = []
            self.ids = [5, 4, 3, 2, 1]
            self.dates = {
                5: "2026-11-30", 4: "2026-11-20", 3: "2026-10-15",
                2: "2026-10-01", 1: "2026-09-01", 6: "2026-11-10",
            }

        async def list_activities(self, start, limit):
            self.calls.append(start)
            items = [
                {"id": item, "start_time": f"{self.dates[item]} 07:00:00"}
                for item in self.ids[start:start + limit]
            ]
            next_start = start + limit if start + limit < len(self.ids) else None
            return {"activities": items, "has_more": next_start is not None, "next_start": next_start}

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'overlap.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = DatedHistoryGateway()
    sync = SyncService(sessions, gateway, "America/Bogota")
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    assert gateway.calls == [0, 2, 4]

    gateway.calls.clear()
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    assert gateway.calls == [0, 2]

    gateway.ids.insert(2, 6)
    gateway.calls.clear()
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    assert gateway.calls == [0, 2, 4]
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Activity)) == 6
        assert db.scalar(select(Activity).where(Activity.external_id == "6")).local_date.isoformat() == "2026-11-10"


def test_explicit_full_history_resumes_and_refreshes_old_activity(tmp_path, monkeypatch):
    class HistoryGateway:
        def __init__(self):
            self.calls = []
            self.fail_at = None
            self.old_name = "Anterior"

        async def list_activities(self, start, limit):
            self.calls.append(start)
            if start == self.fail_at:
                raise GarminUnavailable("Garmin temporalmente no disponible")
            dates = ["2026-11-30", "2026-11-20", "2026-10-15", "2026-10-01", "2026-09-01"]
            items = [
                {"id": index + 1, "name": self.old_name if index == 4 else f"Actividad {index + 1}",
                 "start_time": f"{dates[index]} 07:00:00"}
                for index in range(start, min(start + limit, len(dates)))
            ]
            next_start = start + limit if start + limit < len(dates) else None
            return {"activities": items, "has_more": next_start is not None, "next_start": next_start}

    async def no_sleep(_delay):
        pass

    monkeypatch.setattr("apps.api.app.sync.asyncio.sleep", no_sleep)
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'full_history.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = HistoryGateway()
    sync = SyncService(sessions, gateway, "America/Bogota")

    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    assert gateway.calls == [0, 2, 4]
    gateway.old_name = "Anterior corregida"
    gateway.calls.clear()
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    assert gateway.calls == [0, 2]
    with sessions() as db:
        assert db.scalar(select(Activity.name).where(Activity.external_id == "5")) == "Anterior"

    gateway.calls.clear()
    gateway.fail_at = 4
    full_id = sync.create_or_resume(full_history=True)
    asyncio.run(sync.run_job(full_id, page_size=2))
    assert gateway.calls == [0, 2, 4, 4, 4]
    with sessions() as db:
        job = db.get(SyncJob, full_id)
        assert (job.status, job.next_start, job.full_history) == ("partial", 4, True)
        assert db.scalar(select(func.count()).select_from(Activity)) == 5
    with pytest.raises(ValueError, match="pendiente"):
        sync.create_or_resume()

    gateway.fail_at = None
    gateway.calls.clear()
    restarted = SyncService(sessions, gateway, "America/Bogota")
    assert restarted.create_or_resume(full_history=True) == full_id
    asyncio.run(restarted.run_job(full_id, page_size=2))
    assert gateway.calls == [4]
    with sessions() as db:
        assert db.get(SyncJob, full_id).status == "succeeded"
        assert db.scalar(select(Activity.name).where(Activity.external_id == "5")) == "Anterior corregida"
        assert db.scalar(select(func.count()).select_from(Activity)) == 5


def test_active_job_rejects_different_sync_mode(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'mode_conflict.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    sync = SyncService(sessions, PagedGateway(), "America/Bogota")
    job_id = sync.create_or_resume(full_history=True)
    assert sync.create_or_resume(full_history=True) == job_id
    with pytest.raises(ValueError, match="otro tipo"):
        sync.create_or_resume()


def test_oldest_date_keeps_dated_coverage_when_page_has_missing_dates(tmp_path):
    class MixedDatesGateway:
        def __init__(self):
            self.fail_next_page = True

        async def list_activities(self, start, limit):
            if start == 1 and self.fail_next_page:
                raise GarminUnavailable("Garmin no disponible")
            items = (
                [{"id": 1, "start_time": "2026-11-25 07:00:00"}]
                if start == 0 else [{"id": 2}, {"id": 3, "start_time": "2026-10-10 07:00:00"}]
            )
            return {
                "activities": items, "has_more": start == 0,
                "next_start": 1 if start == 0 else None,
            }

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'mixed_dates.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = MixedDatesGateway()
    sync = SyncService(sessions, gateway, "America/Bogota")
    job_id = sync.create_or_resume()
    asyncio.run(sync.run_job(job_id, page_size=2))
    with sessions() as db:
        job = db.get(SyncJob, job_id)
        assert job.status == "partial"
        assert job.next_start == 1
        assert job_dict(job)["oldest_date_reached"] == "2026-11-25"

    gateway.fail_next_page = False
    restarted = SyncService(sessions, gateway, "America/Bogota")
    assert restarted.create_or_resume() == job_id
    asyncio.run(restarted.run_job(job_id, page_size=2))
    with sessions() as db:
        assert db.get(SyncJob, job_id).status == "succeeded"
        assert job_dict(db.get(SyncJob, job_id))["oldest_date_reached"] == "2026-10-10"


def test_transient_read_recovers_without_replaying_committed_page(tmp_path, monkeypatch):
    class FlakyGateway:
        def __init__(self):
            self.calls = []
            self.failed = False

        async def list_activities(self, start, limit):
            self.calls.append(start)
            if start == 1 and not self.failed:
                self.failed = True
                raise GarminUnavailable("Garmin temporalmente no disponible")
            return {
                "start": start, "count": 1, "activities": [{"id": start + 1}],
                "has_more": start == 0, "next_start": 1 if start == 0 else None,
            }

    async def no_sleep(_delay):
        pass

    monkeypatch.setattr("apps.api.app.sync.asyncio.sleep", no_sleep)
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'flaky.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = FlakyGateway()
    sync = SyncService(sessions, gateway, "America/Bogota")
    job_id = sync.create_or_resume()
    asyncio.run(sync.run_job(job_id, page_size=1))

    assert gateway.calls == [0, 1, 1]
    with sessions() as db:
        job = db.get(SyncJob, job_id)
        assert (job.status, job.next_start, job.page_count, job.processed_count) == (
            "succeeded", 2, 2, 2,
        )
        assert db.scalar(select(func.count()).select_from(Activity)) == 2


@pytest.mark.parametrize("page", [
    None,
    {"activities": [{"id": 1}], "has_more": True, "next_start": True},
    {"activities": [{"id": 1}], "has_more": True, "next_start": 0},
    {"activities": [], "has_more": True, "next_start": 1},
    {"activities": [{}], "has_more": False, "next_start": None},
    {"start": 1, "activities": [{"id": 1}], "has_more": False},
    {"count": 2, "activities": [{"id": 1}], "has_more": False},
])
def test_invalid_page_keeps_checkpoint_and_does_not_store_rows(tmp_path, page):
    class InvalidGateway:
        async def list_activities(self, start, limit):
            return page

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'invalid.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    sync = SyncService(sessions, InvalidGateway(), "America/Bogota")
    job_id = sync.create_or_resume()
    asyncio.run(sync.run_job(job_id, page_size=1))

    with sessions() as db:
        job = db.get(SyncJob, job_id)
        assert (job.status, job.next_start, job.page_count) == ("partial", 0, 0)
        assert db.scalar(select(func.count()).select_from(Activity)) == 0


def test_auth_error_is_not_retried(tmp_path):
    class AuthGateway:
        calls = 0

        async def list_activities(self, start, limit):
            self.calls += 1
            raise GarminUnavailable("Garmin MCP no disponible o no autenticado")

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'auth.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = AuthGateway()
    sync = SyncService(sessions, gateway, "America/Bogota")
    job_id = sync.create_or_resume()
    asyncio.run(sync.run_job(job_id))

    assert gateway.calls == 1
    with sessions() as db:
        assert db.get(SyncJob, job_id).status == "needs_auth"


def test_transient_error_exhausts_attempts_without_advancing_checkpoint(tmp_path, monkeypatch):
    class FailingGateway:
        calls = 0

        async def list_activities(self, start, limit):
            self.calls += 1
            raise GarminUnavailable("Servicio temporalmente no disponible")

    async def no_sleep(_delay):
        pass

    monkeypatch.setattr("apps.api.app.sync.asyncio.sleep", no_sleep)
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'exhausted.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = FailingGateway()
    sync = SyncService(sessions, gateway, "America/Bogota")
    job_id = sync.create_or_resume()
    asyncio.run(sync.run_job(job_id))

    assert gateway.calls == 3
    with sessions() as db:
        job = db.get(SyncJob, job_id)
        assert (job.status, job.next_start, job.page_count) == ("partial", 0, 0)
