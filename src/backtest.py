"""Phase 5 backtest: replay verdict rules over history vs plain monthly buying.

Produces a short markdown report in docs/backtest-report.md.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import yfinance as yf

from src.db import get_connection
from src.indicators import compute_indicators
from src.verdict import compute_verdict_for_row, load_thresholds

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "docs" / "backtest-report.md"


@dataclass
class BacktestResult:
    ticker: str
    period: str
    months: int
    baseline_invested: float
    baseline_shares: float
    baseline_value: float
    strategy_invested: float
    strategy_shares: float
    strategy_cash: float
    strategy_value: float
    baseline_avg_cost: float
    strategy_avg_cost: float
    buys_full: int
    buys_half: int
    buys_skipped_then_fallback: int
    buys_skipped: int


def _monthly_buy_dates(dates: pd.Series) -> set[str]:
    d = pd.to_datetime(dates)
    firsts = d.groupby([d.dt.year, d.dt.month]).min()
    return set(firsts.dt.strftime("%Y-%m-%d"))


def run_backtest_for_prices(
    ticker: str,
    etf_type: str,
    prices: pd.DataFrame,
    t: dict[str, Any],
    monthly_amount: float = 1000.0,
) -> BacktestResult:
    prices = prices.sort_values("date").reset_index(drop=True)
    ind = compute_indicators(prices[["date", "adj_close"]])
    merged = prices.merge(ind.drop(columns=["adj_close"]), on="date", how="left")
    buy_dates = _monthly_buy_dates(merged["date"])

    baseline_shares = 0.0
    baseline_invested = 0.0
    strat_shares = 0.0
    strat_invested = 0.0
    strat_cash = 0.0
    buys_full = buys_half = buys_skipped = buys_skipped_then_fallback = 0
    last_buy_action_index = -999

    for i, row in merged.iterrows():
        date = str(row["date"])
        if date not in buy_dates:
            continue
        price = float(row["adj_close"])
        # count history up to this row
        history_days = i + 1
        v = compute_verdict_for_row(
            etf_id=0,
            ticker=ticker,
            etf_type=etf_type,
            date=date,
            price=price,
            sma_200=None if pd.isna(row.get("sma_200")) else float(row["sma_200"]),
            pct_from_sma_200=None if pd.isna(row.get("pct_from_sma_200")) else float(row["pct_from_sma_200"]),
            high_12m=None if pd.isna(row.get("high_12m")) else float(row["high_12m"]),
            low_12m=None if pd.isna(row.get("low_12m")) else float(row["low_12m"]),
            drawdown_12m=None if pd.isna(row.get("drawdown_12m")) else float(row["drawdown_12m"]),
            rsi_14=None if pd.isna(row.get("rsi_14")) else float(row["rsi_14"]),
            history_days=history_days,
            stale_data=False,
            t=t,
        )

        # baseline: always buy monthly_amount
        baseline_shares += monthly_amount / price
        baseline_invested += monthly_amount

        # strategy: this month's money joins any cash saved earlier
        strat_cash += monthly_amount
        amount = 0.0
        if v.verdict == "invest_now" or v.not_enough_data:
            amount = monthly_amount
            buys_full += 1
            last_buy_action_index = i
        elif v.verdict == "invest_half":
            # fallback: if waited/invest_half for ~30 trading days worth of buys? use month count proxy
            # simpler: if no full buy in last 30 calendar-ish trading rows (~30 trading days), force full buy
            if i - last_buy_action_index > 30:
                amount = monthly_amount
                buys_skipped_then_fallback += 1
                last_buy_action_index = i
            else:
                amount = monthly_amount * 0.5
                buys_half += 1
                last_buy_action_index = i
        else:  # wait
            if i - last_buy_action_index > 30:
                amount = monthly_amount
                buys_skipped_then_fallback += 1
                last_buy_action_index = i
            else:
                amount = 0.0
                buys_skipped += 1
                # do not update last_buy_action_index

        # A full buy also spends the saved cash (no interest assumed while it waits).
        if amount == monthly_amount:
            amount = strat_cash
        strat_shares += amount / price
        strat_invested += amount
        strat_cash -= amount

    last_price = float(merged["adj_close"].iloc[-1])
    baseline_value = baseline_shares * last_price
    strategy_value = strat_shares * last_price + strat_cash
    months = len(buy_dates)
    return BacktestResult(
        ticker=ticker,
        period=f"{merged['date'].iloc[0]} to {merged['date'].iloc[-1]}",
        months=months,
        baseline_invested=baseline_invested,
        baseline_shares=baseline_shares,
        baseline_value=baseline_value,
        strategy_invested=strat_invested,
        strategy_shares=strat_shares,
        strategy_cash=strat_cash,
        strategy_value=strategy_value,
        baseline_avg_cost=(baseline_invested / baseline_shares) if baseline_shares else 0.0,
        strategy_avg_cost=(strat_invested / strat_shares) if strat_shares else 0.0,
        buys_full=buys_full,
        buys_half=buys_half,
        buys_skipped_then_fallback=buys_skipped_then_fallback,
        buys_skipped=buys_skipped,
    )


def _load_db_prices(ticker: str) -> tuple[pd.DataFrame, str]:
    conn = get_connection()
    try:
        row = conn.execute("SELECT id, etf_type FROM etf WHERE ticker = ?", (ticker,)).fetchone()
        if row is None:
            raise ValueError(f"Ticker not in DB: {ticker}")
        prices = pd.read_sql_query(
            "SELECT date, adj_close FROM price_daily WHERE etf_id = ? ORDER BY date ASC",
            conn,
            params=(int(row["id"]),),
        )
        return prices, str(row["etf_type"])
    finally:
        conn.close()


def _fetch_long_history(ticker: str, start: str = "2007-01-01") -> pd.DataFrame:
    df = yf.download(ticker, start=start, interval="1d", auto_adjust=False, progress=False, threads=False)
    if df is None or df.empty:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] for c in df.columns]
    df = df.reset_index().rename(columns={"Date": "date", "Adj Close": "adj_close"})
    df = df[["date", "adj_close"]].dropna()
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    return df


def _fmt_money(x: float) -> str:
    return f"{x:,.2f}"


def _result_row(r: BacktestResult) -> str:
    diff = r.strategy_value - r.baseline_value
    diff_pct = (diff / r.baseline_value * 100) if r.baseline_value else 0.0
    return (
        f"| {r.ticker} | {r.period} | {r.months} | {_fmt_money(r.baseline_invested)} | {_fmt_money(r.baseline_value)} | "
        f"{_fmt_money(r.strategy_invested)} | {_fmt_money(r.strategy_value)} | {_fmt_money(r.strategy_cash)} | "
        f"{_fmt_money(r.baseline_avg_cost)} | {_fmt_money(r.strategy_avg_cost)} | {diff_pct:+.2f}% | "
        f"{r.buys_full}/{r.buys_half}/{r.buys_skipped}/{r.buys_skipped_then_fallback} |"
    )


def build_report(results: list[BacktestResult], note_2008: str) -> str:
    lines = []
    lines.append("# Backtest Report (Phase 5)")
    lines.append("")
    lines.append("Short, decision-aid sanity check (not a promise of returns).")
    lines.append("")
    lines.append("## Setup")
    lines.append("")
    lines.append("- Baseline: invest a fixed $1,000 on the first trading day of each month (plain monthly buying).")
    lines.append("- Strategy: on each monthly buy day use the verdict engine (signals A–C, thresholds from `config/thresholds.yaml`).")
    lines.append("  - `invest_now` => invest $1,000 plus all cash saved earlier (a fallback buy does the same)")
    lines.append("  - `invest_half` => invest $500 (or $1,000 if fallback triggered)")
    lines.append("  - `wait` => invest $0 (or $1,000 if fallback triggered)")
    lines.append("  - fallback: if no buy action for >30 trading days, force a full $1,000 buy (matches 30-day fallback intent).")
    lines.append("- Uninvested cash is held as cash with 0% return (conservative). No fees/taxes/slippage modeled.")
    lines.append("- Uses adjusted close prices. This is a rough replay, not a full trading simulator.")
    lines.append("")
    lines.append("## Results")
    lines.append("")
    lines.append("| Ticker | Period | Months | Baseline invested | Baseline value | Strategy invested | Strategy value (incl. cash) | Cash held | Baseline avg cost | Strategy avg cost | Value diff vs baseline | Buys full/half/skip/fallback |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for r in results:
        lines.append(_result_row(r))
    lines.append("")
    lines.append("## 2008 / 2020 / 2022 coverage")
    lines.append("")
    lines.append(note_2008)
    lines.append("")
    lines.append("## Readout")
    lines.append("")
    lines.append("- The strategy should avoid buying at stretched peaks and buy more near deep dips, with similar or better results than plain monthly buying.")
    lines.append("- If results look poor or too aggressive/conservative, tune `config/thresholds.yaml` and re-run this backtest before Phase 6.")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase 5 backtest and write report.")
    parser.add_argument("--skip-long", action="store_true", help="Skip extra long-history (2008) proxy fetch")
    args = parser.parse_args()

    t = load_thresholds()
    results: list[BacktestResult] = []

    for ticker in ["IVV.AX", "VOO", "VTI"]:
        prices, etf_type = _load_db_prices(ticker)
        if prices.empty:
            print(f"{ticker}: no data")
            continue
        r = run_backtest_for_prices(ticker, etf_type, prices, t)
        results.append(r)
        print(f"{ticker}: baseline={r.baseline_value:.2f} strategy={r.strategy_value:.2f}")

    note_2008 = (
        "- 2020 and 2022 are covered by the 10-year watchlist history (2016-2026) above.\n"
        "- 2008 is outside the 10-year window for current watchlist fetches; "
    )
    if not args.skip_long:
        try:
            vti_long = _fetch_long_history("VTI", start="2007-01-01")
            if not vti_long.empty:
                r2008 = run_backtest_for_prices("VTI (2007+ proxy)", "broad", vti_long, t)
                results.append(r2008)
                note_2008 += (
                    "a long-history VTI proxy (2007+) was replayed to include the 2008 crisis period. "
                    "See the VTI (2007+ proxy) row."
                )
                print(f"VTI 2007+ proxy: baseline={r2008.baseline_value:.2f} strategy={r2008.strategy_value:.2f}")
            else:
                note_2008 += "long-history proxy fetch returned no data (run with network to include 2008)."
        except Exception as e:  # noqa: BLE001
            note_2008 += f"long-history proxy fetch failed ({e}); 2020/2022 still covered."
    else:
        note_2008 += "long-history proxy fetch skipped (--skip-long)."

    report = build_report(results, note_2008)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"Report written: {REPORT_PATH}")


if __name__ == "__main__":
    main()
