"""On-demand, local-only operational counters with a fixed 30-day window."""
from __future__ import annotations

import ipaddress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from stat import S_ISREG
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .persistence.models import RecoverySyncJob, SyncJob, WorkoutPublication

WINDOW_DAYS = 30
SYNC_STATES = ("queued", "running", "succeeded", "partial", "needs_auth")
PUBLICATION_STATES = ("pending_upload", "uploaded", "scheduled", "device_requested", "failed", "unknown")
UPLOAD_STATES = ("pending", "uploaded", "failed", "unknown")
SCHEDULE_STATES = ("pending", "scheduled", "failed", "unknown", "skipped")
DEVICE_STATES = ("pending", "requested", "failed", "unknown", "skipped")


def _unavailable_storage(reason: str) -> dict[str, int | str | None]:
    return {
        "status": "unavailable",
        "reason": reason,
        "sqlite_main_file_bytes": None,
        "sqlite_wal_file_bytes": None,
        "total_sqlite_file_bytes": None,
    }


def storage_footprint(bind: Any) -> dict[str, int | str | None]:
    """Return current SQLite main/WAL file sizes, never the database path."""
    if getattr(getattr(bind, "dialect", None), "name", None) != "sqlite":
        return _unavailable_storage("non_sqlite")
    database = getattr(getattr(bind, "url", None), "database", None)
    if not database or database == ":memory:" or database.startswith("file:"):
        return _unavailable_storage("in_memory_or_uri")

    main_path = Path(database)
    wal_path = Path(f"{database}-wal")
    try:
        main_stat = main_path.stat()
        if not S_ISREG(main_stat.st_mode):
            return _unavailable_storage("stat_error")
        main_bytes = main_stat.st_size
        try:
            wal_stat = wal_path.stat()
            if not S_ISREG(wal_stat.st_mode):
                return _unavailable_storage("stat_error")
            wal_bytes = wal_stat.st_size
        except FileNotFoundError:
            wal_bytes = 0
    except (OSError, ValueError):
        return _unavailable_storage("stat_error")

    return {
        "status": "available",
        "reason": None,
        "sqlite_main_file_bytes": main_bytes,
        "sqlite_wal_file_bytes": wal_bytes,
        "total_sqlite_file_bytes": main_bytes + wal_bytes,
    }


def _status_counts(db: Session, model: type, field_name: str, account_id: str,
                   since: datetime, until: datetime, known_states: tuple[str, ...]) -> dict[str, int]:
    field = getattr(model, field_name)
    grouped = db.execute(select(field, func.count()).where(
        model.account_id == account_id,
        model.created_at >= since,
        model.created_at <= until,
    ).group_by(field)).all()
    counts = {state: 0 for state in known_states}
    other_count = 0
    for state, count in grouped:
        if state in counts:
            counts[state] += int(count)
        else:
            # Never return arbitrary persisted status text in diagnostics.
            other_count += int(count)
    if other_count:
        counts["other"] = other_count
    return counts


def operational_summary(db: Session, account_id: str, now: datetime | None = None) -> dict:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    since = current.astimezone(timezone.utc) - timedelta(days=WINDOW_DAYS)
    activity = _status_counts(db, SyncJob, "status", account_id, since, current, SYNC_STATES)
    recovery = _status_counts(db, RecoverySyncJob, "status", account_id, since, current, SYNC_STATES)
    publications = {
        "state": _status_counts(db, WorkoutPublication, "state", account_id, since, current, PUBLICATION_STATES),
        "upload": _status_counts(db, WorkoutPublication, "upload_status", account_id, since, current, UPLOAD_STATES),
        "schedule": _status_counts(db, WorkoutPublication, "schedule_status", account_id, since, current, SCHEDULE_STATES),
        "device": _status_counts(db, WorkoutPublication, "device_status", account_id, since, current, DEVICE_STATES),
    }
    return {
        "window_days": WINDOW_DAYS,
        "window_basis": "rolling_created_at_utc",
        "activity_sync": {"total": sum(activity.values()), "by_status": activity},
        "recovery_sync": {"total": sum(recovery.values()), "by_status": recovery},
        "publications": {"total": sum(publications["state"].values()), "by_state": publications["state"],
                         "component_status_counts": {key: value for key, value in publications.items() if key != "state"}},
        "database_files": storage_footprint(db.get_bind()),
        "storage": "computed_on_request; no telemetry rows persisted",
    }


def _request_is_loopback(request: Request) -> bool:
    client = request.client
    if client is None:
        return False
    try:
        return ipaddress.ip_address(client.host).is_loopback
    except ValueError:
        return False


def _host_is_local(request: Request) -> bool:
    host_header = request.headers.get("host", "")
    if not host_header or len(host_header) > 255:
        return False
    try:
        parsed = urlsplit(f"//{host_header}")
        hostname = parsed.hostname
        # Accessing .port validates malformed port syntax.
        _ = parsed.port
        if parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
            return False
    except ValueError:
        return False
    if hostname is None:
        return False
    if hostname.casefold() == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def create_operations_diagnostics_router(sessions: sessionmaker[Session], account_id: str,
                                         app_environment: str) -> APIRouter:
    router = APIRouter(prefix="/api/diagnostics", tags=["local diagnostics"])

    @router.get("/operations")
    def operations(request: Request) -> dict:
        if app_environment != "local" or not _request_is_loopback(request) or not _host_is_local(request):
            raise HTTPException(status_code=404, detail="Diagnóstico local no disponible")
        with sessions() as db:
            return operational_summary(db, account_id)

    return router
