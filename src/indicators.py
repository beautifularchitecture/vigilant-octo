"""Compute daily indicators from price_daily and store in indicator_daily.

Phase 3: 200-day SMA, distance from SMA, 12-month high/low, drawdown, RSI(14).
Uses adjusted closing prices. Idempotent (UNIQUE etf_id,date).
"""

from __future__ import annotations

import argparse
from typing import Any

import numpy as np
import pandas as pd

from src.db import get_connection, utc_now_iso

TRADING_DAYS_12M = 252
SMA_WINDOW = 200
RSI_PERIOD = 14


def compute_rsi_wilder(closes: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    """Classic Wilder RSI (14). Returns NaN until enough data."""
    delta = closes.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)

    # Wilder smoothing: first avg = simple mean of first `period` values, then exponential Wilder.
    avg_gain = pd.Series(np.nan, index=closes.index, dtype=float)
    avg_loss = pd.Series(np.nan, index=closes.index, dtype=float)

    if len(closes) <= period:
        return pd.Series(np.nan, index=closes.index, dtype=float)

    first_gain = gain.iloc[1 : period + 1].mean()
    first_loss = loss.iloc[1 : period + 1].mean()
    avg_gain.iloc[period] = first_gain
    avg_loss.iloc[period] = first_loss

    for i in range(period + 1, len(closes)):
        avg_gain.iloc[i] = (avg_gain.iloc[i - 1] * (period - 1) + gain.iloc[i]) / period
        avg_loss.iloc[i] = (avg_loss.iloc[i - 1] * (period - 1) + loss.iloc[i]) / period

    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    # Handle edge cases
    rsi = rsi.where(avg_loss != 0, 100.0)
    rsi = rsi.where(~((avg_gain == 0) & (avg_loss == 0)), 50.0)
    return rsi


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Compute indicator columns for a single ETF price history.

    Expects columns: date, adj_close (sorted by date ascending).
    """
    out = df[["date", "adj_close"]].copy()
    close = out["adj_close"].astype(float)

    out["sma_200"] = close.rolling(window=SMA_WINDOW, min_periods=SMA_WINDOW).mean()
    out["pct_from_sma_200"] = ((close - out["sma_200"]) / out["sma_200"]) * 100

    out["high_12m"] = close.rolling(window=TRADING_DAYS_12M, min_periods=1).max()
    out["low_12m"] = close.rolling(window=TRADING_DAYS_12M, min_periods=1).min()
    out["drawdown_12m"] = ((close / out["high_12m"]) - 1) * 100

    out["rsi_14"] = compute_rsi_wilder(close, period=RSI_PERIOD)
    return out


def _store_indicators(conn, etf_id: int, df: pd.DataFrame) -> int:
    now = utc_now_iso()
    rows = []
    for _, r in df.iterrows():
        rows.append({
            "etf_id": etf_id,
            "date": str(r["date"]),
            "sma_200": None if pd.isna(r.get("sma_200")) else float(r["sma_200"]),
            "pct_from_sma_200": None if pd.isna(r.get("pct_from_sma_200")) else float(r["pct_from_sma_200"]),
            "high_12m": None if pd.isna(r.get("high_12m")) else float(r["high_12m"]),
            "low_12m": None if pd.isna(r.get("low_12m")) else float(r["low_12m"]),
            "drawdown_12m": None if pd.isna(r.get("drawdown_12m")) else float(r["drawdown_12m"]),
            "rsi_14": None if pd.isna(r.get("rsi_14")) else float(r["rsi_14"]),
            "created_at": now,
        })
    if not rows:
        return 0
    count = "SELECT COUNT(*) FROM indicator_daily WHERE etf_id = ?"
    before = conn.execute(count, (etf_id,)).fetchone()[0]
    conn.executemany(
        """
        INSERT INTO indicator_daily
            (etf_id, date, sma_200, pct_from_sma_200, high_12m, low_12m, drawdown_12m, rsi_14, created_at)
        VALUES
            (:etf_id, :date, :sma_200, :pct_from_sma_200, :high_12m, :low_12m, :drawdown_12m, :rsi_14, :created_at)
        ON CONFLICT(etf_id, date) DO UPDATE SET
            sma_200=excluded.sma_200, pct_from_sma_200=excluded.pct_from_sma_200,
            high_12m=excluded.high_12m, low_12m=excluded.low_12m,
            drawdown_12m=excluded.drawdown_12m, rsi_14=excluded.rsi_14
        """,
        rows,
    )
    conn.commit()
    return conn.execute(count, (etf_id,)).fetchone()[0] - before


def run_indicators(market: str | None = None, db_path=None) -> list[dict[str, Any]]:
    conn = get_connection() if db_path is None else get_connection(db_path)
    results: list[dict[str, Any]] = []
    try:
        params: tuple[Any, ...] = ()
        where = "WHERE active = 1"
        if market:
            where += " AND market = ?"
            params = (market,)
        etfs = conn.execute(
            f"SELECT id, ticker, market FROM etf {where} ORDER BY market, ticker",
            params,
        ).fetchall()

        for row in etfs:
            etf_id = int(row["id"])
            prices = pd.read_sql_query(
                "SELECT date, adj_close FROM price_daily WHERE etf_id = ? ORDER BY date ASC",
                conn,
                params=(etf_id,),
            )
            if prices.empty:
                print(f"{row['ticker']}: no prices, skipped")
                results.append({"ticker": row["ticker"], "rows": 0, "inserted": 0})
                continue
            indicators = compute_indicators(prices)
            inserted = _store_indicators(conn, etf_id, indicators)
            results.append({"ticker": row["ticker"], "rows": len(indicators), "inserted": inserted})
            print(f"{row['ticker']}: rows={len(indicators)} inserted={inserted}")
        return results
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute indicators for active ETFs.")
    parser.add_argument("--market", choices=["ASX", "US"], help="Compute only this market (default: all active)")
    args = parser.parse_args()
    results = run_indicators(market=args.market)
    if not results:
        print("No active ETFs found. Run setup and price fetch first.")
        return
    print(f"Done. ETFs={len(results)} inserted={sum(r['inserted'] for r in results)}")


if __name__ == "__main__":
    main()
