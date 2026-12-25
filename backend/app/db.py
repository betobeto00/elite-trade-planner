"""SQLite local: conexiones cortas, PRAGMAs de eficiencia y migraciones versionadas."""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from app.config import data_dir, ensure_runtime_files

logger = logging.getLogger("etp.db")

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"

_init_lock = threading.Lock()
_initialized_paths: set[str] = set()


def utc_now_iso() -> str:
    """Fecha actual UTC con segundos, formato canónico de la app."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def db_path() -> Path:
    """Ruta de app.db (se resuelve en cada llamada para respetar ETP_DATA_DIR)."""
    return data_dir() / "data" / "app.db"


def _configure(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA cache_size = -2000")  # ~2 MB por conexión
    conn.execute("PRAGMA temp_store = FILE")


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    """Abre una conexión corta por operación y la cierra siempre."""
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5.0)
    try:
        _configure(conn)
        yield conn
    finally:
        conn.close()


def _discover_migrations() -> list[tuple[int, Path]]:
    migrations: list[tuple[int, Path]] = []
    if not MIGRATIONS_DIR.is_dir():
        return migrations
    for file in sorted(MIGRATIONS_DIR.glob("*.sql")):
        prefix = file.stem.split("_", 1)[0]
        if prefix.isdigit():
            migrations.append((int(prefix), file))
    migrations.sort(key=lambda item: item[0])
    return migrations


def migrate(conn: sqlite3.Connection) -> list[int]:
    """Aplica migraciones pendientes en orden. Devuelve versiones aplicadas."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    conn.commit()
    applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    newly_applied: list[int] = []
    for version, file in _discover_migrations():
        if version in applied:
            continue
        sql = file.read_text(encoding="utf-8")
        try:
            conn.executescript(sql)
        except sqlite3.Error:
            conn.rollback()
            raise
        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
            (version, utc_now_iso()),
        )
        conn.commit()
        newly_applied.append(version)
        logger.info("Migración aplicada: %s", file.name)
    return newly_applied


def ensure_db() -> Path:
    """Garantiza directorios, archivo SQLite y migraciones (idempotente y seguro entre hilos)."""
    paths = ensure_runtime_files()
    path = paths["db"]
    key = str(path)
    if key in _initialized_paths and path.is_file():
        return path
    with _init_lock:
        if key in _initialized_paths and path.is_file():
            return path
        with connection() as conn:
            migrate(conn)
        _initialized_paths.add(key)
    return path


def reset_initialization_cache() -> None:
    """Solo para tests: olvida qué rutas ya se migraron en este proceso."""
    with _init_lock:
        _initialized_paths.clear()
