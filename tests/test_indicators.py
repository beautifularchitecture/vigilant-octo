from __future__ import annotations

import pandas as pd
import pytest

from src.indicators import compute_indicators


def _sample_price_series() -> pd.DataFrame:
    """One ETF, 260 business days.

    Prices rise 0.5/day for 200 days (100.0 -> 199.5), then fall 1.0/day for 60 days.
    Chosen so SMA/drawdown/RSI can be hand-checked on 3 sample dates.
    """
    dates = pd.bdate_range("2023-01-02", periods=260)
    prices: list[float] = []
    for i in range(260):
        if i < 200:
            prices.append(100.0 + i * 0.5)
        else:
            prices.append(199.5 - (i - 199) * 1.0)
    return pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "adj_close": prices})


def _row_for_date(df: pd.DataFrame, date: str) -> pd.Series:
    rows = df[df["date"] == date]
    assert len(rows) == 1
    return rows.iloc[0]


def test_indicators_match_hand_checked_values_on_three_dates() -> None:
    df = compute_indicators(_sample_price_series())

    # 2023-10-06 (index 199, 200th row): first day SMA200 is available.
    # close = 199.5
    # SMA200 = mean(100.0, 100.5, ..., 199.5) = (100.0 + 199.5) / 2 = 149.75
    # pct_from_sma_200 = (199.5 - 149.75) / 149.75 * 100 = 33.222...
    # 12m high/low (window 200 rows, min_periods=1) = 199.5 / 100.0
    # drawdown_12m = (199.5 / 199.5 - 1) * 100 = 0.0
    # RSI14 = 100.0 (pure uptrend, avg loss = 0)
    d1 = _row_for_date(df, "2023-10-06")
    assert d1["adj_close"] == pytest.approx(199.5)
    assert d1["sma_200"] == pytest.approx(149.75)
    assert d1["pct_from_sma_200"] == pytest.approx(33.2220367278798)
    assert d1["high_12m"] == pytest.approx(199.5)
    assert d1["low_12m"] == pytest.approx(100.0)
    assert d1["drawdown_12m"] == pytest.approx(0.0)
    assert d1["rsi_14"] == pytest.approx(100.0)

    # 2023-11-03 (index 219): 20 days into decline (close fell 199.5 -> 179.5).
    # close = 179.5
    # SMA200 = mean(values[20..219]) = mean(110.0 ... 179.5 step 0.5 then 198.5..179.5 step -1)
    #         = 158.175 (hand-checked via rolling mean definition)
    # pct_from_sma_200 = (179.5 - 158.175) / 158.175 * 100 = 13.4819...
    # high_12m = 199.5 (peak before decline), low_12m = 100.0
    # drawdown_12m = (179.5 / 199.5 - 1) * 100 = -10.02506...
    # RSI14 = 12.8125 (Wilder smoothing, sustained decline)
    d2 = _row_for_date(df, "2023-11-03")
    assert d2["adj_close"] == pytest.approx(179.5)
    assert d2["sma_200"] == pytest.approx(158.175)
    assert d2["pct_from_sma_200"] == pytest.approx(13.481902955587158)
    assert d2["high_12m"] == pytest.approx(199.5)
    assert d2["low_12m"] == pytest.approx(100.0)
    assert d2["drawdown_12m"] == pytest.approx(-10.025062656641603)
    assert d2["rsi_14"] == pytest.approx(12.812489419518542)

    # 2023-12-29 (index 259): 60 days into decline (close 139.5).
    # close = 139.5
    # SMA200 = 166.025 (rolling mean over window ending at index 259)
    # pct_from_sma_200 = (139.5 - 166.025) / 166.025 * 100 = -15.9765...
    # high_12m = 199.5, low_12m = 104.0 (min of last 252 rows = index 8 value = 104.0)
    # drawdown_12m = (139.5 / 199.5 - 1) * 100 = -30.07519...
    # RSI14 = 0.5894 (deep sustained decline)
    d3 = _row_for_date(df, "2023-12-29")
    assert d3["adj_close"] == pytest.approx(139.5)
    assert d3["sma_200"] == pytest.approx(166.025)
    assert d3["pct_from_sma_200"] == pytest.approx(-15.976509561812982)
    assert d3["high_12m"] == pytest.approx(199.5)
    assert d3["low_12m"] == pytest.approx(104.0)
    assert d3["drawdown_12m"] == pytest.approx(-30.075187969924812)
    assert d3["rsi_14"] == pytest.approx(0.5894424413591253)


def test_sma200_is_nan_before_200th_row() -> None:
    df = compute_indicators(_sample_price_series())
    # first 199 rows (indices 0..198) should not have SMA200
    assert df.loc[:198, "sma_200"].isna().all()
    assert pd.notna(df.loc[199, "sma_200"])
