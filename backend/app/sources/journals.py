"""Lector incremental de journals y Status.json (respaldo/reconciliación de EDMC)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.db import connection, utc_now_iso
from app.services.commander import apply_event
from app.services.freshness import to_iso_utc

logger = logging.getLogger("etp.journals")

MAX_BACKFILL_FILES = 10
MAX_READ_BYTES_PER_FILE = 8 * 1024 * 1024
MAX_LINE_BYTES = 2 * 1024 * 1024
MAX_STORED_PAYLOAD = 256 * 1024
MAX_STATUS_BYTES = 64 * 1024
JOURNAL_POLL_SECONDS = 2.0
STATUS_UID_PREFIX = "jrn-status"

RELEVANT_EVENTS = {
    "Commander",
    "LoadGame",
    "Loadout",
    "Location",
    "FSDJump",
    "CarrierJump",
    "Docked",
    "Undocked",
    "Cargo",
    "Market",
    "MarketBuy",
    "MarketSell",
    "ShipyardSwap",
    "Embark",
    "Disembark",
}

# Campos que se conservan de cada evento para no guardar Modules/Inventory/etc.
JOURNAL_FIELDS: dict[str, tuple[str, ...]] = {
    "Commander": ("Name",),
    "LoadGame": (
        "Commander",
        "Ship",
        "ShipID",
        "ShipName",
        "ShipIdent",
        "FuelLevel",
        "FuelCapacity",
        "Credits",
    ),
    "Loadout": (
        "Ship",
        "ShipID",
        "ShipName",
        "ShipIdent",
        "CargoCapacity",
        "MaxJumpRange",
        "FuelCapacity",
    ),
    "Location": ("StarSystem", "SystemAddress", "StarPos", "Docked", "StationName", "MarketID"),
    "FSDJump": ("StarSystem", "SystemAddress", "StarPos", "FuelLevel", "JumpDist"),
    "CarrierJump": ("StarSystem", "SystemAddress", "StarPos", "FuelLevel"),
    "Docked": ("StationName", "MarketID", "StarSystem", "SystemAddress", "StarPos"),
    "Undocked": ("StationName", "MarketID"),
    "Cargo": ("Count",),
    "Market": ("MarketID", "StationName", "StarSystem", "Items"),
    "MarketBuy": ("MarketID", "Type", "Count", "BuyPrice", "TotalCost", "Credits"),
    "MarketSell": ("MarketID", "Type", "Count", "SellPrice", "TotalSale", "Credits"),
    "ShipyardSwap": ("ShipType", "ShipID", "ShipName", "ShipIdent"),
    "Embark": (),
    "Disembark": (),
}

_status_cache: dict[str, tuple[int, int]] = {}
_status_lock = threading.Lock()


def journals_dir() -> Path | None:
    """Directorio de journals de Elite Dangerous (override ETP_JOURNALS_DIR para tests)."""
    override = os.environ.get("ETP_JOURNALS_DIR")
    if override:
        return Path(override)
    if os.name != "nt":
        return None
    userprofile = os.environ.get("USERPROFILE")
    base = Path(userprofile) if userprofile else Path.home()
    return base / "Saved Games" / "Frontier Developments" / "Elite Dangerous"


def list_journal_files(directory: Path) -> list[Path]:
    try:
        files = [p for p in directory.glob("Journal.*.log") if p.is_file()]
    except OSError:
        return []
    files.sort(key=lambda p: p.name)
    return files


def _iso_from_mtime(path: Path) -> str | None:
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    return datetime.fromtimestamp(mtime, tz=UTC).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )


def _read_lines(path: Path, offset: int, max_bytes: int) -> tuple[list[tuple[int, bytes]], int]:
    """Lee líneas completas desde `offset` (máx. max_bytes); deja pendiente la línea parcial."""
    try:
        with path.open("rb") as handle:
            handle.seek(offset)
            data = handle.read(max_bytes)
    except OSError:
        return [], offset
    if not data:
        return [], offset
    end = data.rfind(b"\n")
    if end == -1:
        return [], offset
    chunk = data[: end + 1]
    lines: list[tuple[int, bytes]] = []
    position = offset
    for raw in chunk.split(b"\n")[:-1]:
        lines.append((position, raw))
        position += len(raw) + 1
    return lines, position


def _event_uid(file_name: str, byte_offset: int, raw_line: bytes) -> str:
    digest = hashlib.sha1()
    digest.update(file_name.encode("utf-8"))
    digest.update(b":")
    digest.update(str(byte_offset).encode("ascii"))
    digest.update(b":")
    digest.update(raw_line)
    return "jrn-" + digest.hexdigest()


def sanitize_journal_event(event: dict[str, Any]) -> dict[str, Any]:
    """Copia solo los campos necesarios por tipo de evento (descarta listas enormes)."""
    etype = event.get("event")
    if not isinstance(etype, str) or etype not in JOURNAL_FIELDS:
        return {}
    clean: dict[str, Any] = {"event": etype}
    timestamp = event.get("timestamp")
    if isinstance(timestamp, str):
        clean["timestamp"] = timestamp
    for key in JOURNAL_FIELDS[etype]:
        if key not in event or event[key] is None:
            continue
        value = event[key]
        if key == "Items":
            if not isinstance(value, list) or not value:
                continue
            clean["Items"] = value[:500]
        elif isinstance(value, (str, int, float, bool)):
            clean[key] = value
        elif key in ("StarPos", "FuelCapacity") and isinstance(value, (list, tuple, dict)):
            clean[key] = value
    return clean


def _parse_line(raw_line: bytes) -> dict[str, Any] | None:
    if len(raw_line) > MAX_LINE_BYTES:
        return None
    try:
        text = raw_line.decode("utf-8", errors="replace").strip()
        if not text:
            return None
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _find_commander(files: list[Path]) -> str | None:
    """Busca el nombre del comandante en los journals seleccionados (de más nuevo a más viejo)."""
    for path in reversed(files):
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for index, line in enumerate(handle):
                    if index >= 300:
                        break
                    if '"Commander"' not in line and '"LoadGame"' not in line:
                        continue
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    if event.get("event") == "Commander":
                        name = event.get("Name")
                    elif event.get("event") == "LoadGame":
                        name = event.get("Commander")
                    else:
                        continue
                    if isinstance(name, str) and name.strip():
                        return name.strip()[:128]
        except OSError:
            continue
    return None


def _existing_commander(conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT commander FROM commander_state ORDER BY received_at DESC LIMIT 1"
    ).fetchone()
    return row["commander"] if row is not None else None


def _select_files(
    files: list[Path], cursors: dict[str, int], max_files: int
) -> tuple[list[Path], dict[str, int]]:
    if not cursors:
        selected = files[-max_files:] if max_files > 0 else files
        return selected, {path.name: 0 for path in selected}
    latest = max(cursors)
    selected = [path for path in files if path.name in cursors or path.name > latest]
    starts = {path.name: cursors.get(path.name, 0) for path in selected}
    return selected, starts


def scan_journals(
    conn: sqlite3.Connection,
    directory: Path | str | None = None,
    *,
    max_files: int = MAX_BACKFILL_FILES,
    now_iso: str | None = None,
) -> dict[str, int]:
    """Procesa journals nuevos o añadidos. En la primera pasada hace backfill de los últimos N."""
    target = Path(directory) if directory is not None else journals_dir()
    result = {"files": 0, "events": 0, "applied": 0, "inserted": 0}
    if target is None or not target.is_dir():
        return result
    files = list_journal_files(target)
    if not files:
        return result

    cursor_rows = conn.execute(
        "SELECT journal_file, byte_offset FROM journal_cursors"
    ).fetchall()
    cursors = {row["journal_file"]: int(row["byte_offset"]) for row in cursor_rows}
    selected, starts = _select_files(files, cursors, max_files)
    if not selected:
        return result

    now = now_iso or utc_now_iso()
    current_commander = _existing_commander(conn) or _find_commander(selected)

    for path in selected:
        try:
            size = path.stat().st_size
        except OSError:
            continue
        offset = starts.get(path.name, 0)
        if offset > size:
            offset = 0
        if offset >= size:
            continue
        result["files"] += 1
        file_bytes = 0
        while offset < size and file_bytes < MAX_READ_BYTES_PER_FILE:
            budget = min(MAX_READ_BYTES_PER_FILE - file_bytes, 2 * 1024 * 1024)
            lines, new_offset = _read_lines(path, offset, budget)
            if new_offset <= offset:
                break
            file_bytes += new_offset - offset
            with conn:
                for byte_offset, raw_line in lines:
                    event = _parse_line(raw_line)
                    if event is None:
                        continue
                    etype = event.get("event")
                    if not isinstance(etype, str) or etype not in RELEVANT_EVENTS:
                        continue
                    timestamp = to_iso_utc(event.get("timestamp"))
                    if timestamp is None:
                        continue
                    command_name = None
                    if etype == "Commander" and isinstance(event.get("Name"), str):
                        command_name = event["Name"].strip()[:128] or None
                    elif etype == "LoadGame" and isinstance(event.get("Commander"), str):
                        command_name = event["Commander"].strip()[:128] or None
                    if command_name:
                        current_commander = command_name
                    sanitized = sanitize_journal_event(event)
                    sanitized["timestamp"] = timestamp
                    payload_json = json.dumps(
                        sanitized, ensure_ascii=False, separators=(",", ":")
                    )
                    if len(payload_json) > MAX_STORED_PAYLOAD:
                        sanitized.pop("Items", None)
                        payload_json = json.dumps(
                            sanitized, ensure_ascii=False, separators=(",", ":")
                        )
                    event_uid = _event_uid(path.name, byte_offset, raw_line)
                    cursor = conn.execute(
                        "INSERT OR IGNORE INTO ingest_events"
                        " (event_uid, commander, source, kind, event_type, event_timestamp,"
                        "  payload_json, received_at)"
                        " VALUES (?, ?, 'journal', 'journal', ?, ?, ?, ?)",
                        (
                            event_uid,
                            current_commander,
                            etype,
                            timestamp,
                            payload_json,
                            now,
                        ),
                    )
                    result["events"] += 1
                    if cursor.rowcount == 1:
                        result["inserted"] += 1
                        if current_commander:
                            entry = sanitized
                            if apply_event(
                                conn,
                                commander=current_commander,
                                source="journal",
                                kind="journal",
                                event_type=etype,
                                entry=entry,
                                event_timestamp=timestamp,
                                received_at=now,
                            ):
                                result["applied"] += 1
                conn.execute(
                    "INSERT INTO journal_cursors(journal_file, byte_offset, updated_at)"
                    " VALUES (?, ?, ?)"
                    " ON CONFLICT(journal_file) DO UPDATE SET"
                    " byte_offset = excluded.byte_offset, updated_at = excluded.updated_at",
                    (path.name, new_offset, now),
                )
            offset = new_offset
    return result


def scan_status_file(
    conn: sqlite3.Connection,
    directory: Path | str | None = None,
    *,
    force: bool = False,
    now_iso: str | None = None,
) -> dict[str, Any]:
    """Aplica Status.json solo si es más reciente que el último estado (precedencia por fecha)."""
    target = Path(directory) if directory is not None else journals_dir()
    if target is None:
        return {"processed": False}
    path = target / "Status.json"
    try:
        stat = path.stat()
    except OSError:
        with _status_lock:
            _status_cache.pop(str(path), None)
        return {"processed": False}
    stamp = (stat.st_mtime_ns, stat.st_size)
    key = str(path)
    with _status_lock:
        if not force and _status_cache.get(key) == stamp:
            return {"processed": False}
    try:
        if stat.st_size > MAX_STATUS_BYTES:
            data = None
        else:
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        data = None
    with _status_lock:
        _status_cache[key] = stamp
    if not isinstance(data, dict):
        return {"processed": False}
    commander = _existing_commander(conn)
    if not commander:
        return {"processed": False}
    timestamp = to_iso_utc(data.get("timestamp")) or _iso_from_mtime(path)
    if timestamp is None:
        return {"processed": False}
    entry = {
        "Flags": data.get("Flags"),
        "Fuel": data.get("Fuel"),
        "Cargo": data.get("Cargo"),
    }
    entry = {name: value for name, value in entry.items() if value is not None}
    if not entry:
        return {"processed": False}
    now = now_iso or utc_now_iso()
    with conn:
        applied = apply_event(
            conn,
            commander=commander,
            source="journal",
            kind="dashboard",
            event_type="Status",
            entry=entry,
            event_timestamp=timestamp,
            received_at=now,
        )
    return {"processed": True, "applied": applied, "timestamp": timestamp}


def reset_status_cache() -> None:
    """Solo para tests: olvida el último Status.json procesado."""
    with _status_lock:
        _status_cache.clear()


def journal_file_exists(directory: Path | str | None = None) -> bool:
    """Comprueba rápido si hay journals (para evitar trabajo inútil en el monitor)."""
    target = Path(directory) if directory is not None else journals_dir()
    if target is None or not target.is_dir():
        return False
    try:
        return any(target.glob("Journal.*.log")) or (target / "Status.json").is_file()
    except OSError:
        return False


class JournalMonitor:
    """Hilo daemon que relee journals añadidos cada 2 s con conexiones cortas."""

    def __init__(self, interval: float = JOURNAL_POLL_SECONDS) -> None:
        self.interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="etp-journal-monitor", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                if journal_file_exists():
                    with connection() as conn:
                        scan_journals(conn)
                        scan_status_file(conn)
            except Exception:
                logger.exception("Fallo al leer journals locales")
            self._stop.wait(self.interval)


journal_monitor = JournalMonitor()
