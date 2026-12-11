"""Read selected Connect IQ power fields from original FIT bytes in memory.

This module is registered by ``local_mcp_extension`` inside the pinned Garmin
MCP process, so it reuses that process's authenticated Garmin client. FIT bytes
and unselected developer fields never cross the MCP boundary.
"""

from __future__ import annotations

import gzip
import json
import math
import time
import threading
import zipfile
from datetime import datetime
from io import BytesIO
from typing import Any

from garmin_fit_sdk import Decoder, Stream
from garmin_fit_sdk.fit import BASE_TYPE_DEFINITIONS, BASE_TYPE_MASK


MAX_COMPRESSED_BYTES = 16 * 1024 * 1024
MAX_FIT_BYTES = 32 * 1024 * 1024
MAX_COMPRESSION_RATIO = 100
MAX_RECORDS = 30_000
MAX_MESSAGES = 50_000
MAX_DEVELOPER_FIELDS = 128
MAX_RESPONSE_CHARS = 6_000_000
MAX_DOWNLOAD_SECONDS = 60
MAX_DECODE_SECONDS = 25
PAGE_LIMIT = 1000
CACHE_TTL_SECONDS = 90
CHUNK_SIZE = 64 * 1024
_CACHE_LOCK = threading.Lock()
_POWER_CACHE: dict[str, Any] | None = None
_SERIES_CACHE: dict[str, Any] | None = None

STANDARD_SERIES_FIELDS = {
    "heart_rate": (3, "bpm"),
    "cadence": (4, "rpm"),
    "speed": (6, "m/s"),
    "altitude": (2, "m"),
    "distance": (5, "m"),
    "power": (7, "watts"),
}

# CyclingDF4 2 developer field confirmed from an authorized original FIT read.
CYCLINGDF4_APP_ID = "40f6af01a3e94edfa936a2bdb5c37bc6"
CYCLINGDF4_CADENCE_FIELD = (CYCLINGDF4_APP_ID, 0, 2)


def _safe_application_id(value: Any) -> str | None:
    if isinstance(value, bytes):
        raw = value
    elif isinstance(value, list) and len(value) == 16 and all(type(item) is int and 0 <= item <= 255 for item in value):
        raw = bytes(value)
    else:
        return None
    return raw.hex()


def _read_bounded(response: Any) -> bytes:
    encoding = str(response.headers.get("Content-Encoding", "identity")).lower()
    if encoding not in ("", "identity"):
        raise ValueError("Unsupported HTTP content encoding")
    length = response.headers.get("Content-Length")
    if length is not None and int(length) > MAX_COMPRESSED_BYTES:
        raise ValueError("FIT download exceeds the compressed size limit")

    result = bytearray()
    deadline = time.monotonic() + MAX_DOWNLOAD_SECONDS
    for chunk in response.raw.stream(CHUNK_SIZE, decode_content=False):
        if time.monotonic() > deadline:
            raise ValueError("FIT download exceeded the time limit")
        if not chunk:
            continue
        if len(result) + len(chunk) > MAX_COMPRESSED_BYTES:
            raise ValueError("FIT download exceeds the compressed size limit")
        result.extend(chunk)
    return bytes(result)


def _read_fit_member(source: Any, declared_size: int, compressed_size: int) -> bytes:
    if declared_size <= 0 or declared_size > MAX_FIT_BYTES:
        raise ValueError("Expanded FIT exceeds the size limit")
    if compressed_size <= 0 or declared_size > compressed_size * MAX_COMPRESSION_RATIO:
        raise ValueError("FIT archive expansion ratio exceeds the limit")
    result = bytearray()
    while True:
        chunk = source.read(CHUNK_SIZE)
        if not chunk:
            break
        if len(result) + len(chunk) > MAX_FIT_BYTES:
            raise ValueError("Expanded FIT exceeds the size limit")
        result.extend(chunk)
    if len(result) != declared_size:
        raise ValueError("Expanded FIT size does not match archive metadata")
    return bytes(result)


def extract_fit_bytes(download: bytes) -> bytes:
    """Accept raw FIT, one-FIT ZIP, or gzip while bounding expansion."""
    if not download or len(download) > MAX_COMPRESSED_BYTES:
        raise ValueError("FIT download exceeds the compressed size limit")
    if download.startswith(b"PK"):
        with zipfile.ZipFile(BytesIO(download)) as archive:
            members = [item for item in archive.infolist() if item.filename.lower().endswith(".fit")]
            if len(members) != 1:
                raise ValueError("FIT archive must contain exactly one FIT file")
            info = members[0]
            with archive.open(info, "r") as member:
                return _read_fit_member(member, info.file_size, info.compress_size)
    if download.startswith(b"\x1f\x8b"):
        compressed_size = len(download)
        result = bytearray()
        with gzip.GzipFile(fileobj=BytesIO(download), mode="rb") as archive:
            while True:
                chunk = archive.read(CHUNK_SIZE)
                if not chunk:
                    break
                if len(result) + len(chunk) > MAX_FIT_BYTES:
                    raise ValueError("Expanded FIT exceeds the size limit")
                result.extend(chunk)
                if len(result) > compressed_size * MAX_COMPRESSION_RATIO:
                    raise ValueError("FIT archive expansion ratio exceeds the limit")
        return bytes(result)
    if len(download) > MAX_FIT_BYTES:
        raise ValueError("FIT exceeds the size limit")
    return download


def _fit_field_definitions(fit_bytes: bytes) -> tuple[list[dict], list[dict]]:
    metadata_by_key: dict[Any, dict] = {}
    records: list[dict] = []
    message_count = 0
    started = time.monotonic()

    def on_field_description(key: Any, developer_id: dict, description: dict) -> None:
        if len(metadata_by_key) >= MAX_DEVELOPER_FIELDS:
            raise ValueError("Too many FIT developer fields")
        application_id = _safe_application_id(developer_id.get("application_id"))
        developer_data_index = description.get("developer_data_index")
        definition_number = description.get("field_definition_number")
        if type(developer_data_index) is not int or not 0 <= developer_data_index <= 254:
            return
        if type(definition_number) is not int or not 0 <= definition_number <= 255:
            return
        if key is None:
            return
        scale = description.get("scale", 1)
        offset = description.get("offset", 0)
        if isinstance(scale, list):
            scale = scale[0] if len(scale) == 1 else None
        if isinstance(offset, list):
            offset = offset[0] if len(offset) == 1 else None
        metadata_by_key[key] = {
            "key": key,
            "application_id": application_id,
            "developer_data_index": developer_data_index,
            "field_definition_number": definition_number,
            "name": description.get("field_name") or description.get("name"),
            "units": description.get("units"),
            "fit_base_type_id": description.get("fit_base_type_id"),
            "scale": scale,
            "offset": offset,
        }

    def on_message(global_message_number: int, message: dict) -> None:
        nonlocal message_count
        message_count += 1
        if message_count > MAX_MESSAGES:
            raise ValueError("FIT contains too many messages")
        if time.monotonic() - started > MAX_DECODE_SECONDS:
            raise ValueError("FIT decoding exceeded the time limit")
        if global_message_number != 20:
            return
        if len(records) >= MAX_RECORDS:
            raise ValueError("FIT contains too many record messages")
        timestamp = message.get("timestamp")
        if isinstance(timestamp, datetime):
            timestamp = timestamp.isoformat()
        if not isinstance(timestamp, str):
            timestamp = None
        records.append({
            "timestamp": timestamp,
            "standard_power": message.get("power"),
            "standard_fields": {name: message.get(name) for name in STANDARD_SERIES_FIELDS},
            "developer_fields": message.get("developer_fields", {}),
        })

    decoder = Decoder(Stream.from_byte_array(bytearray(fit_bytes)))
    messages, errors = decoder.read(
        convert_datetimes_to_dates=True,
        mesg_listener=on_message,
        field_description_listener=on_field_description,
    )
    if errors:
        raise ValueError("FIT decoder rejected the file")
    if not isinstance(messages, dict):
        raise ValueError("FIT decoder returned an invalid result")
    return list(metadata_by_key.values()), records


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_watts(value: Any) -> bool:
    return isinstance(value, str) and value.strip().casefold() in {"w", "watt", "watts"}


def _watt_value(value: Any, metadata: dict) -> float | None:
    if isinstance(value, list):
        if len(value) != 1:
            return None
        value = value[0]
    scale = metadata.get("scale", 1)
    offset = metadata.get("offset", 0)
    if not _finite(value) or not _finite(scale) or scale <= 0 or not _finite(offset):
        return None
    base_type_id = metadata.get("fit_base_type_id")
    if type(base_type_id) is int:
        base_type = base_type_id & BASE_TYPE_MASK
        invalid = BASE_TYPE_DEFINITIONS.get(base_type, {}).get("invalid")
        if invalid is not None and value == invalid:
            return None
    watts = value / scale - offset
    return float(watts) if math.isfinite(watts) and watts >= 0 else None


def decode_power_fit(fit_bytes: bytes, configured_fields: tuple[Any, ...]) -> dict:
    """Decode only standard and configured watts; expose bounded field metadata."""
    metadata, records = _fit_field_definitions(fit_bytes)
    by_key = {item["key"]: item for item in metadata}
    candidates = []
    for item in metadata:
        if not isinstance(item.get("name"), str) or not isinstance(item.get("units"), str):
            continue
        public = {key: value for key, value in item.items() if key != "key"}
        public.pop("scale", None)
        public.pop("offset", None)
        candidates.append(public)

    messages = []
    for index, record in enumerate(records):
        fields = [{"name": "timestamp", "value": record["timestamp"]}]
        standard = record["standard_power"]
        if _finite(standard) and standard >= 0:
            fields.append({"name": "power", "definition_number": 7, "units": "watts", "value": standard})
        for spec in configured_fields:
            for key, raw_value in record["developer_fields"].items():
                definition = by_key.get(key)
                if definition is None or (
                    definition["application_id"], definition["developer_data_index"],
                    definition["field_definition_number"],
                ) != (
                    spec.application_id, spec.developer_data_index,
                    spec.definition_number,
                ) or not _is_watts(definition.get("units")):
                    continue
                watts = _watt_value(raw_value, definition)
                if watts is not None:
                    fields.append({
                        "name": definition["name"],
                        "definition_number": definition["field_definition_number"],
                        "developer_data_index": definition["developer_data_index"],
                        "application_id": definition["application_id"],
                        "units": definition["units"],
                        "value": watts,
                    })
        messages.append({"message_index": index, "type_index": index, "type": "record", "fields": fields})

    return {"developer_field_candidates": candidates, "messages": messages, "record_count": len(records)}


def decode_activity_series_fit(fit_bytes: bytes) -> dict:
    """Decode allowlisted standard fields and confirmed CyclingDF4 cadence."""
    metadata, records = _fit_field_definitions(fit_bytes)
    definitions = {item["key"]: item for item in metadata}
    messages = []
    for index, record in enumerate(records):
        fields = [{"name": "timestamp", "definition_number": 253, "value": record["timestamp"]}]
        for name, (definition, units) in STANDARD_SERIES_FIELDS.items():
            value = record["standard_fields"].get(name)
            if not _finite(value):
                continue
            fields.append({"name": name, "definition_number": definition, "units": units, "value": value})
        for key, raw_value in record["developer_fields"].items():
            descriptor = definitions.get(key)
            if descriptor is None or (
                descriptor["application_id"], descriptor["developer_data_index"],
                descriptor["field_definition_number"],
            ) != CYCLINGDF4_CADENCE_FIELD:
                continue
            if not isinstance(descriptor.get("units"), str) or descriptor["units"].strip().casefold() not in {"rpm", "revolutions per minute"}:
                continue
            if isinstance(raw_value, list):
                if len(raw_value) != 1:
                    continue
                raw_value = raw_value[0]
            scale, offset = descriptor.get("scale", 1), descriptor.get("offset", 0)
            if not _finite(raw_value) or not _finite(scale) or scale <= 0 or not _finite(offset):
                continue
            base_type_id = descriptor.get("fit_base_type_id")
            if type(base_type_id) is int:
                invalid = BASE_TYPE_DEFINITIONS.get(base_type_id & BASE_TYPE_MASK, {}).get("invalid")
                if invalid is not None and raw_value == invalid:
                    continue
            cadence = raw_value / scale - offset
            if _finite(cadence) and 0 <= cadence <= 500:
                fields.append({"name": "cadence", "definition_number": 4, "units": "rpm", "value": cadence})
                break
        messages.append({"message_index": index, "type_index": index, "type": "record", "fields": fields})
    return {"messages": messages, "record_count": len(records)}


def _download_original_fit(client: Any, activity_id: str) -> bytes:
    """Stream the authenticated original-file endpoint through the MCP client."""
    path = f"{client.garmin_connect_fit_download}/{int(activity_id)}"
    response = client.client._run_request(
        "GET", path, headers={"Accept": "*/*", "Accept-Encoding": "identity"},
        stream=True, timeout=(5, 15)
    )
    try:
        return _read_bounded(response)
    finally:
        response.close()


def _cached_page(activity_id: str, client: Any, offset: int, fields: tuple[Any, ...]) -> dict:
    """Keep one short-lived, curated series in memory across MCP page calls."""
    global _POWER_CACHE
    now = time.monotonic()
    if _POWER_CACHE is None or now - _POWER_CACHE["created_at"] > CACHE_TTL_SECONDS or _POWER_CACHE["activity_id"] != activity_id:
        _POWER_CACHE = None
    if offset == 0 and _POWER_CACHE is None:
        downloaded = _download_original_fit(client, activity_id)
        fit_bytes = extract_fit_bytes(downloaded)
        if not fit_bytes:
            raise FileNotFoundError("FIT data not found")
        decoded = decode_power_fit(fit_bytes, fields)
        _POWER_CACHE = {
            "activity_id": activity_id,
            "created_at": now,
            "fit_size_bytes": len(fit_bytes),
            "developer_field_candidates": decoded["developer_field_candidates"],
            "messages": decoded["messages"],
        }
        if len(json.dumps(_POWER_CACHE, ensure_ascii=True, separators=(",", ":"))) > MAX_RESPONSE_CHARS:
            _POWER_CACHE = None
            raise ValueError("Curated FIT cache exceeds the size limit")
    if _POWER_CACHE is None or _POWER_CACHE["activity_id"] != activity_id:
        raise ValueError("FIT page expired; restart from offset zero")
    total = len(_POWER_CACHE["messages"])
    if offset > total:
        raise ValueError("FIT page offset exceeds record count")
    selected = _POWER_CACHE["messages"][offset:offset + PAGE_LIMIT]
    next_offset = offset + len(selected)
    page: dict[str, Any] = {
        "activity_id": int(activity_id),
        "source": "garmin_original_fit",
        "fit_size_bytes": _POWER_CACHE["fit_size_bytes"],
        "record_stream": {"included": True, "total_count": total, "returned_count": len(selected)},
        "pagination": {
            "total_eligible_count": total, "returned_count": len(selected),
            "offset": offset, "limit": PAGE_LIMIT,
            "next_offset": next_offset if next_offset < total else None,
        },
        "messages": selected,
    }
    if offset == 0:
        page["developer_field_candidates"] = _POWER_CACHE["developer_field_candidates"]
    if next_offset == total:
        _POWER_CACHE = None
    if len(json.dumps(page, ensure_ascii=True, separators=(",", ":"))) > MAX_RESPONSE_CHARS:
        _POWER_CACHE = None
        raise ValueError("Curated FIT page exceeds the response size limit")
    return page


def _cached_series_page(activity_id: str, client: Any, offset: int) -> dict:
    """Return a page of allowlisted fields from the bounded FIT decode cache."""
    global _SERIES_CACHE
    now = time.monotonic()
    if (_SERIES_CACHE is None or now - _SERIES_CACHE["created_at"] > CACHE_TTL_SECONDS
            or _SERIES_CACHE["activity_id"] != activity_id):
        _SERIES_CACHE = None
    if offset == 0 and _SERIES_CACHE is None:
        downloaded = _download_original_fit(client, activity_id)
        fit_bytes = extract_fit_bytes(downloaded)
        if not fit_bytes:
            raise FileNotFoundError("FIT data not found")
        decoded = decode_activity_series_fit(fit_bytes)
        _SERIES_CACHE = {
            "activity_id": activity_id,
            "created_at": now,
            "fit_size_bytes": len(fit_bytes),
            "messages": decoded["messages"],
        }
        if len(json.dumps(_SERIES_CACHE, ensure_ascii=True, separators=(",", ":"))) > MAX_RESPONSE_CHARS:
            _SERIES_CACHE = None
            raise ValueError("Curated FIT cache exceeds the size limit")
    if _SERIES_CACHE is None or _SERIES_CACHE["activity_id"] != activity_id:
        raise ValueError("FIT page expired; restart from offset zero")
    total = len(_SERIES_CACHE["messages"])
    if offset > total:
        raise ValueError("FIT page offset exceeds record count")
    selected = _SERIES_CACHE["messages"][offset:offset + PAGE_LIMIT]
    next_offset = offset + len(selected)
    page = {
        "activity_id": int(activity_id),
        "source": "garmin_original_fit",
        "fit_size_bytes": _SERIES_CACHE["fit_size_bytes"],
        "record_stream": {"included": True, "total_count": total, "returned_count": len(selected)},
        "pagination": {
            "total_eligible_count": total, "returned_count": len(selected),
            "offset": offset, "limit": PAGE_LIMIT,
            "next_offset": next_offset if next_offset < total else None,
        },
        "messages": selected,
    }
    if next_offset == total:
        _SERIES_CACHE = None
    if len(json.dumps(page, ensure_ascii=True, separators=(",", ":"))) > MAX_RESPONSE_CHARS:
        _SERIES_CACHE = None
        raise ValueError("Curated FIT page exceeds the response size limit")
    return page


def register_tools(app: Any, activity_analysis: Any) -> Any:
    """Register local FIT power extension on the already authenticated MCP app."""
    from mcp.types import ToolAnnotations

    @app.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True))
    async def get_activity_power_fit(activity_id: str, message_offset: int = 0, message_limit: int = PAGE_LIMIT) -> str:
        """Return bounded standard and configured Connect IQ power samples from original FIT."""
        if (
            not str(activity_id).isdecimal() or int(activity_id) <= 0
            or type(message_offset) is not int or message_offset < 0
            or type(message_limit) is not int or message_limit != PAGE_LIMIT
        ):
            return "Invalid activity ID"
        client = activity_analysis.garmin_client
        if client is None:
            return "Garmin client is unavailable"
        try:
            with _CACHE_LOCK:
                payload = _cached_page(str(int(activity_id)), client, message_offset, _configured_fields_from_env())
            return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        except FileNotFoundError:
            return f"No FIT data returned for activity {int(activity_id)}"
        except Exception:
            # Do not include exception text: FIT/parser/network errors can contain
            # request details or private metadata. The API maps this safe marker.
            return f"Error downloading FIT data for activity {int(activity_id)}: bounded local FIT read failed"

    @app.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True))
    async def get_activity_series_fit(activity_id: str, message_offset: int = 0, message_limit: int = PAGE_LIMIT) -> str:
        """Return bounded timestamped standard FIT sensor fields without location data."""
        if (
            not str(activity_id).isdecimal() or int(activity_id) <= 0
            or type(message_offset) is not int or message_offset < 0
            or type(message_limit) is not int or message_limit != PAGE_LIMIT
        ):
            return "Invalid activity ID"
        client = activity_analysis.garmin_client
        if client is None:
            return "Garmin client is unavailable"
        try:
            with _CACHE_LOCK:
                payload = _cached_series_page(str(int(activity_id)), client, message_offset)
            return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        except FileNotFoundError:
            return f"No FIT data returned for activity {int(activity_id)}"
        except Exception:
            return f"Error downloading FIT data for activity {int(activity_id)}: bounded local FIT read failed"

    return app


def _configured_fields_from_env() -> tuple[Any, ...]:
    from .activity_power import configured_fields
    import os

    return configured_fields(os.getenv("GARMIN_CONNECT_IQ_POWER_FIELDS"))[1:]
