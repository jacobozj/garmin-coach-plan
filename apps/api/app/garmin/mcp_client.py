"""Read-only MCP stdio client for the pinned Taxuspt/garmin_mcp package."""

import asyncio
import json
import logging
import os
import sys
from contextlib import AsyncExitStack
from datetime import date
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .gateway import Capability, GarminUnavailable, classify
from .activity_power import MAX_PAGE_CHARS


logger = logging.getLogger(__name__)


READ_ALLOWLIST = "get_activities,get_activity,get_activity_splits,get_activity_fit_messages,get_full_name,get_user_profile,get_unit_system,get_heart_rate_zones,get_sleep_summary"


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
    def __init__(self, token_dir: Path | None = None):
        self.token_dir = token_dir or token_directory()
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        if self._session is not None:
            return
        env = os.environ.copy()
        for key in ("GARMIN_EMAIL", "GARMIN_PASSWORD", "GARMIN_EMAIL_FILE", "GARMIN_PASSWORD_FILE"):
            env.pop(key, None)
        env["GARMINTOKENS"] = str(self.token_dir)
        env["GARMIN_MCP_TRANSPORT"] = "stdio"
        env["GARMIN_ENABLED_TOOLS"] = READ_ALLOWLIST
        params = StdioServerParameters(command=sys.executable, args=["-m", "garmin_mcp"], env=env)
        stack = AsyncExitStack()
        try:
            read, write = await stack.enter_async_context(stdio_client(params))
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
        except asyncio.CancelledError:
            await stack.aclose()
            raise
        except Exception as exc:
            await stack.aclose()
            logger.warning("Garmin MCP startup failed: %s", type(exc).__name__)
            raise GarminUnavailable("No se pudo iniciar Garmin MCP local") from exc
        self._stack = stack
        self._session = session

    async def close(self) -> None:
        stack, self._stack = self._stack, None
        self._session = None
        if stack is not None:
            await stack.aclose()

    def connection_status(self) -> dict[str, Any]:
        return {
            "mcp_ready": self._session is not None,
            "garmin_tokens_present": (self.token_dir / "garmin_tokens.json").is_file(),
        }

    async def _request(self, method: str, *args: Any) -> Any:
        if self._session is None:
            raise GarminUnavailable("Garmin MCP local no está disponible; instala el extra [garmin] y reinicia la API")
        try:
            async with self._lock:
                if method == "list_tools":
                    return await self._session.list_tools()
                if method == "call_tool":
                    return await self._session.call_tool(*args)
        except Exception as exc:
            logger.warning("Garmin MCP request failed: %s", type(exc).__name__)
            raise GarminUnavailable("Garmin MCP no disponible o no autenticado") from exc
        raise ValueError("Unsupported MCP operation")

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
        result = await self._request("call_tool", "get_activity_fit_messages", {
            "activity_id": activity_id, "message_types": ["record"], "include_records": True,
            "message_offset": offset, "message_limit": limit,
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
