import asyncio

from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Base
from apps.api.app.sync import SyncService


def demo_client(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = DemoGarminGateway()
    return TestClient(create_app(gateway, sessions)), SyncService(sessions, gateway, "America/Bogota", "demo")


def test_demo_activities_are_cached_synthetic_and_paginated(tmp_path):
    client, sync = demo_client(tmp_path)
    assert client.get("/api/activities").json()["total"] == 0
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    response = client.get("/api/activities?offset=1&limit=1")
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "demo"
    assert body["source"] == "synthetic"
    assert body["total"] == 3
    assert len(body["activities"]) == 1
    assert body["activities"][0]["id"].startswith("demo-")


def test_demo_capabilities_do_not_claim_real_schemas(tmp_path):
    client, _ = demo_client(tmp_path)
    response = client.get("/api/capabilities")
    assert response.status_code == 200
    assert response.json()["mode"] == "demo"
    assert [tool["name"] for tool in response.json()["tools"]] == ["get_activities"]


def test_pagination_rejects_invalid_values(tmp_path):
    client, _ = demo_client(tmp_path)
    assert client.get("/api/activities?offset=-1").status_code == 422
    assert client.get("/api/activities?limit=101").status_code == 422
