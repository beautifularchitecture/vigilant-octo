from __future__ import annotations

import sqlite3
from pathlib import Path

from src.db import get_connection, init_db, seed_etfs, setup


EXPECTED_TABLES = {
    "etf",
    "price_daily",
    "indicator_daily",
    "news_item",
    "verdict",
    "notification_log",
    "settings",
    "job_run",
    "purchase",
    "llm_note",
}


def _table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    return {r[0] for r in rows}


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return [r[1] for r in rows]


def _index_names(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA index_list({table})").fetchall()
    return {r[1] for r in rows}


def test_init_db_creates_all_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    conn = get_connection(db_path)
    try:
        init_db(conn)
        assert _table_names(conn) == EXPECTED_TABLES
    finally:
        conn.close()


def test_setup_runs_twice_without_errors_and_no_duplicate_etfs(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    watchlist = Path(__file__).resolve().parents[1] / "config" / "watchlist.yaml"

    first = setup(db_path=db_path, watchlist_path=watchlist)
    second = setup(db_path=db_path, watchlist_path=watchlist)

    assert first["etfs_inserted"] == 5
    assert second["etfs_inserted"] == 0
    assert first["etf_count"] == 5
    assert second["etf_count"] == 5
    assert set(first["tables"]) == EXPECTED_TABLES

    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT ticker, market, currency, etf_type FROM etf ORDER BY ticker").fetchall()
        assert [(r["ticker"], r["market"], r["currency"], r["etf_type"]) for r in rows] == [
            ("IVV.AX", "ASX", "AUD", "broad"),
            ("VAS.AX", "ASX", "AUD", "broad"),
            ("VGS.AX", "ASX", "AUD", "broad"),
            ("VOO", "US", "USD", "broad"),
            ("VTI", "US", "USD", "broad"),
        ]
    finally:
        conn.close()


def test_tables_have_expected_columns(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    conn = get_connection(db_path)
    try:
        init_db(conn)
        assert _columns(conn, "etf") == [
            "id", "ticker", "name", "market", "currency", "etf_type", "active", "notify", "created_at"
        ]
        assert _columns(conn, "price_daily") == [
            "id", "etf_id", "date", "open", "high", "low", "close", "adj_close", "volume", "source", "created_at"
        ]
        assert _columns(conn, "indicator_daily") == [
            "id", "etf_id", "date", "sma_200", "pct_from_sma_200", "high_12m", "low_12m", "drawdown_12m", "rsi_14", "created_at"
        ]
        assert _columns(conn, "news_item") == [
            "id", "published_at", "source", "title", "url", "topic", "sentiment", "event_flag", "market", "created_at"
        ]
        assert _columns(conn, "verdict") == [
            "id", "etf_id", "date", "score", "verdict", "confidence", "target_price", "reason",
            "signal_a", "signal_b", "signal_c", "signal_d", "stale_data", "created_at"
        ]
        assert _columns(conn, "notification_log") == [
            "id", "sent_at", "etf_id", "trigger", "message", "status", "created_at"
        ]
        assert _columns(conn, "settings") == ["key", "value", "created_at"]
        assert _columns(conn, "job_run") == [
            "id", "job", "market", "started_at", "finished_at", "status", "error", "created_at"
        ]
    finally:
        conn.close()


def test_required_indexes_exist(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    conn = get_connection(db_path)
    try:
        init_db(conn)
        assert "idx_price_daily_etf_date" in _index_names(conn, "price_daily")
        assert "idx_indicator_daily_etf_date" in _index_names(conn, "indicator_daily")
        assert "idx_verdict_etf_date" in _index_names(conn, "verdict")
        assert "idx_news_item_published_at" in _index_names(conn, "news_item")
    finally:
        conn.close()
