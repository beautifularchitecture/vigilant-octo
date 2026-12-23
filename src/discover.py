"""Scan a list of ASX ETFs and describe each: price signal, past risk, fee and similarity to your plan.

The price signal uses signals A-C only (no news). Nothing here predicts returns.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import yaml

from src.db import get_setting, set_setting, utc_now_iso
from src.fetch_prices import drop_unfinished_bar, fetch_yfinance
from src.indicators import compute_indicators
from src.verdict import compute_verdict_for_row, load_thresholds

DISCOVER_PATH = Path(__file__).resolve().parents[1] / "config" / "discover.yaml"
SETTING_KEY = "discover_scan"
MIN_WEEKS = 52


def load_funds(path: Path = DISCOVER_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _weekly_returns(prices: pd.DataFrame) -> pd.Series:
    series = prices.set_index(pd.to_datetime(prices["date"]))["adj_close"]
    return series.resample("W-FRI").last().pct_change(fill_method=None).dropna().tail(156)


def _fit(fund: dict[str, Any], in_plan: bool, similarity: float | None, limit: float) -> str:
    if in_plan:
        return "In your plan"
    if fund["role"] == "narrow":
        return "Higher-risk extra"
    if fund["role"] == "cushion":
        return "Cushion"
    if similarity is None:
        return "Not compared"
    return "Similar to your plan" if similarity >= limit else "Adds some variety"


FIT_ORDER = ["In your plan", "Adds some variety", "Similar to your plan", "Higher-risk extra", "Cushion", "Not compared"]


def scan(targets: dict[str, float], config: dict[str, Any] | None = None,
         fetch: Callable[[str], pd.DataFrame] = fetch_yfinance) -> dict[str, Any]:
    """Fetch and describe every fund. A failed fund is reported, not fatal."""
    config = config or load_funds()
    thresholds = load_thresholds()
    prices: dict[str, pd.DataFrame] = {}
    problems: list[str] = []
    for fund in config["funds"]:
        ticker = fund["ticker"]
        try:
            px = drop_unfinished_bar(fetch(ticker), "ASX").sort_values("date").reset_index(drop=True)
            if px.empty:
                raise ValueError("no data")
            prices[ticker] = px
        except Exception as e:  # noqa: BLE001 - one bad ticker must not stop the scan
            problems.append(f"{ticker}: {e}")

    # Weekly ups and downs of the plan as a whole and of each fund in it. A copy of one holding
    # can look different from the whole mix, so the closest match of any of them counts.
    weights = {t: w for t, w in targets.items() if w > 0 and t in prices}
    references: dict[str, pd.Series] = {}
    if weights:
        frame = pd.DataFrame({t: _weekly_returns(prices[t]) for t in weights}).dropna()
        references = {t: frame[t] for t in weights}
        references["your whole plan"] = sum(frame[t] * w for t, w in weights.items()) / sum(weights.values())

    rows = []
    for fund in config["funds"]:
        ticker = fund["ticker"]
        if ticker not in prices:
            continue
        px = prices[ticker]
        r = compute_indicators(px).iloc[-1]

        def num(name: str) -> float | None:
            return None if pd.isna(r[name]) else float(r[name])

        v = compute_verdict_for_row(
            etf_id=0, ticker=ticker, etf_type="narrow" if fund["role"] == "narrow" else "broad", date=r["date"],
            price=float(r["adj_close"]), sma_200=num("sma_200"), pct_from_sma_200=num("pct_from_sma_200"),
            high_12m=num("high_12m"), low_12m=num("low_12m"), drawdown_12m=num("drawdown_12m"), rsi_14=num("rsi_14"),
            history_days=len(px), stale_data=False, t=thresholds,
        )
        similarity, closest = None, None
        own = _weekly_returns(px)
        for name, series in references.items():
            pair = pd.concat([series, own], axis=1).dropna()
            if name == ticker or len(pair) < MIN_WEEKS:
                continue
            value = round(float(pair.iloc[:, 0].corr(pair.iloc[:, 1])), 2)
            if similarity is None or value > similarity:
                similarity, closest = value, name
        years = (pd.Timestamp(px["date"].iloc[-1]) - pd.Timestamp(px["date"].iloc[0])).days / 365.25
        yearly = ((px["adj_close"].iloc[-1] / px["adj_close"].iloc[0]) ** (1 / years) - 1) * 100 if years >= 1 else None
        rows.append({
            **{k: fund.get(k) for k in ("ticker", "name", "holds", "role", "fee_pct", "fee_source")},
            "price_date": r["date"], "price": float(r["adj_close"]),
            "verdict": v.verdict, "score": None if v.not_enough_data else v.score, "why": v.reason,
            "drawdown_12m": num("drawdown_12m"), "pct_from_sma_200": num("pct_from_sma_200"), "rsi_14": num("rsi_14"),
            "years": round(years, 1), "yearly_return": None if yearly is None else round(float(yearly), 1),
            "worst_fall": round(float((px["adj_close"] / px["adj_close"].cummax() - 1).min()) * 100, 1),
            "similarity": similarity,
            "closest_to": closest,
            "fit": _fit(fund, targets.get(ticker, 0) > 0, similarity, config["similar_correlation"]),
        })
    rows.sort(key=lambda row: (FIT_ORDER.index(row["fit"]), row["ticker"]))
    return {"scanned_at": utc_now_iso(), "funds": rows, "problems": problems}


def save_scan(conn: sqlite3.Connection, result: dict[str, Any]) -> None:
    set_setting(conn, SETTING_KEY, json.dumps(result))


def load_scan(conn: sqlite3.Connection) -> dict[str, Any] | None:
    stored = get_setting(conn, SETTING_KEY)
    return json.loads(stored) if stored else None


def public_facts(row: dict[str, Any]) -> dict[str, Any]:
    """What may be sent to the AI: market facts only, nothing derived from your own plan."""
    return {k: v for k, v in row.items() if k not in ("similarity", "closest_to", "fit")}
