"""Curate power samples from the pinned MCP FIT record response.

Only explicitly identified watt fields are accepted. FIT messages, location fields,
and the original file never cross the persistence boundary.
"""

import json
import hashlib
import math
import statistics
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .gateway import GarminUnavailable


PAGE_LIMIT = 1000
MAX_RECORDS = 30000
MAX_FIT_BYTES = 32 * 1024 * 1024
MAX_PAGE_CHARS = 6_000_000
MAX_CHART_SAMPLES = 300


@dataclass(frozen=True)
class PowerField:
    name: str
    definition_number: int
    units: str
    source: str
    application_id: str | None = None
    developer_data_index: int | None = None


# FIT profile record (message 20), field 7. Verified against the installed
# fitparse profile and the pinned MCP serializer; it reports units "watts".
STANDARD_POWER = PowerField("power", 7, "watts", "fit_standard")
POWER_CACHE_VERSION = 2


def mapping_hash(fields: tuple[PowerField, ...]) -> str:
    identity = [POWER_CACHE_VERSION, [
        (field.name, field.definition_number, field.units, field.source,
         field.application_id, field.developer_data_index)
        for field in fields
    ]]
    return hashlib.sha256(json.dumps(identity, ensure_ascii=True).encode("utf-8")).hexdigest()


def empty_power_result(fields: tuple[PowerField, ...]) -> dict[str, Any]:
    return {
        "mapping_hash": mapping_hash(fields), "source": "FIT original", "unit": "W",
        "record_count": 0, "sample_count": 0, "coverage_percent": 0,
        "first_timestamp": None, "last_timestamp": None,
        "median_interval_seconds": None, "sample_frequency_hz": None,
        "gap_count": 0, "ambiguous_record_count": 0, "duplicate_timestamp_count": 0,
        "avg_watts": None, "max_watts": None, "normalized_watts": None, "samples": [],
        "developer_field_candidates": [],
    }


def configured_fields(raw: str | None) -> tuple[PowerField, ...]:
    """Configure Connect IQ fields by app identity and FIT developer identifiers."""
    if not raw or not raw.strip():
        return (STANDARD_POWER,)
    try:
        items = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("GARMIN_CONNECT_IQ_POWER_FIELDS debe ser JSON válido") from exc
    if not isinstance(items, list) or len(items) > 8:
        raise ValueError("GARMIN_CONNECT_IQ_POWER_FIELDS debe ser una lista de máximo 8 campos")
    fields = [STANDARD_POWER]
    for item in items:
        required = {"application_id", "developer_data_index", "definition_number", "units"}
        if not isinstance(item, dict) or set(item) != required:
            raise ValueError("Cada campo Connect IQ requiere application_id, developer_data_index, definition_number y units")
        app_id, data_index, number, units = (item[key] for key in ("application_id", "developer_data_index", "definition_number", "units"))
        if (
            not isinstance(app_id, str) or len(app_id) != 32
            or any(char not in "0123456789abcdefABCDEF" for char in app_id)
            or type(data_index) is not int or not 0 <= data_index <= 254
            or type(number) is not int or not 0 <= number <= 255
            or units not in ("watts", "W")
        ):
            raise ValueError("Identificador Connect IQ o unidad inválidos")
        spec = PowerField("connect_iq", number, "watts", "connect_iq", app_id.lower(), data_index)
        if any((old.application_id, old.developer_data_index, old.definition_number) == (spec.application_id, spec.developer_data_index, spec.definition_number) for old in fields):
            raise ValueError("Campo Connect IQ duplicado")
        fields.append(spec)
    return tuple(fields)


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    # fitparse serializes FIT UTC timestamps as naive ISO strings.
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _finite_watts(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def _watt_unit(value: Any) -> bool:
    return isinstance(value, str) and value.strip().casefold() in {"w", "watt", "watts"}


class PowerCollector:
    def __init__(self, activity_id: str, fields: tuple[PowerField, ...]):
        self.activity_id = str(int(activity_id)) if activity_id.isdecimal() else activity_id
        self.fields = fields
        self.next_offset = 0
        self.total_records: int | None = None
        self.fit_size: int | None = None
        self.samples: list[dict[str, Any]] = []
        self.field_candidates: list[dict[str, Any]] = []
        self.ambiguous_count = 0
        self._last_message_index = -1

    def add_page(self, payload: dict[str, Any]) -> int | None:
        if not isinstance(payload, dict) or str(payload.get("activity_id")) != self.activity_id:
            raise GarminUnavailable("La serie FIT no corresponde a la actividad solicitada")
        if payload.get("source") != "garmin_original_fit":
            raise GarminUnavailable("Fuente FIT inesperada")
        fit_size = payload.get("fit_size_bytes")
        if not isinstance(fit_size, int) or isinstance(fit_size, bool) or not 0 <= fit_size <= MAX_FIT_BYTES:
            raise GarminUnavailable("FIT fuera del límite permitido")
        if self.fit_size is not None and fit_size != self.fit_size:
            raise GarminUnavailable("El FIT cambió entre páginas")
        self.fit_size = fit_size
        candidates = payload.get("developer_field_candidates", [])
        if self.next_offset == 0:
            if not isinstance(candidates, list) or len(candidates) > 128:
                raise GarminUnavailable("Metadatos Connect IQ fuera de límites")
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    raise GarminUnavailable("Metadatos Connect IQ inválidos")
                app_id = candidate.get("application_id")
                index = candidate.get("developer_data_index")
                number = candidate.get("field_definition_number")
                if ((app_id is not None and (not isinstance(app_id, str) or len(app_id) != 32
                                             or any(char not in "0123456789abcdef" for char in app_id.lower())))
                        or type(index) is not int or not 0 <= index <= 254
                        or type(number) is not int or not 0 <= number <= 255):
                    raise GarminUnavailable("Identificador Connect IQ inválido")
                name, units = candidate.get("name"), candidate.get("units")
                if (name is not None and (not isinstance(name, str) or len(name) > 80)
                        or units is not None and (not isinstance(units, str) or len(units) > 40)):
                    raise GarminUnavailable("Descripción Connect IQ fuera de límites")
                self.field_candidates.append({key: candidate.get(key) for key in (
                    "application_id", "developer_data_index", "field_definition_number",
                    "name", "units", "fit_base_type_id",
                )})
        stream = payload.get("record_stream")
        page = payload.get("pagination")
        messages = payload.get("messages")
        if not isinstance(stream, dict) or stream.get("included") is not True or not isinstance(page, dict) or not isinstance(messages, list):
            raise GarminUnavailable("Respuesta FIT incompleta")
        total = page.get("total_eligible_count")
        count = stream.get("total_count")
        if (not isinstance(total, int) or isinstance(total, bool) or total < 0 or total > MAX_RECORDS
                or not isinstance(count, int) or isinstance(count, bool) or count != total):
            raise GarminUnavailable("Número de registros FIT fuera de límites")
        if self.total_records is not None and total != self.total_records:
            raise GarminUnavailable("La cantidad de registros FIT cambió entre páginas")
        self.total_records = total
        if (type(page.get("offset")) is not int or page["offset"] != self.next_offset
                or type(page.get("limit")) is not int or page["limit"] != PAGE_LIMIT
                or type(page.get("returned_count")) is not int or page["returned_count"] != len(messages)
                or type(stream.get("returned_count")) is not int or stream["returned_count"] != len(messages)):
            raise GarminUnavailable("Paginación FIT inconsistente")
        if len(messages) > PAGE_LIMIT or self.next_offset + len(messages) > total:
            raise GarminUnavailable("Página FIT fuera de límites")
        for message in messages:
            if not isinstance(message, dict) or message.get("type") != "record":
                raise GarminUnavailable("Mensaje FIT inesperado")
            message_index = message.get("message_index")
            if type(message_index) is not int or message_index <= self._last_message_index:
                raise GarminUnavailable("Orden de registros FIT inválido")
            self._last_message_index = message_index
            self._add_record(message)
        next_offset = page.get("next_offset")
        expected = self.next_offset + len(messages)
        if next_offset is None:
            if expected != total:
                raise GarminUnavailable("La serie FIT terminó incompleta")
        elif type(next_offset) is not int or next_offset != expected or next_offset <= self.next_offset or next_offset >= total:
            raise GarminUnavailable("El cursor FIT no avanza correctamente")
        self.next_offset = expected
        return next_offset

    def _add_record(self, message: dict[str, Any]) -> None:
        fields = message.get("fields")
        if not isinstance(fields, list) or len(fields) > 256:
            raise GarminUnavailable("Campos FIT fuera de límites")
        timestamps = [field.get("value") for field in fields if isinstance(field, dict) and field.get("name") == "timestamp"]
        if len(timestamps) != 1 or (stamp := _timestamp(timestamps[0])) is None:
            return
        matches: list[tuple[PowerField, float]] = []
        for field in fields:
            if not isinstance(field, dict):
                raise GarminUnavailable("Campo FIT inválido")
            for spec in self.fields:
                standard_match = spec.source == "fit_standard" and (
                    field.get("name"), field.get("definition_number"), field.get("units")
                ) == (spec.name, spec.definition_number, spec.units)
                developer_match = spec.source == "connect_iq" and (
                    field.get("application_id"), field.get("developer_data_index"),
                    field.get("definition_number"),
                ) == (
                    spec.application_id, spec.developer_data_index,
                    spec.definition_number,
                ) and _watt_unit(field.get("units")) and _watt_unit(spec.units)
                if (standard_match or developer_match) and _finite_watts(field.get("value")):
                    matches.append((spec, float(field["value"])))
        if any(spec.source == "fit_standard" for spec, _ in matches):
            matches = [match for match in matches if match[0].source == "fit_standard"]
        if len(matches) > 1:
            self.ambiguous_count += 1
            return
        if matches:
            spec, watts = matches[0]
            self.samples.append({
                "timestamp": stamp.isoformat(), "watts": watts,
                "unit": spec.units,
                "field_name": spec.name, "definition_number": spec.definition_number,
                "source": spec.source,
                "application_id": spec.application_id,
                "developer_data_index": spec.developer_data_index,
            })

    def result(self) -> dict[str, Any]:
        if self.total_records is None or self.next_offset != self.total_records:
            raise GarminUnavailable("Serie FIT incompleta")
        seen_times: set[str] = set()
        ordered = []
        duplicates = 0
        for sample in sorted(self.samples, key=lambda item: item["timestamp"]):
            if sample["timestamp"] in seen_times:
                duplicates += 1
                continue
            seen_times.add(sample["timestamp"])
            ordered.append(sample)
        times = [datetime.fromisoformat(sample["timestamp"]) for sample in ordered]
        intervals = [(b - a).total_seconds() for a, b in zip(times, times[1:]) if b > a]
        median = statistics.median(intervals) if intervals else None
        gaps = sum(interval > 2 * median for interval in intervals) if median and median > 0 else 0
        values = [sample["watts"] for sample in ordered]
        return {
            "mapping_hash": mapping_hash(self.fields),
            "source": "FIT original", "unit": "W", "record_count": self.total_records,
            "sample_count": len(ordered), "coverage_percent": round(100 * len(ordered) / self.total_records, 1) if self.total_records else 0,
            "first_timestamp": ordered[0]["timestamp"] if ordered else None,
            "last_timestamp": ordered[-1]["timestamp"] if ordered else None,
            "median_interval_seconds": median, "gap_count": gaps,
            "sample_frequency_hz": round(1 / median, 3) if median and median > 0 else None,
            "ambiguous_record_count": self.ambiguous_count,
            "duplicate_timestamp_count": duplicates,
            "avg_watts": round(statistics.fmean(values), 1) if values else None,
            "max_watts": max(values) if values else None,
            "normalized_watts": None,
            "samples": ordered,
            "developer_field_candidates": self.field_candidates,
        }


def chart_samples(samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bound the API payload; keep both ends, while summary uses all samples."""
    if len(samples) <= MAX_CHART_SAMPLES:
        return samples
    indexes = [round(index * (len(samples) - 1) / (MAX_CHART_SAMPLES - 1)) for index in range(MAX_CHART_SAMPLES)]
    return [samples[index] for index in indexes]
