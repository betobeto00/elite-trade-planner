"""Tests unitarios de frescura: límites 7/30/90, fechas nulas, ISO vs epoch y etiquetas."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from app.services.freshness import (
    classify_freshness,
    parse_timestamp,
    to_iso_utc,
    worst_freshness,
)

NOW = datetime(2026, 12, 24, 12, 0, 0, tzinfo=UTC)


def test_thresholds_exact_days():
    assert classify_freshness(NOW - timedelta(days=7), NOW)["status"] == "fresh"
    assert classify_freshness(NOW - timedelta(days=7, seconds=1), NOW)["status"] == "recent"
    assert classify_freshness(NOW - timedelta(days=30), NOW)["status"] == "recent"
    assert classify_freshness(NOW - timedelta(days=30, seconds=1), NOW)["status"] == "old"
    assert classify_freshness(NOW - timedelta(days=90), NOW)["status"] == "old"
    assert classify_freshness(NOW - timedelta(days=90, seconds=1), NOW)["status"] == "stale"


def test_zero_and_future_are_fresh():
    assert classify_freshness(NOW, NOW)["status"] == "fresh"
    future = classify_freshness(NOW + timedelta(hours=2), NOW)
    assert future["status"] == "fresh"
    assert future["age_days"] == 0.0


def test_unknown_dates_never_fresh():
    for value in (None, "", "no-es-fecha", []):
        item = classify_freshness(value, NOW)
        assert item["status"] == "unknown"
        assert item["label"] == "Sin fecha de actualización"
        assert item["age_days"] is None
        assert item["market_updated_at"] is None
        assert item["source"] == "unknown"


def test_source_unknown_when_not_allowed():
    item = classify_freshness(NOW, NOW, source="otra")
    assert item["source"] == "unknown"
    item = classify_freshness(NOW, NOW, source="edmc")
    assert item["source"] == "edmc"


def test_iso_z_and_offset_and_naive_are_utc():
    iso_z = "2026-12-23T22:46:40Z"
    iso_offset = "2026-12-23T23:46:40+01:00"
    iso_naive = "2026-12-23T22:46:40"
    dt = datetime(2026, 12, 23, 22, 46, 40, tzinfo=UTC)
    for value in (iso_z, iso_offset, iso_naive, dt):
        parsed = parse_timestamp(value)
        assert parsed == dt, value
        assert to_iso_utc(value) == iso_z


def test_epoch_seconds_equivalent_to_iso():
    epoch = 1798066000  # 2026-12-23T22:46:40Z
    assert to_iso_utc(epoch) == "2026-12-23T22:46:40Z"
    item_iso = classify_freshness("2026-12-23T22:46:40Z", NOW)
    item_epoch = classify_freshness(epoch, NOW)
    assert item_iso == item_epoch
    assert item_iso["status"] == "fresh"
    assert item_iso["market_updated_at"] == "2026-12-23T22:46:40Z"


def test_timezone_now_is_converted_to_utc():
    now_plus2 = datetime(2026, 12, 24, 14, 0, 0, tzinfo=timezone(timedelta(hours=2)))
    assert parse_timestamp(now_plus2) == NOW
    assert classify_freshness("2026-12-23T12:00:00Z", now_plus2)["age_days"] == 1.0


def test_labels_spanish():
    assert classify_freshness(NOW - timedelta(seconds=20), NOW)["label"] == (
        "Actualizado hace menos de un minuto"
    )
    assert classify_freshness(NOW - timedelta(minutes=1), NOW)["label"] == (
        "Actualizado hace 1 minuto"
    )
    assert classify_freshness(NOW - timedelta(minutes=5), NOW)["label"] == (
        "Actualizado hace 5 minutos"
    )
    assert classify_freshness(NOW - timedelta(hours=1), NOW)["label"] == (
        "Actualizado hace 1 hora"
    )
    assert classify_freshness(NOW - timedelta(hours=5), NOW)["label"] == (
        "Actualizado hace 5 horas"
    )
    item = classify_freshness("2026-12-23T22:46:40Z", NOW)
    assert item["age_days"] == 0.55
    assert item["label"] == "Actualizado hace 13 horas"
    assert classify_freshness(NOW - timedelta(days=1, hours=2), NOW)["label"] == (
        "Actualizado hace 1 día"
    )
    assert classify_freshness(NOW - timedelta(days=3), NOW)["label"] == (
        "Actualizado hace 3 días"
    )


def test_worst_freshness_unknown_wins():
    fresh = classify_freshness(NOW, NOW)
    old = classify_freshness(NOW - timedelta(days=45), NOW)
    unknown = classify_freshness(None, NOW)
    stale = classify_freshness(NOW - timedelta(days=100), NOW)
    assert worst_freshness([fresh, old])["status"] == "old"
    assert worst_freshness([fresh, stale])["status"] == "stale"
    assert worst_freshness([fresh, unknown, old])["status"] == "unknown"
    assert worst_freshness([])["status"] == "unknown"
