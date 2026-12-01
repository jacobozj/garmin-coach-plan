from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity
from apps.api.app.sync import utc_now


def test_legacy_demo_records_never_appear_as_real_garmin(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    sessions = make_session_factory(url)
    with sessions.begin() as db:
        db.add(Activity(
            account_id="primary", external_id="demo-101", name="Ejemplo", sport="cycling",
            start_utc=None, local_date=None, duration_s=None, distance_m=None,
            source_json={"id": "demo-101"}, updated_at=utc_now(),
        ))

    command.upgrade(config, "head")
    monkeypatch.setenv("GARMIN_MODE", "real")
    client = TestClient(create_app(DemoGarminGateway(), sessions))
    assert client.get("/api/activities").json()["total"] == 0
