"""Verdict engine (Phase 4+9): score, verdict, confidence, target price, reason.

Reads thresholds from config/thresholds.yaml. Saves one verdict row per ETF per day.
Signal D uses recent news (VADER sentiment + event flags) when news data exists.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from src.db import get_connection, utc_now_iso

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"
THRESHOLDS_PATH = CONFIG_DIR / "thresholds.yaml"


def load_thresholds(path: Path = THRESHOLDS_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return data


def clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


@dataclass(frozen=True)
class SignalResult:
    name: str
    points: int
    direction: str  # 'positive' | 'neutral' | 'negative'
    reason: str


def signal_a(pct_from_sma_200: float, t: dict[str, Any]) -> SignalResult:
    cfg = t["signals"]["sma_200"]
    pct = pct_from_sma_200
    if pct > cfg["far_above_pct"]:
        return SignalResult("A", int(cfg["far_above_points"]), "negative", f"Price is {pct:.1f}% above its 200-day average")
    if pct > cfg["above_pct"]:
        return SignalResult("A", int(cfg["above_points"]), "negative", f"Price is {pct:.1f}% above its 200-day average")
    if abs(pct) <= cfg["near_pct"]:
        return SignalResult("A", int(cfg["near_points"]), "neutral", f"Price is near its 200-day average ({pct:+.1f}%)")
    if pct >= cfg["far_below_pct"]:
        # between -15% and -5% (below average)
        return SignalResult("A", int(cfg["below_points"]), "positive", f"Price is {abs(pct):.1f}% below its 200-day average")
    return SignalResult("A", int(cfg["far_below_points"]), "positive", f"Price is {abs(pct):.1f}% below its 200-day average")


def signal_b(drawdown_12m_pct: float, etf_type: str, t: dict[str, Any]) -> SignalResult:
    """drawdown_12m_pct is negative percent (e.g. -8.0 means 8% below 12m high)."""
    cfg = t["signals"]["drawdown_12m"]
    dd = abs(drawdown_12m_pct)  # magnitude as positive percent
    if dd < cfg["shallow_max_pct"]:
        return SignalResult("B", int(cfg["shallow_points"]), "negative", f"Price is only {dd:.1f}% below its 12-month high")
    if dd < cfg["mild_max_pct"]:
        return SignalResult("B", int(cfg["mild_points"]), "neutral", f"Price is {dd:.1f}% below its 12-month high")
    if dd < cfg["moderate_max_pct"]:
        return SignalResult("B", int(cfg["moderate_points"]), "positive", f"Price is {dd:.1f}% below its 12-month high")
    if dd < cfg["deep_max_pct"]:
        return SignalResult("B", int(cfg["deep_points"]), "positive", f"Price is {dd:.1f}% below its 12-month high")
    # > 25%
    points = int(cfg["very_deep_points_broad"] if etf_type == "broad" else cfg["very_deep_points_narrow"])
    return SignalResult("B", points, "positive", f"Price is {dd:.1f}% below its 12-month high")


def signal_c(rsi_14: float, t: dict[str, Any]) -> SignalResult:
    cfg = t["signals"]["rsi_14"]
    rsi = rsi_14
    if rsi > cfg["overbought"]:
        return SignalResult("C", int(cfg["overbought_points"]), "negative", f"RSI is {rsi:.1f} (overheated)")
    if rsi >= cfg["high"]:
        return SignalResult("C", int(cfg["high_points"]), "negative", f"RSI is {rsi:.1f} (elevated)")
    if rsi > cfg["low"]:
        # neutral band 35-65 in spec text: "35 to 65: 0"; low=25 means 25-35 is +8
        if rsi < cfg["neutral_low"]:
            return SignalResult("C", int(cfg["low_points"]), "positive", f"RSI is {rsi:.1f} (low)")
        return SignalResult("C", int(cfg["neutral_points"]), "neutral", f"RSI is {rsi:.1f} (neutral)")
    # rsi <= 25
    if rsi < cfg["low"]:
        return SignalResult("C", int(cfg["oversold_points"]), "positive", f"RSI is {rsi:.1f} (oversold)")
    # exactly 25 falls to 25-35 band
    return SignalResult("C", int(cfg["low_points"]), "positive", f"RSI is {rsi:.1f} (low)")


@dataclass(frozen=True)
class NewsSignalInput:
    sentiment_avg: float | None
    has_major_negative_event: bool
    news_count: int


def _load_news_signal_input(conn, *, market: str, as_of_date: str) -> NewsSignalInput:
    """Load last-7-day news relevant to market or 'both'."""
    as_of = datetime.strptime(as_of_date, "%Y-%m-%d").date()
    since = (as_of - timedelta(days=7)).isoformat()
    rows = conn.execute(
        """
        SELECT sentiment, event_flag
        FROM news_item
        WHERE date(published_at) >= date(?)
          AND (market = ? OR market = 'both')
        """,
        (since, market),
    ).fetchall()
    if not rows:
        return NewsSignalInput(sentiment_avg=None, has_major_negative_event=False, news_count=0)
    sentiments = [float(r["sentiment"]) for r in rows if r["sentiment"] is not None]
    avg = sum(sentiments) / len(sentiments) if sentiments else None
    negative_flags = {"rate_decision", "war", "crash", "political_shock"}
    has_neg = any((r["event_flag"] in negative_flags) for r in rows)
    return NewsSignalInput(sentiment_avg=avg, has_major_negative_event=has_neg, news_count=len(rows))


def signal_d(*, etf_type: str, drawdown_12m: float, rsi_14: float, news: NewsSignalInput | None, t: dict[str, Any]) -> SignalResult:
    cfg = t["signals"]["news"]
    max_abs = int(cfg["max_abs_points"])
    if news is None or news.news_count == 0:
        return SignalResult("D", 0, "neutral", "No recent news signal")

    points = 0
    reasons: list[str] = []
    # Broad ETF, major negative event flagged, and drawdown at least 8%: plus 10
    dd_mag = abs(drawdown_12m)
    if etf_type == "broad" and news.has_major_negative_event and dd_mag >= float(cfg["broad_negative_drawdown_min_pct"]):
        points += int(cfg["broad_negative_points"])
        reasons.append("major negative event with price drawdown")

    # Euphoria (very positive sentiment and RSI above 70): minus 10
    avg = news.sentiment_avg
    if avg is not None and avg >= 0.25 and rsi_14 > float(cfg["euphoria_rsi_min"]):
        points += int(cfg["euphoria_points"])  # negative
        reasons.append("very positive news sentiment with elevated RSI")

    # Narrow ETF: no positive news boost.
    if etf_type == "narrow" and points > 0:
        points = 0
        reasons = []

    points = clamp(points, -max_abs, max_abs)
    if points == 0:
        return SignalResult("D", 0, "neutral", "News signal neutral")
    direction = "positive" if points > 0 else "negative"
    reason = "News: " + ("; ".join(reasons) if reasons else "adjustment")
    return SignalResult("D", points, direction, reason)


def compute_target_price(*, price: float, sma_200: float | None, high_12m: float | None, low_12m: float | None, t: dict[str, Any]) -> float:
    candidates: list[float] = []
    if sma_200 is not None:
        candidates.append(float(sma_200))
    if high_12m is not None:
        for pct in t["target_price"]["pullback_candidates_pct"]:
            candidates.append(float(high_12m) * (1 - pct / 100))
    if low_12m is not None:
        candidates.append(float(low_12m))
    below = [c for c in candidates if c < price]
    if not below:
        # "If today’s price is already below every candidate, the target is today’s price..."
        return float(price)
    return max(below)


def verdict_from_score(score: int, t: dict[str, Any]) -> str:
    if score >= int(t["verdict"]["invest_now_min"]):
        return "invest_now"
    if score >= int(t["verdict"]["invest_half_min"]):
        return "invest_half"
    return "wait"


def confidence_for(verdict: str, signals: list[SignalResult], *, stale_data: bool, news_missing: bool, t: dict[str, Any]) -> int:
    cfg = t["confidence"]
    agree = 0
    for s in signals:
        if verdict == "invest_now" and s.direction == "positive":
            agree += 1
        elif verdict == "wait" and s.direction == "negative":
            agree += 1
        elif verdict == "invest_half" and s.direction == "neutral":
            agree += 1
        # also count mild same-way? spec says "neutral or mild for invest half" - keep simple: neutral only
    share = agree / len(signals)
    conf = int(round(cfg["min"] + share * (cfg["max"] - cfg["min"])))
    conf = clamp(conf, int(cfg["min"]), int(cfg["max"]))
    if stale_data or news_missing:
        conf = clamp(conf - int(cfg["stale_or_missing_news_penalty"]), int(cfg["min"]), int(cfg["max"]))
    return conf


def build_reason(signals: list[SignalResult], *, stale_data: bool, not_enough_data: bool, news_missing: bool = False) -> str:
    if not_enough_data:
        return "Not enough price history yet (need at least 250 trading days)."
    # Pick two strongest by absolute points, break ties by A,B,C,D order
    ranked = sorted(signals, key=lambda s: (-abs(s.points), s.name))
    parts = [s.reason for s in ranked[:2] if s.points != 0 or s.name in ("A", "B")]
    if not parts:
        parts = [ranked[0].reason]
    reason = ". ".join(p.rstrip(".") for p in parts) + "."
    if stale_data:
        reason += " Data may be stale."
    if news_missing:
        reason += " News data is missing."
    return reason


@dataclass
class VerdictResult:
    etf_id: int
    ticker: str
    date: str
    score: int
    verdict: str
    confidence: int
    target_price: float | None
    reason: str
    signal_a: int
    signal_b: int
    signal_c: int
    signal_d: int
    stale_data: bool
    not_enough_data: bool


def compute_verdict_for_row(
    *,
    etf_id: int,
    ticker: str,
    etf_type: str,
    date: str,
    price: float,
    sma_200: float | None,
    pct_from_sma_200: float | None,
    high_12m: float | None,
    low_12m: float | None,
    drawdown_12m: float | None,
    rsi_14: float | None,
    history_days: int,
    stale_data: bool,
    t: dict[str, Any],
    news: NewsSignalInput | None = None,
    news_missing: bool = False,
) -> VerdictResult:
    min_days = int(t["data_quality"]["min_history_trading_days"])
    if history_days < min_days or sma_200 is None or pct_from_sma_200 is None or drawdown_12m is None or rsi_14 is None:
        return VerdictResult(
            etf_id=etf_id, ticker=ticker, date=date, score=0, verdict="not_enough_data",
            confidence=int(t["confidence"]["min"]), target_price=None,
            reason=build_reason([], stale_data=stale_data, not_enough_data=True, news_missing=False),
            signal_a=0, signal_b=0, signal_c=0, signal_d=0,
            stale_data=stale_data, not_enough_data=True,
        )

    sa = signal_a(float(pct_from_sma_200), t)
    sb = signal_b(float(drawdown_12m), etf_type, t)
    sc = signal_c(float(rsi_14), t)
    sd = signal_d(etf_type=etf_type, drawdown_12m=float(drawdown_12m), rsi_14=float(rsi_14), news=news, t=t)
    signals = [sa, sb, sc, sd]

    raw_score = int(t["score"]["start"]) + sa.points + sb.points + sc.points + sd.points
    score = clamp(raw_score, int(t["score"]["min"]), int(t["score"]["max"]))
    verdict = verdict_from_score(score, t)
    target = compute_target_price(price=price, sma_200=sma_200, high_12m=high_12m, low_12m=low_12m, t=t)

    # Spec: "If today’s price is already below every candidate..." => invest now
    candidates = []
    if sma_200 is not None:
        candidates.append(float(sma_200))
    if high_12m is not None:
        for pct in t["target_price"]["pullback_candidates_pct"]:
            candidates.append(float(high_12m) * (1 - pct / 100))
    if low_12m is not None:
        candidates.append(float(low_12m))
    below = [c for c in candidates if c < price]
    if not below and candidates:
        verdict = "invest_now"
        # keep score as computed, but verdict forced by target-price rule

    conf = confidence_for(verdict, signals, stale_data=stale_data, news_missing=news_missing, t=t)
    reason = build_reason(signals, stale_data=stale_data, not_enough_data=False, news_missing=news_missing)

    return VerdictResult(
        etf_id=etf_id, ticker=ticker, date=date, score=score, verdict=verdict,
        confidence=conf, target_price=target, reason=reason,
        signal_a=sa.points, signal_b=sb.points, signal_c=sc.points, signal_d=sd.points,
        stale_data=stale_data, not_enough_data=False,
    )


def _is_stale(latest_price_date: str | None, t: dict[str, Any]) -> bool:
    if latest_price_date is None:
        return True
    latest = datetime.strptime(latest_price_date, "%Y-%m-%d").date()
    today = datetime.now(timezone.utc).date()
    return (today - latest).days > int(t["data_quality"]["stale_after_days"])


def _apply_fallback(conn, etf_id: int, date: str, verdict: str, t: dict[str, Any]) -> str:
    """If wait/invest_half for 30 days, mark fallback by appending note to reason (no auto trade)."""
    days = int(t["fallback"]["days_waiting"])
    rows = conn.execute(
        """
        SELECT verdict FROM verdict
        WHERE etf_id = ? AND date < ?
        ORDER BY date DESC LIMIT ?
        """,
        (etf_id, date, days),
    ).fetchall()
    if len(rows) < days:
        return ""
    if all(r["verdict"] in ("wait", "invest_half") for r in rows):
        return f" Fallback reminder: verdict has been wait/invest_half for {days} days; consider the regular monthly buy (no auto-trade)."
    return ""


def run_verdicts(*, market: str | None = None, db_path: Path | None = None, thresholds_path: Path = THRESHOLDS_PATH) -> list[VerdictResult]:
    t = load_thresholds(thresholds_path)
    conn = get_connection() if db_path is None else get_connection(db_path)
    results: list[VerdictResult] = []
    try:
        params: list[Any] = []
        where = "WHERE e.active = 1"
        if market:
            where += " AND e.market = ?"
            params.append(market)
        etfs = conn.execute(
            f"SELECT id, ticker, market, etf_type FROM etf e {where} ORDER BY ticker",
            params,
        ).fetchall()

        # If news table has never been populated, don't penalize (news module not active yet).
        news_table_has_rows = conn.execute("SELECT 1 FROM news_item LIMIT 1").fetchone() is not None

        for etf in etfs:
            etf_id = int(etf["id"])
            row = conn.execute(
                """
                SELECT p.date, p.adj_close, i.sma_200, i.pct_from_sma_200, i.high_12m, i.low_12m,
                       i.drawdown_12m, i.rsi_14,
                       (SELECT COUNT(*) FROM price_daily p2 WHERE p2.etf_id = p.etf_id) as history_days
                FROM price_daily p
                LEFT JOIN indicator_daily i ON i.etf_id = p.etf_id AND i.date = p.date
                WHERE p.etf_id = ?
                ORDER BY p.date DESC
                LIMIT 1
                """,
                (etf_id,),
            ).fetchone()
            if row is None:
                print(f"{etf['ticker']}: no price data, skipping")
                continue

            news = _load_news_signal_input(conn, market=str(etf["market"]), as_of_date=row["date"]) if news_table_has_rows else None
            news_missing = bool(news_table_has_rows and (news is None or news.news_count == 0))

            stale = _is_stale(row["date"], t)
            v = compute_verdict_for_row(
                etf_id=etf_id,
                ticker=etf["ticker"],
                etf_type=etf["etf_type"],
                date=row["date"],
                price=float(row["adj_close"]),
                sma_200=None if row["sma_200"] is None else float(row["sma_200"]),
                pct_from_sma_200=None if row["pct_from_sma_200"] is None else float(row["pct_from_sma_200"]),
                high_12m=None if row["high_12m"] is None else float(row["high_12m"]),
                low_12m=None if row["low_12m"] is None else float(row["low_12m"]),
                drawdown_12m=None if row["drawdown_12m"] is None else float(row["drawdown_12m"]),
                rsi_14=None if row["rsi_14"] is None else float(row["rsi_14"]),
                history_days=int(row["history_days"] or 0),
                stale_data=stale,
                t=t,
                news=news,
                news_missing=news_missing,
            )

            fallback_note = _apply_fallback(conn, etf_id, v.date, v.verdict, t)
            reason = v.reason + fallback_note

            conn.execute(
                """
                INSERT INTO verdict (
                    etf_id, date, score, verdict, confidence, target_price, reason,
                    signal_a, signal_b, signal_c, signal_d, stale_data, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(etf_id, date) DO UPDATE SET
                    score=excluded.score,
                    verdict=excluded.verdict,
                    confidence=excluded.confidence,
                    target_price=excluded.target_price,
                    reason=excluded.reason,
                    signal_a=excluded.signal_a,
                    signal_b=excluded.signal_b,
                    signal_c=excluded.signal_c,
                    signal_d=excluded.signal_d,
                    stale_data=excluded.stale_data
                """,
                (
                    v.etf_id, v.date, v.score, v.verdict, v.confidence, v.target_price, reason,
                    v.signal_a, v.signal_b, v.signal_c, v.signal_d, 1 if v.stale_data else 0,
                    utc_now_iso(),
                ),
            )
            conn.commit()
            v.reason = reason
            results.append(v)
            print(f"{v.ticker}: score={v.score} verdict={v.verdict} confidence={v.confidence}% target={v.target_price} inserted=1")
        return results
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute verdicts (Phase 4, no news).")
    parser.add_argument("--market", choices=["ASX", "US"], help="Limit to one market")
    parser.add_argument("--db", type=Path, default=None, help="SQLite DB path")
    parser.add_argument("--thresholds", type=Path, default=THRESHOLDS_PATH, help="Thresholds YAML path")
    args = parser.parse_args()
    results = run_verdicts(market=args.market, db_path=args.db, thresholds_path=args.thresholds)
    print(f"Verdicts computed: {len(results)}")


if __name__ == "__main__":
    main()
