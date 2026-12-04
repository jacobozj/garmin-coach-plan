from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3

import pytest
from alembic import command
from alembic.config import Config

from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, WorkoutPublication, WorkoutPublicationEvent
from apps.api.app.persistence.sqlite_backup import (
    _repository_root,
    backup_database,
    current_migration_head,
    restore_database,
    validate_database,
)


ROOT = Path(__file__).resolve().parents[3]


def _migrated_database(path, monkeypatch):
    database_url = f"sqlite:///{path.resolve().as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("GARMIN_MODE", "demo")
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")
    sessions = make_session_factory(database_url)
    with sessions.begin() as db:
        now = datetime(2026, 12, 4, tzinfo=timezone.utc)
        db.add(Activity(
            account_id="demo", external_id="synthetic-backup-activity", name="Synthetic test run",
            sport="running", start_utc=now, local_date=date(2026, 12, 4), duration_s=600,
            distance_m=1000, source_json={"source": "synthetic_fixture"}, updated_at=now,
        ))
        db.add(WorkoutPublication(
            id="synthetic-op-0001", account_id="demo", workout_id="synthetic-workout-0001",
            revision=1, idempotency_key="synthetic-key-0001", request_hash="a" * 64,
            dto_hash="b" * 64, dto_json={"workoutName": "Synthetic only"},
            calendar_date=date(2026, 12, 5), device_id=None, state="succeeded",
            upload_status="uploaded", schedule_status="scheduled", device_status="skipped",
            external_workout_id="synthetic-garmin-workout", external_schedule_id="synthetic-schedule",
            device_request_id=None, last_error_code=None, attempts=1, created_at=now, updated_at=now,
        ))
        db.add(WorkoutPublicationEvent(
            account_id="demo", publication_id="synthetic-op-0001", component="upload",
            from_status="pending", to_status="uploaded", attempt=1, error_code=None, occurred_at=now,
        ))
    return database_url


def _check_synthetic_rows(path):
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM activities WHERE account_id = 'demo'").fetchone() == (1,)
        assert db.execute("SELECT external_id FROM activities WHERE account_id = 'demo'").fetchone() == (
            "synthetic-backup-activity",
        )
        assert db.execute("SELECT state, attempts FROM workout_publications").fetchone() == ("succeeded", 1)
        assert db.execute("SELECT component, from_status, to_status FROM workout_publication_events").fetchone() == (
            "upload", "pending", "uploaded",
        )


def test_backup_and_restore_preserve_synthetic_state_and_validate_head(tmp_path, monkeypatch):
    source = tmp_path / "synthetic-source.sqlite"
    _migrated_database(source, monkeypatch)
    backup = tmp_path / "private-backups" / "synthetic-backup.sqlite"
    backup.parent.mkdir()

    assert backup_database(source, backup) == current_migration_head()
    assert validate_database(backup) == current_migration_head()
    _check_synthetic_rows(backup)

    restored = tmp_path / "restored" / "synthetic-restored.sqlite"
    restored.parent.mkdir()
    assert restore_database(backup, restored) == current_migration_head()
    assert validate_database(restored) == current_migration_head()
    _check_synthetic_rows(restored)
    assert source.exists()


def test_backup_and_restore_refuse_existing_destination_without_overwrite(tmp_path, monkeypatch):
    source = tmp_path / "synthetic-source.sqlite"
    _migrated_database(source, monkeypatch)
    existing = tmp_path / "existing.sqlite"
    existing.write_bytes(b"keep this file")

    with pytest.raises(FileExistsError):
        backup_database(source, existing)
    with pytest.raises(FileExistsError):
        restore_database(source, existing)
    assert existing.read_bytes() == b"keep this file"


def test_backup_rejects_destination_inside_repository(tmp_path, monkeypatch):
    source = tmp_path / "synthetic-source.sqlite"
    _migrated_database(source, monkeypatch)
    # The function resolves the active checkout root; redirecting the requested
    # path into that root is covered without creating any file there.
    destination = _repository_root() / "backup-test-must-not-be-created.sqlite"
    with pytest.raises(ValueError, match="fuera del repositorio"):
        backup_database(source, destination)
    assert not destination.exists()


def test_restore_rejects_destination_inside_repository(tmp_path, monkeypatch):
    source = tmp_path / "synthetic-source.sqlite"
    _migrated_database(source, monkeypatch)
    destination = _repository_root() / "restore-test-must-not-be-created.sqlite"

    with pytest.raises(ValueError, match="fuera del repositorio"):
        restore_database(source, destination)
    assert not destination.exists()


def test_restore_rejects_database_without_valid_alembic_head(tmp_path):
    invalid = tmp_path / "synthetic-invalid.sqlite"
    with sqlite3.connect(invalid) as db:
        db.execute("CREATE TABLE synthetic_fixture (value TEXT)")
    destination = tmp_path / "restored.sqlite"

    with pytest.raises(ValueError, match="revisión Alembic"):
        restore_database(invalid, destination)
    assert not destination.exists()


def test_restore_rejects_non_sqlite_source_and_cleans_temporary_file(tmp_path):
    invalid = tmp_path / "synthetic-not-sqlite.sqlite"
    invalid.write_bytes(b"synthetic invalid database")
    destination = tmp_path / "restored.sqlite"

    with pytest.raises(sqlite3.DatabaseError):
        restore_database(invalid, destination)
    assert not destination.exists()
    assert list(tmp_path.glob(".garmin-coach-sqlite-*.tmp")) == []
