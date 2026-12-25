"""Mercados: normalización de cotas y upsert por fecha/fuente (nunca pisa datos más nuevos)."""

from __future__ import annotations

import logging
import sqlite3
from typing import Any

from app.services.commodities import commodity_key, display_name
from app.services.freshness import parse_timestamp, to_iso_utc

logger = logging.getLogger("etp.markets")

MAX_MARKET_ITEMS = 500
MAX_PRICE = 2_000_000_000
SOURCE_RANK = {"manual": 4, "capi": 3, "edmc": 3, "eddn": 2, "spansh": 1}

_SOURCE_RANK_SQL = (
    "CASE {col} WHEN 'manual' THEN 4 WHEN 'capi' THEN 3 WHEN 'edmc' THEN 3"
    " WHEN 'eddn' THEN 2 ELSE 1 END"
)


def _first(item: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in item and item[key] is not None:
            return item[key]
    return None


def _clean_int(value: Any, low: int = 0, high: int = MAX_PRICE) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, float):
        if not value == value or value in (float("inf"), float("-inf")) or not value.is_integer():
            return None
        value = int(value)
    elif isinstance(value, str):
        try:
            value = int(float(value.strip()))
        except ValueError:
            return None
    elif not isinstance(value, int):
        return None
    if value < low or value > high:
        return None
    return value


def _clean_text(value: Any, max_len: int = 128) -> str | None:
    if not isinstance(value, str):
        return None
    text = "".join(ch for ch in value if ch >= " " and ch != "\x7f").strip()
    text = " ".join(text.split())
    return text[:max_len] or None


def normalize_market_items(items: Any) -> list[dict[str, Any]]:
    """Convierte una lista heterogénea (Spansh/EDMC/CAPI) en filas de mercado normalizadas."""
    if not isinstance(items, list):
        return []
    rows: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        raw_name = _first(item, "Name", "name", "commodity", "commodity_key", "Commodity")
        key = commodity_key(raw_name)
        if not key:
            continue
        raw_display = _first(
            item, "display_name", "DisplayName", "Name_Localised", "name_localised", "Name", "name"
        )
        disp = display_name(raw_display) or display_name(raw_name) or key
        category = _clean_text(_first(item, "Category", "category"), 64)
        buy = _clean_int(_first(item, "BuyPrice", "buy_price"))
        sell = _clean_int(_first(item, "SellPrice", "sell_price"))
        supply = _clean_int(_first(item, "Stock", "stock", "supply"))
        demand = _clean_int(_first(item, "Demand", "demand"))
        if buy is None and sell is None and supply is None and demand is None:
            continue
        row = {
            "commodity": key,
            "display_name": disp,
            "category": category,
            "buy_price": buy,
            "sell_price": sell,
            "supply": supply,
            "demand": demand,
        }
        if key in seen:
            previous = rows[seen[key]]
            if row["category"] is None:
                row["category"] = previous["category"]
            rows[seen[key]] = row
        else:
            seen[key] = len(rows)
            rows.append(row)
        if len(rows) >= MAX_MARKET_ITEMS:
            break
    return rows


def _upsert_commodities(conn: sqlite3.Connection, rows: list[dict[str, Any]], now: str) -> None:
    for row in rows:
        conn.execute(
            "INSERT INTO commodities(commodity_key, display_name, category, updated_at)"
            " VALUES (?, ?, ?, ?)"
            " ON CONFLICT(commodity_key) DO UPDATE SET"
            " display_name = excluded.display_name,"
            " category = COALESCE(excluded.category, commodities.category),"
            " updated_at = excluded.updated_at",
            (row["commodity"], row["display_name"], row["category"], now),
        )


def upsert_market_rows(
    conn: sqlite3.Connection,
    market_id: int,
    rows: list[dict[str, Any]],
    *,
    source: str,
    quote_updated_at: Any,
    fetched_at: str,
) -> int:
    """Inserta/actualiza cotas solo si son más recientes (o empatan con fuente prioritaria)."""
    if not rows or not isinstance(market_id, int) or market_id <= 0:
        return 0
    if source not in SOURCE_RANK:
        return 0
    quote_iso = to_iso_utc(quote_updated_at)
    if quote_iso is None:
        return 0
    station = conn.execute(
        "SELECT market_updated_at, market_updated_source FROM stations WHERE market_id = ?",
        (market_id,),
    ).fetchone()
    if station is None:
        return 0

    _upsert_commodities(conn, rows, fetched_at)
    sql = (
        "INSERT INTO markets (market_id, commodity, buy_price, sell_price, supply, demand,"
        " category, quote_updated_at, source, fetched_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(market_id, commodity) DO UPDATE SET"
        " buy_price = excluded.buy_price, sell_price = excluded.sell_price,"
        " supply = excluded.supply, demand = excluded.demand,"
        " category = COALESCE(excluded.category, markets.category),"
        " quote_updated_at = excluded.quote_updated_at, source = excluded.source,"
        " fetched_at = excluded.fetched_at"
        " WHERE excluded.quote_updated_at > markets.quote_updated_at"
        " OR (excluded.quote_updated_at = markets.quote_updated_at AND "
        + _SOURCE_RANK_SQL.format(col="excluded.source")
        + " >= "
        + _SOURCE_RANK_SQL.format(col="markets.source")
        + ")"
    )
    written = 0
    for row in rows:
        cursor = conn.execute(
            sql,
            (
                market_id,
                row["commodity"],
                row["buy_price"],
                row["sell_price"],
                row["supply"],
                row["demand"],
                row["category"],
                quote_iso,
                source,
                fetched_at,
            ),
        )
        if cursor.rowcount > 0:
            written += 1

    new_dt = parse_timestamp(quote_iso)
    current_dt = parse_timestamp(station["market_updated_at"])
    current_source = station["market_updated_source"] or ""
    update_station = False
    if new_dt is not None:
        if current_dt is None or new_dt > current_dt:
            update_station = True
        elif new_dt == current_dt and SOURCE_RANK[source] >= SOURCE_RANK.get(current_source, 0):
            update_station = True
    if update_station:
        conn.execute(
            "UPDATE stations SET has_market_data = 1, market_updated_at = ?,"
            " market_updated_source = ? WHERE market_id = ?",
            (quote_iso, source, market_id),
        )
    elif written:
        conn.execute("UPDATE stations SET has_market_data = 1 WHERE market_id = ?", (market_id,))
    return written


def apply_market_event(
    conn: sqlite3.Connection,
    entry: dict[str, Any] | None,
    *,
    source: str,
    event_timestamp: Any,
    fetched_at: str,
) -> int:
    """Aplica `Items` de un evento `Market` de journal/EDMC."""
    if not isinstance(entry, dict):
        return 0
    market_id = _clean_int(entry.get("MarketID"), 1, 10**12)
    items = entry.get("Items")
    if market_id is None or not isinstance(items, list) or not items:
        return 0
    rows = normalize_market_items(items)
    return upsert_market_rows(
        conn,
        market_id,
        rows,
        source=source,
        quote_updated_at=event_timestamp,
        fetched_at=fetched_at,
    )


def apply_market_summary(
    conn: sqlite3.Connection,
    summary: dict[str, Any] | None,
    *,
    source: str,
    default_timestamp: Any,
    fetched_at: str,
) -> int:
    """Aplica un resumen de mercado sanitizado de `cmdr_data` (CAPI)."""
    if not isinstance(summary, dict):
        return 0
    market_id = _clean_int(summary.get("market_id") or summary.get("MarketID"), 1, 10**12)
    if market_id is None:
        return 0
    items = summary.get("commodities")
    if not isinstance(items, list):
        items = summary.get("Items")
    if not isinstance(items, list) or not items:
        return 0
    rows = normalize_market_items(items)
    quote_ts = (
        to_iso_utc(summary.get("timestamp"))
        or to_iso_utc(summary.get("market_updated_at"))
        or to_iso_utc(default_timestamp)
    )
    return upsert_market_rows(
        conn, market_id, rows, source=source, quote_updated_at=quote_ts, fetched_at=fetched_at
    )
