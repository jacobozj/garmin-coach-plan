import asyncio

from sqlalchemy import func, select

from apps.api.app.garmin.gateway import GarminUnavailable
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base, SyncJob
from apps.api.app.sync import SyncService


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
        assert db.scalar(select(func.count()).select_from(Activity)) == 2

    gateway.fail_at = None
    restarted = SyncService(sessions, gateway, "America/Bogota")
    assert restarted.create_or_resume() == job_id
    asyncio.run(restarted.run_job(job_id, page_size=2))
    with sessions() as db:
        job = db.get(SyncJob, job_id)
        assert job.status == "succeeded"
        assert job.processed_count == 3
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


def test_completed_history_only_refreshes_recent_known_page(tmp_path):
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
    assert gateway.calls == [0]

    gateway.ids.insert(0, 6)
    gateway.calls.clear()
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    assert gateway.calls == [0, 2]
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Activity)) == 6
