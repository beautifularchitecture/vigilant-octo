from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.db import get_connection, init_db, seed_etfs
from src.fetch_prices import _stooq_symbol, _store_prices, fetch_for_etf, run_fetch_prices


def _seed(db_path: Path) -> None:
    conn = get_connection(db_path)
    try:
        init_db(conn)
        seed_etfs(conn, Path(__file__).resolve().parents[1] / "config" / "watchlist.yaml")
    finally:
        conn.close()


def test_stooq_symbol_mapping() -> None:
    assert _stooq_symbol("VOO") == "voo.us"
    assert _stooq_symbol("IVV.AX") == "ivv.ax"
    assert _stooq_symbol("vti") == "vti.us"


def test_store_prices_inserts_and_ignores_duplicates(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    _seed(db_path)
    conn = get_connection(db_path)
    try:
        etf_id = conn.execute("SELECT id FROM etf WHERE ticker='VOO'").fetchone()["id"]
        df = pd.DataFrame([
            {"date": "2024-01-02", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "adj_close": 1.4, "volume": 100, "source": "yfinance"},
            {"date": "2024-01-03", "open": 2, "high": 3, "low": 1.5, "close": 2.5, "adj_close": 2.4, "volume": 200, "source": "yfinance"},
        ])
        inserted1 = _store_prices(conn, etf_id, df)
        inserted2 = _store_prices(conn, etf_id, df)
        count = conn.execute("SELECT COUNT(*) FROM price_daily WHERE etf_id=?", (etf_id,)).fetchone()[0]
        assert inserted1 == 2
        assert inserted2 == 0
        assert count == 2
    finally:
        conn.close()


def test_fetch_for_etf_falls_back_to_stooq(monkeypatch) -> None:
    import src.fetch_prices as fp

    def fake_yf(*args, **kwargs):
        return pd.DataFrame()

    def fake_stooq(ticker: str):
        return pd.DataFrame([
            {"date": "2024-01-02", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "adj_close": 1.5, "volume": 100, "source": "stooq"},
        ])

    monkeypatch.setattr(fp, "fetch_yfinance", fake_yf)
    monkeypatch.setattr(fp, "fetch_stooq", fake_stooq)
    df, source = fetch_for_etf("VOO")
    assert source == "stooq"
    assert len(df) == 1


def test_run_fetch_prices_logs_job_run_and_stores_rows(monkeypatch, tmp_path: Path) -> None:
    import src.fetch_prices as fp

    db_path = tmp_path / "test.db"
    _seed(db_path)

    def fake_fetch(ticker: str, period: str = "10y"):
        return pd.DataFrame([
            {"date": "2024-01-02", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "adj_close": 1.4, "volume": 100, "source": "yfinance"},
            {"date": "2024-01-03", "open": 2, "high": 3, "low": 1.5, "close": 2.5, "adj_close": 2.4, "volume": 200, "source": "yfinance"},
        ]), "yfinance"

    monkeypatch.setattr(fp, "fetch_for_etf", fake_fetch)
    results = fp.run_fetch_prices(market="US", period="10y", db_path=db_path)

    assert len(results) == 2  # VOO and VTI
    assert all(r.error is None for r in results)
    assert sum(r.rows_inserted for r in results) == 4

    conn = get_connection(db_path)
    try:
        runs = conn.execute("SELECT job, market, status, error FROM job_run").fetchall()
        assert len(runs) == 1
        assert runs[0]["job"] == "fetch_prices"
        assert runs[0]["market"] == "US"
        assert runs[0]["status"] == "ok"
        assert runs[0]["error"] is None
        total_prices = conn.execute("SELECT COUNT(*) FROM price_daily").fetchone()[0]
        assert total_prices == 4
    finally:
        conn.close()
