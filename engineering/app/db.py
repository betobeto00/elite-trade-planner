"""Base de datos del módulo: SQLite local o Postgres (Supabase) en modo nube."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import cloud_mode, ensure_runtime_files

logger = logging.getLogger("etp.engineering.db")

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
POSTGRES_MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations_postgres"

_init_lock = threading.Lock()
_initialized_paths: set[str] = set()
_current_user_id: ContextVar[str | None] = ContextVar("etp_current_user_id", default=None)


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def db_path() -> Path:
    return ensure_runtime_files()["db"]


def current_user_id() -> str | None:
    return _current_user_id.get()


def set_current_user(user_id: str | None) -> None:
    _current_user_id.set(user_id)


def reset_current_user() -> None:
    _current_user_id.set(None)


def _translate_sql(sql: str) -> str:
    return sql.replace("?", "%s")


class PgRow:
    """Fila compatible con acceso por nombre e índice (estilo sqlite3.Row)."""

    def __init__(self, mapping: dict[str, Any]) -> None:
        self._mapping = mapping
        self._values = list(mapping.values())

    def __getitem__(self, key: int | str) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return self._mapping[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self._mapping.get(key, default)

    def keys(self) -> list[str]:
        return list(self._mapping.keys())

    def __iter__(self) -> Iterator[str]:
        return iter(self._mapping)

    def __len__(self) -> int:
        return len(self._mapping)

    def __repr__(self) -> str:
        return f"PgRow({self._mapping!r})"


class PgCursor:
    def __init__(self, raw: Any) -> None:
        self._raw = raw

    def execute(self, sql: str, params: Any = None) -> PgCursor:
        if params is None:
            self._raw.execute(_translate_sql(sql))
        else:
            self._raw.execute(_translate_sql(sql), params)
        return self

    def executemany(self, sql: str, params_seq: Any) -> PgCursor:
        self._raw.executemany(_translate_sql(sql), params_seq)
        return self

    def fetchone(self) -> PgRow | None:
        row = self._raw.fetchone()
        if row is None:
            return None
        return row if isinstance(row, PgRow) else PgRow(dict(row))

    def fetchall(self) -> list[PgRow]:
        return [
            row if isinstance(row, PgRow) else PgRow(dict(row))
            for row in self._raw.fetchall()
        ]

    def __iter__(self) -> Iterator[PgRow]:
        for row in self._raw:
            yield row if isinstance(row, PgRow) else PgRow(dict(row))

    @property
    def lastrowid(self) -> int:
        with self._raw.connection.cursor() as raw_cursor:
            raw_cursor.execute("SELECT lastval()")
            row = raw_cursor.fetchone()
        value = row["lastval"] if isinstance(row, dict) else row[0]
        return int(value)

    @property
    def rowcount(self) -> int:
        return int(self._raw.rowcount)

    def close(self) -> None:
        self._raw.close()

    def __enter__(self) -> PgCursor:
        self._raw.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        return self._raw.__exit__(exc_type, exc, tb)


class PgConnection:
    """Adaptador mínimo de conexión psycopg con la interfaz usada por los servicios."""

    def __init__(self, raw: Any) -> None:
        self._raw = raw

    def execute(self, sql: str, params: Any = None) -> PgCursor:
        return PgCursor(self._raw.cursor()).execute(sql, params)

    def executemany(self, sql: str, params_seq: Any) -> PgCursor:
        return PgCursor(self._raw.cursor()).executemany(sql, params_seq)

    def cursor(self) -> PgCursor:
        return PgCursor(self._raw.cursor())

    def commit(self) -> None:
        self._raw.commit()

    def rollback(self) -> None:
        self._raw.rollback()

    def close(self) -> None:
        self._raw.close()

    def __enter__(self) -> PgConnection:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        if exc_type is None:
            self._raw.commit()
        else:
            self._raw.rollback()
        return False


def _configure(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA cache_size = -2000")
    conn.execute("PRAGMA temp_store = FILE")


def _pg_connect(user_id: str | None) -> PgConnection:
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:  # pragma: no cover - dependencia declarada
        raise RuntimeError("psycopg es necesario en el modo nube") from exc
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL no está definido en el modo nube")
    raw = psycopg.connect(
        database_url,
        row_factory=dict_row,
        connect_timeout=10,
        application_name="etp-engineering",
    )
    if user_id:
        with raw.cursor() as cursor:
            cursor.execute("SET ROLE authenticated")
            cursor.execute(
                "SELECT set_config('request.jwt.claims', %s, false)",
                (json.dumps({"sub": user_id, "role": "authenticated"}),),
            )
        raw.commit()
    return PgConnection(raw)


@contextmanager
def connection() -> Iterator[Any]:
    if cloud_mode():
        pg_conn = _pg_connect(_current_user_id.get())
        try:
            yield pg_conn
        finally:
            pg_conn.close()
        return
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


def _discover_postgres_migrations() -> list[tuple[int, Path]]:
    migrations: list[tuple[int, Path]] = []
    if not POSTGRES_MIGRATIONS_DIR.is_dir():
        return migrations
    for file in sorted(POSTGRES_MIGRATIONS_DIR.glob("*.sql")):
        prefix = file.stem.split("_", 1)[0]
        if prefix.isdigit():
            migrations.append((int(prefix), file))
    migrations.sort(key=lambda item: item[0])
    return migrations


def _split_sql(script: str) -> list[str]:
    lines = []
    for line in script.splitlines():
        if line.strip().startswith("--"):
            continue
        lines.append(line)
    return [statement.strip() for statement in "\n".join(lines).split(";") if statement.strip()]


def _migrate_postgres(conn: PgConnection) -> list[int]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version integer PRIMARY KEY, applied_at text NOT NULL)"
    )
    conn.commit()
    applied = {
        int(row[0])
        for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
    }
    newly_applied: list[int] = []
    for version, file in _discover_postgres_migrations():
        if version in applied:
            continue
        sql = file.read_text(encoding="utf-8")
        try:
            for statement in _split_sql(sql):
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (version, utc_now_iso()),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        newly_applied.append(version)
        logger.info("Migración Postgres aplicada: %s", file.name)
    return newly_applied


def migrate(conn: Any) -> list[int]:
    if cloud_mode():
        return _migrate_postgres(conn)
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
    paths = ensure_runtime_files()
    path = paths["db"]
    if cloud_mode():
        key = "cloud"
        if key in _initialized_paths:
            return path
        with _init_lock:
            if key in _initialized_paths:
                return path
            with connection() as conn:
                migrate(conn)
            _initialized_paths.add(key)
        return path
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
    with _init_lock:
        _initialized_paths.clear()
