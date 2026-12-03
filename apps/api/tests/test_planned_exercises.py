from fastapi.testclient import TestClient

from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Base


def client_for(tmp_path, monkeypatch, mode="demo"):
    monkeypatch.setenv("GARMIN_MODE", mode)
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'exercises.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    client = TestClient(create_app(DemoGarminGateway(), sessions))
    plan = client.post("/api/plans", json={"name":"Rutina", "start_date":"2026-12-01", "end_date":"2026-12-31"}).json()["plan"]
    return client, plan


def planned_session(client, plan, sport="strength"):
    return client.post(f"/api/plans/{plan['id']}/sessions", json={
        "title":"Rutina local", "sport":sport, "local_date":"2026-12-03", "status":"planned",
    }).json()["session"]


def path(plan, session, suffix=""):
    return f"/api/plans/{plan['id']}/sessions/{session['id']}/exercises{suffix}"


def test_exercises_crud_optional_values_and_reorder(tmp_path, monkeypatch):
    client, plan = client_for(tmp_path, monkeypatch)
    session = planned_session(client, plan)
    root = path(plan, session)
    first = client.post(root, json={"name":"Sentadilla", "sets":3, "repetitions":8, "load_kg":40, "rest_seconds":90}).json()["exercise"]
    second = client.post(root, json={"name":"Movilidad de cadera", "duration_seconds":60}).json()["exercise"]
    assert first["source"] == "manual" and first["ordinal"] == 0
    assert first["duration_seconds"] is None and first["rest_seconds"] == 90
    assert second["sets"] is None and second["load_kg"] is None

    reordered = client.put(root + "/reorder", json={"exercise_ids":[second["id"], first["id"]]}).json()["exercises"]
    assert [(item["name"], item["ordinal"]) for item in reordered] == [("Movilidad de cadera", 0), ("Sentadilla", 1)]
    patched = client.patch(root + "/" + first["id"], json={"load_kg":None, "rest_seconds":0}).json()["exercise"]
    assert patched["load_kg"] is None and patched["rest_seconds"] == 0
    assert client.get(root).json()["exercises"][1]["id"] == first["id"]
    assert client.delete(root + "/" + first["id"]).json()["external_effect"] is False


def test_exercises_restricted_to_strength_mobility_and_account_session_ownership(tmp_path, monkeypatch):
    client, plan = client_for(tmp_path, monkeypatch)
    running = planned_session(client, plan, "running")
    assert client.get(path(plan, running)).status_code == 409
    strength = planned_session(client, plan)
    exercise = client.post(path(plan, strength), json={"name":"Puente", "duration_seconds":30}).json()["exercise"]
    monkeypatch.setenv("GARMIN_MODE", "real")
    real, _ = client_for(tmp_path / "other", monkeypatch, "real")
    assert real.get(path(plan, strength)).status_code == 404
    assert client.get(path(plan, strength, "/" + exercise["id"])).status_code == 200


def test_exercise_input_and_reorder_are_strict(tmp_path, monkeypatch):
    client, plan = client_for(tmp_path, monkeypatch)
    session = planned_session(client, plan, "mobility")
    root = path(plan, session)
    assert client.post(root, json={"name":"Estiramiento", "sets":0}).status_code == 422
    a = client.post(root, json={"name":"A"}).json()["exercise"]
    b = client.post(root, json={"name":"B"}).json()["exercise"]
    assert client.put(root + "/reorder", json={"exercise_ids":[a["id"]]}).status_code == 422
    assert client.put(root + "/reorder", json={"exercise_ids":[a["id"], a["id"]]}).status_code == 422
    assert client.post(root, json={"name":"C", "garmin_id":"x"}).status_code == 422
