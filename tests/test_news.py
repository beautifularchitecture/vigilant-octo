from __future__ import annotations

from pathlib import Path

from src.db import get_connection, init_db, seed_etfs
from src.fetch_news import classify_topic, detect_event_flag, score_sentiment
from src.verdict import NewsSignalInput, compute_verdict_for_row, load_thresholds, signal_d

T = load_thresholds()


def _base_news(**overrides):
    base = dict(sentiment_avg=-0.2, has_major_negative_event=True, news_count=5)
    base.update(overrides)
    return NewsSignalInput(**base)


def test_classify_topic_and_event_flag() -> None:
    assert classify_topic("Market crash sparks panic sell-off") == "crash"
    assert detect_event_flag("Central bank announces rate decision and raises rates") == "rate_decision"
    assert detect_event_flag("Missile strike escalates war fears") == "war"


def test_sentiment_scores_direction() -> None:
    assert score_sentiment("Stocks surge on strong growth and great earnings") > 0
    assert score_sentiment("Market crash and panic as investors fear collapse") < 0


def test_signal_d_crash_headline_and_8pct_drop_raises_broad_score_by_at_most_10() -> None:
    # Done-check: fake crash headline / major negative event + 8% drop => +10 for broad, capped at 10
    news = _base_news(has_major_negative_event=True, sentiment_avg=-0.5, news_count=3)
    no_news = None

    base_kwargs = dict(
        etf_id=1, ticker="VOO", etf_type="broad", date="2026-01-02",
        price=100.0, sma_200=100.0, pct_from_sma_200=0.0, high_12m=108.7, low_12m=90.0,
        drawdown_12m=-8.0, rsi_14=50.0, history_days=300, stale_data=False, t=T,
        news_missing=False,
    )

    without = compute_verdict_for_row(**base_kwargs, news=no_news)
    with_news = compute_verdict_for_row(**base_kwargs, news=news)

    assert with_news.signal_d == 10
    assert (with_news.score - without.score) == 10
    assert with_news.score - without.score <= 10


def test_signal_d_no_positive_boost_for_narrow_etf() -> None:
    news = _base_news(has_major_negative_event=True, sentiment_avg=-0.5, news_count=3)
    res = signal_d(etf_type="narrow", drawdown_12m=-10.0, rsi_14=50.0, news=news, t=T)
    assert res.points == 0


def test_signal_d_euphoria_negative_adjustment() -> None:
    news = _base_news(has_major_negative_event=False, sentiment_avg=0.6, news_count=3)
    res = signal_d(etf_type="broad", drawdown_12m=-2.0, rsi_14=75.5, news=news, t=T)
    assert res.points == -10


def test_signal_d_no_price_drop_means_no_negative_event_boost() -> None:
    news = _base_news(has_major_negative_event=True, sentiment_avg=-0.8, news_count=3)
    res = signal_d(etf_type="broad", drawdown_12m=-2.0, rsi_14=50.0, news=news, t=T)
    assert res.points == 0


def test_run_fetch_news_stores_items_and_is_idempotent(monkeypatch, tmp_path: Path) -> None:
    import src.fetch_news as fn

    db_path = tmp_path / "test.db"
    conn = get_connection(db_path)
    try:
        init_db(conn)
    finally:
        conn.close()

    feeds_path = tmp_path / "feeds.yaml"
    feeds_path.write_text("feeds:\n  - name: TestFeed\n    url: https://example.com/rss\n    market: US\n", encoding="utf-8")

    fake_items = [
        {"title": "Market crash panic as stocks plunge", "url": "https://example.com/a", "published_at": "2026-12-20T00:00:00+00:00"},
        {"title": "Central bank holds rates steady", "url": "https://example.com/b", "published_at": "2026-12-21T00:00:00+00:00"},
    ]
    monkeypatch.setattr(fn, "fetch_feed", lambda url: fake_items)

    r1 = fn.run_fetch_news(db_path=db_path, feeds_path=feeds_path)
    r2 = fn.run_fetch_news(db_path=db_path, feeds_path=feeds_path)
    assert r1["inserted"] == 2
    assert r2["inserted"] == 0

    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT title, topic, event_flag, market, sentiment FROM news_item ORDER BY url").fetchall()
        assert len(rows) == 2
        assert rows[0]["topic"] == "crash"
        assert rows[0]["event_flag"] == "crash"
        assert rows[0]["market"] == "US"
        assert rows[0]["sentiment"] is not None
    finally:
        conn.close()
