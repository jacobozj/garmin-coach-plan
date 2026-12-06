"""Curated FIT series contract, pagination and local cache tests."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from datetime import datetime, timezone
from garmin_fit_sdk import Encoder

from apps.api.app.garmin.activity_series import ActivitySeriesCollector, PAGE_LIMIT
from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.garmin.gateway import GarminUnavailable
from apps.api.app.garmin.mcp_client import LocalMcpGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base
from apps.api.app.sync import SyncService


ROOT = Path(__file__).resolve().parents[3]


def test_local_fit_decoder_exposes_only_standard_series_fields():
    from apps.api.app.garmin.connectiq_fit import decode_activity_series_fit

    encoder = Encoder()
    encoder.write_mesg({
        "mesg_num": 20,
        "timestamp": datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
        "heart_rate": 142,
        "cadence": 84,
        "speed": 4.2,
        "altitude": 1234.5,
        "distance": 8.4,
        "power": 215,
        "position_lat": 123456,
        "position_long": 654321,
    })
    decoded = decode_activity_series_fit(encoder.close())
    fields = decoded["messages"][0]["fields"]
    assert decoded["record_count"] == 1
    assert {field["name"] for field in fields} == {
        "timestamp", "heart_rate", "cadence", "speed", "altitude", "distance", "power",
    }
    assert {field["name"]: field.get("units") for field in fields} == {
        "timestamp": None, "heart_rate": "bpm", "cadence": "rpm", "speed": "m/s",
        "altitude": "m", "distance": "m", "power": "watts",
    }


def test_synthetic_fit_series_paginates_and_discards_location():
    fixture = json.loads((ROOT / "fixtures/activity_fit_series_examples.json").read_text(encoding="utf-8"))
    assert fixture["synthetic"] is True
    gateway = DemoGarminGateway()
    collector = ActivitySeriesCollector("demo-101")
    page = asyncio.run(gateway.get_activity_fit_messages("demo-101", 0, 2))
    assert collector.add_page(page) == 2
    second = asyncio.run(gateway.get_activity_fit_messages("demo-101", 2, 2))
    assert collector.add_page(second) is None
    result = collector.result()
    assert result["record_count"] == 3
    assert result["status"] == "loaded"
    assert result["metrics"]["heart_rate"]["sample_count"] == 2
    assert result["metrics"]["heart_rate"]["coverage_percent"] == 66.7
    assert result["metrics"]["power"]["samples"][-1]["value"] == 0
    serialized = json.dumps(result)
    assert "position_lat" not in serialized
    assert "position_long" not in serialized
    assert "raw_value" not in serialized


def test_series_collector_rejects_wrong_identity_and_nonadvancing_page():
    gateway = DemoGarminGateway()
    page = asyncio.run(gateway.get_activity_fit_messages("demo-101", 0, 2))
    wrong = dict(page, activity_id="demo-102")
    with pytest.raises(GarminUnavailable, match="no corresponde"):
        ActivitySeriesCollector("demo-101").add_page(wrong)

    malformed = json.loads(json.dumps(page))
    malformed["pagination"]["next_offset"] = 0
    with pytest.raises(GarminUnavailable, match="no avanzó"):
        ActivitySeriesCollector("demo-101").add_page(malformed)


def test_fit_series_mcp_call_is_record_only_and_masks_errors(tmp_path):
    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            assert method == "call_tool"
            assert args == ("get_activity_series_fit", {
                "activity_id": "123", "message_offset": 0, "message_limit": 1000,
            })
            return SimpleNamespace(isError=False, content=[SimpleNamespace(
                type="text", text='{"activity_id":123,"fit_size_bytes":50,"record_stream":{"included":true,"total_count":0,"returned_count":0},"pagination":{"total_eligible_count":0,"returned_count":0,"offset":0,"limit":1000},"messages":[]}',
            )])

    response = asyncio.run(FakeGateway(tmp_path).get_activity_fit_messages("123", 0, 1000))
    assert response["activity_id"] == 123

    class ErrorGateway(FakeGateway):
        async def _request(self, method, *args):
            return SimpleNamespace(isError=False, content=[SimpleNamespace(
                type="text", text="Error downloading FIT data for activity 123: private response body",
            )])

    with pytest.raises(GarminUnavailable) as error:
        asyncio.run(ErrorGateway(tmp_path).get_activity_fit_messages("123", 0, 1000))
    assert "private response body" not in str(error.value)


def test_series_endpoint_caches_results_and_retries_failures(tmp_path):
    class CountingGateway(DemoGarminGateway):
        calls = 0
        fail = False

        async def get_activity_fit_messages(self, activity_id, offset, limit):
            self.calls += 1
            if self.fail:
                raise GarminUnavailable("Fallo temporal sintético")
            return await super().get_activity_fit_messages(activity_id, offset, limit)

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'series.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = CountingGateway()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    client = TestClient(create_app(gateway, sessions))

    assert client.get("/api/activities/demo-101/series").json()["status"] == "unloaded"
    gateway.fail = True
    assert client.post("/api/activities/demo-101/series-sync").status_code == 503
    assert client.get("/api/activities/demo-101/series").json()["status"] == "unloaded"
    gateway.fail = False
    loaded = client.post("/api/activities/demo-101/series-sync")
    assert loaded.status_code == 200
    body = loaded.json()
    assert body["status"] == "loaded"
    assert body["metrics"]["cadence"]["unit"] == "rpm"
    assert body["metrics"]["heart_rate"]["sample_count"] == 2
    assert "position" not in loaded.text
    assert client.post("/api/activities/demo-101/series-sync").json() == body
    assert gateway.calls == 2

    with sessions() as db:
        row = db.scalar(select(Activity).where(Activity.external_id == "demo-101"))
        assert "position" not in json.dumps(row.series_json)
        assert row.series_json["metrics"]["heart_rate"]["sample_count"] == 2

    restarted = TestClient(create_app(gateway, sessions))
    assert restarted.get("/api/activities/demo-101/series").json() == body
    assert gateway.calls == 2


def test_series_without_sensor_data_is_empty_not_zero(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'empty-series.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = DemoGarminGateway()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    client = TestClient(create_app(gateway, sessions))
    result = client.post("/api/activities/demo-105/series-sync").json()
    assert result["status"] == "empty"
    assert result["metrics"]["heart_rate"]["sample_count"] == 0
    assert result["metrics"]["heart_rate"]["samples"] == []
