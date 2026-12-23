"""Phase 9: fetch RSS news, score sentiment, flag events, store in news_item.

Free sources only (RSS + VADER). Idempotent by URL unique constraint.
"""

from __future__ import annotations

import argparse
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import feedparser
import requests
import yaml
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

from src.db import get_connection, utc_now_iso

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"
DEFAULT_FEEDS_PATH = CONFIG_DIR / "news_feeds.yaml"

_analyzer = SentimentIntensityAnalyzer()

# Keyword rules (simple/transparent). Keep small and conservative.
TOPIC_KEYWORDS: dict[str, list[str]] = {
    "war": ["war", "invasion", "conflict", "missile", "troops", "ceasefire", "military attack"],
    "rates": ["interest rate", "rate hike", "rate cut", "central bank", "fomc", "rba", "fed", "inflation", "cpi"],
    "tariffs": ["tariff", "trade war", "sanction", "import duty", "export ban"],
    "oil": ["oil price", "crude", "opec", "brent", "wti"],
    "crash": ["market crash", "sell-off", "selloff", "plunge", "rout", "panic", "circuit breaker", "meltdown"],
}

# Event flags can raise alerts and change scores, so they use specific phrases, not single words.
EVENT_FLAG_KEYWORDS: dict[str, list[str]] = {
    "rate_decision": ["rate decision", "rate hike", "rate cut", "raises rates", "cuts rates", "holds rates", "fomc statement", "cash rate"],
    "war": ["declares war", "invasion", "invades", "military attack", "military strike", "missile strike", "airstrike", "outbreak of war"],
    "crash": ["market crash", "stock market crash", "circuit breaker", "panic selling", "market meltdown"],
    "political_shock": ["coup", "assassination", "debt default", "sovereign default", "government shutdown", "impeachment", "snap election"],
}


def _matches(text: str, keywords: list[str]) -> bool:
    """Whole-word match (allowing a plural 's'), so 'war' does not match 'award'."""
    return any(re.search(rf"\b{re.escape(k)}s?\b", text, re.IGNORECASE) for k in keywords)


def load_feeds(path: Path = DEFAULT_FEEDS_PATH) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    feeds = data.get("feeds", [])
    return [f for f in feeds if isinstance(f, dict) and f.get("url")]


def classify_topic(text: str) -> str:
    for topic, keywords in TOPIC_KEYWORDS.items():
        if _matches(text, keywords):
            return topic
    return "other"


def detect_event_flag(text: str) -> str | None:
    for flag, keywords in EVENT_FLAG_KEYWORDS.items():
        if _matches(text, keywords):
            return flag
    return None


def score_sentiment(text: str) -> float:
    # VADER compound score is -1..1
    return float(_analyzer.polarity_scores(text)["compound"])


def _parse_published(entry: Any) -> str:
    # Try common feedparser fields; fall back to now.
    for key in ("published_parsed", "updated_parsed"):
        val = getattr(entry, key, None) or (entry.get(key) if isinstance(entry, dict) else None)
        if val:
            try:
                dt = datetime(*val[:6], tzinfo=timezone.utc)
                return dt.replace(microsecond=0).isoformat()
            except Exception:
                pass
    return utc_now_iso()


def fetch_feed(url: str) -> list[dict[str, Any]]:
    resp = requests.get(url, timeout=20, headers={"User-Agent": "vigilant-octo/0.1 (personal use)"})
    resp.raise_for_status()
    parsed = feedparser.parse(resp.content)
    items: list[dict[str, Any]] = []
    for entry in parsed.entries:
        title = (entry.get("title") or "").strip()
        link = (entry.get("link") or "").strip()
        if not title or not link:
            continue
        items.append({
            "title": title,
            "url": link,
            "published_at": _parse_published(entry),
        })
    return items


def run_fetch_news(*, db_path=None, feeds_path: Path = DEFAULT_FEEDS_PATH) -> dict[str, Any]:
    feeds = load_feeds(feeds_path)
    conn = get_connection() if db_path is None else get_connection(db_path)
    inserted = 0
    errors: list[str] = []
    working = 0
    started = utc_now_iso()
    try:
        for feed in feeds:
            name = str(feed.get("name") or feed.get("url"))
            market = str(feed.get("market") or "both").upper()
            if market not in {"ASX", "US", "BOTH"}:
                market = "BOTH"
            market = "both" if market == "BOTH" else market
            try:
                items = fetch_feed(str(feed["url"]))
            except Exception as e:  # noqa: BLE001
                errors.append(f"{name}: {e}")
                continue
            if not items:
                errors.append(f"{name}: returned no items")
                continue
            working += 1
            for item in items:
                text = item["title"]
                topic = classify_topic(text)
                event_flag = detect_event_flag(text)
                sentiment = score_sentiment(text)
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO news_item
                        (published_at, source, title, url, topic, sentiment, event_flag, market, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["published_at"], name, item["title"], item["url"],
                        topic, sentiment, event_flag, market, utc_now_iso(),
                    ),
                )
                inserted += cur.rowcount
        conn.commit()
        status = "ok" if not errors else ("partial" if working else "failed")
        error = "; ".join(errors)[:1000] if errors else None
        finished = utc_now_iso()
        conn.execute(
            """
            INSERT INTO job_run (job, market, started_at, finished_at, status, error, created_at)
            VALUES ('fetch_news', NULL, ?, ?, ?, ?, ?)
            """,
            (started, finished, status, error, finished),
        )
        conn.commit()
        result = {"inserted": inserted, "feeds": len(feeds), "errors": errors, "status": status}
        print(f"News: feeds={len(feeds)} inserted={inserted} status={status}")
        if errors:
            for e in errors:
                print(f"  feed error: {e}")
        return result
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch RSS news and store sentiment/event flags.")
    parser.add_argument("--feeds", type=Path, default=DEFAULT_FEEDS_PATH, help="Path to news feeds YAML")
    args = parser.parse_args()
    run_fetch_news(feeds_path=args.feeds)


if __name__ == "__main__":
    main()
