import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.garmin.mcp_client import LocalMcpWorkoutPublicationGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Base


def make_client(tmp_path, monkeypatch, gateway=None):
    monkeypatch.setenv("GARMIN_MODE", "demo")
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'workouts.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    return TestClient(create_app(DemoGarminGateway(), sessions, publication_gateway=gateway or DemoGarminGateway()))


def test_workout_crud_revision_and_preview_flags_missing_hr_zone(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    created = client.post("/api/workouts", json={"name": "Umbral", "sport": "road_cycling", "steps": [
        {"kind": "warmup", "duration_type": "seconds", "duration_value": 600},
        {"kind": "repeat", "repeat_count": 4, "steps": [
            {"kind": "interval", "duration_type": "seconds", "duration_value": 180,
             "target": {"type": "power_percent_ftp", "minimum": 95, "maximum": 105}},
            {"kind": "recovery", "duration_type": "seconds", "duration_value": 120,
             "target": {"type": "heart_rate_zone", "zone_name": "Z2", "minimum": 1, "maximum": 1}},
        ]},
        {"kind": "cooldown", "duration_type": "meters", "duration_value": 1000},
    ]})
    assert created.status_code == 201
    workout = created.json()["workout"]
    assert workout["revision"] == 1
    preview = client.get(f"/api/workouts/{workout['id']}/preview").json()
    assert preview["valid"] is False
    assert preview["garmin_translation"] == "blocked"
    assert preview["external_effect"] is False
    assert preview["garmin_dto_preview"] is None
    assert preview["known_duration_seconds"] == 1800
    assert preview["duration_complete"] is False
    assert [item["code"] for item in preview["flags"]] == ["duration_unknown"]
    assert [item["code"] for item in preview["issues"]] == ["missing_target_basis"]
    assert preview["issues"][0]["path"] == "steps[1].steps[1].target"

    changed = client.put(f"/api/workouts/{workout['id']}", json={"name": "Fondo", "sport": "running", "steps": [
        {"kind": "open", "notes": "Suave, a sensaciones"},
    ]})
    assert changed.json()["workout"]["revision"] == 2
    open_preview = client.get(f"/api/workouts/{workout['id']}/preview").json()
    assert open_preview["flags"][0]["code"] == "open_step"
    assert open_preview["known_duration_seconds"] == 0
    assert open_preview["garmin_translation"] == "blocked"
    revisions = client.get(f"/api/workouts/{workout['id']}/revisions").json()["revisions"]
    assert [item["revision"] for item in revisions] == [1]
    assert revisions[0]["snapshot"]["name"] == "Umbral"
    assert client.get("/api/workouts").json()["workouts"][0]["name"] == "Fondo"
    assert client.delete(f"/api/workouts/{workout['id']}").json()["external_effect"] is False
    assert client.get(f"/api/workouts/{workout['id']}").status_code == 404


def test_workout_preview_builds_audited_garmin_dto_without_external_effect(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    created = client.post("/api/workouts", json={"name": "Repeticiones", "sport": "running", "steps": [
        {"kind": "warmup", "duration_type": "seconds", "duration_value": 300},
        {"kind": "repeat", "repeat_count": 3, "steps": [
            {"kind": "interval", "duration_type": "meters", "duration_value": 400,
             "target": {"type": "pace_seconds_per_km", "minimum": 240, "maximum": 300}},
            {"kind": "recovery", "duration_type": "seconds", "duration_value": 90,
             "target": {"type": "heart_rate_bpm", "minimum": 110, "maximum": 140}},
        ]},
    ]}).json()["workout"]
    preview = client.get(f"/api/workouts/{created['id']}/preview").json()
    dto = preview["garmin_dto_preview"]
    assert preview["valid"] is True
    assert preview["garmin_translation"] == "preview_ready"
    assert preview["external_effect"] is False
    assert dto["workoutName"] == "Repeticiones"
    group = dto["workoutSegments"][0]["workoutSteps"][1]
    assert group["type"] == "RepeatGroupDTO"
    assert group["stepOrder"] == 2 and group["numberOfIterations"] == 3
    assert group["workoutSteps"][0]["stepOrder"] == 3
    assert group["workoutSteps"][0]["targetValueOne"] == 1000 / 300
    assert group["workoutSteps"][0]["targetValueTwo"] == 1000 / 240
    assert group["workoutSteps"][1]["targetValueOne"] == 110


def test_workout_preview_marks_unmapped_targets_and_maps_strength_metadata(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    cadence = client.post("/api/workouts", json={"name": "Cadencia", "sport": "road_cycling", "steps": [
        {"kind": "interval", "duration_type": "seconds", "duration_value": 60,
         "target": {"type": "cadence_rpm", "minimum": 80, "maximum": 95}},
    ]}).json()["workout"]
    cadence_preview = client.get(f"/api/workouts/{cadence['id']}/preview").json()
    assert cadence_preview["garmin_translation"] == "blocked"
    assert cadence_preview["issues"][0]["code"] == "unsupported_target"
    assert cadence_preview["garmin_dto_preview"] is None

    assert client.post("/api/workouts", json={"name": "Fuerza sin ejercicio", "sport": "strength", "steps": [
        {"kind": "interval", "duration_type": "repetitions", "duration_value": 10},
    ]}).status_code == 422
    strength_response = client.post("/api/workouts", json={"name": "Sentadillas", "sport": "strength", "steps": [
        {"kind": "interval", "duration_type": "repetitions", "duration_value": 10,
         "category": "SQUAT", "exercise_name": "BARBELL_SQUAT"},
    ]}).json()["workout"]
    strength_preview = client.get(f"/api/workouts/{strength_response['id']}/preview").json()
    strength_dto = strength_preview["garmin_dto_preview"]
    assert strength_preview["garmin_translation"] == "preview_ready"
    assert strength_dto["sportType"] == {"sportTypeId": 5, "sportTypeKey": "strength_training"}
    exercise = strength_dto["workoutSegments"][0]["workoutSteps"][0]
    assert exercise["category"] == "SQUAT" and exercise["exerciseName"] == "BARBELL_SQUAT"
    assert exercise["endCondition"] == {"conditionTypeId": 10, "conditionTypeKey": "reps"}

    mobility = client.post("/api/workouts", json={"name": "Movilidad", "sport": "mobility", "steps": [
        {"kind": "interval", "duration_type": "seconds", "duration_value": 120},
    ]}).json()["workout"]
    mobility_preview = client.get(f"/api/workouts/{mobility['id']}/preview").json()
    assert mobility_preview["garmin_dto_preview"]["sportType"] == {"sportTypeId": 11, "sportTypeKey": "mobility"}


def test_workout_rejects_implicit_units_and_invalid_repeat_tree(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    root = {"name": "Prueba", "sport": "running"}
    assert client.post("/api/workouts", json={**root, "steps": [{"kind": "interval", "duration_value": 60}]}).status_code == 422
    assert client.post("/api/workouts", json={**root, "steps": [{"kind": "repeat", "repeat_count": 3, "steps": []}]}).status_code == 422
    assert client.post("/api/workouts", json={**root, "steps": [{"kind": "interval", "duration_type": "seconds", "duration_value": 60, "duration_unit": "seconds"}]}).status_code == 422


def _publication_request(client, name="Publicable", device_id="synthetic-watch-1", calendar_date="2026-12-10",
                         idempotency_key="local-workout-revision-1"):
    workout = client.post("/api/workouts", json={"name": name, "sport": "running", "steps": [
        {"kind": "interval", "duration_type": "seconds", "duration_value": 600},
    ]}).json()["workout"]
    preview = client.get(f"/api/workouts/{workout['id']}/preview").json()
    request = {"confirm": True, "revision": workout["revision"], "preview_hash": preview["preview_hash"],
               "idempotency_key": idempotency_key, "calendar_date": calendar_date, "device_id": device_id}
    return workout["id"], request


def test_simulated_publication_is_confirmed_and_idempotent_across_double_submit(tmp_path, monkeypatch):
    class SlowUploadGateway(DemoGarminGateway):
        async def create_workout(self, dto, idempotency_key):
            await asyncio.sleep(0.03)
            return await super().create_workout(dto, idempotency_key)

    gateway = SlowUploadGateway()
    client = make_client(tmp_path, monkeypatch, gateway)
    workout_id, request = _publication_request(client)
    async def submit_twice():
        transport = httpx.ASGITransport(app=client.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
            return await asyncio.gather(
                async_client.post(f"/api/workouts/{workout_id}/publish", json=request),
                async_client.post(f"/api/workouts/{workout_id}/publish", json=request),
            )
    first, second = asyncio.run(submit_twice())
    assert first.status_code == second.status_code == 200
    operation = first.json()
    assert second.json()["id"] == operation["id"]
    assert operation["state"] == "device_requested"
    assert operation["external_effect"] is False
    assert operation["steps"]["upload"]["status"] == "uploaded"
    assert operation["steps"]["schedule"]["status"] == "scheduled"
    assert operation["steps"]["device"]["status"] == "requested"
    assert operation["steps"]["device"]["delivery_confirmed"] is False
    assert len(gateway.simulated_workouts) == len(gateway.simulated_schedules) == len(gateway.simulated_device_requests) == 1
    assert gateway.write_call_counts == {"upload": 1, "schedule": 1, "device": 1}


def test_publication_timeout_reconciles_created_workout_before_retry(tmp_path, monkeypatch):
    class TimeoutAfterCreateGateway(DemoGarminGateway):
        timeout_next_upload = True

        async def create_workout(self, dto, idempotency_key):
            result = await super().create_workout(dto, idempotency_key)
            if self.timeout_next_upload:
                self.timeout_next_upload = False
                raise TimeoutError("synthetic timeout after remote effect")
            return result

    gateway = TimeoutAfterCreateGateway()
    client = make_client(tmp_path, monkeypatch, gateway)
    workout_id, request = _publication_request(client, device_id=None, calendar_date=None,
                                                idempotency_key="timeout-operation-key")
    first = client.post(f"/api/workouts/{workout_id}/publish", json=request).json()
    assert first["state"] == "unknown"
    assert first["steps"]["upload"]["status"] == "unknown"
    retried = client.post(f"/api/publications/{first['id']}/retry").json()
    assert retried["state"] == "uploaded"
    assert retried["steps"]["upload"]["workout_id"] == next(iter(gateway.simulated_workouts.values()))["workout_id"]
    assert gateway.write_call_counts["upload"] == 1
    assert len(gateway.simulated_workouts) == 1


def test_publication_history_is_redacted_append_only_across_unknown_retry(tmp_path, monkeypatch):
    class TimeoutAfterCreateGateway(DemoGarminGateway):
        timeout_next_upload = True

        async def create_workout(self, dto, idempotency_key):
            result = await super().create_workout(dto, idempotency_key)
            if self.timeout_next_upload:
                self.timeout_next_upload = False
                raise TimeoutError("sensitive provider response must not be persisted")
            return result

    gateway = TimeoutAfterCreateGateway()
    client = make_client(tmp_path, monkeypatch, gateway)
    workout_id, request = _publication_request(
        client, name="Plan privado", device_id=None, calendar_date=None,
        idempotency_key="private-idempotency-key",
    )
    first = client.post(f"/api/workouts/{workout_id}/publish", json=request).json()
    assert first["state"] == "unknown"

    history_url = f"/api/publications/{first['id']}/history"
    before_retry = client.get(history_url)
    assert before_retry.status_code == 200
    first_events = before_retry.json()["events"]
    assert any(event["component"] == "upload" and event["from_status"] == "pending"
               and event["to_status"] == "unknown" and event["error_code"] == "upload_timeout"
               and event["attempt"] == 1 for event in first_events)

    retried = client.post(f"/api/publications/{first['id']}/retry").json()
    assert retried["state"] == "uploaded"
    after_retry = client.get(history_url)
    assert after_retry.status_code == 200
    events = after_retry.json()["events"]
    assert len(events) > len(first_events)
    assert events[:len(first_events)] == first_events
    assert any(event["component"] == "upload" and event["from_status"] == "unknown"
               and event["to_status"] == "uploaded" and event["attempt"] == 2 for event in events)

    serialized = after_retry.text
    for private_value in (
        "Plan privado", "private-idempotency-key", "dto_json", "workout_id", "device_id",
        "sensitive provider response", "demo-workout",
    ):
        assert private_value not in serialized
    assert client.get("/api/publications/not-an-operation/history").status_code == 404


def test_real_publication_unknown_timeout_never_creates_a_second_workout(tmp_path, monkeypatch):
    class AmbiguousExternalGateway(DemoGarminGateway):
        external_effect = True
        supports_device_delivery = False
        create_attempts = 0

        async def find_created_workout(self, dto, idempotency_key):
            return None

        async def create_workout(self, dto, idempotency_key):
            self.create_attempts += 1
            raise TimeoutError("synthetic ambiguous external outcome")

    gateway = AmbiguousExternalGateway()
    client = make_client(tmp_path, monkeypatch, gateway)
    mode = client.get("/api/publication-mode").json()
    assert mode == {"mode": "garmin", "external_effect": True,
                    "supports_device_delivery": False, "available": True}
    workout_id, request = _publication_request(client, device_id=None, calendar_date=None,
                                                idempotency_key="external-timeout-key")
    first = client.post(f"/api/workouts/{workout_id}/publish", json=request).json()
    assert first["external_effect"] is True
    assert first["state"] == "unknown"
    retried = client.post(f"/api/publications/{first['id']}/retry").json()
    assert retried["state"] == "unknown"
    assert retried["last_error_code"] == "upload_requires_manual_reconciliation"
    assert gateway.create_attempts == 1


def test_real_publication_rejects_unreconcilable_device_push_before_writing(tmp_path, monkeypatch):
    class ExternalGateway(DemoGarminGateway):
        external_effect = True
        supports_device_delivery = False
        create_attempts = 0

        async def create_workout(self, dto, idempotency_key):
            self.create_attempts += 1
            return await super().create_workout(dto, idempotency_key)

    gateway = ExternalGateway()
    client = make_client(tmp_path, monkeypatch, gateway)
    workout_id, request = _publication_request(client, idempotency_key="external-device-key")
    response = client.post(f"/api/workouts/{workout_id}/publish", json=request)
    assert response.status_code == 409
    assert "no se puede reconciliar" in response.json()["detail"]
    assert gateway.create_attempts == 0


def test_real_workout_writes_are_opt_in_and_local_only(tmp_path, monkeypatch):
    monkeypatch.setenv("GARMIN_MODE", "real")
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("GARMIN_WORKOUT_WRITES_ENABLED", "true")
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'write-opt-in.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    app = create_app(sessions=sessions)
    assert isinstance(app.state.synthetic_publication_gateway, LocalMcpWorkoutPublicationGateway)

    monkeypatch.setenv("GARMIN_MODE", "demo")
    with pytest.raises(ValueError, match="GARMIN_MODE=real"):
        create_app(sessions=sessions)


def test_publication_schedule_timeout_reconciles_same_calendar_entry(tmp_path, monkeypatch):
    class TimeoutAfterScheduleGateway(DemoGarminGateway):
        timeout_next_schedule = True

        async def schedule_workout(self, external_workout_id, calendar_date, idempotency_key):
            result = await super().schedule_workout(external_workout_id, calendar_date, idempotency_key)
            if self.timeout_next_schedule:
                self.timeout_next_schedule = False
                raise TimeoutError("synthetic timeout after schedule")
            return result

    gateway = TimeoutAfterScheduleGateway()
    client = make_client(tmp_path, monkeypatch, gateway)
    workout_id, request = _publication_request(client, device_id=None, idempotency_key="schedule-timeout-key")
    first = client.post(f"/api/workouts/{workout_id}/publish", json=request).json()
    assert first["steps"]["upload"]["status"] == "uploaded"
    assert first["steps"]["schedule"]["status"] == "unknown"
    retried = client.post(f"/api/publications/{first['id']}/retry").json()
    assert retried["steps"]["schedule"]["status"] == "scheduled"
    assert retried["steps"]["schedule"]["scheduled_workout_id"] == next(iter(gateway.simulated_schedules.values()))["scheduled_workout_id"]
    assert gateway.write_call_counts == {"upload": 1, "schedule": 1, "device": 0}
    assert len(gateway.simulated_schedules) == 1


def test_device_failure_retry_does_not_recreate_or_reschedule_workout(tmp_path, monkeypatch):
    class FailDeviceOnceGateway(DemoGarminGateway):
        device_attempts = 0

        async def send_workout_to_device(self, external_workout_id, device_id, idempotency_key):
            self.device_attempts += 1
            if self.device_attempts == 1:
                raise RuntimeError("synthetic device rejection")
            await asyncio.sleep(0.03)
            return await super().send_workout_to_device(external_workout_id, device_id, idempotency_key)

    gateway = FailDeviceOnceGateway()
    client = make_client(tmp_path, monkeypatch, gateway)
    workout_id, request = _publication_request(client, idempotency_key="device-retry-operation")
    first = client.post(f"/api/workouts/{workout_id}/publish", json=request).json()
    assert first["state"] == "failed"
    assert first["steps"]["upload"]["status"] == "uploaded"
    assert first["steps"]["schedule"]["status"] == "scheduled"
    assert first["steps"]["device"]["status"] == "failed"
    async def retry_twice():
        transport = httpx.ASGITransport(app=client.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
            return await asyncio.gather(
                async_client.post(f"/api/publications/{first['id']}/retry"),
                async_client.post(f"/api/publications/{first['id']}/retry"),
            )
    retried, retried_again = [response.json() for response in asyncio.run(retry_twice())]
    assert retried["state"] == retried_again["state"] == "device_requested"
    assert gateway.write_call_counts == {"upload": 1, "schedule": 1, "device": 1}
    assert len(gateway.simulated_workouts) == len(gateway.simulated_schedules) == len(gateway.simulated_device_requests) == 1


def test_device_timeout_reconciles_accepted_request_without_resending(tmp_path, monkeypatch):
    class TimeoutAfterDeviceGateway(DemoGarminGateway):
        timeout_next_device = True

        async def send_workout_to_device(self, external_workout_id, device_id, idempotency_key):
            result = await super().send_workout_to_device(external_workout_id, device_id, idempotency_key)
            if self.timeout_next_device:
                self.timeout_next_device = False
                raise TimeoutError("synthetic timeout after accepted request")
            return result

    gateway = TimeoutAfterDeviceGateway()
    client = make_client(tmp_path, monkeypatch, gateway)
    workout_id, request = _publication_request(client, idempotency_key="device-timeout-operation")
    first = client.post(f"/api/workouts/{workout_id}/publish", json=request).json()
    assert first["steps"]["upload"]["status"] == "uploaded"
    assert first["steps"]["schedule"]["status"] == "scheduled"
    assert first["steps"]["device"]["status"] == "unknown"
    retried = client.post(f"/api/publications/{first['id']}/retry").json()
    assert retried["steps"]["device"]["status"] == "requested"
    assert retried["steps"]["device"]["request_id"] == next(iter(gateway.simulated_device_requests.values()))["device_request_id"]
    assert gateway.write_call_counts == {"upload": 1, "schedule": 1, "device": 1}
    assert len(gateway.simulated_workouts) == len(gateway.simulated_schedules) == len(gateway.simulated_device_requests) == 1


def test_simulated_publication_requires_confirmation_and_current_preview(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    workout_id, request = _publication_request(client, device_id=None, calendar_date=None,
                                                idempotency_key="confirmation-required-key")
    request["confirm"] = False
    assert client.post(f"/api/workouts/{workout_id}/publish", json=request).status_code == 400
    request["confirm"] = True
    request["preview_hash"] = "0" * 64
    assert client.post(f"/api/workouts/{workout_id}/publish", json=request).status_code == 409


def test_idempotency_key_cannot_be_reused_for_another_workout(tmp_path, monkeypatch):
    gateway = DemoGarminGateway()
    client = make_client(tmp_path, monkeypatch, gateway)
    workout_id, request = _publication_request(client, device_id=None, calendar_date=None,
                                                idempotency_key="reused-across-workouts")
    assert client.post(f"/api/workouts/{workout_id}/publish", json=request).status_code == 200
    other_id, other_request = _publication_request(client, device_id=None, calendar_date=None,
                                                    idempotency_key="reused-across-workouts")
    assert client.get(f"/api/workouts/{other_id}/preview").json()["preview_hash"] == request["preview_hash"]
    assert client.post(f"/api/workouts/{other_id}/publish", json=other_request).status_code == 409
    assert len(gateway.simulated_workouts) == 1


def test_rescheduling_same_revision_reuses_one_synthetic_workout_id(tmp_path, monkeypatch):
    gateway = DemoGarminGateway()
    client = make_client(tmp_path, monkeypatch, gateway)
    workout_id, request = _publication_request(client, device_id=None, calendar_date="2026-12-10",
                                                idempotency_key="schedule-date-one")
    first = client.post(f"/api/workouts/{workout_id}/publish", json=request).json()
    second_request = {**request, "calendar_date": "2026-12-11", "idempotency_key": "schedule-date-two"}
    second = client.post(f"/api/workouts/{workout_id}/publish", json=second_request).json()
    assert first["steps"]["upload"]["workout_id"] == second["steps"]["upload"]["workout_id"]
    assert first["steps"]["schedule"]["scheduled_workout_id"] != second["steps"]["schedule"]["scheduled_workout_id"]
    assert len(gateway.simulated_workouts) == 1
    assert len(gateway.simulated_schedules) == 2


def test_real_mode_simulation_uses_isolated_gateway_without_real_writes(tmp_path, monkeypatch):
    monkeypatch.setenv("GARMIN_MODE", "real")
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'real-mode.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = DemoGarminGateway()
    client = TestClient(create_app(gateway, sessions, publication_gateway=DemoGarminGateway()))
    workout = client.post("/api/workouts", json={"name": "Run", "sport": "running", "steps": [
        {"kind": "interval", "duration_type": "seconds", "duration_value": 300},
    ]}).json()["workout"]
    preview = client.get(f"/api/workouts/{workout['id']}/preview").json()
    response = client.post(f"/api/workouts/{workout['id']}/publish", json={
        "confirm": True, "revision": workout["revision"], "preview_hash": preview["preview_hash"],
        "idempotency_key": "real-mode-is-disabled",
    })
    assert response.status_code == 200
    assert response.json()["external_effect"] is False
    assert response.json()["steps"]["upload"]["workout_id"].startswith("demo-workout-")
    assert gateway.write_call_counts == {"upload": 0, "schedule": 0, "device": 0}
