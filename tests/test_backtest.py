from __future__ import annotations

import pandas as pd

from src.backtest import _monthly_buy_dates, run_backtest_for_prices
from src.verdict import load_thresholds


def test_monthly_buy_dates_picks_first_trading_day_per_month() -> None:
    dates = pd.Series(["2024-01-02", "2024-01-03", "2024-02-01", "2024-02-02"])
    assert _monthly_buy_dates(dates) == {"2024-01-02", "2024-02-01"}


def test_backtest_runs_on_synthetic_prices() -> None:
    t = load_thresholds()
    dates = pd.bdate_range("2020-01-01", periods=400).strftime("%Y-%m-%d")
    # simple uptrend then dip then recovery
    prices = []
    p = 100.0
    for i in range(400):
        if i < 250:
            p += 0.2
        elif i < 300:
            p -= 0.8
        else:
            p += 0.6
        prices.append(p)
    df = pd.DataFrame({"date": dates, "adj_close": prices})
    r = run_backtest_for_prices("TEST", "broad", df, t, monthly_amount=1000.0)
    assert r.months > 0
    assert r.baseline_invested > 0
    assert r.baseline_value > 0
    assert r.strategy_value > 0
    assert r.buys_full + r.buys_half + r.buys_skipped + r.buys_skipped_then_fallback == r.months
