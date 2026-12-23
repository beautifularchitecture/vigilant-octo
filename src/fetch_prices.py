"""Fetch daily ETF prices (yfinance primary, Stooq fallback) into price_daily.

Phase 2: stores adjusted prices, logs each run in job_run. Safe to re-run (no duplicates).
"""

from __future__ import annotations

import argparse
import io
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import yfinance as yf

from src.db import get_connection, utc_now_iso


@dataclass
class FetchResult:
    etf_id: int
    ticker: str
    market: str
    source: str
    rows_fetched: int
    rows_inserted: int
    error: str | None = None


def _stooq_symbol(ticker: str) -> str:
    # Stooq uses lowercase symbols; US ETFs like VOO -> voo.us, ASX like IVV.AX -> ivv.ax
    t = ticker.strip().lower()
    if t.endswith(".ax"):
        return t
    # US tickers on stooq typically need .us suffix
    if "." not in t:
        return f"{t}.us"
    return t


def _normalize_date(value: Any) -> str:
    ts = pd.Timestamp(value)
    # yfinance may return tz-aware timestamps; store market date as YYYY-MM-DD.
    if ts.tzinfo is not None:
        ts = ts.tz_convert("UTC")
    return ts.date().isoformat()


MARKET_CLOSE = {"ASX": (ZoneInfo("Australia/Sydney"), time(16, 0)), "US": (ZoneInfo("America/New_York"), time(16, 0))}


def drop_unfinished_bar(df: pd.DataFrame, market: str, now: datetime | None = None) -> pd.DataFrame:
    """Remove today's row while the market's day is not finished, so a mid-day price is never stored."""
    zone, close = MARKET_CLOSE[market]
    local = (now or datetime.now(timezone.utc)).astimezone(zone)
    # 30 minutes of slack for the closing auction and delayed free data.
    finished = local >= datetime.combine(local.date(), close, zone) + timedelta(minutes=30)
    today = local.date().isoformat()
    return df[df["date"] < today] if not finished else df[df["date"] <= today]


def fetch_yfinance(ticker: str, period: str = "10y") -> pd.DataFrame:
    df = yf.download(
        ticker,
        period=period,
        interval="1d",
        auto_adjust=False,
        progress=False,
        threads=False,
    )
    if df is None or df.empty:
        return pd.DataFrame()
    # yfinance may return MultiIndex columns for single ticker in newer versions.
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] for c in df.columns]
    df = df.reset_index()
    # Normalize expected columns
    rename = {
        "Date": "date",
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close",
        "Adj Close": "adj_close",
        "Volume": "volume",
    }
    df = df.rename(columns=rename)
    needed = {"date", "open", "high", "low", "close", "adj_close", "volume"}
    if not needed.issubset(df.columns):
        return pd.DataFrame()
    df = df[list(needed)].copy()
    df["date"] = df["date"].map(_normalize_date)
    df["source"] = "yfinance"
    # Drop rows without adjusted close
    df = df.dropna(subset=["adj_close", "date"])
    return df


def fetch_stooq(ticker: str) -> pd.DataFrame:
    symbol = _stooq_symbol(ticker)
    url = f"https://stooq.com/q/d/l/?s={symbol}&i=d"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    text = resp.text.strip()
    if not text or text.lower().startswith("no data"):
        return pd.DataFrame()
    df = pd.read_csv(io.StringIO(text))
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.rename(columns={
        "Date": "date",
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close",
        "Volume": "volume",
    })
    needed = {"date", "open", "high", "low", "close", "volume"}
    if not needed.issubset(df.columns):
        return pd.DataFrame()
    # Stooq daily CSV has no separate adjusted-close column; use Close as adj_close (best-effort fallback).
    df["adj_close"] = df["close"]
    df = df[["date", "open", "high", "low", "close", "adj_close", "volume"]].copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date.astype(str)
    df["source"] = "stooq"
    df = df.dropna(subset=["adj_close", "date"])
    # Keep last ~10 years worth when possible (Stooq returns long history).
    if not df.empty:
        cutoff = (pd.Timestamp.now("UTC").normalize() - pd.DateOffset(years=10)).date().isoformat()
        df = df[df["date"] >= cutoff]
    return df


def _store_prices(conn, etf_id: int, df: pd.DataFrame) -> int:
    now = utc_now_iso()
    rows = []
    for _, r in df.iterrows():
        vol = r.get("volume")
        rows.append({
            "etf_id": etf_id,
            "date": str(r["date"]),
            "open": None if pd.isna(r.get("open")) else float(r["open"]),
            "high": None if pd.isna(r.get("high")) else float(r["high"]),
            "low": None if pd.isna(r.get("low")) else float(r["low"]),
            "close": None if pd.isna(r.get("close")) else float(r["close"]),
            "adj_close": float(r["adj_close"]),
            "volume": None if pd.isna(vol) else int(vol),
            "source": str(r["source"]),
            "created_at": now,
        })
    if not rows:
        return 0
    count = "SELECT COUNT(*) FROM price_daily WHERE etf_id = ?"
    before = conn.execute(count, (etf_id,)).fetchone()[0]
    # Adjusted closes are revised after dividends, so yfinance overwrites stored rows.
    # Stooq has no adjusted close and only fills gaps.
    conn.executemany(
        """
        INSERT INTO price_daily
            (etf_id, date, open, high, low, close, adj_close, volume, source, created_at)
        VALUES
            (:etf_id, :date, :open, :high, :low, :close, :adj_close, :volume, :source, :created_at)
        ON CONFLICT(etf_id, date) DO UPDATE SET
            open=excluded.open, high=excluded.high, low=excluded.low, close=excluded.close,
            adj_close=excluded.adj_close, volume=excluded.volume, source=excluded.source
        WHERE excluded.source = 'yfinance'
        """,
        rows,
    )
    conn.commit()
    return conn.execute(count, (etf_id,)).fetchone()[0] - before


def _log_job_run(conn, *, market: str | None, started_at: str, status: str, error: str | None) -> None:
    finished_at = utc_now_iso()
    conn.execute(
        """
        INSERT INTO job_run (job, market, started_at, finished_at, status, error, created_at)
        VALUES ('fetch_prices', :market, :started_at, :finished_at, :status, :error, :created_at)
        """,
        {
            "market": market,
            "started_at": started_at,
            "finished_at": finished_at,
            "status": status,
            "error": error,
            "created_at": finished_at,
        },
    )
    conn.commit()


def fetch_for_etf(ticker: str, period: str = "10y") -> tuple[pd.DataFrame, str]:
    """Try yfinance, then Stooq. Returns (df, source). Raises if both fail."""
    errors: list[str] = []
    try:
        df = fetch_yfinance(ticker, period=period)
        if not df.empty:
            return df, "yfinance"
        errors.append("yfinance returned no data")
    except Exception as e:  # noqa: BLE001 - fallback path must be resilient
        errors.append(f"yfinance error: {e}")

    try:
        df = fetch_stooq(ticker)
        if not df.empty:
            return df, "stooq"
        errors.append("stooq returned no data")
    except Exception as e:  # noqa: BLE001
        errors.append(f"stooq error: {e}")

    raise RuntimeError("; ".join(errors) or "no price data available")


def run_fetch_prices(market: str | None = None, period: str = "10y", db_path=None) -> list[FetchResult]:
    conn = get_connection() if db_path is None else get_connection(db_path)
    results: list[FetchResult] = []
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
        if not etfs:
            return results

        # Log one job_run per market (per docs: separate runs for ASX/US close).
        markets = sorted({row["market"] for row in etfs})
        market_started: dict[str, str] = {m: utc_now_iso() for m in markets}
        market_errors: dict[str, list[str]] = {m: [] for m in markets}

        for row in etfs:
            ticker = row["ticker"]
            etf_market = row["market"]
            try:
                df, source = fetch_for_etf(ticker, period=period)
                df = drop_unfinished_bar(df, etf_market)
                inserted = _store_prices(conn, int(row["id"]), df)
                results.append(FetchResult(
                    etf_id=int(row["id"]), ticker=ticker, market=etf_market,
                    source=source, rows_fetched=len(df), rows_inserted=inserted,
                ))
                print(f"{ticker}: source={source} fetched={len(df)} inserted={inserted}")
            except Exception as e:  # noqa: BLE001 - do not crash whole run
                msg = f"{ticker}: {e}"
                market_errors[etf_market].append(msg)
                results.append(FetchResult(
                    etf_id=int(row["id"]), ticker=ticker, market=etf_market,
                    source="none", rows_fetched=0, rows_inserted=0, error=str(e),
                ))
                print(f"{ticker}: ERROR {e}")

        for m in markets:
            errs = market_errors[m]
            m_results = [r for r in results if r.market == m]
            ok_count = sum(1 for r in m_results if r.error is None)
            if not m_results or ok_count == 0:
                status = "failed"
            elif errs:
                status = "partial"
            else:
                status = "ok"
            _log_job_run(conn, market=m, started_at=market_started[m], status=status,
                         error=" | ".join(errs) if errs else None)
        return results
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch ETF daily prices into SQLite.")
    parser.add_argument("--market", choices=["ASX", "US"], help="Fetch only this market (default: all active)")
    parser.add_argument("--period", default="10y", help="History period for yfinance (default: 10y)")
    args = parser.parse_args()
    results = run_fetch_prices(market=args.market, period=args.period)
    if not results:
        print("No active ETFs found. Run: uv run python -m src.db")
        return
    total_inserted = sum(r.rows_inserted for r in results)
    errors = [r for r in results if r.error]
    print(f"Done. ETFs={len(results)} inserted={total_inserted} errors={len(errors)}")


if __name__ == "__main__":
    main()
