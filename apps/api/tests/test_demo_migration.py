from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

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
        # Insert against the old physical schema, not the current ORM model.
        db.execute(text("""
            INSERT INTO activities (account_id, external_id, name, sport, source_json, updated_at)
            VALUES (:account_id, :external_id, :name, :sport, :source_json, :updated_at)
        """), {
            "account_id": "primary", "external_id": "demo-101", "name": "Ejemplo",
            "sport": "cycling", "source_json": '{"id": "demo-101"}', "updated_at": utc_now(),
        })

    command.upgrade(config, "head")
    monkeypatch.setenv("GARMIN_MODE", "real")
    client = TestClient(create_app(DemoGarminGateway(), sessions))
    assert client.get("/api/activities").json()["total"] == 0
    with sessions() as db:
        assert db.execute(text("SELECT detail_loaded_at FROM activities")).scalar() is None
        assert db.execute(text("SELECT splits_loaded_at FROM activities")).scalar() is None
        assert db.execute(text("SELECT power_loaded_at FROM activities")).scalar() is None


def test_power_cache_migration_is_reversible_without_losing_activity(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'power-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0007")
    sessions = make_session_factory(url)
    with sessions.begin() as db:
        db.execute(text("""
            INSERT INTO activities (account_id, external_id, name, source_json, updated_at)
            VALUES ('demo', 'demo-900', 'Sintética', '{}', :updated_at)
        """), {"updated_at": utc_now()})
    command.upgrade(config, "0008")
    with sessions() as db:
        columns = {row[1] for row in db.execute(text("PRAGMA table_info(activities)"))}
        assert {"power_json", "power_loaded_at"} <= columns
        assert db.execute(text("SELECT count(*) FROM activities")).scalar() == 1
    command.downgrade(config, "0007")
    with sessions() as db:
        columns = {row[1] for row in db.execute(text("PRAGMA table_info(activities)"))}
        assert "power_json" not in columns
        assert db.execute(text("SELECT count(*) FROM activities")).scalar() == 1


def test_activity_splits_migration_upgrades_and_downgrades_without_losing_activity(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'splits-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0006")
    sessions = make_session_factory(url)
    with sessions.begin() as db:
        db.execute(text("""
            INSERT INTO activities (account_id, external_id, name, source_json, updated_at)
            VALUES ('demo', 'demo-900', 'Sintética', '{}', :updated_at)
        """), {"updated_at": utc_now()})

    command.upgrade(config, "0007")
    with sessions() as db:
        columns = {row[1] for row in db.execute(text("PRAGMA table_info(activities)"))}
        assert {"splits_json", "splits_loaded_at"} <= columns
        assert db.execute(text("SELECT count(*) FROM activities")).scalar() == 1
    command.downgrade(config, "0006")
    with sessions() as db:
        columns = {row[1] for row in db.execute(text("PRAGMA table_info(activities)"))}
        assert "splits_json" not in columns
        assert "splits_loaded_at" not in columns
        assert db.execute(text("SELECT count(*) FROM activities")).scalar() == 1


def test_activity_series_migration_is_reversible_and_preserves_activity(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'series-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0016")
    sessions = make_session_factory(url)
    with sessions.begin() as db:
        db.execute(text("""
            INSERT INTO activities (account_id, external_id, name, source_json, updated_at)
            VALUES ('demo', 'demo-900', 'Sintética', '{}', :updated_at)
        """), {"updated_at": utc_now()})
    command.upgrade(config, "0017")
    with sessions() as db:
        columns = {row[1] for row in db.execute(text("PRAGMA table_info(activities)"))}
        assert {"series_json", "series_loaded_at"} <= columns
        assert db.execute(text("SELECT count(*) FROM activities")).scalar() == 1
    command.downgrade(config, "0016")
    with sessions() as db:
        columns = {row[1] for row in db.execute(text("PRAGMA table_info(activities)"))}
        assert "series_json" not in columns
        assert "series_loaded_at" not in columns
        assert db.execute(text("SELECT count(*) FROM activities")).scalar() == 1


def test_exercise_execution_migration_is_reversible(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'exercise-execution-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0017")
    sessions = make_session_factory(url)
    command.upgrade(config, "0018")
    with sessions.begin() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "exercise_execution_logs" in tables
        db.execute(text("""
            INSERT INTO exercise_execution_logs
            (id, account_id, local_date, sport, title, notes, exercises_json, planned_session_id,
             activity_external_id, source, created_at, updated_at)
            VALUES ('execution-1', 'demo', '2026-12-03', 'strength', 'Sesión', NULL, '[]', NULL,
                    NULL, 'manual', :now, :now)
        """), {"now": utc_now()})
    command.downgrade(config, "0017")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "exercise_execution_logs" not in tables

def test_athlete_profile_migration_is_reversible(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'profile-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0008")
    sessions = make_session_factory(url)

    command.upgrade(config, "0009")
    with sessions.begin() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "athlete_profiles" in tables
        db.execute(text("""
            INSERT INTO athlete_profiles (account_id, profile_json, source, updated_at)
            VALUES ('demo', '{}', 'user_declared', :updated_at)
        """), {"updated_at": utc_now()})

    command.downgrade(config, "0008")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "athlete_profiles" not in tables


def test_training_plan_migration_is_reversible(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'planning-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0009")
    sessions = make_session_factory(url)

    command.upgrade(config, "0010")
    with sessions.begin() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert {"training_plans", "planned_sessions", "planned_session_revisions"} <= tables
        db.execute(text("""
            INSERT INTO training_plans
                (id, account_id, name, start_date, end_date, status, source, revision, created_at, updated_at)
            VALUES
                ('plan-test', 'demo', 'Sintético', '2026-12-01', '2026-12-07', 'draft', 'manual', 1, :now, :now)
        """), {"now": utc_now()})

    command.downgrade(config, "0009")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "training_plans" not in tables
        assert "planned_sessions" not in tables
        assert "planned_session_revisions" not in tables


def test_planned_exercises_migration_is_reversible(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'exercises-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0010")
    sessions = make_session_factory(url)
    command.upgrade(config, "0011")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "planned_exercises" in tables
    command.downgrade(config, "0010")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "planned_exercises" not in tables


def test_local_workouts_migration_is_reversible(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'workouts-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0011")
    sessions = make_session_factory(url)
    command.upgrade(config, "0012")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert {"workouts", "workout_revisions"} <= tables
    command.upgrade(config, "0013")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "workout_publications" in tables
    command.downgrade(config, "0012")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "workout_publications" not in tables
        assert {"workouts", "workout_revisions"} <= tables
    command.downgrade(config, "0011")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "workouts" not in tables
        assert "workout_revisions" not in tables


def test_planned_session_workout_link_migration_preserves_existing_sessions(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'planned-session-workout-link.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0013")
    sessions = make_session_factory(url)
    with sessions.begin() as db:
        db.execute(text("""
            INSERT INTO training_plans
                (id, account_id, name, start_date, end_date, status, source, revision, created_at, updated_at)
            VALUES ('plan-1', 'demo', 'Plan', '2026-12-01', '2026-12-31', 'planned', 'manual', 1,
                    '2026-12-01T00:00:00', '2026-12-01T00:00:00')
        """))
        db.execute(text("""
            INSERT INTO planned_sessions
                (id, plan_id, account_id, title, sport, local_date, status, source, revision, created_at, updated_at)
            VALUES ('session-1', 'plan-1', 'demo', 'Carrera', 'running', '2026-12-08', 'planned', 'manual', 1,
                    '2026-12-01T00:00:00', '2026-12-01T00:00:00')
        """))

    command.upgrade(config, "0014")
    with sessions() as db:
        columns = {row[1] for row in db.execute(text("PRAGMA table_info('planned_sessions')"))}
        foreign_keys = {row[2] for row in db.execute(text("PRAGMA foreign_key_list('planned_sessions')"))}
        assert "workout_id" in columns
        assert "workouts" in foreign_keys
        assert db.execute(text("SELECT workout_id FROM planned_sessions WHERE id='session-1'")).scalar() is None

    command.downgrade(config, "0013")
    with sessions() as db:
        columns = {row[1] for row in db.execute(text("PRAGMA table_info('planned_sessions')"))}
        assert "workout_id" not in columns
        assert db.execute(text("SELECT title FROM planned_sessions WHERE id='session-1'")).scalar() == "Carrera"


def test_publication_event_migration_preserves_operations_and_is_reversible(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'publication-events-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0015")
    sessions = make_session_factory(url)
    with sessions.begin() as db:
        db.execute(text("""
            INSERT INTO workout_publications
                (id, account_id, workout_id, revision, idempotency_key, request_hash, dto_hash, dto_json,
                 calendar_date, device_id, state, upload_status, schedule_status, device_status,
                 external_workout_id, external_schedule_id, device_request_id, last_error_code, attempts,
                 created_at, updated_at)
            VALUES
                ('operation-1', 'demo', 'workout-1', 1, 'synthetic-key', 'a', 'b', '{}', NULL, NULL,
                 'unknown', 'unknown', 'skipped', 'skipped', NULL, NULL, NULL, 'upload_timeout', 1,
                 '2026-12-01T00:00:00', '2026-12-01T00:00:00')
        """))

    command.upgrade(config, "head")
    with sessions.begin() as db:
        db.execute(text("""
            INSERT INTO workout_publication_events
                (account_id, publication_id, component, from_status, to_status, attempt, error_code, occurred_at)
            VALUES ('demo', 'operation-1', 'upload', 'pending', 'unknown', 1, 'upload_timeout', :occurred_at)
        """), {"occurred_at": utc_now()})
        assert db.execute(text("SELECT count(*) FROM workout_publication_events")).scalar() == 1
        assert db.execute(text("SELECT state FROM workout_publications WHERE id='operation-1'")).scalar() == "unknown"

    command.downgrade(config, "0015")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "workout_publication_events" not in tables
        assert db.execute(text("SELECT state FROM workout_publications WHERE id='operation-1'")).scalar() == "unknown"


def test_garmin_metric_snapshots_migration_is_reversible_and_preserves_existing_data(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'garmin-metrics-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0018")
    sessions = make_session_factory(url)
    with sessions.begin() as db:
        db.add(Activity(account_id="demo", external_id="kept-activity", name="Synthetic",
            sport="running", source_json={"synthetic": True}, updated_at=utc_now()))

    command.upgrade(config, "0019")
    with sessions.begin() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert {"garmin_metric_snapshots", "garmin_metrics_sync_jobs"} <= tables
        db.execute(text("""
            INSERT INTO garmin_metric_snapshots (account_id, local_date, payload_json, source, updated_at)
            VALUES ('demo', '2026-12-01', '{"daily":{}}', 'synthetic_fixture', :now)
        """), {"now": utc_now()})
        db.execute(text("""
            INSERT INTO garmin_metrics_sync_jobs
                (id, account_id, status, start_date, end_date, next_date, processed_days,
                 last_error, created_at, updated_at)
            VALUES ('metric-job', 'demo', 'succeeded', '2026-12-01', '2026-12-01',
                    '2026-12-02', 1, NULL, :now, :now)
        """), {"now": utc_now()})
        assert db.execute(text("SELECT count(*) FROM garmin_metric_snapshots")).scalar() == 1
        assert db.execute(text("SELECT count(*) FROM garmin_metrics_sync_jobs")).scalar() == 1

    command.downgrade(config, "0018")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "garmin_metric_snapshots" not in tables
        assert "garmin_metrics_sync_jobs" not in tables
        assert db.scalar(text("SELECT count(*) FROM activities WHERE external_id='kept-activity'")) == 1


def test_plan_review_migration_is_reversible_and_keeps_existing_plan(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'plan-review-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0019")
    sessions = make_session_factory(url)
    with sessions.begin() as db:
        db.execute(text("""
            INSERT INTO training_plans
                (id, account_id, name, start_date, end_date, status, source, revision, created_at, updated_at)
            VALUES ('kept-plan', 'demo', 'Plan sintético', '2026-12-01', '2026-12-31',
                    'planned', 'manual', 1, '2026-12-01', '2026-12-01')
        """))

    command.upgrade(config, "0020")
    with sessions.begin() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert {"plan_review_schedules", "plan_review_jobs"} <= tables
        db.execute(text("""
            INSERT INTO plan_review_schedules
                (account_id, plan_id, enabled, paused, weekday, local_time, timezone, updated_at)
            VALUES ('demo', 'kept-plan', 0, 0, 0, '09:00', 'America/Bogota', '2026-12-01')
        """))
        db.execute(text("""
            INSERT INTO plan_review_jobs
                (id, account_id, plan_id, week_start, dedupe_key, state, baseline_revision,
                 created_at, updated_at)
            VALUES ('review-job', 'demo', 'kept-plan', '2026-12-07', 'manual:week', 'queued', 1,
                    '2026-12-01', '2026-12-01')
        """))
        assert db.execute(text("SELECT count(*) FROM plan_review_jobs")).scalar() == 1

    command.downgrade(config, "0019")
    with sessions() as db:
        tables = {row[0] for row in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "plan_review_schedules" not in tables
        assert "plan_review_jobs" not in tables
        assert db.execute(text("SELECT count(*) FROM training_plans WHERE id='kept-plan'")).scalar() == 1
