from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

import src.notify as notify
from src import llm
from src.db import deactivate_etf, get_connection, init_db, seed_etfs
from src.fetch_news import classify_topic, detect_event_flag
from src.fetch_prices import _store_prices, drop_unfinished_bar
from src.planner import add_purchase, holdings, load_portfolio, plan_month, risk_warnings
from src.verdict import load_thresholds

SYDNEY = ZoneInfo("Australia/Sydney")
ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=SYDNEY)


@pytest.fixture
def conn(tmp_path: Path):
    connection = get_connection(tmp_path / "t.db")
    init_db(connection)
    seed_etfs(connection, ROOT / "config" / "watchlist.yaml")
    yield connection
    connection.close()


@pytest.fixture
def db_path(conn) -> Path:
    return Path(conn.execute("PRAGMA database_list").fetchone()["file"])


def _id(conn, ticker: str) -> int:
    return conn.execute("SELECT id FROM etf WHERE ticker=?", (ticker,)).fetchone()["id"]


def _snap(ticker: str, price: float, verdict: str = "invest_half", currency: str = "AUD") -> dict:
    return {"ticker": ticker, "price": price, "verdict": verdict, "currency": currency}


@pytest.mark.parametrize("title", ["Forward signs with club", "Just reward for spirit", "A couple buys a house", "Coupon payments rise"])
def test_keywords_match_whole_words_only(title: str) -> None:
    assert classify_topic(title) == "other"
    assert detect_event_flag(title) is None


def test_unfinished_trading_day_is_dropped() -> None:
    df = pd.DataFrame({"date": ["2026-12-21", "2026-12-22"]})
    assert list(drop_unfinished_bar(df, "ASX", NOW)["date"]) == ["2026-12-21"]
    assert len(drop_unfinished_bar(df, "ASX", NOW.replace(hour=17))) == 2


def test_yfinance_revises_stored_price_but_stooq_does_not(conn) -> None:
    etf_id = _id(conn, "VOO")

    def store(price: float, source: str) -> float:
        _store_prices(conn, etf_id, pd.DataFrame([{"date": "2026-01-02", "open": 1, "high": 1, "low": 1, "close": 1,
                                                   "adj_close": price, "volume": 1, "source": source}]))
        return conn.execute("SELECT adj_close FROM price_daily").fetchone()[0]

    assert store(10, "yfinance") == 10
    assert store(9, "yfinance") == 9
    assert store(12, "stooq") == 9


def test_plan_invests_amount_in_aud_and_favours_the_underweight_etf(conn) -> None:
    config = load_portfolio()
    snapshot = [_snap("VAS.AX", 100.0), _snap("VGS.AX", 150.0)]
    plan = plan_month(3000, snapshot, [{"ticker": "VAS.AX", "value": 10000.0}], config)
    assert [o.ticker for o in plan.orders] == ["VGS.AX"]
    assert plan.orders[0].cost <= 3000
    assert plan.leftover < 150 + 1e-9

    split = plan_month(3000, snapshot, [], config)
    assert {o.ticker for o in split.orders} == {"VAS.AX", "VGS.AX"}
    assert sum(o.cost for o in split.orders) + split.leftover == pytest.approx(3000)


def test_plan_still_invests_when_signal_says_wait() -> None:
    snapshot = [_snap("VAS.AX", 100.0, "wait"), _snap("VGS.AX", 150.0, "wait")]
    assert plan_month(1000, snapshot, [], load_portfolio()).orders


def test_plan_skips_foreign_currency() -> None:
    config = {**load_portfolio(), "targets": {"VOO": 100}}
    plan = plan_month(1000, [_snap("VOO", 600.0, currency="USD")], [], config)
    assert not plan.orders and "USD" in plan.notes[0]


def test_holdings_and_purchase_records_survive_removal(conn) -> None:
    etf_id = _id(conn, "VAS.AX")
    add_purchase(conn, etf_id=etf_id, date="2026-12-01", units=10, price=100, brokerage=10)
    assert holdings(conn)[0]["cost"] == 1010
    deactivate_etf(conn, "VAS.AX", delete_history=True)
    assert holdings(conn)[0]["units"] == 10


def test_risk_warning_needs_price_fall_and_serious_news(conn) -> None:
    snapshot = [{"ticker": "VAS.AX", "market": "ASX", "pct_from_sma_200": -8.0, "drawdown_12m": -20.0}]
    assert risk_warnings(conn, snapshot, load_thresholds(), NOW) == {}
    conn.execute("""INSERT INTO news_item (published_at, source, title, url, topic, event_flag, market, created_at)
                    VALUES ('2026-12-21T00:00:00+00:00','x','Market crash','u','crash','crash','both','x')""")
    assert "not an instruction to sell" in risk_warnings(conn, snapshot, load_thresholds(), NOW)["VAS.AX"]


def test_buy_reminder_is_not_repeated_daily(conn, db_path, monkeypatch) -> None:
    sent: list[str] = []
    monkeypatch.setattr(notify, "send_telegram_message", sent.append)
    conn.execute("""INSERT INTO verdict (etf_id,date,score,verdict,confidence,reason,created_at)
                    VALUES (?, '2026-12-21', 50, 'invest_half', 60, 'r', 'x')""", (_id(conn, "VAS.AX"),))
    conn.commit()
    for day in range(20):
        notify.notify_fallback(db_path=db_path, now_sydney=NOW + timedelta(days=day))
    assert len(sent) == 1

    add_purchase(conn, etf_id=_id(conn, "VAS.AX"), date="2027-01-25", units=1, price=100, brokerage=0)
    assert notify.notify_fallback(db_path=db_path, now_sydney=NOW + timedelta(days=40)) == []


def test_dry_run_records_nothing(conn, db_path) -> None:
    conn.execute("""INSERT INTO verdict (etf_id,date,score,verdict,confidence,reason,created_at)
                    VALUES (?, '2026-12-21', 50, 'invest_half', 60, 'r', 'x')""", (_id(conn, "VAS.AX"),))
    conn.commit()
    assert notify.notify_fallback(db_path=db_path, now_sydney=NOW, send=False)[0]["status"] == "dry_run"
    assert conn.execute("SELECT COUNT(*) FROM notification_log").fetchone()[0] == 0


class _Model:
    def __init__(self) -> None:
        self.calls: list = []

    def invoke(self, messages):
        self.calls.append(messages)
        return type("Reply", (), {"content": "Plain words."})()


def test_ai_note_is_cached_and_excludes_holdings(conn) -> None:
    etf_id = _id(conn, "VAS.AX")
    add_purchase(conn, etf_id=etf_id, date="2026-12-01", units=1234, price=100, brokerage=0)
    row = {"id": etf_id, "market": "ASX", "ticker": "VAS.AX", "price_date": "2026-12-21", "price": 101.0}
    model = _Model()
    assert llm.make_note(conn, row, "explain", model) == "Plain words."
    assert llm.make_note(conn, row, "explain", model) == "Plain words."
    assert len(model.calls) == 1
    assert "1234" not in model.calls[0][1].content


def test_ai_without_key_says_how_to_fix(monkeypatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(llm.LLMUnavailable, match="OPENROUTER_API_KEY"):
        llm.get_model()
