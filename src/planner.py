"""Monthly plan, purchase records and the "worth reviewing" check.

The plan invests the whole monthly amount. Price signals only tilt which ETF gets more.
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from src.db import get_setting, utc_now_iso

PORTFOLIO_PATH = Path(__file__).resolve().parents[1] / "config" / "portfolio.yaml"


def load_portfolio(conn: sqlite3.Connection | None = None, path: Path = PORTFOLIO_PATH) -> dict[str, Any]:
    """Defaults from config/portfolio.yaml, overridden by what was saved on the Settings screen."""
    with path.open("r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    if conn is not None:
        targets = get_setting(conn, "targets")
        if targets:
            config["targets"] = json.loads(targets)
        brokerage = get_setting(conn, "brokerage_aud")
        if brokerage is not None:
            config["brokerage_aud"] = float(brokerage)
    return config


def latest_snapshot(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every active ETF with its latest price and verdict."""
    rows = conn.execute(
        """
        SELECT e.id, e.ticker, e.name, e.market, e.currency, e.etf_type, e.notify,
               p.date AS price_date, p.adj_close AS price,
               v.date AS verdict_date, v.verdict, v.score, v.confidence, v.target_price, v.reason,
               v.signal_a, v.signal_b, v.signal_c, v.signal_d, v.stale_data,
               i.sma_200, i.pct_from_sma_200, i.high_12m, i.drawdown_12m, i.rsi_14
        FROM etf e
        LEFT JOIN price_daily p ON p.etf_id = e.id
             AND p.date = (SELECT MAX(date) FROM price_daily WHERE etf_id = e.id)
        LEFT JOIN verdict v ON v.etf_id = e.id
             AND v.date = (SELECT MAX(date) FROM verdict WHERE etf_id = e.id)
        LEFT JOIN indicator_daily i ON i.etf_id = e.id AND i.date = p.date
        WHERE e.active = 1
        ORDER BY e.ticker
        """
    ).fetchall()
    return [dict(r) for r in rows]


def add_purchase(conn: sqlite3.Connection, *, etf_id: int, date: str, units: float, price: float, brokerage: float) -> None:
    conn.execute(
        "INSERT INTO purchase (etf_id, date, units, price, brokerage, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (etf_id, date, units, price, brokerage, utc_now_iso()),
    )
    conn.commit()


def delete_purchase(conn: sqlite3.Connection, purchase_id: int) -> None:
    conn.execute("DELETE FROM purchase WHERE id = ?", (purchase_id,))
    conn.commit()


def list_purchases(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT pu.id, pu.date, e.ticker, e.currency, pu.units, pu.price, pu.brokerage
           FROM purchase pu JOIN etf e ON e.id = pu.etf_id ORDER BY pu.date DESC, pu.id DESC"""
    ).fetchall()
    return [dict(r) for r in rows]


def holdings(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Units, cost and current value per ETF. Each stays in its own currency."""
    rows = conn.execute(
        """
        SELECT e.id, e.ticker, e.currency, SUM(pu.units) AS units,
               SUM(pu.units * pu.price + pu.brokerage) AS cost,
               (SELECT adj_close FROM price_daily WHERE etf_id = e.id ORDER BY date DESC LIMIT 1) AS price
        FROM purchase pu JOIN etf e ON e.id = pu.etf_id
        GROUP BY e.id ORDER BY e.ticker
        """
    ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["value"] = None if item["price"] is None else item["units"] * item["price"]
        item["gain"] = None if item["value"] is None else item["value"] - item["cost"]
        result.append(item)
    return result


@dataclass
class Order:
    ticker: str
    units: int
    price: float
    cost: float
    why: str


@dataclass
class Plan:
    orders: list[Order] = field(default_factory=list)
    leftover: float = 0.0
    notes: list[str] = field(default_factory=list)


def plan_month(amount: float, snapshot: list[dict[str, Any]], held: list[dict[str, Any]], config: dict[str, Any]) -> Plan:
    """Put this month's money into the ETFs furthest below their target share."""
    plan = Plan(leftover=amount)
    by_ticker = {s["ticker"]: s for s in snapshot}
    targets = {t: float(w) for t, w in config["targets"].items() if float(w) > 0}
    usable: dict[str, float] = {}
    for ticker, weight in targets.items():
        s = by_ticker.get(ticker)
        if not s or s.get("price") is None:
            plan.notes.append(f"{ticker} has no price yet, so it is left out. Load market data first.")
        elif s["currency"] != "AUD":
            plan.notes.append(f"{ticker} is priced in {s['currency']}. The plan only uses Australian-dollar ETFs.")
        else:
            usable[ticker] = weight
    if not usable or amount <= 0:
        return plan

    values = {h["ticker"]: h["value"] or 0.0 for h in held if h["ticker"] in usable}
    total_after = sum(values.values()) + amount
    weight_sum = sum(usable.values())
    gaps = {t: max(0.0, total_after * w / weight_sum - values.get(t, 0.0)) for t, w in usable.items()}
    tilted = {t: g * config["price_tilt"].get(by_ticker[t].get("verdict") or "not_enough_data", 1.0) for t, g in gaps.items()}

    count = max(1, min(int(config["max_orders"]), int(amount // config["min_order_aud"])))
    chosen = sorted((t for t in tilted if tilted[t] > 0), key=lambda t: -tilted[t])[:count]
    while len(chosen) > 1:
        total = sum(tilted[t] for t in chosen)
        if amount * tilted[chosen[-1]] / total >= config["min_order_aud"]:
            break
        chosen.pop()

    total = sum(tilted[t] for t in chosen)
    fee = float(config["brokerage_aud"])
    for ticker in chosen:
        price = float(by_ticker[ticker]["price"])
        units = math.floor((amount * tilted[ticker] / total - fee) / price)
        if units < 1:
            plan.notes.append(f"Not enough this month to buy one unit of {ticker} plus the fee.")
            continue
        share_now = 100 * values.get(ticker, 0.0) / sum(values.values()) if sum(values.values()) else 0.0
        why = f"You hold {share_now:.0f}% of your plan in this; your target is {100 * usable[ticker] / weight_sum:.0f}%."
        cost = units * price + fee
        plan.orders.append(Order(ticker=ticker, units=units, price=price, cost=cost, why=why))
        plan.leftover -= cost
    return plan


def risk_warnings(conn: sqlite3.Connection, snapshot: list[dict[str, Any]], thresholds: dict[str, Any], now: datetime | None = None) -> dict[str, str]:
    """ETFs worth a second look: below trend, well off the high, and serious recent news."""
    cfg = thresholds["risk_warning"]
    since = ((now or datetime.now(timezone.utc)) - timedelta(days=cfg["news_days"])).date().isoformat()
    result: dict[str, str] = {}
    for s in snapshot:
        pct, drawdown = s.get("pct_from_sma_200"), s.get("drawdown_12m")
        if pct is None or drawdown is None or pct >= cfg["below_sma_pct"] or -drawdown < cfg["drawdown_min_pct"]:
            continue
        news = conn.execute(
            """SELECT title FROM news_item WHERE event_flag IN ('war', 'crash', 'political_shock')
               AND (market = ? OR market = 'both') AND date(published_at) >= ? ORDER BY published_at DESC LIMIT 1""",
            (s["market"], since),
        ).fetchone()
        if news:
            result[s["ticker"]] = (
                f"{-drawdown:.0f}% below its 12-month high, under its 200-day average, and in the news: "
                f"\"{news['title']}\". This is a prompt to review, not an instruction to sell."
            )
    return result
