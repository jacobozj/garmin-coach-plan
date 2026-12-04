"""Explicit, validated SQLite backup and restore operations.

The utility never chooses a database implicitly. Restore always creates a new
destination and refuses to replace an existing file.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def _repository_root() -> Path:
    return Path(__file__).resolve().parents[4]


def current_migration_head() -> str:
    root = _repository_root()
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    head = ScriptDirectory.from_config(config).get_current_head()
    if head is None:
        raise ValueError("No hay una revisión Alembic única para validar")
    return head


def _source_path(path: str | Path) -> Path:
    resolved = Path(path).expanduser().resolve(strict=True)
    if not resolved.is_file():
        raise ValueError("El origen debe ser un archivo SQLite existente")
    return resolved


def _new_destination(path: str | Path) -> Path:
    requested = Path(path).expanduser()
    if not requested.name or requested.name in {".", ".."}:
        raise ValueError("La ruta de destino debe nombrar un archivo nuevo")
    parent = requested.parent.resolve(strict=True)
    if not parent.is_dir():
        raise ValueError("La carpeta de destino no existe")
    destination = parent / requested.name
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("El destino ya existe; no se sobrescribirá")
    return destination


def _within(path: Path, directory: Path) -> bool:
    try:
        path.relative_to(directory)
        return True
    except ValueError:
        return False


def _validate_connection(connection: sqlite3.Connection, expected_head: str) -> str:
    integrity = connection.execute("PRAGMA integrity_check").fetchall()
    if integrity != [("ok",)]:
        raise ValueError("La base no pasó PRAGMA integrity_check")
    foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
    if foreign_key_errors:
        raise ValueError("La base contiene referencias foráneas inválidas")
    try:
        revisions = connection.execute("SELECT version_num FROM alembic_version").fetchall()
    except sqlite3.Error as exc:
        raise ValueError("La base no tiene una revisión Alembic válida") from exc
    if len(revisions) != 1 or revisions[0][0] != expected_head:
        actual = ", ".join(str(row[0]) for row in revisions) or "sin revisión"
        raise ValueError(f"La revisión Alembic ({actual}) no coincide con la aplicación ({expected_head})")
    return str(revisions[0][0])


def validate_database(path: str | Path, expected_head: str | None = None) -> str:
    """Validate a migrated SQLite file without modifying it, returning its revision."""
    source = _source_path(path)
    head = expected_head or current_migration_head()
    connection = sqlite3.connect(str(source), timeout=10)
    try:
        connection.execute("PRAGMA query_only = ON")
        return _validate_connection(connection, head)
    finally:
        connection.close()


def _snapshot_to_new_file(source: Path, destination: Path, expected_head: str) -> str:
    descriptor, temporary_name = tempfile.mkstemp(prefix=".garmin-coach-sqlite-", suffix=".tmp", dir=destination.parent)
    os.close(descriptor)
    temporary = Path(temporary_name)
    source_connection: sqlite3.Connection | None = None
    destination_connection: sqlite3.Connection | None = None
    try:
        source_connection = sqlite3.connect(str(source), timeout=10)
        source_connection.execute("PRAGMA query_only = ON")
        _validate_connection(source_connection, expected_head)
        destination_connection = sqlite3.connect(str(temporary), timeout=10)
        source_connection.backup(destination_connection)
        destination_connection.close()
        destination_connection = None
        source_connection.close()
        source_connection = None

        revision = validate_database(temporary, expected_head)
        # A same-directory hard link creates the final name atomically and fails
        # if another process created it, so we never overwrite an existing file.
        os.link(temporary, destination)
        return revision
    finally:
        if destination_connection is not None:
            destination_connection.close()
        if source_connection is not None:
            source_connection.close()
        temporary.unlink(missing_ok=True)


def backup_database(source_path: str | Path, backup_path: str | Path) -> str:
    """Create a consistent backup outside the repository; never overwrite."""
    source = _source_path(source_path)
    destination = _new_destination(backup_path)
    root = _repository_root().resolve()
    if _within(destination, root):
        raise ValueError("Guarda el backup fuera del repositorio")
    if source == destination:
        raise ValueError("El origen y el destino deben ser distintos")
    return _snapshot_to_new_file(source, destination, current_migration_head())


def restore_database(backup_path: str | Path, destination_path: str | Path) -> str:
    """Restore a validated backup to a new path; never replace a database."""
    source = _source_path(backup_path)
    destination = _new_destination(destination_path)
    root = _repository_root().resolve()
    if _within(destination, root):
        raise ValueError("Restaura el backup fuera del repositorio")
    if source == destination:
        raise ValueError("El backup y el destino deben ser distintos")
    return _snapshot_to_new_file(source, destination, current_migration_head())
