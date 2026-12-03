import asyncio
import threading
import time
from datetime import date, datetime, timezone

from fastapi.testclient import TestClient

from apps.api.app.garmin.mcp_client import LocalMcpGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base, SyncJob
from apps.api.app.sync import SyncService


class SlowGateway(LocalMcpGarminGateway):
    def __init__(self, token_dir):
        super().__init__(token_dir)
        self.started = threading.Event()
        self.release = threading.Event()
        self.ready = False

    async def start(self):
        self.started.set()
        await asyncio.to_thread(self.release.wait)
        self.ready = True

    async def close(self):
        self.release.set()

    def connection_status(self):
        return {"mcp_ready": self.ready, "garmin_tokens_present": False}

    async def list_activities(self, start, limit):
        assert self.ready
        return {"activities": [], "has_more": False, "next_start": None}


def test_cached_activities_load_before_mcp_and_interrupted_job_waits(tmp_path, monkeypatch):
    monkeypatch.setenv("GARMIN_MODE", "real")
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'cached.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = SlowGateway(tmp_path / "tokens")
    now = datetime.now(timezone.utc)
    with sessions.begin() as db:
        db.add(Activity(
            account_id="primary", external_id="cached-1", name="Actividad guardada",
            sport="running", start_utc=now, local_date=date(2026, 11, 30),
            duration_s=1200, distance_m=3000, source_json={}, updated_at=now,
        ))
    job_id = SyncService(sessions, gateway, "America/Bogota").create_or_resume()
    with sessions.begin() as db:
        db.get(SyncJob, job_id).status = "running"

    timer = threading.Timer(3, gateway.release.set)
    timer.start()
    try:
        with TestClient(create_app(gateway, sessions)) as client:
            assert gateway.started.wait(1)
            assert not gateway.release.is_set(), "FastAPI waited for MCP before serving the cache"
            assert client.get("/api/activities").json()["activities"][0]["id"] == "cached-1"
            assert client.get("/api/connection").json()["mcp_connecting"] is True
            assert client.get(f"/api/sync/{job_id}").json()["status"] == "queued"

            gateway.release.set()
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if client.get(f"/api/sync/{job_id}").json()["status"] == "succeeded":
                    break
                time.sleep(0.01)
            assert client.get(f"/api/sync/{job_id}").json()["status"] == "succeeded"
            assert client.get("/api/connection").json()["mcp_connecting"] is False
    finally:
        gateway.release.set()
        timer.cancel()
