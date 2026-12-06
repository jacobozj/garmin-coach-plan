import asyncio
import importlib
import json
import time
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base, DailyMetric
from apps.api.app.persistence.models import SyncJob
from apps.api.app.recovery_sync import RecoverySyncService
from apps.api.app.sync import SyncService
from apps.api.app.sync import utc_now


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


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
    assert body["total"] == 5
    assert len(body["activities"]) == 1
    assert body["activities"][0]["id"].startswith("demo-")
    assert body["activities"][0]["start_utc"].endswith("+00:00")


def test_demo_capabilities_do_not_claim_real_schemas(tmp_path):
    client, _ = demo_client(tmp_path)
    response = client.get("/api/capabilities")
    assert response.status_code == 200
    assert response.json()["mode"] == "demo"
    assert [tool["name"] for tool in response.json()["tools"]] == [
        "get_activities", "get_activity", "get_activity_splits", "get_activity_fit_messages", "get_activity_power_fit", "get_activity_series_fit", "get_sleep_summary",
        "get_stats", "get_training_readiness", "get_training_status", "get_training_load_balance",
        "get_hrv_trend", "get_training_load_trend", "get_vo2max_trend",
    ]


def test_cache_status_shows_only_successful_current_account_jobs(tmp_path):
    client, sync = demo_client(tmp_path)
    empty = client.get("/api/cache-status").json()
    assert empty["timezone"] == "America/Bogota"
    assert empty["activities_last_success"] is None
    assert empty["recovery_last_success"] is None

    with sync.sessions.begin() as db:
        db.add(SyncJob(
            id="other-success", account_id="primary", status="succeeded",
            next_start=0, page_count=0, processed_count=0, last_error=None,
            created_at=utc_now(), updated_at=utc_now(),
        ))
    assert client.get("/api/cache-status").json()["activities_last_success"] is None

    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    recovery = RecoverySyncService(sync.sessions, sync.gateway, "demo")
    asyncio.run(recovery.run_job(recovery.create_or_resume(date(2026, 11, 25), date(2026, 11, 25))))
    status = client.get("/api/cache-status").json()
    assert status["activities_last_success"].endswith("+00:00")
    assert status["recovery_last_success"].endswith("+00:00")


def test_pagination_rejects_invalid_values(tmp_path):
    client, _ = demo_client(tmp_path)
    assert client.get("/api/activities?offset=-1").status_code == 422
    assert client.get("/api/activities?limit=101").status_code == 422


def test_filters_and_cached_detail(tmp_path):
    client, sync = demo_client(tmp_path)
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    all_activities = client.get("/api/activities").json()["activities"]
    selected = all_activities[0]
    response = client.get("/api/activities", params={"sport": selected["type"], "search": selected["name"]})
    assert response.status_code == 200
    assert any(row["id"] == selected["id"] for row in response.json()["activities"])
    assert client.get("/api/activities", params={"search": "unlikely search"}).json()["total"] == 0
    assert client.get("/api/activities", params={"from_date": "2027-01-01"}).json()["total"] == 0
    assert client.get("/api/activities", params={"from_date": "2026-12-01", "to_date": "2026-01-01"}).status_code == 422

    detail = client.get(f"/api/activities/{selected['id']}")
    assert detail.status_code == 200
    assert detail.json()["activity"]["id"] == selected["id"]
    assert "metrics" in detail.json()["activity"]
    assert detail.json()["activity"]["detail_status"] == "unloaded"
    assert detail.json()["activity"]["detail"] is None
    assert client.get("/api/activities/not-found").status_code == 404

    strength = client.get("/api/activities/demo-103").json()["activity"]
    assert strength["type"] == "strength_training"
    assert strength["distance_meters"] is None
    assert strength["metrics"]["avg_hr_bpm"] is None


def test_demo_covers_five_disciplines_and_preserves_missing_metrics(tmp_path):
    fixture = json.loads((FIXTURES / "demo_activities.json").read_text(encoding="utf-8"))
    assert fixture["synthetic"] is True
    client, sync = demo_client(tmp_path)
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))

    expected = {
        "road_biking": "demo-101",
        "mountain_biking": "demo-104",
        "running": "demo-102",
        "strength_training": "demo-103",
        "stretching": "demo-105",
    }
    for sport, activity_id in expected.items():
        filtered = client.get("/api/activities", params={"sport": sport}).json()
        assert filtered["total"] == 1
        assert filtered["activities"][0]["id"] == activity_id
        detail = client.get(f"/api/activities/{activity_id}").json()["activity"]
        assert detail["type"] == sport

    for activity_id in ("demo-103", "demo-105"):
        activity = client.get(f"/api/activities/{activity_id}").json()["activity"]
        assert activity["distance_meters"] is None
        assert activity["metrics"] == {
            "moving_duration_seconds": None,
            "avg_hr_bpm": None,
            "max_hr_bpm": None,
            "calories": None,
        }


def test_overview_uses_cached_local_dates_and_preserves_metric_coverage(tmp_path):
    client, sync = demo_client(tmp_path)
    assert client.get("/api/overview").json()["activity_count"] == 0
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))

    result = client.get("/api/overview", params={"on_date": "2026-11-25", "days": 7})
    assert result.status_code == 200
    body = result.json()
    assert (body["mode"], body["source"]) == ("demo", "synthetic")
    assert (body["start_date"], body["end_date"]) == ("2026-11-19", "2026-11-25")
    assert body["activity_count"] == 5
    by_sport = {item["sport"]: item for item in body["sports"]}
    assert set(by_sport) == {"road_biking", "mountain_biking", "running", "strength_training", "stretching"}
    assert by_sport["road_biking"]["distance_meters"] == 42000
    assert by_sport["road_biking"]["distance_count"] == 1
    assert by_sport["strength_training"]["duration_seconds"] == 2700
    assert by_sport["strength_training"]["distance_count"] == 0
    assert by_sport["strength_training"]["distance_meters"] is None
    assert by_sport["stretching"]["distance_meters"] is None

    default_demo_period = client.get("/api/overview").json()
    assert default_demo_period["end_date"] == "2026-11-25"
    assert default_demo_period["activity_count"] == 5

    shorter = client.get("/api/overview", params={"on_date": "2026-11-25", "days": 2}).json()
    assert shorter["activity_count"] == 1
    assert shorter["sports"][0]["sport"] == "road_biking"
    assert client.get("/api/overview", params={"days": 0}).status_code == 422
    assert client.get("/api/overview", params={"days": 367}).status_code == 422

    with sync.sessions.begin() as db:
        db.query(Activity).filter_by(external_id="demo-105").one().account_id = "primary"
    assert client.get("/api/overview", params={"on_date": "2026-11-25", "days": 7}).json()["activity_count"] == 4


def test_activity_detail_sync_is_cached_and_preserves_summary(tmp_path):
    class CountingGateway(DemoGarminGateway):
        calls = 0

        async def get_activity(self, activity_id):
            self.calls += 1
            return await super().get_activity(activity_id)

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'detail.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = CountingGateway()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    client = TestClient(create_app(gateway, sessions))
    original = client.get("/api/activities/demo-101").json()["activity"]
    assert gateway.calls == 0

    first = client.post("/api/activities/demo-101/detail-sync")
    assert first.status_code == 200
    loaded = first.json()["activity"]
    assert loaded["detail_status"] == "loaded"
    assert loaded["detail_loaded_at"] is not None
    assert loaded["detail"]["description"] == "Detalle sintético de demostración"
    assert loaded["duration_seconds"] == original["duration_seconds"]
    assert client.post("/api/activities/demo-101/detail-sync").json()["activity"] == loaded
    assert client.get("/api/activities/demo-101").json()["activity"] == loaded
    assert gateway.calls == 1

    # A later summary sync must not erase the separately cached detail.
    asyncio.run(sync.run_job(sync.create_or_resume()))
    assert client.get("/api/activities/demo-101").json()["activity"]["detail"] == loaded["detail"]
    assert client.post("/api/activities/unknown/detail-sync").status_code == 404


def test_activity_detail_missing_and_failure_are_distinct(tmp_path):
    from apps.api.app.garmin.gateway import GarminUnavailable

    class VariableGateway(DemoGarminGateway):
        calls = 0
        fail = False

        async def get_activity(self, activity_id):
            self.calls += 1
            if self.fail:
                raise GarminUnavailable("Lectura temporalmente no disponible")
            return None

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'missing.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = VariableGateway()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    client = TestClient(create_app(gateway, sessions))

    gateway.fail = True
    failed = client.post("/api/activities/demo-101/detail-sync")
    assert failed.status_code == 503
    assert client.get("/api/activities/demo-101").json()["activity"]["detail_status"] == "unloaded"
    gateway.fail = False
    empty = client.post("/api/activities/demo-101/detail-sync").json()["activity"]
    assert empty["detail_status"] == "empty"
    assert empty["detail"] is None
    assert empty["detail_loaded_at"] is not None
    assert client.post("/api/activities/demo-101/detail-sync").json()["activity"] == empty
    assert gateway.calls == 2


def test_activity_detail_concurrent_posts_call_gateway_once(tmp_path):
    import httpx

    class SlowGateway(DemoGarminGateway):
        calls = 0

        async def get_activity(self, activity_id):
            self.calls += 1
            await asyncio.sleep(0.02)
            return await super().get_activity(activity_id)

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'concurrent.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = SlowGateway()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    app = create_app(gateway, sessions)

    async def request_twice():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await asyncio.gather(*(
                client.post("/api/activities/demo-101/detail-sync") for _ in range(2)
            ))

    responses = asyncio.run(request_twice())
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    assert gateway.calls == 1


def test_activity_detail_rejects_unexpected_or_unidentified_payload(tmp_path):
    class BadGateway(DemoGarminGateway):
        payload = {"secret_route": [[1, 2]], "avg_hr_bpm": 123}

        async def get_activity(self, activity_id):
            return self.payload

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'bad.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = BadGateway()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    client = TestClient(create_app(gateway, sessions))
    assert client.post("/api/activities/demo-101/detail-sync").status_code == 503
    assert client.get("/api/activities/demo-101").json()["activity"]["detail_status"] == "unloaded"

    gateway.payload = {"id": "demo-101", "avg_hr_bpm": 123, "secret_route": [[1, 2]]}
    response = client.post("/api/activities/demo-101/detail-sync")
    assert response.status_code == 200
    assert response.json()["activity"]["detail"] == {"id": "demo-101", "avg_hr_bpm": 123}


def test_activity_splits_sync_is_curated_cached_and_preserves_summary(tmp_path):
    class CountingGateway(DemoGarminGateway):
        calls = 0

        async def get_activity_splits(self, activity_id):
            self.calls += 1
            payload = await super().get_activity_splits(activity_id)
            if payload:
                payload["private_route"] = [[1, 2]]
                payload["laps"][0]["latitude"] = 4.5
            return payload

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'splits.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = CountingGateway()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    client = TestClient(create_app(gateway, sessions))
    original = client.get("/api/activities/demo-101").json()["activity"]
    assert original["splits_status"] == "unloaded"

    first = client.post("/api/activities/demo-101/splits-sync")
    assert first.status_code == 200
    loaded = first.json()["activity"]
    assert loaded["splits_status"] == "loaded"
    assert loaded["splits_loaded_at"] is not None
    assert loaded["splits"]["lap_count"] == 2
    assert "private_route" not in loaded["splits"]
    assert "latitude" not in loaded["splits"]["laps"][0]
    assert loaded["duration_seconds"] == original["duration_seconds"]
    assert client.post("/api/activities/demo-101/splits-sync").json()["activity"] == loaded
    assert gateway.calls == 1

    asyncio.run(sync.run_job(sync.create_or_resume()))
    assert client.get("/api/activities/demo-101").json()["activity"]["splits"] == loaded["splits"]
    assert client.post("/api/activities/unknown/splits-sync").status_code == 404


def test_activity_splits_missing_failure_and_invalid_payload_are_distinct(tmp_path):
    from apps.api.app.garmin.gateway import GarminUnavailable

    class VariableGateway(DemoGarminGateway):
        calls = 0
        outcome = "fail"

        async def get_activity_splits(self, activity_id):
            self.calls += 1
            if self.outcome == "fail":
                raise GarminUnavailable("Lectura temporalmente no disponible")
            if self.outcome == "invalid":
                return {"activity_id": activity_id, "laps": "private raw value"}
            return None

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'splits-missing.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = VariableGateway()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    client = TestClient(create_app(gateway, sessions))

    assert client.post("/api/activities/demo-101/splits-sync").status_code == 503
    assert client.get("/api/activities/demo-101").json()["activity"]["splits_status"] == "unloaded"
    gateway.outcome = "invalid"
    assert client.post("/api/activities/demo-101/splits-sync").status_code == 503
    assert client.get("/api/activities/demo-101").json()["activity"]["splits_status"] == "unloaded"
    gateway.outcome = "empty"
    empty = client.post("/api/activities/demo-101/splits-sync").json()["activity"]
    assert empty["splits_status"] == "empty"
    assert empty["splits"] is None
    assert client.post("/api/activities/demo-101/splits-sync").json()["activity"] == empty
    assert gateway.calls == 3


def test_sync_status_is_scoped_to_current_account(tmp_path):
    client, sync = demo_client(tmp_path)
    with sync.sessions.begin() as db:
        db.add(SyncJob(
            id="other-account-job", account_id="primary", status="succeeded",
            next_start=0, page_count=0, processed_count=0, last_error=None,
            created_at=utc_now(), updated_at=utc_now(),
        ))
    assert client.get("/api/sync/other-account-job").status_code == 404


def test_cached_daily_recovery_preserves_missing_metrics(tmp_path):
    client, sync = demo_client(tmp_path)
    recovery = RecoverySyncService(sync.sessions, sync.gateway, "demo")
    job_id = recovery.create_or_resume(date(2026, 11, 23), date(2026, 11, 25))
    asyncio.run(recovery.run_job(job_id))

    response = client.get("/api/recovery", params={"start_date": "2026-11-23", "end_date": "2026-11-26"})
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "demo"
    assert body["days_with_data"] == 3
    assert body["days"][0]["metrics"]["sleep_seconds"] == {
        "value": 28800.0, "unit": "s", "source": "synthetic",
    }
    assert "sleep_score" not in body["days"][0]["metrics"]
    assert body["days"][3]["metrics"] == {}
    assert client.get(f"/api/recovery/sync/{job_id}").json()["status"] == "succeeded"
    assert client.get("/api/recovery", params={"start_date": "2026-11-01", "end_date": "2026-12-02"}).status_code == 422


def test_first_sync_starts_ninety_day_recovery_job(tmp_path):
    client, _ = demo_client(tmp_path)
    response = client.post("/api/sync")
    assert response.status_code == 202
    recovery_id = response.json()["recovery_job_id"]
    status = client.get(f"/api/recovery/sync/{recovery_id}")
    assert status.status_code == 200
    assert (date.fromisoformat(status.json()["end_date"]) - date.fromisoformat(status.json()["start_date"])).days == 89


def test_demo_sync_finishes_both_read_jobs(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'both.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    with TestClient(create_app(DemoGarminGateway(), sessions)) as client:
        response = client.post("/api/sync")
        assert response.status_code == 202
        activity_id = response.json()["id"]
        recovery_id = response.json()["recovery_job_id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            activity = client.get(f"/api/sync/{activity_id}").json()
            recovery = client.get(f"/api/recovery/sync/{recovery_id}").json()
            if activity["status"] == recovery["status"] == "succeeded":
                break
            time.sleep(0.01)
        assert activity["status"] == "succeeded"
        assert recovery["status"] == "succeeded"
        assert client.get("/api/activities").json()["total"] == 5
        next_response = client.post("/api/sync")
        next_recovery = client.get(f"/api/recovery/sync/{next_response.json()['recovery_job_id']}").json()
        assert (date.fromisoformat(next_recovery["end_date"]) - date.fromisoformat(next_recovery["start_date"])).days == 6


def test_history_sync_endpoint_uses_full_scan_and_rejects_mode_conflict(tmp_path):
    client, sync = demo_client(tmp_path)
    asyncio.run(sync.run_job(sync.create_or_resume(), page_size=2))
    response = client.post("/api/sync/history")
    assert response.status_code == 202
    assert response.json()["full_history"] is True
    assert client.get(f"/api/sync/{response.json()['id']}").json()["full_history"] is True
    conflict_client, conflict_sync = demo_client(tmp_path / "conflict")
    conflict_sync.create_or_resume(full_history=True)
    assert conflict_client.post("/api/sync").status_code == 409


def test_older_recovery_endpoint_uses_explicit_floor_and_reports_completion(tmp_path):
    client, sync = demo_client(tmp_path)
    recovery = RecoverySyncService(sync.sessions, sync.gateway, "demo")
    asyncio.run(recovery.run_job(recovery.create_or_resume(date(2026, 11, 23), date(2026, 11, 25))))

    complete = client.post("/api/recovery/sync/older", params={"earliest_date": "2026-11-23"})
    assert complete.status_code == 200
    assert complete.json() == {"id": None, "status": "complete"}

    older = client.post("/api/recovery/sync/older", params={"earliest_date": "2026-01-01"})
    assert older.status_code == 202
    assert older.json()["end_date"] == "2026-11-22"
    assert (date.fromisoformat(older.json()["end_date"]) - date.fromisoformat(older.json()["start_date"])).days == 89


def test_recent_recovery_uses_configured_local_date_and_cached_coverage(tmp_path, monkeypatch):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = datetime(2026, 11, 30, 12, 30, tzinfo=timezone.utc)
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr(importlib.import_module("apps.api.app.main"), "datetime", FixedDateTime)
    monkeypatch.setenv("APP_TIMEZONE", "Pacific/Kiritimati")
    client, sync = demo_client(tmp_path)
    with sync.sessions.begin() as db:
        for day, value in ((date(2026, 11, 29), 72), (date(2026, 12, 1), 81)):
            db.add(DailyMetric(
                account_id="demo", local_date=day, metric_type="sleep_score", value=value,
                unit="score", source="synthetic", updated_at=utc_now(),
            ))
    response = client.get("/api/recovery/recent", params={"days": 3})
    assert response.status_code == 200
    body = response.json()
    assert (body["start_date"], body["end_date"], body["days_with_data"]) == ("2026-11-29", "2026-12-01", 2)
    assert [day["date"] for day in body["days"]] == ["2026-11-29", "2026-11-30", "2026-12-01"]
    assert body["days"][1]["metrics"] == {}
    assert body["days"][2]["metrics"]["sleep_score"]["value"] == 81
    assert client.get("/api/recovery/recent", params={"days": 0}).status_code == 422
    assert client.get("/api/recovery/recent", params={"days": 32}).status_code == 422

    monkeypatch.setenv("APP_TIMEZONE", "America/Bogota")
    bogota_client, _ = demo_client(tmp_path / "bogota")
    assert bogota_client.get("/api/recovery/recent", params={"days": 1}).json()["end_date"] == "2026-11-30"
