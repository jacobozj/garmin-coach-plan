"""Synthetic FIT record contract and privacy checks for power series."""

import asyncio
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from apps.api.app.garmin.activity_power import (
    PAGE_LIMIT, PowerCollector, PowerField, STANDARD_POWER, configured_fields,
)
from apps.api.app.garmin.demo import DemoGarminGateway
from apps.api.app.garmin.gateway import GarminUnavailable
from apps.api.app.garmin.mcp_client import LocalMcpGarminGateway
from apps.api.app.main import create_app
from apps.api.app.persistence.database import make_session_factory
from apps.api.app.persistence.models import Activity, Base
from apps.api.app.sync import SyncService
from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[3]


def test_synthetic_fit_examples_are_explicit_and_location_never_persists():
    fixture = json.loads((ROOT / "fixtures/activity_fit_power_examples.json").read_text(encoding="utf-8"))
    assert fixture["synthetic"] is True
    gateway = DemoGarminGateway()
    collector = PowerCollector("demo-101", (STANDARD_POWER, PowerField("synthetic_ci_power", 42, "watts", "connect_iq")))
    page = asyncio.run(gateway.get_activity_fit_records("demo-101", 0, PAGE_LIMIT))
    assert collector.add_page(page) is None
    result = collector.result()
    assert result["sample_count"] == 4
    assert result["avg_watts"] == 162.5
    assert result["max_watts"] == 260
    assert result["gap_count"] == 0
    assert result["samples"][2]["watts"] == 0
    assert result["samples"][0]["unit"] == "watts"
    assert result["sample_frequency_hz"] == 1
    assert all(sample["source"] == "connect_iq" for sample in result["samples"])
    assert "position" not in json.dumps(result)


@pytest.mark.parametrize("mapping", [
    '[{"name":"iq_power","definition_number":42,"units":"watts"}]',
    '[{"name":"iq_power","definition_number":42,"units":"W"}]',
])
def test_connect_iq_mapping_requires_exact_name_number_and_unit(mapping):
    configured = configured_fields(mapping)
    assert configured[0] == STANDARD_POWER
    assert configured[1].source == "connect_iq"
    collector = PowerCollector("123", configured)
    payload = asyncio.run(DemoGarminGateway().get_activity_fit_records("demo-101", 0, PAGE_LIMIT))
    payload["activity_id"] = "123"
    for message in payload["messages"]:
        message["fields"][1]["name"] = "iq_power"
        message["fields"][1]["units"] = configured[1].units
    collector.add_page(payload)
    assert collector.result()["sample_count"] == 4
    payload["messages"][0]["fields"][1]["definition_number"] = 43
    other = PowerCollector("123", configured)
    other.add_page(payload)
    assert other.result()["sample_count"] == 3


@pytest.mark.parametrize("raw", [
    '{}', '[{"name":"power","definition_number":7,"units":"watts"}]',
    '[{"name":"iq","definition_number":true,"units":"watts"}]',
    '[{"name":"iq","definition_number":2,"units":"rpm"}]',
    '[{"name":"iq","definition_number":2,"units":"watts","private":1}]',
])
def test_invalid_or_ambiguous_config_is_rejected(raw):
    with pytest.raises(ValueError):
        configured_fields(raw)


def test_pagination_rejects_repeated_cursor_changed_file_and_missing_page():
    gateway = DemoGarminGateway()
    first = asyncio.run(gateway.get_activity_fit_records("demo-101", 0, 2))
    first["pagination"]["limit"] = PAGE_LIMIT
    collector = PowerCollector("demo-101", (STANDARD_POWER,))
    assert collector.add_page(first) == 2
    repeated = dict(first)
    with pytest.raises(GarminUnavailable):
        collector.add_page(repeated)
    second = asyncio.run(gateway.get_activity_fit_records("demo-101", 2, 2))
    second["pagination"]["limit"] = PAGE_LIMIT
    second["fit_size_bytes"] = 513
    with pytest.raises(GarminUnavailable, match="cambió"):
        collector.add_page(second)
    second["fit_size_bytes"] = 512
    second["pagination"]["next_offset"] = 2
    with pytest.raises(GarminUnavailable):
        collector.add_page(second)


def test_unknown_duplicate_and_ununitized_fields_are_excluded():
    page = asyncio.run(DemoGarminGateway().get_activity_fit_records("demo-101", 0, PAGE_LIMIT))
    first = page["messages"][0]["fields"]
    first[1]["units"] = "rpm"
    page["messages"][1]["fields"][1]["units"] = None
    page["messages"][2]["fields"].append(dict(page["messages"][2]["fields"][1]))
    page["messages"][3]["fields"][1]["value"] = float("nan")
    collector = PowerCollector("demo-101", (PowerField("synthetic_ci_power", 42, "watts", "connect_iq"),))
    collector.add_page(page)
    result = collector.result()
    assert result["sample_count"] == 0
    assert result["avg_watts"] is None
    assert result["ambiguous_record_count"] == 1
    assert "position" not in json.dumps(result)


def test_duplicate_timestamps_do_not_inflate_average_or_coverage():
    page = asyncio.run(DemoGarminGateway().get_activity_fit_records("demo-104", 0, PAGE_LIMIT))
    page["messages"][1]["fields"][0]["value"] = page["messages"][0]["fields"][0]["value"]
    collector = PowerCollector("demo-104", (STANDARD_POWER,))
    collector.add_page(page)
    result = collector.result()
    assert result["sample_count"] == 1
    assert result["duplicate_timestamp_count"] == 1
    assert result["coverage_percent"] == 50
    assert result["avg_watts"] == 120


def test_large_or_truncated_fit_is_rejected_without_result():
    page = asyncio.run(DemoGarminGateway().get_activity_fit_records("demo-101", 0, PAGE_LIMIT))
    page["fit_size_bytes"] = 33 * 1024 * 1024
    with pytest.raises(GarminUnavailable, match="límite"):
        PowerCollector("demo-101", (STANDARD_POWER,)).add_page(page)
    page["fit_size_bytes"] = 512
    page["pagination"]["total_eligible_count"] = 30001
    page["record_stream"]["total_count"] = 30001
    with pytest.raises(GarminUnavailable, match="límite"):
        PowerCollector("demo-101", (STANDARD_POWER,)).add_page(page)
    page["pagination"]["total_eligible_count"] = 5
    page["record_stream"]["total_count"] = 5
    with pytest.raises(GarminUnavailable, match="incompleta"):
        PowerCollector("demo-101", (STANDARD_POWER,)).add_page(page)


def test_complete_two_page_series_keeps_every_valid_sample_once():
    template = asyncio.run(DemoGarminGateway().get_activity_fit_records("demo-104", 0, PAGE_LIMIT))
    sample = template["messages"][0]
    first = copy.deepcopy(template)
    first["messages"] = []
    for index in range(PAGE_LIMIT):
        message = copy.deepcopy(sample)
        message["message_index"] = index
        message["type_index"] = index
        message["fields"][0]["value"] = f"2026-11-20T13:{15 + index // 60:02d}:{index % 60:02d}Z"
        first["messages"].append(message)
    first["pagination"] = {"total_eligible_count": 1001, "returned_count": 1000,
                           "offset": 0, "limit": PAGE_LIMIT, "next_offset": 1000}
    first["record_stream"] = {"included": True, "total_count": 1001, "returned_count": 1000}
    second = copy.deepcopy(template)
    second["messages"] = [copy.deepcopy(sample)]
    second["messages"][0]["message_index"] = 1000
    second["messages"][0]["fields"][0]["value"] = "2026-11-20T13:31:40Z"
    second["pagination"] = {"total_eligible_count": 1001, "returned_count": 1,
                            "offset": 1000, "limit": PAGE_LIMIT}
    second["record_stream"] = {"included": True, "total_count": 1001, "returned_count": 1}
    collector = PowerCollector("demo-104", (STANDARD_POWER,))
    assert collector.add_page(first) == 1000
    assert collector.add_page(second) is None
    assert collector.result()["sample_count"] == 1001


def test_mcp_call_uses_only_record_page_and_masks_private_error(tmp_path):
    class FakeGateway(LocalMcpGarminGateway):
        async def _request(self, method, *args):
            assert method == "call_tool"
            assert args == ("get_activity_fit_messages", {
                "activity_id": "123", "message_types": ["record"], "include_records": True,
                "message_offset": 0, "message_limit": PAGE_LIMIT,
            })
            return SimpleNamespace(isError=False, content=[SimpleNamespace(
                type="text", text="Error downloading FIT data for activity 123: private account failed",
            )])

    with pytest.raises(GarminUnavailable) as error:
        asyncio.run(FakeGateway(tmp_path).get_activity_fit_records("123", 0, PAGE_LIMIT))
    assert "private account" not in str(error.value)


def test_power_endpoint_caches_curated_samples_and_retryable_failure(tmp_path):
    class CountingGateway(DemoGarminGateway):
        calls = 0
        fail = False

        async def get_activity_fit_records(self, activity_id, offset, limit):
            self.calls += 1
            if self.fail:
                raise GarminUnavailable("Fallo temporal sintético")
            return await super().get_activity_fit_records(activity_id, offset, limit)

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'power.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = CountingGateway()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    client = TestClient(create_app(gateway, sessions))
    assert client.get("/api/activities/demo-101/power").json()["status"] == "unloaded"
    assert client.get("/api/activities/demo-102/power").json()["status"] == "unsupported"
    assert client.post("/api/activities/demo-102/power-sync").status_code == 409
    gateway.fail = True
    assert client.post("/api/activities/demo-101/power-sync").status_code == 503
    assert client.get("/api/activities/demo-101/power").json()["status"] == "unloaded"
    gateway.fail = False
    loaded = client.post("/api/activities/demo-101/power-sync")
    assert loaded.status_code == 200
    assert loaded.json()["status"] == "loaded"
    assert loaded.json()["summary"]["sample_count"] == 4
    assert loaded.json()["samples"][0]["field_name"] == "synthetic_ci_power"
    assert "position" not in loaded.text
    assert client.post("/api/activities/demo-101/power-sync").json() == loaded.json()
    assert gateway.calls == 2
    assert client.get("/api/activities/demo-101").json()["activity"]["power_summary"]["sample_count"] == 4
    with sessions() as db:
        cached = db.scalar(select(Activity).where(Activity.external_id == "demo-101"))
        assert "position" not in json.dumps(cached.power_json)
        assert "fields" not in json.dumps(cached.power_json)
    # Reopening the app and summary sync must reuse the same curated cache.
    asyncio.run(sync.run_job(sync.create_or_resume()))
    restarted = TestClient(create_app(gateway, sessions))
    assert restarted.get("/api/activities/demo-101/power").json() == loaded.json()
    assert gateway.calls == 2


def test_incomplete_page_is_retriable_and_never_persisted(tmp_path):
    class TruncatedGateway(DemoGarminGateway):
        truncate = True

        async def get_activity_fit_records(self, activity_id, offset, limit):
            page = await super().get_activity_fit_records(activity_id, offset, limit)
            if self.truncate:
                page["pagination"]["total_eligible_count"] += 1
                page["record_stream"]["total_count"] += 1
            return page

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'truncated.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = TruncatedGateway()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    client = TestClient(create_app(gateway, sessions))
    assert client.post("/api/activities/demo-101/power-sync").status_code == 503
    assert client.get("/api/activities/demo-101/power").json()["status"] == "unloaded"
    with sessions() as db:
        row = db.scalar(select(Activity).where(Activity.external_id == "demo-101"))
        assert row.power_json is None
    gateway.truncate = False
    assert client.post("/api/activities/demo-101/power-sync").json()["status"] == "loaded"


def test_absent_power_is_empty_not_zero(tmp_path):
    class NoPower(DemoGarminGateway):
        async def get_activity_fit_records(self, activity_id, offset, limit):
            page = await super().get_activity_fit_records("demo-101", offset, limit)
            page["activity_id"] = activity_id
            for message in page["messages"]:
                message["fields"][1]["units"] = "rpm"
            return page

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'empty.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = NoPower()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    client = TestClient(create_app(gateway, sessions))
    empty = client.post("/api/activities/demo-104/power-sync").json()
    assert empty["status"] == "empty"
    assert empty["summary"]["avg_watts"] is None
    assert empty["samples"] == []
    assert client.post("/api/activities/demo-104/power-sync").json() == empty


def test_new_explicit_mapping_invalidates_only_power_cache(monkeypatch, tmp_path):
    class CountingGateway(DemoGarminGateway):
        calls = 0

        async def get_activity_fit_records(self, activity_id, offset, limit):
            self.calls += 1
            return await super().get_activity_fit_records(activity_id, offset, limit)

    sessions = make_session_factory(f"sqlite:///{tmp_path / 'remap.db'}")
    Base.metadata.create_all(sessions.kw["bind"])
    gateway = CountingGateway()
    sync = SyncService(sessions, gateway, "America/Bogota", "demo")
    asyncio.run(sync.run_job(sync.create_or_resume()))
    client = TestClient(create_app(gateway, sessions))
    assert client.post("/api/activities/demo-101/power-sync").json()["status"] == "loaded"
    assert client.post("/api/activities/demo-101/detail-sync").json()["activity"]["detail_status"] == "loaded"
    assert gateway.calls == 1
    monkeypatch.setenv("GARMIN_CONNECT_IQ_POWER_FIELDS", '[{"name":"other_iq","definition_number":43,"units":"W"}]')
    remapped = TestClient(create_app(gateway, sessions))
    assert remapped.get("/api/activities/demo-101/power").json()["status"] == "unloaded"
    assert remapped.get("/api/activities/demo-101").json()["activity"]["detail_status"] == "loaded"
    assert remapped.post("/api/activities/demo-101/power-sync").json()["status"] == "loaded"
    assert gateway.calls == 2
