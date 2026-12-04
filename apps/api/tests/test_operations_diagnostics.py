from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Base, RecoverySyncJob, SyncJob, WorkoutPublication
from apps.api.app.operations_diagnostics import storage_footprint


def diagnostic_client(tmp_path, monkeypatch, app_env="local", client_ip="127.0.0.1", database_url=None):
    monkeypatch.setenv("APP_ENV", app_env)
    monkeypatch.setenv("GARMIN_MODE", "demo")
    if app_env == "cloud":
        monkeypatch.setenv("INTERNAL_API_TOKEN", "x" * 32)
    sessions = make_session_factory(database_url or f"sqlite:///{tmp_path / 'operations.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    return TestClient(create_app(DemoGarminGateway(), sessions), client=(client_ip, 50000),
                      headers={"Host": "127.0.0.1:8000"}), sessions


def test_operational_diagnostics_aggregates_30_days_and_redacts_private_fields(tmp_path, monkeypatch):
    client, sessions = diagnostic_client(tmp_path, monkeypatch)
    now = datetime.now(timezone.utc)
    recent = now - timedelta(days=5)
    old = now - timedelta(days=31)
    with sessions.begin() as db:
        db.add_all([
            SyncJob(id="sensitive-job-id", account_id="demo", status="succeeded", next_start=0,
                page_count=1, processed_count=5, last_error="secret-sync-error", created_at=recent, updated_at=recent),
            SyncJob(id="partial-job-id", account_id="demo", status="partial", next_start=1,
                page_count=1, processed_count=2, last_error="private-error", created_at=recent, updated_at=recent),
            SyncJob(id="old-job-id", account_id="demo", status="needs_auth", next_start=0,
                page_count=0, processed_count=0, last_error=None, created_at=old, updated_at=old),
            SyncJob(id="future-job-id", account_id="demo", status="succeeded", next_start=0,
                page_count=0, processed_count=0, last_error=None,
                created_at=now + timedelta(days=1), updated_at=now + timedelta(days=1)),
            SyncJob(id="other-account-job", account_id="other", status="needs_auth", next_start=0,
                page_count=0, processed_count=0, last_error=None, created_at=recent, updated_at=recent),
            RecoverySyncJob(id="sensitive-recovery-id", account_id="demo", status="needs_auth",
                start_date=date.today(), end_date=date.today(), next_date=date.today(), processed_days=0,
                last_error="private-recovery-error", created_at=recent, updated_at=recent),
            RecoverySyncJob(id="old-recovery-id", account_id="demo", status="succeeded",
                start_date=date.today(), end_date=date.today(), next_date=date.today(), processed_days=1,
                last_error=None, created_at=old, updated_at=old),
            WorkoutPublication(id="sensitive-publication-id", account_id="demo", workout_id="private-workout-id",
                revision=1, idempotency_key="private-idempotency-key", request_hash="a" * 64, dto_hash="b" * 64,
                dto_json={"workoutName": "private-workout-name", "token": "secret-token-value"},
                calendar_date=date.today(), device_id="private-device-id", state="unknown", upload_status="unknown",
                schedule_status="pending", device_status="unknown", external_workout_id="external-workout-id",
                external_schedule_id="external-schedule-id", device_request_id="device-request-id",
                last_error_code="secret-error-code", attempts=2, created_at=recent, updated_at=recent),
            WorkoutPublication(id="other-account-publication", account_id="other", workout_id="other-workout",
                revision=1, idempotency_key="other-key", request_hash="c" * 64, dto_hash="d" * 64,
                dto_json={}, calendar_date=None, device_id=None, state="failed", upload_status="failed",
                schedule_status="skipped", device_status="skipped", external_workout_id=None,
                external_schedule_id=None, device_request_id=None, last_error_code=None, attempts=1,
                created_at=recent, updated_at=recent),
        ])

    response = client.get("/api/diagnostics/operations")
    assert response.status_code == 200
    body = response.json()
    assert body["window_days"] == 30
    assert body["window_basis"] == "rolling_created_at_utc"
    assert body["activity_sync"] == {
        "total": 2, "by_status": {"queued": 0, "running": 0, "succeeded": 1, "partial": 1, "needs_auth": 0},
    }
    assert body["recovery_sync"]["total"] == 1
    assert body["recovery_sync"]["by_status"]["needs_auth"] == 1
    assert body["publications"]["total"] == 1
    assert body["publications"]["by_state"]["unknown"] == 1
    assert body["publications"]["component_status_counts"]["upload"]["unknown"] == 1
    assert body["storage"] == "computed_on_request; no telemetry rows persisted"
    serialized = response.text
    for private_value in (
        "sensitive-job-id", "private-error", "private-recovery-error", "private-workout-name",
        "private-workout-id", "private-device-id", "external-workout-id", "secret-token-value",
        "secret-error-code", "other-account-job",
    ):
        assert private_value not in serialized


def test_operational_diagnostics_rejects_non_loopback_and_cloud(tmp_path, monkeypatch):
    remote_client, _ = diagnostic_client(tmp_path, monkeypatch, client_ip="198.51.100.7")
    assert remote_client.get("/api/diagnostics/operations").status_code == 404

    local_client, _ = diagnostic_client(tmp_path, monkeypatch)
    proxied = local_client.get("/api/diagnostics/operations", headers={"Host": "outside.example"})
    assert proxied.status_code == 404

    cloud_client, _ = diagnostic_client(tmp_path, monkeypatch, app_env="cloud")
    response = cloud_client.get("/api/diagnostics/operations", headers={"Authorization": f"Bearer {'x' * 32}"})
    assert response.status_code == 404


def test_operational_diagnostics_reports_sqlite_main_and_wal_bytes_without_path(tmp_path, monkeypatch):
    private_dir = tmp_path / "sensitive-cache-location"
    private_dir.mkdir()
    database_path = private_dir / "operations.db"
    client, _ = diagnostic_client(tmp_path, monkeypatch, database_url=f"sqlite:///{database_path}")

    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA wal_autocheckpoint=0")
        connection.execute("CREATE TABLE wal_probe (value TEXT)")
        connection.execute("INSERT INTO wal_probe VALUES ('synthetic')")
        connection.commit()
        wal_path = Path(f"{database_path}-wal")
        assert wal_path.stat().st_size > 0

        response = client.get("/api/diagnostics/operations")
        assert response.status_code == 200
        footprint = response.json()["database_files"]
        assert footprint["status"] == "available"
        assert footprint["reason"] is None
        assert footprint["sqlite_main_file_bytes"] == database_path.stat().st_size
        assert footprint["sqlite_wal_file_bytes"] == wal_path.stat().st_size
        assert footprint["total_sqlite_file_bytes"] == (
            footprint["sqlite_main_file_bytes"] + footprint["sqlite_wal_file_bytes"]
        )
        assert str(database_path) not in response.text
        assert private_dir.name not in response.text
    finally:
        connection.close()


def test_storage_footprint_returns_unavailable_for_non_sqlite_and_memory(monkeypatch):
    non_sqlite = SimpleNamespace(
        dialect=SimpleNamespace(name="postgresql"),
        url=SimpleNamespace(database="private-database-name"),
    )
    assert storage_footprint(non_sqlite) == {
        "status": "unavailable", "reason": "non_sqlite",
        "sqlite_main_file_bytes": None, "sqlite_wal_file_bytes": None,
        "total_sqlite_file_bytes": None,
    }

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("GARMIN_MODE", "demo")
    memory_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False},
                                  poolclass=StaticPool)
    try:
        footprint = storage_footprint(memory_engine)
        assert footprint["status"] == "unavailable"
        assert footprint["sqlite_main_file_bytes"] is None
        assert footprint["sqlite_wal_file_bytes"] is None
        sessions = sessionmaker(bind=memory_engine, expire_on_commit=False)
        Base.metadata.create_all(memory_engine)
        client = TestClient(create_app(DemoGarminGateway(), sessions), client=("127.0.0.1", 50000),
                            headers={"Host": "localhost"})
        response = client.get("/api/diagnostics/operations")
        assert response.status_code == 200
        assert response.json()["database_files"]["status"] == "unavailable"
        client.close()
    finally:
        memory_engine.dispose()


def test_operational_diagnostics_stat_failure_is_nonfatal_and_redacted(tmp_path, monkeypatch):
    client, sessions = diagnostic_client(tmp_path, monkeypatch)
    database_path = Path(sessions.kw["bind"].url.database)
    original_stat = Path.stat

    def fail_database_stat(path, *args, **kwargs):
        if path == database_path:
            raise PermissionError("private path must not escape")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_database_stat)
    response = client.get("/api/diagnostics/operations")
    assert response.status_code == 200
    footprint = response.json()["database_files"]
    assert footprint == {
        "status": "unavailable", "reason": "stat_error",
        "sqlite_main_file_bytes": None, "sqlite_wal_file_bytes": None,
        "total_sqlite_file_bytes": None,
    }
    assert str(database_path) not in response.text
    assert "private path must not escape" not in response.text
