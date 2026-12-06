"""Curate selected, non-location FIT record series for activity detail."""

import json
import math
from datetime import datetime, timezone
from typing import Any

from .gateway import GarminUnavailable


PAGE_LIMIT = 1000
MAX_RECORDS = 30_000
MAX_FIT_BYTES = 32 * 1024 * 1024
MAX_PAGE_CHARS = 6_000_000
MAX_CHART_SAMPLES = 300

# Match each FIT record field by its profile name, definition and declared unit.
# Coordinates and all other fields are intentionally excluded.
METRIC_FIELDS = {
    "heart_rate": ("heart_rate", 3, "bpm", 1, 300),
    "cadence": ("cadence", 4, "rpm", 0, 500),
    "speed": ("speed", 6, "m/s", 0, 150),
    "altitude": ("altitude", 2, "m", -12000, 100000),
    "distance": ("distance", 5, "m", 0, 2_000_000),
    "power": ("power", 7, "watts", 0, 10000),
}


def _timestamp(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    else:
        parsed = parsed.astimezone(timezone.utc)
    return parsed.isoformat().replace("+00:00", "Z")


def _metric_value(field: dict, spec: tuple) -> float | None:
    name, definition, unit, minimum, maximum = spec
    if field.get("name") != name or field.get("definition_number") != definition:
        return None
    actual_unit = field.get("units")
    if not isinstance(actual_unit, str) or actual_unit.strip().casefold() != unit.casefold():
        return None
    value = field.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number) or not minimum <= number <= maximum:
        return None
    return number


def chart_samples(samples: list[dict], limit: int = MAX_CHART_SAMPLES) -> list[dict]:
    if len(samples) <= limit:
        return samples
    last_index = len(samples) - 1
    indices = sorted({round(index * last_index / (limit - 1)) for index in range(limit)})
    return [samples[index] for index in indices]


class ActivitySeriesCollector:
    """Validate FIT pagination and retain only an explicit sensor allowlist."""

    def __init__(self, activity_id: str):
        self.activity_id = str(int(activity_id)) if activity_id.isdecimal() else activity_id
        self.next_offset = 0
        self.record_count: int | None = None
        self.fit_size_bytes: int | None = None
        self.series = {key: [] for key in METRIC_FIELDS}
        self.ambiguous_records = {key: 0 for key in METRIC_FIELDS}
        self.duplicate_timestamps = {key: 0 for key in METRIC_FIELDS}
        self._timestamps: dict[str, set[str]] = {key: set() for key in METRIC_FIELDS}

    def add_page(self, payload: dict[str, Any]) -> int | None:
        if not isinstance(payload, dict) or str(payload.get("activity_id")) != self.activity_id:
            raise GarminUnavailable("La página FIT no corresponde a la actividad solicitada")
        fit_size = payload.get("fit_size_bytes")
        if type(fit_size) is not int or not 0 <= fit_size <= MAX_FIT_BYTES:
            raise GarminUnavailable("Tamaño FIT fuera de límites")
        if len(json.dumps(payload, ensure_ascii=True, separators=(",", ":"))) > MAX_PAGE_CHARS:
            raise GarminUnavailable("Respuesta FIT fuera de límites")

        stream = payload.get("record_stream")
        pagination = payload.get("pagination")
        messages = payload.get("messages")
        if not isinstance(stream, dict) or stream.get("included") is not True:
            raise GarminUnavailable("La página FIT no contiene el flujo de registros")
        total = stream.get("total_count")
        returned = stream.get("returned_count")
        offset = pagination.get("offset") if isinstance(pagination, dict) else None
        page_limit = pagination.get("limit") if isinstance(pagination, dict) else None
        eligible = pagination.get("total_eligible_count") if isinstance(pagination, dict) else None
        page_returned = pagination.get("returned_count") if isinstance(pagination, dict) else None
        if (
            type(total) is not int or not 0 <= total <= MAX_RECORDS
            or type(returned) is not int or returned < 0
            or type(offset) is not int or offset != self.next_offset
            or type(page_limit) is not int or not 1 <= page_limit <= PAGE_LIMIT
            or returned > page_limit
            or type(eligible) is not int or eligible != total
            or type(page_returned) is not int or page_returned != returned
            or not isinstance(messages, list) or len(messages) != returned
        ):
            raise GarminUnavailable("Paginación FIT inválida")
        if self.record_count is None:
            self.record_count = total
            self.fit_size_bytes = fit_size
        elif total != self.record_count or fit_size != self.fit_size_bytes:
            raise GarminUnavailable("La paginación FIT cambió entre páginas")
        if self.next_offset + returned > total:
            raise GarminUnavailable("La página FIT excede el total de registros")

        for message in messages:
            if not isinstance(message, dict) or message.get("type") != "record":
                raise GarminUnavailable("Respuesta FIT contiene mensajes ajenos a record")
            fields = message.get("fields")
            if not isinstance(fields, list):
                raise GarminUnavailable("Registro FIT sin campos válidos")
            timestamp_fields = [
                field for field in fields
                if isinstance(field, dict)
                and field.get("name") == "timestamp"
                and field.get("definition_number") == 253
            ]
            timestamp = _timestamp(timestamp_fields[0].get("value")) if len(timestamp_fields) == 1 else None
            if timestamp is None:
                continue
            for metric, spec in METRIC_FIELDS.items():
                matching = [field for field in fields if isinstance(field, dict)
                            and field.get("name") == spec[0]
                            and field.get("definition_number") == spec[1]]
                if len(matching) > 1:
                    self.ambiguous_records[metric] += 1
                    continue
                if not matching:
                    continue
                value = _metric_value(matching[0], spec)
                if value is None:
                    continue
                if timestamp in self._timestamps[metric]:
                    self.duplicate_timestamps[metric] += 1
                    continue
                self._timestamps[metric].add(timestamp)
                self.series[metric].append({"timestamp": timestamp, "value": value})

        next_offset = pagination.get("next_offset")
        new_offset = self.next_offset + returned
        if new_offset < total:
            if type(next_offset) is not int or next_offset <= self.next_offset or next_offset != new_offset:
                raise GarminUnavailable("La página FIT no avanzó de forma válida")
            if returned == 0:
                raise GarminUnavailable("Página FIT vacía antes del final del flujo")
            self.next_offset = next_offset
            return next_offset
        if next_offset is not None or new_offset != total:
            raise GarminUnavailable("El flujo FIT terminó de forma inconsistente")
        self.next_offset = new_offset
        return None

    def result(self) -> dict[str, Any]:
        record_count = self.record_count or 0
        metrics = {}
        for key, (_, _, unit, _, _) in METRIC_FIELDS.items():
            samples = self.series[key]
            metrics[key] = {
                "unit": unit,
                "sample_count": len(samples),
                "coverage_percent": round(len(samples) * 100 / record_count, 1) if record_count else 0,
                "first_timestamp": samples[0]["timestamp"] if samples else None,
                "last_timestamp": samples[-1]["timestamp"] if samples else None,
                "ambiguous_record_count": self.ambiguous_records[key],
                "duplicate_timestamp_count": self.duplicate_timestamps[key],
                "samples": samples,
            }
        has_samples = any(self.series.values())
        return {
            "source": "garmin_original_fit",
            "record_count": record_count,
            "fit_size_bytes": self.fit_size_bytes,
            "status": "loaded" if has_samples else "empty",
            "metrics": metrics,
        }
