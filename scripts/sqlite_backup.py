"""Create or restore a validated SQLite snapshot at an explicitly chosen path."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from apps.api.app.persistence.sqlite_backup import backup_database, restore_database


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="Crear un backup consistente sin sobrescribir archivos")
    backup.add_argument("--source", required=True, type=Path, help="Archivo SQLite existente")
    backup.add_argument("--destination", required=True, type=Path, help="Ruta nueva fuera del repositorio")
    restore = commands.add_parser("restore", help="Restaurar un backup validado a una ruta nueva")
    restore.add_argument("--source", required=True, type=Path, help="Archivo SQLite de backup")
    restore.add_argument("--destination", required=True, type=Path, help="Ruta SQLite nueva fuera del repositorio; nunca se sobrescribe")
    args = parser.parse_args()

    try:
        revision = (
            backup_database(args.source, args.destination)
            if args.command == "backup"
            else restore_database(args.source, args.destination)
        )
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"No se completó la operación SQLite: {exc}", file=sys.stderr)
        return 2
    print(f"Operación {args.command} completada; revisión Alembic {revision}; destino {args.destination.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
