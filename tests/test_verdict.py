from __future__ import annotations

from pathlib import Path

import pytest

from src.db import get_connection, init_db, seed_etfs
from src.verdict import (
    THRESHOLDS_PATH,
    compute_target_price,
    compute_verdict_for_row,
    load_thresholds,
    run_verdicts,
    signal_a,
    signal_b,
    signal_c,
    verdict_from_score,
)

T = load_thresholds(THRESHOLDS_PATH)


# --- Signal A boundaries (distance from 200DMA, percent) ---

@pytest.mark.parametrize("pct,expected", [
    (15.1, -20),  # more than 15% above
    (15.0, -10),  # exactly 15% is NOT "more than 15%" => 5-15 band
    (5.1, -10),   # 5-15 above
    (5.0, 0),     # within 5% either side (boundary)
    (0.0, 0),
    (-5.0, 0),    # within 5% either side
    (-5.1, 10),   # 5-15 below
    (-15.0, 10),  # exactly 15% below => 5-15 band (not "more than 15%")
    (-15.1, 15),  # more than 15% below
])
def test_signal_a_boundaries(pct: float, expected: int) -> None:
    assert signal_a(pct, T).points == expected


# --- Signal B boundaries (drawdown magnitude; input is negative percent) ---

@pytest.mark.parametrize("drawdown,etf_type,expected", [
    (-2.9, "broad", -10),  # less than 3%
    (-3.0, "broad", 0),    # 3-8%
    (-7.9, "broad", 0),
    (-8.0, "broad", 10),   # 8-15%
    (-14.9, "broad", 10),
    (-15.0, "broad", 20),  # 15-25%
    (-24.9, "broad", 20),
    (-25.0, "broad", 25),  # >25% boundary goes to very deep
    (-30.0, "broad", 25),
    (-30.0, "narrow", 10), # narrow ETF capped
    (-25.1, "narrow", 10),
])
def test_signal_b_boundaries(drawdown: float, etf_type: str, expected: int) -> None:
    assert signal_b(drawdown, etf_type, T).points == expected


# --- Signal C boundaries (RSI 14) ---

@pytest.mark.parametrize("rsi,expected", [
    (75.1, -15),  # above 75
    (75.0, -8),   # 65-75
    (65.0, -8),   # 65-75
    (64.9, 0),    # 35-65
    (35.0, 0),    # 35-65
    (34.9, 8),    # 25-35
    (25.0, 8),    # 25-35
    (24.9, 12),   # below 25
])
def test_signal_c_boundaries(rsi: float, expected: int) -> None:
    assert signal_c(rsi, T).points == expected


# --- Verdict score boundaries ---

@pytest.mark.parametrize("score,expected", [
    (65, "invest_now"),
    (64, "invest_half"),
    (40, "invest_half"),
    (39, "wait"),
    (100, "invest_now"),
    (0, "wait"),
])
def test_verdict_from_score_boundaries(score: int, expected: str) -> None:
    assert verdict_from_score(score, T) == expected


# --- Target price ---

def test_target_price_picks_highest_candidate_below_price() -> None:
    # price 100, sma200 95, high12m 110 (so 5% below=104.5, 10% below=99), low12m 90
    target = compute_target_price(price=100.0, sma_200=95.0, high_12m=110.0, low_12m=90.0, t=T)
    # candidates below 100: 95, 99, 90 => highest is 99
    assert target == pytest.approx(99.0)


def test_target_price_when_price_below_all_candidates() -> None:
    # price 80, sma200 95, high12m 100 (5%=95,10%=90), low12m 85
    target = compute_target_price(price=80.0, sma_200=95.0, high_12m=100.0, low_12m=85.0, t=T)
    assert target == pytest.approx(80.0)


# --- Full verdict computation / edge cases ---

def _base_kwargs(**overrides):
    base = dict(
        etf_id=1, ticker="VOO", etf_type="broad", date="2026-01-02",
        price=100.0, sma_200=95.0, pct_from_sma_200=5.263, high_12m=110.0, low_12m=90.0,
        drawdown_12m=-9.09, rsi_14=50.0, history_days=300, stale_data=False, t=T,
    )
    base.update(overrides)
    return base


def test_not_enough_data_when_history_too_short() -> None:
    v = compute_verdict_for_row(**_base_kwargs(history_days=249))
    assert v.verdict == "not_enough_data"
    assert v.target_price is None


def test_not_enough_data_when_indicators_missing() -> None:
    v = compute_verdict_for_row(**_base_kwargs(sma_200=None, pct_from_sma_200=None))
    assert v.verdict == "not_enough_data"


def test_price_below_all_candidates_forces_invest_now() -> None:
    # price below sma200, below 5%/10% pullbacks, below 12m low
    v = compute_verdict_for_row(**_base_kwargs(
        price=80.0, sma_200=95.0, pct_from_sma_200=-15.79, high_12m=100.0, low_12m=85.0,
        drawdown_12m=-20.0, rsi_14=30.0,
    ))
    assert v.verdict == "invest_now"
    assert v.target_price == pytest.approx(80.0)


def test_stale_data_reduces_confidence_and_marks_reason() -> None:
    fresh = compute_verdict_for_row(**_base_kwargs(stale_data=False))
    stale = compute_verdict_for_row(**_base_kwargs(stale_data=True))
    assert stale.stale_data is True
    assert stale.confidence == max(40, fresh.confidence - 10)
    assert "stale" in stale.reason.lower()


# --- DB integration: verdicts saved ---

def _seed_db_with_prices(tmp_path: Path) -> Path:
    db_path = tmp_path / "test.db"
    conn = get_connection(db_path)
    try:
        init_db(conn)
        seed_etfs(conn, Path(__file__).resolve().parents[1] / "config" / "watchlist.yaml")
        # insert 260 days of simple prices for VOO
        etf_id = conn.execute("SELECT id FROM etf WHERE ticker='VOO'").fetchone()["id"]
        import pandas as pd
        dates = pd.bdate_range("2025-01-02", periods=260).strftime("%Y-%m-%d")
        rows = []
        for i, d in enumerate(dates):
            price = 500.0 + i * 0.2  # gentle uptrend
            rows.append((etf_id, d, price, price, price, price, price, 1000, "yfinance", "2026-01-01T00:00:00+00:00"))
        conn.executemany(
            """INSERT INTO price_daily (etf_id,date,open,high,low,close,adj_close,volume,source,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            rows,
        )
        conn.commit()
    finally:
        conn.close()
    # compute indicators into same db
    from src.indicators import run_indicators
    run_indicators(market="US", db_path=db_path)
    return db_path


def test_run_verdicts_saves_rows(tmp_path: Path) -> None:
    db_path = _seed_db_with_prices(tmp_path)
    results = run_verdicts(market="US", db_path=db_path, thresholds_path=THRESHOLDS_PATH)
    # VOO has prices+indicators; VTI has no prices so is skipped.
    assert [r.ticker for r in results] == ["VOO"]

    conn = get_connection(db_path)
    try:
        voov = conn.execute(
            """SELECT v.* FROM verdict v JOIN etf e ON e.id=v.etf_id WHERE e.ticker='VOO'"""
        ).fetchone()
        assert voov is not None
        assert voov["verdict"] in ("invest_now", "invest_half", "wait", "not_enough_data")
        assert 0 <= voov["score"] <= 100
        assert 40 <= voov["confidence"] <= 90
        assert voov["reason"]
        # rerun should not duplicate
        run_verdicts(market="US", db_path=db_path, thresholds_path=THRESHOLDS_PATH)
        count = conn.execute(
            """SELECT COUNT(*) FROM verdict v JOIN etf e ON e.id=v.etf_id WHERE e.ticker='VOO'"""
        ).fetchone()[0]
        assert count == 1
    finally:
        conn.close()


def test_fallback_note_added_after_30_days_wait_or_invest_half(tmp_path: Path) -> None:
    db_path = _seed_db_with_prices(tmp_path)
    conn = get_connection(db_path)
    try:
        etf_id = conn.execute("SELECT id FROM etf WHERE ticker='VOO'").fetchone()["id"]
        # insert 30 prior wait verdicts
        rows = [
            (etf_id, f"2025-11-{i:02d}", 35, "wait", 50, 90.0, "prev", 0, 0, 0, 0, 0, "2025-11-01T00:00:00+00:00")
            for i in range(1, 31)
        ]
        conn.executemany(
            """INSERT INTO verdict (etf_id,date,score,verdict,confidence,target_price,reason,
               signal_a,signal_b,signal_c,signal_d,stale_data,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            rows,
        )
        conn.commit()
    finally:
        conn.close()

    results = run_verdicts(market="US", db_path=db_path, thresholds_path=THRESHOLDS_PATH)
    voov = [r for r in results if r.ticker == "VOO"][0]
    assert "Fallback reminder" in voov.reason
