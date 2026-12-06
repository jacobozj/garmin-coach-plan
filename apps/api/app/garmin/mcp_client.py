"""Read-only MCP stdio client for the pinned Taxuspt/garmin_mcp package."""

import asyncio
import json
import logging
import math
import numbers
import os
import sys
from contextlib import AsyncExitStack
from datetime import date, datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .gateway import Capability, GarminUnavailable, classify
from .activity_power import MAX_PAGE_CHARS


logger = logging.getLogger(__name__)


READ_ALLOWLIST = "get_activities,get_activity,get_activity_splits,get_activity_fit_messages,get_activity_power_fit,get_activity_series_fit,get_full_name,get_user_profile,get_unit_system,get_heart_rate_zones,get_sleep_summary,get_stats,get_training_readiness,get_training_status,get_training_load_balance,get_hrv_trend,get_training_load_trend,get_vo2max_trend"
PUBLICATION_ALLOWLIST = "get_workouts,get_workout_by_id,get_scheduled_workouts,upload_workout,schedule_workout"
MCP_OPERATION_LABELS = frozenset({
    "initialize", "tools_list", "activities", "activity_detail", "activity_splits", "activity_fit",
    "recovery_summary", "profile", "workout_reconciliation", "workout_upload", "workout_schedule", "other",
})
MCP_TOOL_LABELS = {
    "get_activities": "activities",
    "get_activity": "activity_detail",
    "get_activity_splits": "activity_splits",
    "get_activity_fit_messages": "activity_fit",
    "get_activity_power_fit": "activity_fit",
    "get_activity_series_fit": "activity_fit",
    "get_sleep_summary": "recovery_summary",
    "get_stats": "daily_metrics",
    "get_training_readiness": "daily_metrics",
    "get_training_status": "daily_metrics",
    "get_training_load_balance": "daily_metrics",
    "get_hrv_trend": "daily_metrics",
    "get_training_load_trend": "daily_metrics",
    "get_vo2max_trend": "daily_metrics",
    "get_full_name": "profile",
    "get_user_profile": "profile",
    "get_unit_system": "profile",
    "get_heart_rate_zones": "profile",
    "get_workouts": "workout_reconciliation",
    "get_workout_by_id": "workout_reconciliation",
    "get_scheduled_workouts": "workout_reconciliation",
    "upload_workout": "workout_upload",
    "schedule_workout": "workout_schedule",
}


def _operation_label(method: str, args: tuple[Any, ...]) -> str:
    if method == "list_tools":
        return "tools_list"
    if method == "call_tool" and args and isinstance(args[0], str):
        return MCP_TOOL_LABELS.get(args[0], "other")
    return "other"


def _read_error(message: str) -> GarminUnavailable:
    """Map upstream text failures to safe, actionable categories."""
    lowered = message.casefold()
    if any(marker in lowered for marker in ("429", "too many requests", "rate limit")):
        return GarminUnavailable("Garmin limitó las solicitudes; intenta reanudar la sincronización más tarde")
    if any(marker in lowered for marker in ("401", "unauthorized", "login", "token", "authentication", "autenticación")):
        return GarminUnavailable("Garmin rechazó la lectura; verifica la autenticación")
    return GarminUnavailable("Garmin no pudo completar la lectura; intenta reanudar la sincronización")


def token_directory() -> Path:
    configured = os.getenv("GARMIN_TOKEN_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    base = os.getenv("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / "GarminCoach" / "tokens"


class LocalMcpGarminGateway:
    enabled_tools = READ_ALLOWLIST

    def __init__(self, token_dir: Path | None = None):
        self.token_dir = token_dir or token_directory()
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None
        self._lock = asyncio.Lock()
        self._mcp_state = "stopped"
        self._last_operation: str | None = None
        self._last_duration_ms: float | None = None
        self._last_success_at: datetime | None = None
        self._last_failure_at: datetime | None = None
        self._last_error_code: str | None = None
        self._garmin_auth_status = "unverified"

    def _record_success(self, operation: str, duration_ms: float) -> None:
        self._mcp_state = "ready"
        self._last_operation = operation
        self._last_duration_ms = round(max(0.0, duration_ms), 1)
        self._last_success_at = datetime.now(timezone.utc)
        self._last_error_code = None

    def _record_failure(self, error_code: str, operation: str, duration_ms: float) -> None:
        self._mcp_state = "unavailable"
        self._last_operation = operation
        self._last_duration_ms = round(max(0.0, duration_ms), 1)
        self._last_failure_at = datetime.now(timezone.utc)
        self._last_error_code = error_code

    async def start(self) -> None:
        if self._session is not None:
            return
        self._mcp_state = "starting"
        self._garmin_auth_status = "unverified"
        operation = "initialize"
        started_at = perf_counter()
        env = os.environ.copy()
        for key in ("GARMIN_EMAIL", "GARMIN_PASSWORD", "GARMIN_EMAIL_FILE", "GARMIN_PASSWORD_FILE"):
            env.pop(key, None)
        env["GARMINTOKENS"] = str(self.token_dir)
        env["GARMIN_MCP_TRANSPORT"] = "stdio"
        env["GARMIN_ENABLED_TOOLS"] = self.enabled_tools
        params = StdioServerParameters(command=sys.executable, args=["-m", "apps.api.app.garmin.local_mcp_extension"], env=env)
        stack = AsyncExitStack()
        try:
            read, write = await stack.enter_async_context(stdio_client(params))
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
        except asyncio.CancelledError:
            try:
                await stack.aclose()
            except Exception as close_exc:
                logger.warning("Garmin MCP startup cleanup failed: %s", type(close_exc).__name__)
            finally:
                self._mcp_state = "stopped"
            raise
        except Exception as exc:
            try:
                await stack.aclose()
            except Exception as close_exc:
                logger.warning("Garmin MCP startup cleanup failed: %s", type(close_exc).__name__)
            self._record_failure("startup_failed", operation, (perf_counter() - started_at) * 1000)
            logger.warning("Garmin MCP startup failed: %s", type(exc).__name__)
            raise GarminUnavailable("No se pudo iniciar Garmin MCP local") from exc
        self._stack = stack
        self._session = session
        self._record_success(operation, (perf_counter() - started_at) * 1000)

    async def close(self) -> None:
        stack, self._stack = self._stack, None
        self._session = None
        try:
            if stack is not None:
                await stack.aclose()
        finally:
            self._mcp_state = "stopped"
            self._garmin_auth_status = "unverified"

    def connection_status(self) -> dict[str, Any]:
        return {
            "mcp_state": self._mcp_state,
            "mcp_ready": self._mcp_state == "ready" and self._session is not None,
            "mcp_last_operation": self._last_operation,
            "mcp_last_duration_ms": self._last_duration_ms,
            "mcp_last_success_at": self._last_success_at.isoformat() if self._last_success_at else None,
            "mcp_last_failure_at": self._last_failure_at.isoformat() if self._last_failure_at else None,
            "mcp_last_error_code": self._last_error_code,
            "garmin_auth_status": self._garmin_auth_status,
            # This is filesystem presence only; it does not validate Garmin authentication.
            "garmin_tokens_present": (self.token_dir / "garmin_tokens.json").is_file(),
        }

    async def _request(self, method: str, *args: Any) -> Any:
        if self._session is None:
            raise GarminUnavailable("Garmin MCP local no está disponible; instala el extra [garmin] y reinicia la API")
        if method not in {"list_tools", "call_tool"}:
            raise ValueError("Unsupported MCP operation")
        operation = _operation_label(method, args)
        if operation not in MCP_OPERATION_LABELS:
            operation = "other"
        started_at = perf_counter()
        try:
            async with self._lock:
                if method == "list_tools":
                    result = await self._session.list_tools()
                else:
                    result = await self._session.call_tool(*args)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            stack, self._stack = self._stack, None
            self._session = None
            self._record_failure("request_failed", operation, (perf_counter() - started_at) * 1000)
            self._garmin_auth_status = "unverified"
            if stack is not None:
                try:
                    await stack.aclose()
                except Exception as close_exc:
                    logger.warning("Garmin MCP cleanup failed: %s", type(close_exc).__name__)
            logger.warning("Garmin MCP request failed: %s", type(exc).__name__)
            raise GarminUnavailable("Garmin MCP no disponible o no autenticado") from exc
        duration_ms = (perf_counter() - started_at) * 1000
        if method == "call_tool" and bool(getattr(result, "isError", False)):
            self._last_operation = operation
            self._last_duration_ms = round(max(0.0, duration_ms), 1)
            self._last_failure_at = datetime.now(timezone.utc)
            self._last_error_code = "tool_error"
            self._garmin_auth_status = "unverified"
        else:
            self._record_success(operation, duration_ms)
        return result

    async def capabilities(self) -> list[Capability]:
        result = await self._request("list_tools")
        return [
            Capability(name=tool.name, effect=classify(tool.name), input_schema=tool.inputSchema)
            for tool in result.tools
        ]

    async def list_activities(self, start: int, limit: int) -> dict[str, Any]:
        # Only a hardcoded read tool may be called; never forward arbitrary names.
        result = await self._request("call_tool", "get_activities", {"start": start, "limit": limit})
        blocks = [block.text for block in result.content if block.type == "text"]
        if result.isError:
            raise _read_error(" ".join(blocks))
        if len(blocks) != 1:
            raise GarminUnavailable("Respuesta de actividades inesperada")
        if blocks[0] == f"No activities found at index {start}":
            return {"start": start, "limit": limit, "count": 0, "has_more": False, "next_start": None, "activities": []}
        if blocks[0].startswith("Error retrieving activities:"):
            raise _read_error(blocks[0])
        try:
            payload = json.loads(blocks[0])
        except json.JSONDecodeError as exc:
            raise GarminUnavailable("Respuesta de actividades no estructurada") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("activities"), list):
            raise GarminUnavailable("Respuesta de actividades sin lista válida")
        return payload

    async def get_sleep_summary(self, day: date) -> dict[str, Any] | None:
        requested = day.isoformat()
        result = await self._request("call_tool", "get_sleep_summary", {"date": requested})
        blocks = [block.text for block in result.content if block.type == "text"]
        if result.isError:
            raise _read_error(" ".join(blocks))
        if len(blocks) != 1:
            raise GarminUnavailable("Respuesta de sueño inesperada")
        if blocks[0] == f"No sleep summary found for {requested}":
            return None
        if blocks[0].startswith("Error retrieving sleep summary:"):
            raise _read_error(blocks[0])
        try:
            payload = json.loads(blocks[0])
        except json.JSONDecodeError as exc:
            raise GarminUnavailable("Respuesta de sueño no estructurada") from exc
        if not isinstance(payload, dict):
            raise GarminUnavailable("Respuesta de sueño inválida")
        return payload

    async def _read_json_tool(self, name: str, arguments: dict[str, Any],
                              no_data_prefixes: tuple[str, ...]) -> Any:
        """Decode one fixed, allowlisted read. This helper is never exposed as an API."""
        result = await self._request("call_tool", name, arguments)
        blocks = [block.text for block in result.content if block.type == "text"]
        text = " ".join(blocks).strip()
        if result.isError:
            raise _read_error(text)
        if len(blocks) != 1:
            raise GarminUnavailable("Respuesta de métricas Garmin inesperada")
        if any(text.startswith(prefix) for prefix in no_data_prefixes):
            return None
        if text.startswith("Error "):
            raise _read_error(text)
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise GarminUnavailable("Respuesta de métricas Garmin no estructurada") from exc

    async def get_daily_metrics(self, day: date) -> dict[str, Any] | None:
        requested = day.isoformat()
        payload = await self._read_json_tool(
            "get_stats", {"date": requested}, (f"No stats found for {requested}",),
        )
        if payload is not None and not isinstance(payload, dict):
            raise GarminUnavailable("Resumen diario Garmin inválido")
        return payload

    async def get_training_readiness(self, day: date) -> list[dict[str, Any]] | None:
        requested = day.isoformat()
        payload = await self._read_json_tool(
            "get_training_readiness", {"date": requested},
            (f"No training readiness data found for {requested}",),
        )
        if payload is None:
            return None
        if not isinstance(payload, list) or any(not isinstance(item, dict) for item in payload):
            raise GarminUnavailable("Respuesta de preparación Garmin inválida")
        return payload

    async def get_training_status(self, day: date) -> dict[str, Any] | None:
        requested = day.isoformat()
        payload = await self._read_json_tool(
            "get_training_status", {"date": requested},
            (f"No training status data found for {requested}.",),
        )
        if payload is not None and not isinstance(payload, dict):
            raise GarminUnavailable("Estado de entrenamiento Garmin inválido")
        return payload

    async def get_training_load_balance(self, day: date) -> dict[str, Any] | None:
        requested = day.isoformat()
        payload = await self._read_json_tool(
            "get_training_load_balance", {"date": requested},
            (f"No training load balance data found for {requested}.",),
        )
        if payload is not None and not isinstance(payload, dict):
            raise GarminUnavailable("Balance de carga Garmin inválido")
        return payload

    async def _get_trend(self, name: str, start_date: date, end_date: date,
                         missing_prefix: str) -> dict[str, Any] | None:
        payload = await self._read_json_tool(name, {
            "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
        }, (missing_prefix,))
        if payload is not None and not isinstance(payload, dict):
            raise GarminUnavailable("Tendencia Garmin inválida")
        return payload

    async def get_hrv_trend(self, start_date: date, end_date: date) -> dict[str, Any] | None:
        return await self._get_trend("get_hrv_trend", start_date, end_date, "No HRV data found")

    async def get_training_load_trend(self, start_date: date, end_date: date) -> dict[str, Any] | None:
        return await self._get_trend("get_training_load_trend", start_date, end_date,
                                     "No training load data found")

    async def get_vo2max_trend(self, start_date: date, end_date: date) -> dict[str, Any] | None:
        return await self._get_trend("get_vo2max_trend", start_date, end_date,
                                     "No VO2 max data found")

    async def get_activity(self, activity_id: str) -> dict[str, Any] | None:
        # The pinned tool accepts an integer or its decimal string representation.
        if not activity_id.isdecimal():
            raise GarminUnavailable("ID de actividad Garmin inválido")
        result = await self._request("call_tool", "get_activity", {"activity_id": activity_id})
        blocks = [block.text for block in result.content if block.type == "text"]
        if result.isError:
            raise _read_error(" ".join(blocks))
        if len(blocks) != 1:
            raise GarminUnavailable("Respuesta de detalle inesperada")
        if blocks[0] == f"No activity found with ID {int(activity_id)}":
            return None
        if blocks[0].startswith("Error retrieving activity:"):
            raise _read_error(blocks[0])
        try:
            payload = json.loads(blocks[0])
        except json.JSONDecodeError as exc:
            raise GarminUnavailable("Respuesta de detalle no estructurada") from exc
        if not isinstance(payload, dict):
            raise GarminUnavailable("Respuesta de detalle inválida")
        upstream_id = payload.get("id")
        if not isinstance(upstream_id, (str, int)) or isinstance(upstream_id, bool):
            raise GarminUnavailable("Respuesta de detalle sin ID válido")
        if str(upstream_id) != str(int(activity_id)):
            raise GarminUnavailable("El detalle no corresponde a la actividad solicitada")
        return payload

    async def get_activity_splits(self, activity_id: str) -> dict[str, Any] | None:
        if not activity_id.isdecimal():
            raise GarminUnavailable("ID de actividad Garmin inválido")
        normalized_id = str(int(activity_id))
        result = await self._request("call_tool", "get_activity_splits", {"activity_id": activity_id})
        blocks = [block.text for block in result.content if block.type == "text"]
        if result.isError:
            raise _read_error(" ".join(blocks))
        if len(blocks) != 1:
            raise GarminUnavailable("Respuesta de vueltas inesperada")
        if blocks[0] == f"No splits found for activity with ID {normalized_id}":
            return None
        if blocks[0].startswith("Error retrieving activity splits:"):
            raise _read_error(blocks[0])
        try:
            payload = json.loads(blocks[0])
        except json.JSONDecodeError as exc:
            raise GarminUnavailable("Respuesta de vueltas no estructurada") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("laps"), list):
            raise GarminUnavailable("Respuesta de vueltas inválida")
        upstream_id = payload.get("activity_id")
        if not isinstance(upstream_id, (str, int)) or isinstance(upstream_id, bool):
            raise GarminUnavailable("Respuesta de vueltas sin ID válido")
        if str(upstream_id) != normalized_id:
            raise GarminUnavailable("Las vueltas no corresponden a la actividad solicitada")
        return payload

    async def get_activity_fit_records(self, activity_id: str, offset: int, limit: int) -> dict[str, Any] | None:
        if not activity_id.isdecimal() or offset < 0 or not 1 <= limit <= 5000:
            raise GarminUnavailable("Solicitud FIT inválida")
        result = await self._request("call_tool", "get_activity_power_fit", {
            "activity_id": activity_id, "message_offset": offset, "message_limit": limit,
        })
        blocks = [block.text for block in result.content if block.type == "text"]
        if result.isError:
            raise _read_error(" ".join(blocks))
        if len(blocks) != 1 or len(blocks[0]) > MAX_PAGE_CHARS:
            raise GarminUnavailable("Respuesta FIT fuera de límites")
        if blocks[0] == f"No FIT data returned for activity {int(activity_id)}":
            return None
        if blocks[0].startswith("Error downloading FIT data for activity"):
            raise _read_error(blocks[0])
        if blocks[0].startswith("fitparse library is not installed"):
            raise GarminUnavailable("El lector FIT no está instalado")
        try:
            payload = json.loads(blocks[0])
        except json.JSONDecodeError as exc:
            raise GarminUnavailable("Respuesta FIT no estructurada") from exc
        if not isinstance(payload, dict) or "error" in payload:
            raise GarminUnavailable("Garmin no pudo analizar el FIT")
        if str(payload.get("activity_id")) != str(int(activity_id)):
            raise GarminUnavailable("El FIT no corresponde a la actividad solicitada")
        return payload

    async def get_activity_fit_messages(self, activity_id: str, offset: int, limit: int) -> dict[str, Any] | None:
        if not activity_id.isdecimal() or offset < 0 or not 1 <= limit <= 1000:
            raise GarminUnavailable("Solicitud FIT inválida")
        result = await self._request("call_tool", "get_activity_series_fit", {
            "activity_id": activity_id,
            "message_offset": offset,
            "message_limit": limit,
        })
        blocks = [block.text for block in result.content if block.type == "text"]
        if result.isError:
            raise _read_error(" ".join(blocks))
        if len(blocks) != 1 or len(blocks[0]) > MAX_PAGE_CHARS:
            raise GarminUnavailable("Respuesta FIT fuera de límites")
        if blocks[0] == f"No FIT data returned for activity {int(activity_id)}":
            return None
        if blocks[0].startswith("Error downloading FIT data for activity"):
            raise _read_error(blocks[0])
        try:
            payload = json.loads(blocks[0])
        except json.JSONDecodeError as exc:
            raise GarminUnavailable("Respuesta FIT no estructurada") from exc
        if not isinstance(payload, dict) or "error" in payload:
            raise GarminUnavailable("Garmin no pudo analizar el FIT")
        if str(payload.get("activity_id")) != str(int(activity_id)):
            raise GarminUnavailable("El FIT no corresponde a la actividad solicitada")
        return payload


def _contains_expected_fields(expected: Any, actual: Any) -> bool:
    """Compare only the submitted DTO fields; Garmin may add server metadata."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            key in actual and _contains_expected_fields(value, actual[key])
            for key, value in expected.items()
        )
    if isinstance(expected, list):
        return isinstance(actual, list) and len(expected) == len(actual) and all(
            _contains_expected_fields(wanted, got) for wanted, got in zip(expected, actual)
        )
    if (isinstance(expected, numbers.Real) and not isinstance(expected, bool)
            and isinstance(actual, numbers.Real) and not isinstance(actual, bool)):
        # Garmin Connect persists some numeric workout targets as single precision,
        # so exact float equality can reject the workout that was just uploaded.
        return math.isclose(float(expected), float(actual), rel_tol=1e-8, abs_tol=1e-7)
    return expected == actual


class LocalMcpWorkoutPublicationGateway(LocalMcpGarminGateway):
    """Narrow MCP adapter for confirmed workout creation and calendar scheduling.

    This adapter is constructed only when the local user explicitly enables
    workout writes. Device queue requests are intentionally unsupported because
    the pinned upstream exposes no request ID or idempotent retry contract.
    """

    enabled_tools = PUBLICATION_ALLOWLIST
    external_effect = True
    supports_device_delivery = False
    retry_unknown_device_safe = False
    _publication_tools = frozenset(PUBLICATION_ALLOWLIST.split(","))

    def __init__(self, token_dir: Path | None = None):
        super().__init__(token_dir)
        self._created_by_key: dict[str, dict[str, Any]] = {}
        self._scheduled_by_key: dict[str, dict[str, Any]] = {}

    async def _publication_text(self, tool_name: str, arguments: dict[str, Any]) -> str:
        if tool_name not in self._publication_tools:
            raise GarminUnavailable("Operación MCP de publicación no permitida")
        result = await self._request("call_tool", tool_name, arguments)
        blocks = [block.text for block in result.content if block.type == "text"]
        if result.isError or len(blocks) != 1:
            raise GarminUnavailable("Respuesta MCP de publicación inesperada")
        return blocks[0]

    async def _publication_json(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        text = await self._publication_text(tool_name, arguments)
        if text.startswith("Error ") or text.startswith("No "):
            raise GarminUnavailable("Garmin no pudo verificar la operación de workout")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise GarminUnavailable("Respuesta de workout no estructurada") from exc
        if not isinstance(payload, dict):
            raise GarminUnavailable("Respuesta de workout inválida")
        return payload

    async def _workout_matches(self, workout_id: str, dto: dict[str, Any]) -> bool:
        detail = await self._publication_json(
            "get_workout_by_id", {"workout_id": workout_id, "raw": True}
        )
        return _contains_expected_fields(dto, detail)

    async def find_created_workout(
        self, dto: dict[str, Any], idempotency_key: str
    ) -> dict[str, Any] | None:
        known = self._created_by_key.get(idempotency_key)
        if known is not None:
            return known
        text = await self._publication_text("get_workouts", {})
        if text == "No workouts found.":
            return None
        try:
            listing = json.loads(text)
        except json.JSONDecodeError as exc:
            raise GarminUnavailable("Lista de workouts no estructurada") from exc
        candidates = listing.get("workouts") if isinstance(listing, dict) else None
        if not isinstance(candidates, list):
            raise GarminUnavailable("Lista de workouts inválida")
        name = dto.get("workoutName")
        matching: list[str] = []
        for candidate in candidates:
            workout_id = candidate.get("id") if isinstance(candidate, dict) else None
            if not workout_id or candidate.get("name") != name:
                continue
            try:
                if await self._workout_matches(str(workout_id), dto):
                    matching.append(str(workout_id))
            except GarminUnavailable:
                continue
        if len(matching) > 1:
            raise GarminUnavailable("Hay varios workouts iguales; la reconciliación requiere revisión manual")
        if not matching:
            return None
        result = {"status": "success", "workout_id": matching[0]}
        self._created_by_key[idempotency_key] = result
        return result

    async def create_workout(self, dto: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
        known = await self.find_created_workout(dto, idempotency_key)
        if known is not None:
            return known
        try:
            payload = await self._publication_json("upload_workout", {"workout_data": dto})
        except GarminUnavailable as exc:
            raise TimeoutError("El resultado de la creación no se pudo verificar") from exc
        external_id = payload.get("workout_id") if payload.get("status") == "success" else None
        if not external_id:
            return {"status": "failed"}
        external_id = str(external_id)
        try:
            verified = await self._workout_matches(external_id, dto)
        except GarminUnavailable as exc:
            raise TimeoutError("Workout creado pero su estructura no pudo verificarse") from exc
        if not verified:
            raise TimeoutError("Workout creado pero difiere del DTO confirmado")
        result = {"status": "success", "workout_id": external_id}
        self._created_by_key[idempotency_key] = result
        return result

    async def find_scheduled_workout(
        self, external_workout_id: str, calendar_date: date, idempotency_key: str
    ) -> dict[str, Any] | None:
        known = self._scheduled_by_key.get(idempotency_key)
        if known is not None:
            return known
        day = calendar_date.isoformat()
        text = await self._publication_text(
            "get_scheduled_workouts", {"start_date": day, "end_date": day}
        )
        if text.startswith("No workouts scheduled between "):
            return None
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise GarminUnavailable("Agenda de workouts no estructurada") from exc
        if not isinstance(payload, dict):
            raise GarminUnavailable("Agenda de workouts inválida")
        rows = payload.get("scheduled_workouts", [])
        if not isinstance(rows, list):
            raise GarminUnavailable("Agenda de workouts inválida")
        matches = [row for row in rows if isinstance(row, dict)
                   and str(row.get("workout_id")) == str(external_workout_id)
                   and row.get("date") == day]
        if len(matches) > 1:
            raise GarminUnavailable("Hay varias entradas iguales en la agenda")
        if not matches or not matches[0].get("scheduled_workout_id"):
            return None
        result = {"status": "success", "scheduled_workout_id": str(matches[0]["scheduled_workout_id"])}
        self._scheduled_by_key[idempotency_key] = result
        return result

    async def schedule_workout(
        self, external_workout_id: str, calendar_date: date, idempotency_key: str
    ) -> dict[str, Any]:
        known = await self.find_scheduled_workout(external_workout_id, calendar_date, idempotency_key)
        if known is not None:
            return known
        payload = await self._publication_json("schedule_workout", {
            "workout_id": int(external_workout_id), "calendar_date": calendar_date.isoformat(),
        })
        if payload.get("status") != "success":
            return {"status": "failed"}
        try:
            verified = await self.find_scheduled_workout(external_workout_id, calendar_date, idempotency_key)
        except GarminUnavailable as exc:
            raise TimeoutError("Garmin aceptó la agenda, pero no se pudo consultar") from exc
        if verified is None:
            raise TimeoutError("Garmin aceptó la agenda, pero todavía no se pudo verificar")
        return verified

    async def send_workout_to_device(
        self, external_workout_id: str, device_id: str, idempotency_key: str
    ) -> dict[str, Any]:
        raise GarminUnavailable("El envío directo al reloj no admite reconciliación segura en el SHA fijado")

    async def find_device_request(self, idempotency_key: str) -> dict[str, Any] | None:
        return None
