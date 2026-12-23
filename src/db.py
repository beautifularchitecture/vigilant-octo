"""SQLite database setup and watchlist seeding.

Phase 1: creates the SQLite file/tables and seeds the etf table from config/watchlist.yaml.
Safe to run multiple times (idempotent).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
DEFAULT_DB_PATH = DATA_DIR / "vigilant_octo.db"
WATCHLIST_PATH = CONFIG_DIR / "watchlist.yaml"


def utc_now_iso() -> str:
    """UTC timestamp as ISO text for created_at/ingest times."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _load_watchlist(path: Path = WATCHLIST_PATH) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict) or not isinstance(data.get("etfs"), list):
        raise ValueError(f"Expected a mapping with an 'etfs' list in {path}")
    return data["etfs"]


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS etf (
    id INTEGER PRIMARY KEY,
    ticker TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    market TEXT NOT NULL CHECK (market IN ('ASX', 'US')),
    currency TEXT NOT NULL CHECK (currency IN ('AUD', 'USD')),
    etf_type TEXT NOT NULL CHECK (etf_type IN ('broad', 'narrow')),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    notify INTEGER NOT NULL DEFAULT 1 CHECK (notify IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS price_daily (
    id INTEGER PRIMARY KEY,
    etf_id INTEGER NOT NULL REFERENCES etf(id),
    date TEXT NOT NULL,
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    adj_close REAL NOT NULL,
    volume INTEGER,
    source TEXT NOT NULL CHECK (source IN ('yfinance', 'stooq')),
    created_at TEXT NOT NULL,
    UNIQUE (etf_id, date)
);

CREATE TABLE IF NOT EXISTS indicator_daily (
    id INTEGER PRIMARY KEY,
    etf_id INTEGER NOT NULL REFERENCES etf(id),
    date TEXT NOT NULL,
    sma_200 REAL,
    pct_from_sma_200 REAL,
    high_12m REAL,
    low_12m REAL,
    drawdown_12m REAL,
    rsi_14 REAL,
    created_at TEXT NOT NULL,
    UNIQUE (etf_id, date)
);

CREATE TABLE IF NOT EXISTS news_item (
    id INTEGER PRIMARY KEY,
    published_at TEXT NOT NULL,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    topic TEXT NOT NULL CHECK (topic IN ('war', 'rates', 'tariffs', 'oil', 'crash', 'other')),
    sentiment REAL,
    event_flag TEXT CHECK (event_flag IN ('rate_decision', 'war', 'crash', 'political_shock') OR event_flag IS NULL),
    market TEXT NOT NULL CHECK (market IN ('ASX', 'US', 'both')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS verdict (
    id INTEGER PRIMARY KEY,
    etf_id INTEGER NOT NULL REFERENCES etf(id),
    date TEXT NOT NULL,
    score INTEGER NOT NULL CHECK (score >= 0 AND score <= 100),
    verdict TEXT NOT NULL CHECK (verdict IN ('invest_now', 'invest_half', 'wait', 'not_enough_data')),
    confidence INTEGER NOT NULL CHECK (confidence >= 40 AND confidence <= 90),
    target_price REAL,
    reason TEXT NOT NULL,
    signal_a INTEGER,
    signal_b INTEGER,
    signal_c INTEGER,
    signal_d INTEGER,
    stale_data INTEGER NOT NULL DEFAULT 0 CHECK (stale_data IN (0, 1)),
    created_at TEXT NOT NULL,
    UNIQUE (etf_id, date)
);

CREATE TABLE IF NOT EXISTS notification_log (
    id INTEGER PRIMARY KEY,
    sent_at TEXT NOT NULL,
    etf_id INTEGER REFERENCES etf(id),
    trigger TEXT NOT NULL CHECK (trigger IN ('verdict_change', 'target_hit', 'event', 'fallback', 'data_problem')),
    message TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('sent', 'failed', 'held_for_quiet_hours')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_run (
    id INTEGER PRIMARY KEY,
    job TEXT NOT NULL CHECK (job IN ('fetch_prices', 'compute', 'fetch_news', 'notify')),
    market TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('ok', 'partial', 'failed')),
    error TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS purchase (
    id INTEGER PRIMARY KEY,
    etf_id INTEGER NOT NULL REFERENCES etf(id),
    date TEXT NOT NULL,
    units REAL NOT NULL CHECK (units > 0),
    price REAL NOT NULL CHECK (price > 0),
    brokerage REAL NOT NULL DEFAULT 0 CHECK (brokerage >= 0),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS llm_note (
    id INTEGER PRIMARY KEY,
    etf_id INTEGER NOT NULL REFERENCES etf(id),
    date TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    model TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (etf_id, date, kind)
);

CREATE INDEX IF NOT EXISTS idx_price_daily_etf_date ON price_daily (etf_id, date);
CREATE INDEX IF NOT EXISTS idx_indicator_daily_etf_date ON indicator_daily (etf_id, date);
CREATE INDEX IF NOT EXISTS idx_verdict_etf_date ON verdict (etf_id, date);
CREATE INDEX IF NOT EXISTS idx_news_item_published_at ON news_item (published_at);
"""


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    conn.commit()


def seed_etfs(conn: sqlite3.Connection, watchlist_path: Path = WATCHLIST_PATH) -> int:
    """Insert ETFs from watchlist. Existing tickers are left unchanged. Returns rows inserted."""
    etfs = _load_watchlist(watchlist_path)
    now = utc_now_iso()
    inserted = 0
    for etf in etfs:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO etf (ticker, name, market, currency, etf_type, active, notify, created_at)
            VALUES (:ticker, :name, :market, :currency, :etf_type, :active, :notify, :created_at)
            """,
            {
                "ticker": etf["ticker"],
                "name": etf["name"],
                "market": etf["market"],
                "currency": etf["currency"],
                "etf_type": etf["etf_type"],
                "active": 1 if etf.get("active", True) else 0,
                "notify": 1 if etf.get("notify", True) else 0,
                "created_at": now,
            },
        )
        inserted += cur.rowcount
    conn.commit()
    return inserted


def setup(db_path: Path = DEFAULT_DB_PATH, watchlist_path: Path = WATCHLIST_PATH) -> dict[str, Any]:
    conn = get_connection(db_path)
    try:
        init_db(conn)
        inserted = seed_etfs(conn, watchlist_path)
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        etf_count = conn.execute("SELECT COUNT(*) FROM etf").fetchone()[0]
        return {"db_path": str(db_path), "tables": tables, "etfs_inserted": inserted, "etf_count": etf_count}
    finally:
        conn.close()


def ensure_db(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = get_connection(db_path)
    init_db(conn)
    return conn


def get_setting(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return str(row["value"]) if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO settings (key, value, created_at) VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """,
        (key, value, now),
    )
    conn.commit()


def upsert_etf(conn: sqlite3.Connection, *, ticker: str, name: str, market: str, currency: str, etf_type: str) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO etf (ticker, name, market, currency, etf_type, active, notify, created_at)
        VALUES (?, ?, ?, ?, ?, 1, 1, ?)
        ON CONFLICT(ticker) DO UPDATE SET
            name=excluded.name, market=excluded.market, currency=excluded.currency,
            etf_type=excluded.etf_type, active=1
        """,
        (ticker.strip().upper(), name.strip(), market, currency, etf_type, now),
    )
    conn.commit()


def deactivate_etf(conn: sqlite3.Connection, ticker: str, *, delete_history: bool = False) -> None:
    row = conn.execute("SELECT id FROM etf WHERE ticker = ?", (ticker.strip().upper(),)).fetchone()
    if not row:
        return
    etf_id = int(row["id"])
    # Purchase records are needed for tax, so an ETF with purchases is only deactivated.
    bought = conn.execute("SELECT 1 FROM purchase WHERE etf_id = ? LIMIT 1", (etf_id,)).fetchone()
    if delete_history and not bought:
        for table in ("llm_note", "notification_log", "verdict", "indicator_daily", "price_daily"):
            conn.execute(f"DELETE FROM {table} WHERE etf_id = ?", (etf_id,))
        conn.execute("DELETE FROM etf WHERE id = ?", (etf_id,))
    else:
        conn.execute("UPDATE etf SET active=0 WHERE id=?", (etf_id,))
    conn.commit()


def main() -> None:
    result = setup()
    print(f"Database ready: {result['db_path']}")
    print(f"Tables ({len(result['tables'])}): {', '.join(result['tables'])}")
    print(f"ETFs inserted this run: {result['etfs_inserted']}")
    print(f"ETFs total: {result['etf_count']}")


if __name__ == "__main__":
    main()
