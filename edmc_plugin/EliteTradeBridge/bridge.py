"""Núcleo del puente EDMC -> Elite Trade Planner (solo stdlib; testeable fuera de EDMC)."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from collections.abc import Callable
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

PLUGIN_NAME = "EliteTradeBridge"
PLUGIN_VERSION = "0.1.0"
APP_DIR_NAME = "EliteTradePlanner"

MAX_BATCH_EVENTS = 20
MAX_BATCH_BYTES = 512 * 1024
MAX_OUTBOX_EVENTS = 5000
MAX_OUTBOX_BYTES = 5 * 1024 * 1024
MAX_MARKET_ITEMS = 500
MAX_EVENT_BYTES = 1024 * 1024
REQUEST_TIMEOUT = 2.0
BACKOFF_SECONDS = (1.0, 2.0, 5.0, 15.0, 30.0)
BATCH_WAIT_SECONDS = 0.5
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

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

_INT_KEYS = {
    "ShipID",
    "CargoCapacity",
    "Count",
    "Credits",
    "MarketID",
    "SystemAddress",
    "TotalCost",
    "TotalSale",
    "BuyPrice",
    "SellPrice",
    "Stock",
    "Demand",
}
_FLOAT_KEYS = {"FuelLevel", "MaxJumpRange", "JumpDist"}
_BOOL_KEYS = {"Docked"}
_TEXT_KEYS = {
    "Commander",
    "Name",
    "Ship",
    "ShipName",
    "ShipIdent",
    "StarSystem",
    "StationName",
    "Type",
    "ShipType",
}

_TOKEN_RE = re.compile(
    r"(x-bridge-token|authorization)\s*[:=]\s*(?:Bearer\s+)?[^\s\"',}]+"
    r"|\bBearer\s+[A-Za-z0-9._~+/=-]+"
    r"|\b[0-9a-fA-F]{64}\b"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}\b"
    r"|\bgithub_pat_[A-Za-z0-9_]{20,}\b",
    re.IGNORECASE,
)
logger = logging.getLogger("etp.plugin")


# ---------------------------------------------------------------------------
# Configuración, rutas y logging
# ---------------------------------------------------------------------------


def default_data_dir() -> Path:
    override = os.environ.get("ETP_DATA_DIR")
    if override:
        return Path(override)
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".local" / "share"
    return base / APP_DIR_NAME


def now_iso() -> str:
    now = datetime.now(timezone.utc).replace(microsecond=0)  # noqa: UP017 - Python 3.9+
    return now.isoformat().replace("+00:00", "Z")


def _timestamp_or_now(value: Any) -> str:
    if isinstance(value, str):
        text = value.strip()
        if text and len(text) <= 64:
            return text[:-1] + "Z" if text.endswith("+00:00") else text
    return now_iso()


def redact_text(text: str) -> str:
    return _TOKEN_RE.sub("***", text)


class _RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact_text(record.getMessage())
            record.args = ()
        except Exception:
            record.msg = "[mensaje suprimido]"
            record.args = ()
        return True


def setup_plugin_logging(data_dir: Path | None = None) -> None:
    """Log local rotado y redactado del plugin; nunca debe romper la carga de EDMC."""
    target_dir = Path(data_dir) if data_dir else default_data_dir()
    log_dir = target_dir / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    log_path = log_dir / "plugin.log"
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in list(logger.handlers):
        base = getattr(handler, "baseFilename", None)
        if base and os.path.abspath(base) == os.path.abspath(str(log_path)):
            return
    try:
        handler = RotatingFileHandler(
            log_path, maxBytes=500_000, backupCount=2, encoding="utf-8"
        )
    except OSError:
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    handler.addFilter(_RedactFilter())
    logger.addHandler(handler)


# ---------------------------------------------------------------------------
# Saneamiento de valores y eventos
# ---------------------------------------------------------------------------


def _as_text(value: Any, max_len: int = 128) -> str | None:
    if not isinstance(value, str):
        return None
    text = "".join(ch for ch in value if ch >= " " and ch != "\x7f").strip()
    text = " ".join(text.split())
    return text[:max_len] or None


def _as_int(value: Any, low: int | None = None, high: int | None = None) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            return None
        value = int(value)
    elif isinstance(value, str):
        try:
            value = int(value.strip())
        except ValueError:
            return None
    elif not isinstance(value, int):
        return None
    if low is not None and value < low:
        return None
    if high is not None and value > high:
        return None
    return value


def _as_float(value: Any, low: float | None = None, high: float | None = None) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(number):
        return None
    if low is not None and number < low:
        return None
    if high is not None and number > high:
        return None
    return number


def _as_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _sanitize_star_pos(value: Any) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    parts = [_as_float(part, -1_000_000, 1_000_000) for part in value]
    if any(part is None for part in parts):
        return None
    return [parts[0], parts[1], parts[2]]  # type: ignore[list-item]


def _sanitize_market_items(items: Any) -> list[dict[str, Any]] | None:
    if not isinstance(items, list) or not items:
        return None
    clean: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = _as_text(item.get("Name") or item.get("name"), 128)
        if not name:
            continue
        row: dict[str, Any] = {"Name": name}
        for dest, sources in (
            ("BuyPrice", ("BuyPrice", "buy_price")),
            ("SellPrice", ("SellPrice", "sell_price")),
            ("Stock", ("Stock", "stock", "supply")),
            ("Demand", ("Demand", "demand")),
        ):
            for source in sources:
                if source in item and item[source] is not None:
                    number = _as_int(item[source], 0, 2_000_000_000)
                    if number is not None:
                        row[dest] = number
                    break
        category = _as_text(item.get("Category") or item.get("category"), 64)
        if category:
            row["Category"] = category
        if len(row) > 1:
            clean.append(row)
        if len(clean) >= MAX_MARKET_ITEMS:
            break
    return clean or None


def _sanitize_journal_value(key: str, value: Any) -> Any:
    if key == "StarPos":
        return _sanitize_star_pos(value)
    if key == "FuelCapacity":
        if isinstance(value, dict):
            clean: dict[str, float] = {}
            main = _as_float(value.get("Main"), 0, 100_000)
            reserve = _as_float(value.get("Reserve"), 0, 100_000)
            if main is not None:
                clean["Main"] = main
            if reserve is not None:
                clean["Reserve"] = reserve
            return clean or None
        return _as_float(value, 0, 100_000)
    if key == "Items":
        return _sanitize_market_items(value)
    if key in _INT_KEYS:
        high = 10**18 if key == "SystemAddress" else 10**12 if key == "MarketID" else 2_000_000_000
        return _as_int(value, 0, high)
    if key in _FLOAT_KEYS:
        return _as_float(value, 0, 100_000)
    if key in _BOOL_KEYS:
        return _as_bool(value)
    if key in _TEXT_KEYS:
        return _as_text(value)
    return None


def sanitize_state(state: Any) -> dict[str, Any] | None:
    """Subconjunto seguro del estado EDMC (sin inventarios ni objetos internos)."""
    if not isinstance(state, dict):
        return None
    clean: dict[str, Any] = {}
    ship = _as_text(state.get("Ship"))
    if ship:
        clean["Ship"] = ship
    ship_id = _as_int(state.get("ShipID"), 0, 10**9)
    if ship_id is not None:
        clean["ShipID"] = ship_id
    fuel = state.get("Fuel")
    if isinstance(fuel, dict):
        fuel_clean: dict[str, float] = {}
        main = _as_float(fuel.get("FuelMain"), 0, 100_000)
        reserve = _as_float(fuel.get("FuelReserve"), 0, 100_000)
        if main is not None:
            fuel_clean["FuelMain"] = main
        if reserve is not None:
            fuel_clean["FuelReserve"] = reserve
        if fuel_clean:
            clean["Fuel"] = fuel_clean
    else:
        main = _as_float(fuel, 0, 100_000)
        if main is not None:
            clean["Fuel"] = main
    cargo = _as_int(state.get("Cargo"), 0, 1_000_000)
    if cargo is not None:
        clean["Cargo"] = cargo
    credits = _as_int(state.get("Credits"), 0, 10**15)
    if credits is not None:
        clean["Credits"] = credits
    docked = _as_bool(state.get("Docked"))
    if docked is not None:
        clean["Docked"] = docked
    on_foot = _as_bool(state.get("OnFoot"))
    if on_foot is not None:
        clean["OnFoot"] = on_foot
    legal = _as_text(state.get("LegalState"), 32)
    if legal:
        clean["LegalState"] = legal
    return clean or None


def _uid_for(cmdr: Any, envelope: dict[str, Any]) -> str:
    blob = json.dumps(
        [cmdr or "", envelope],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return "edmc-" + hashlib.sha1(blob.encode("utf-8")).hexdigest()


def build_journal_event(
    cmdr: Any, system: Any, station: Any, entry: Any, state: Any
) -> dict[str, Any] | None:
    """Construye un evento de journal sanitizado o None si no es relevante."""
    if not isinstance(entry, dict):
        return None
    etype = entry.get("event")
    if not isinstance(etype, str) or etype not in JOURNAL_FIELDS:
        return None
    timestamp = _timestamp_or_now(entry.get("timestamp"))
    sanitized: dict[str, Any] = {"event": etype, "timestamp": timestamp}
    for key in JOURNAL_FIELDS[etype]:
        if key in entry and entry[key] is not None:
            value = _sanitize_journal_value(key, entry[key])
            if value is not None:
                sanitized[key] = value
    envelope: dict[str, Any] = {
        "kind": "journal",
        "event_type": etype,
        "event_timestamp": timestamp,
        "entry": sanitized,
    }
    sys_name = _as_text(system)
    if sys_name:
        envelope["system"] = sys_name
    sta_name = _as_text(station)
    if sta_name:
        envelope["station"] = sta_name
    state_clean = sanitize_state(state)
    if state_clean:
        envelope["state"] = state_clean
    envelope["event_uid"] = _uid_for(cmdr, envelope)
    return envelope


def build_dashboard_event(cmdr: Any, entry: Any) -> dict[str, Any] | None:
    """Evento de estado (Flags/Fuel/Cargo) sanitizado; None si no trae datos útiles."""
    if not isinstance(entry, dict):
        return None
    clean: dict[str, Any] = {}
    flags = _as_int(entry.get("Flags"), 0, 2**32 - 1)
    if flags is not None:
        clean["Flags"] = flags
    fuel = entry.get("Fuel")
    if isinstance(fuel, dict):
        main = _as_float(fuel.get("FuelMain"), 0, 100_000)
    else:
        main = _as_float(fuel, 0, 100_000)
    if main is not None:
        clean["Fuel"] = main
    cargo = _as_int(entry.get("Cargo"), 0, 1_000_000)
    if cargo is not None:
        clean["Cargo"] = cargo
    on_foot = _as_bool(entry.get("OnFoot"))
    if on_foot is not None:
        clean["OnFoot"] = on_foot
    if not clean:
        return None
    timestamp = _timestamp_or_now(entry.get("timestamp"))
    envelope: dict[str, Any] = {
        "kind": "dashboard",
        "event_type": "Status",
        "event_timestamp": timestamp,
        "entry": clean,
    }
    envelope["event_uid"] = _uid_for(cmdr, envelope)
    return envelope


def _safe_get(obj: Any, key: str) -> Any:
    try:
        if isinstance(obj, dict):
            return obj.get(key)
        getter = getattr(obj, "get", None)
        if callable(getter):
            try:
                return getter(key, None)
            except TypeError:
                return getter(key)
    except Exception:
        return None
    try:
        if isinstance(obj, (list, tuple, str, bytes, int, float, bool)) or obj is None:
            return None
        return getattr(obj, key, None)
    except Exception:
        return None


def _sanitize_capi_commodities(items: Any) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        return []
    clean: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = _as_text(
            item.get("name")
            or item.get("commodity_key")
            or item.get("commodity")
            or item.get("Name"),
            128,
        )
        if not name:
            continue
        row: dict[str, Any] = {"name": name}
        for dest, sources in (
            ("buy_price", ("buy_price", "buyPrice", "BuyPrice")),
            ("sell_price", ("sell_price", "sellPrice", "SellPrice")),
            ("supply", ("supply", "stock", "Stock")),
            ("demand", ("demand", "Demand")),
        ):
            for source in sources:
                if source in item and item[source] is not None:
                    number = _as_int(item[source], 0, 2_000_000_000)
                    if number is not None:
                        row[dest] = number
                    break
        category = _as_text(item.get("category") or item.get("Category"), 64)
        if category:
            row["category"] = category
        if len(row) > 1:
            clean.append(row)
        if len(clean) >= MAX_MARKET_ITEMS:
            break
    return clean


def sanitize_cmdr_summary(data: Any) -> dict[str, Any] | None:
    """Resumen del perfil CAPI/EDMC: solo campos permitidos y tipos simples."""
    if data is None:
        return None
    summary: dict[str, Any] = {}

    commander = _safe_get(data, "commander")
    name: str | None = None
    if isinstance(commander, str):
        name = _as_text(commander)
    elif isinstance(commander, dict):
        name = _as_text(commander.get("name"))
    if not name:
        name = _as_text(_safe_get(data, "name"))
    if name:
        summary["commander"] = name

    credits = _as_int(_safe_get(data, "credits"), 0, 10**15)
    if credits is not None:
        summary["credits"] = credits

    ship = _safe_get(data, "ship")
    if isinstance(ship, str):
        ship_type = _as_text(ship, 64)
        if ship_type:
            summary["ship"] = ship_type.lower()
    elif isinstance(ship, dict):
        ship_type = _as_text(ship.get("type") or ship.get("name"), 64)
        if ship_type:
            summary["ship"] = ship_type.lower()

    docked = _as_bool(_safe_get(data, "docked"))
    if docked is not None:
        summary["docked"] = docked
    on_foot = _as_bool(_safe_get(data, "on_foot"))
    if on_foot is not None:
        summary["on_foot"] = on_foot

    system = _safe_get(data, "system")
    if system is None:
        system = _safe_get(data, "lastSystem")
    if isinstance(system, str):
        clean_system = _as_text(system)
        if clean_system:
            summary["system"] = {"name": clean_system}
    elif isinstance(system, dict):
        system_clean: dict[str, Any] = {}
        clean_system = _as_text(system.get("name"))
        if clean_system:
            system_clean["name"] = clean_system
        system_id = _as_int(system.get("id64") or system.get("id"), 0, 10**20)
        if system_id is not None:
            system_clean["id64"] = system_id
        if system_clean:
            summary["system"] = system_clean

    station = _safe_get(data, "station")
    if station is None:
        station = _safe_get(data, "lastStarport")
    if isinstance(station, str):
        clean_station = _as_text(station)
        if clean_station:
            summary["station"] = {"name": clean_station}
    elif isinstance(station, dict):
        station_clean: dict[str, Any] = {}
        clean_station = _as_text(station.get("name"))
        if clean_station:
            station_clean["name"] = clean_station
        market_id = _as_int(station.get("market_id") or station.get("id"), 1)
        if market_id is not None:
            station_clean["market_id"] = market_id
        if station_clean:
            summary["station"] = station_clean

    market = _safe_get(data, "market")
    if isinstance(market, dict):
        commodities = _sanitize_capi_commodities(
            market.get("commodities") or market.get("Items") or market.get("items")
        )
        market_id = _as_int(market.get("market_id") or market.get("MarketID"), 1)
        if market_id is None and isinstance(summary.get("station"), dict):
            market_id = summary["station"].get("market_id")
        if commodities and market_id is not None:
            market_clean: dict[str, Any] = {
                "market_id": market_id,
                "timestamp": _timestamp_or_now(market.get("timestamp")),
                "commodities": commodities,
            }
            summary["market"] = market_clean

    return summary or None


def build_cmdr_data_event(data: Any) -> dict[str, Any] | None:
    """Evento `cmdr_data` con resumen sanitizado del comandante y mercado opcional."""
    summary = sanitize_cmdr_summary(data)
    if not summary:
        return None
    timestamp = _timestamp_or_now(_safe_get(data, "timestamp"))
    envelope: dict[str, Any] = {
        "kind": "cmdr_data",
        "event_type": "CmdrData",
        "event_timestamp": timestamp,
        "summary": summary,
    }
    envelope["event_uid"] = _uid_for(summary.get("commander"), envelope)
    return envelope


# ---------------------------------------------------------------------------
# HTTP local
# ---------------------------------------------------------------------------


def endpoint_url(base_url: str) -> str:
    """Valida la URL de bridge.json: HTTP solo loopback; HTTPS para cualquier host."""
    parsed = urllib.parse.urlsplit(base_url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("esquema no permitido")
    hostname = (parsed.hostname or "").lower()
    if not hostname or parsed.username or parsed.password:
        raise ValueError("URL inválida")
    if parsed.scheme == "http" and hostname not in LOOPBACK_HOSTS:
        raise ValueError("HTTP solo se permite en loopback")
    return base_url.rstrip("/") + "/api/ingest/edmc"


_opener: Any = None
_opener_lock = threading.Lock()


def _get_opener() -> Any:
    global _opener
    with _opener_lock:
        if _opener is None:
            # Sin proxies: el tráfico del puente es siempre directo.
            _opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return _opener


def _default_sender(url: str, token: str, body: bytes) -> int:
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Bridge-Token": token,
            "User-Agent": f"{PLUGIN_NAME}/{PLUGIN_VERSION}",
            "Accept": "application/json",
        },
    )
    try:
        with _get_opener().open(request, timeout=REQUEST_TIMEOUT) as response:
            try:
                response.read(4096)
            except Exception:
                pass
            return int(getattr(response, "status", 200))
    except urllib.error.HTTPError as exc:
        try:
            exc.read(1024)
        except Exception:
            pass
        finally:
            try:
                exc.close()
            except Exception:
                pass
        return int(exc.code)


# ---------------------------------------------------------------------------
# Puente: cola en memoria + outbox persistente + worker con backoff
# ---------------------------------------------------------------------------


class Bridge:
    """Encola eventos, persiste el outbox y envía lotes con reintentos."""

    def __init__(
        self,
        data_dir: Path | str | None = None,
        sender: Callable[[str, str, bytes], int] | None = None,
        backoff_seconds: tuple[float, ...] = BACKOFF_SECONDS,
        batch_wait: float = BATCH_WAIT_SECONDS,
        max_batch_events: int = MAX_BATCH_EVENTS,
    ) -> None:
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self._bridge_path = self.data_dir / "bridge.json"
        self._outbox_path = self.data_dir / "plugin_outbox.jsonl"
        self._sender = sender or _default_sender
        self._backoff = tuple(backoff_seconds) or (1.0,)
        self._batch_wait = batch_wait
        self._max_batch_events = max(1, int(max_batch_events))
        self._events: deque[dict[str, Any]] = deque()
        self._pending_uids: set[str] = set()
        self._outbox_bytes = 0
        self._lock = threading.RLock()
        self._file_lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._backoff_index = 0
        self._last_dashboard_sig: str | None = None
        self._bridge_cache: tuple[tuple[int, int], tuple[str, str]] | None = None
        self._load_outbox()

    # -- outbox ---------------------------------------------------------

    def _load_outbox(self) -> None:
        try:
            if not self._outbox_path.is_file():
                return
            with self._outbox_path.open("r", encoding="utf-8", errors="replace") as handle:
                for index, line in enumerate(handle):
                    if index >= MAX_OUTBOX_EVENTS * 2:
                        break
                    text = line.strip()
                    if not text:
                        continue
                    try:
                        record = json.loads(text)
                    except ValueError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    event = record.get("event")
                    if not isinstance(event, dict) or not isinstance(event.get("event_uid"), str):
                        continue
                    commander = record.get("commander")
                    if not isinstance(commander, str):
                        commander = None
                    uid = event["event_uid"]
                    if uid in self._pending_uids:
                        continue
                    self._events.append({"commander": commander, "event": event})
                    self._pending_uids.add(uid)
        except OSError:
            return
        self._outbox_bytes = self._estimate_size_locked()
        if self._trim_locked():
            self._rewrite_outbox_locked()

    def _serialize_record(self, record: dict[str, Any]) -> str:
        return json.dumps(record, ensure_ascii=False, separators=(",", ":"), default=str)

    def _estimate_size_locked(self) -> int:
        return sum(
            len(self._serialize_record(record).encode("utf-8")) + 1 for record in self._events
        )

    def _trim_locked(self) -> bool:
        trimmed = False
        while len(self._events) > MAX_OUTBOX_EVENTS:
            dropped = self._events.popleft()
            self._pending_uids.discard(str(dropped["event"].get("event_uid", "")))
            trimmed = True
        while len(self._events) > 1 and self._outbox_bytes > MAX_OUTBOX_BYTES:
            dropped = self._events.popleft()
            dropped_size = len(self._serialize_record(dropped).encode("utf-8")) + 1
            self._pending_uids.discard(str(dropped["event"].get("event_uid", "")))
            self._outbox_bytes = max(0, self._outbox_bytes - dropped_size)
            trimmed = True
        return trimmed

    def _rewrite_outbox_locked(self) -> None:
        with self._file_lock:
            tmp: Path | None = None
            try:
                self.data_dir.mkdir(parents=True, exist_ok=True)
                tmp = self._outbox_path.with_name(
                    f".{self._outbox_path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
                )
                total = 0
                with tmp.open("w", encoding="utf-8", newline="\n") as handle:
                    for record in self._events:
                        line = self._serialize_record(record) + "\n"
                        total += len(line.encode("utf-8"))
                        handle.write(line)
                os.replace(tmp, self._outbox_path)
                self._outbox_bytes = total
            except OSError as exc:
                logger.warning("No se pudo compactar el outbox: %s", type(exc).__name__)
                try:
                    if tmp is not None and tmp.exists():
                        tmp.unlink()
                except Exception:
                    pass

    def _append_outbox_locked(self, record: dict[str, Any]) -> None:
        with self._file_lock:
            try:
                self.data_dir.mkdir(parents=True, exist_ok=True)
                line = self._serialize_record(record) + "\n"
                with self._outbox_path.open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write(line)
                self._outbox_bytes += len(line.encode("utf-8"))
            except OSError as exc:
                logger.warning("No se pudo escribir el outbox: %s", type(exc).__name__)

    def pending_count(self) -> int:
        with self._lock:
            return len(self._events)

    def enqueue(self, event: dict[str, Any], commander: str | None = None) -> bool:
        """Encola un evento sanitizado; devuelve False si se omite (duplicado/ruido)."""
        if not isinstance(event, dict) or not isinstance(event.get("event_uid"), str):
            return False
        uid = event["event_uid"]
        if event.get("kind") == "dashboard":
            signature = json.dumps(
                event.get("entry") or {}, sort_keys=True, separators=(",", ":")
            )
            if signature == self._last_dashboard_sig:
                return False
            self._last_dashboard_sig = signature
        record = {"commander": commander if isinstance(commander, str) else None, "event": event}
        with self._lock:
            if uid in self._pending_uids:
                return False
            self._events.append(record)
            self._pending_uids.add(uid)
            self._append_outbox_locked(record)
            if len(self._events) > MAX_OUTBOX_EVENTS or self._outbox_bytes > MAX_OUTBOX_BYTES:
                self._trim_locked()
                self._rewrite_outbox_locked()
        self._wake.set()
        return True

    # -- envío ----------------------------------------------------------

    def _read_bridge_config(self) -> tuple[str, str] | None:
        try:
            stat = self._bridge_path.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            return None
        cached = self._bridge_cache
        if cached is not None and cached[0] == stamp:
            return cached[1]
        try:
            raw = json.loads(self._bridge_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict):
            return None
        url = raw.get("url")
        token = raw.get("token")
        if not isinstance(url, str) or not isinstance(token, str):
            return None
        if len(token) < 16 or len(url) > 2048:
            return None
        config = (url, token)
        self._bridge_cache = (stamp, config)
        return config

    def _next_batch(self) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
        with self._lock:
            if not self._events:
                return None
            first_commander = self._events[0].get("commander")
            batch: list[dict[str, Any]] = []
            size = 0
            for record in self._events:
                if record.get("commander") != first_commander:
                    break
                event = record["event"]
                event_size = len(self._serialize_record(event).encode("utf-8"))
                if event_size > MAX_EVENT_BYTES:
                    # Evento anómalo: se descarta para no bloquear la cola.
                    break
                if batch and (
                    len(batch) >= self._max_batch_events
                    or size + event_size > MAX_BATCH_BYTES
                ):
                    break
                batch.append(record)
                size += event_size
            if not batch:
                oversized = self._events.popleft()
                self._pending_uids.discard(str(oversized["event"].get("event_uid", "")))
                self._rewrite_outbox_locked()
                return None
            payload: dict[str, Any] = {
                "plugin_version": PLUGIN_VERSION,
                "events": [record["event"] for record in batch],
            }
            if first_commander:
                payload["commander"] = first_commander
            return batch, payload

    def _remove_sent(self, batch: list[dict[str, Any]]) -> None:
        with self._lock:
            for record in batch:
                if self._events and self._events[0] is record:
                    self._events.popleft()
                else:
                    try:
                        self._events.remove(record)
                    except ValueError:
                        pass
                self._pending_uids.discard(str(record["event"].get("event_uid", "")))
            self._rewrite_outbox_locked()

    def _drop_sent(self, batch: list[dict[str, Any]]) -> None:
        self._remove_sent(batch)

    def send_pending_once(self) -> str:
        """Envía un lote. Devuelve: empty | ok | retry | drop."""
        next_batch = self._next_batch()
        if next_batch is None:
            return "empty"
        batch, payload = next_batch
        config = self._read_bridge_config()
        if config is None:
            logger.warning("bridge.json no disponible; %s eventos en espera", len(self._events))
            return "retry"
        base_url, token = config
        try:
            url = endpoint_url(base_url)
        except ValueError as exc:
            logger.error("URL de bridge.json no permitida: %s", exc)
            return "retry"
        try:
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError):
            logger.error("Lote no serializable; se descarta (%s eventos)", len(batch))
            self._drop_sent(batch)
            return "drop"
        try:
            status = int(self._sender(url, token, body))
        except Exception as exc:
            logger.warning("Envío fallido (%s); se reintentará", type(exc).__name__)
            return "retry"
        if status in (200, 202):
            self._remove_sent(batch)
            self._backoff_index = 0
            logger.info("Lote enviado: %s eventos", len(batch))
            return "ok"
        if status in (401, 403):
            logger.error("Backend rechazó el lote (HTTP %s): token inválido o ausente", status)
            return "retry"
        if status in (400, 413, 422):
            self._drop_sent(batch)
            logger.error("Lote descartado por el backend (HTTP %s): %s eventos", status, len(batch))
            return "drop"
        logger.warning("Backend respondió HTTP %s; se reintentará", status)
        return "retry"

    # -- worker ---------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="etp-plugin-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 1.0) -> None:
        self._stop.set()
        self._wake.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                status = self.send_pending_once()
            except Exception as exc:
                logger.warning("Error inesperado en worker: %s", type(exc).__name__)
                status = "retry"
            if status in ("ok", "drop"):
                if status == "ok":
                    self._backoff_index = 0
                continue
            if status == "empty":
                self._wake.wait(self._batch_wait if self._batch_wait > 0 else 0.2)
                self._wake.clear()
                continue
            delay = self._backoff[min(self._backoff_index, len(self._backoff) - 1)]
            self._backoff_index += 1
            self._stop.wait(delay)


# ---------------------------------------------------------------------------
# Instancia única usada por los hooks de EDMC
# ---------------------------------------------------------------------------

_singleton: Bridge | None = None
_singleton_lock = threading.Lock()


def get_bridge(data_dir: Path | str | None = None, **kwargs: Any) -> Bridge:
    global _singleton
    with _singleton_lock:
        if _singleton is None:
            _singleton = Bridge(data_dir=data_dir, **kwargs)
        return _singleton


def start_plugin() -> Bridge:
    setup_plugin_logging()
    instance = get_bridge()
    instance.start()
    logger.info(
        "Plugin iniciado (versión %s); pendientes: %s",
        PLUGIN_VERSION,
        instance.pending_count(),
    )
    return instance


def stop_plugin(timeout: float = 1.0) -> None:
    global _singleton
    with _singleton_lock:
        instance = _singleton
        _singleton = None
    if instance is not None:
        instance.stop(timeout=timeout)
        logger.info("Plugin detenido; pendientes: %s", instance.pending_count())


def log_exception(context: str) -> None:
    try:
        logger.exception("Error en hook %s", context)
    except Exception:
        pass
