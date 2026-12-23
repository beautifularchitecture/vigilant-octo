from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.db import get_connection, init_db, seed_etfs
from src.scheduler import run_daily_pipeline


def _seed(db_path: Path) -> None:
    conn = get_connection(db_path)
    try:
        init_db(conn)
        seed_etfs(conn, Path(__file__).resolve().parents[1] / "config" / "watchlist.yaml")
    finally:
        conn.close()


def test_scheduler_runs_steps_in_order_and_logs_job_runs(monkeypatch, tmp_path: Path) -> None:
    import src.fetch_prices as fp
    import src.scheduler as sch

    db_path = tmp_path / "test.db"
    _seed(db_path)

    def fake_fetch(ticker: str, period: str = "10y"):
        # 260 days for indicators/verdicts to work
        dates = pd.bdate_range("2025-01-02", periods=260).strftime("%Y-%m-%d")
        return pd.DataFrame([
            {"date": d, "open": 100+i*0.1, "high": 101+i*0.1, "low": 99+i*0.1, "close": 100+i*0.1, "adj_close": 100+i*0.1, "volume": 1000, "source": "yfinance"}
            for i, d in enumerate(dates)
        ]), "yfinance"

    monkeypatch.setattr(fp, "fetch_for_etf", fake_fetch)
    monkeypatch.setattr(sch, "run_fetch_news", lambda **kwargs: {"inserted": 0, "feeds": 0, "errors": [], "status": "ok"})
    monkeypatch.setattr(sch, "flush_held_notifications", lambda **kwargs: 0)
    monkeypatch.setattr(sch, "run_notify_checks", lambda **kwargs: [])

    results = run_daily_pipeline(market="US", db_path=db_path)
    assert [r["status"] for r in results] == ["ok", "ok", "ok", "ok", "ok"]
    assert [r["step"] for r in results] == ["fetch_prices", "compute_indicators", "fetch_news", "compute_verdicts", "notify"]

    conn = get_connection(db_path)
    try:
        jobs = conn.execute("SELECT job, market, status FROM job_run ORDER BY id").fetchall()
        # fetch_prices logs one row internally; scheduler logs compute + notify
        assert [(j["job"], j["market"], j["status"]) for j in jobs] == [
            ("fetch_prices", "US", "ok"),
            ("compute", "US", "ok"),
            ("compute", "US", "ok"),
            ("notify", "US", "ok"),
        ]
        # verdicts were saved
        count = conn.execute("SELECT COUNT(*) FROM verdict").fetchone()[0]
        assert count == 2  # VOO and VTI
    finally:
        conn.close()


def test_scheduler_handles_step_failure(monkeypatch, tmp_path: Path) -> None:
    import src.scheduler as sch

    db_path = tmp_path / "test.db"
    _seed(db_path)

    monkeypatch.setattr(sch, "run_fetch_prices", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(sch, "run_fetch_news", lambda **kwargs: {"inserted": 0, "feeds": 0, "errors": [], "status": "ok"})
    monkeypatch.setattr(sch, "flush_held_notifications", lambda **kwargs: 0)
    monkeypatch.setattr(sch, "run_notify_checks", lambda **kwargs: [])
    # indicators/verdict will also fail because no prices; but we only assert failure is captured
    results = sch.run_daily_pipeline(market="US", db_path=db_path)
    assert results[0]["status"] == "failed"
    assert "boom" in results[0]["error"]
    # later steps still ran (and may fail gracefully) - no crash
    assert len(results) == 5
