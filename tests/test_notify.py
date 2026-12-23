from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from src.db import get_connection, init_db, seed_etfs
from src.notify import flush_held_notifications, is_quiet_hours, notify_verdict_changes

SYDNEY = ZoneInfo("Australia/Sydney")


def _setup_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "test.db"
    conn = get_connection(db_path)
    try:
        init_db(conn)
        seed_etfs(conn, Path(__file__).resolve().parents[1] / "config" / "watchlist.yaml")
        etf_id = conn.execute("SELECT id FROM etf WHERE ticker='VOO'").fetchone()["id"]
        # previous verdict then changed verdict
        rows = [
            (etf_id, "2026-12-20", 45, "invest_half", 60, 630.0, "Prev reason", 0, 0, 0, 0, 0, "2026-12-20T00:00:00+00:00"),
            (etf_id, "2026-12-21", 70, "invest_now", 75, 640.0, "Price dropped below target.", 10, 10, 0, 0, 0, "2026-12-21T00:00:00+00:00"),
        ]
        conn.executemany(
            """INSERT INTO verdict (etf_id,date,score,verdict,confidence,target_price,reason,
               signal_a,signal_b,signal_c,signal_d,stale_data,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            rows,
        )
        conn.commit()
    finally:
        conn.close()
    return db_path


def test_verdict_change_sends_exactly_one_message(monkeypatch, tmp_path: Path) -> None:
    import src.notify as notify

    db_path = _setup_db(tmp_path)
    sent: list[str] = []
    monkeypatch.setattr(notify, "send_telegram_message", lambda text: sent.append(text))

    morning = datetime(2026, 12, 22, 9, 0, tzinfo=SYDNEY)  # outside quiet hours
    r1 = notify_verdict_changes(db_path=db_path, now_sydney=morning, send=True)
    r2 = notify_verdict_changes(db_path=db_path, now_sydney=morning, send=True)

    assert len([r for r in r1 if r["status"] == "sent"]) == 1
    assert len(sent) == 1
    assert "VOO" in sent[0]
    assert "invest now" in sent[0].lower()
    # second run is duplicate
    assert all(r["status"] == "duplicate" for r in r2)


def test_quiet_hours_hold_then_flush(monkeypatch, tmp_path: Path) -> None:
    import src.notify as notify

    db_path = _setup_db(tmp_path)
    sent: list[str] = []
    monkeypatch.setattr(notify, "send_telegram_message", lambda text: sent.append(text))

    night = datetime(2026, 12, 22, 23, 0, tzinfo=SYDNEY)  # quiet hours
    morning = datetime(2026, 12, 23, 7, 30, tzinfo=SYDNEY)  # after quiet hours

    r1 = notify_verdict_changes(db_path=db_path, now_sydney=night, send=True)
    assert len(sent) == 0
    assert any(r["status"] == "held_for_quiet_hours" for r in r1)

    conn = get_connection(db_path)
    try:
        held = conn.execute("SELECT status FROM notification_log").fetchall()
        assert [h["status"] for h in held] == ["held_for_quiet_hours"]
    finally:
        conn.close()

    flushed = flush_held_notifications(db_path=db_path, now_sydney=morning, send=True)
    assert flushed == 1
    assert len(sent) == 1

    conn = get_connection(db_path)
    try:
        statuses = conn.execute("SELECT status FROM notification_log").fetchall()
        assert [s["status"] for s in statuses] == ["sent"]
    finally:
        conn.close()


def test_quiet_hours_window() -> None:
    assert is_quiet_hours(datetime(2026, 12, 22, 23, 0, tzinfo=SYDNEY)) is True
    assert is_quiet_hours(datetime(2026, 12, 22, 6, 59, tzinfo=SYDNEY)) is True
    assert is_quiet_hours(datetime(2026, 12, 22, 7, 0, tzinfo=SYDNEY)) is False
    assert is_quiet_hours(datetime(2026, 12, 22, 12, 0, tzinfo=SYDNEY)) is False


def test_target_hit_sends_once(monkeypatch, tmp_path: Path) -> None:
    import src.notify as notify

    db_path = _setup_db(tmp_path)
    conn = get_connection(db_path)
    try:
        etf_id = conn.execute("SELECT id FROM etf WHERE ticker='VOO'").fetchone()["id"]
        # make latest verdict have target >= price and matching price row
        conn.execute("UPDATE verdict SET target_price=700.0 WHERE etf_id=? AND date='2026-12-21'", (etf_id,))
        conn.execute(
            "INSERT INTO price_daily (etf_id,date,open,high,low,close,adj_close,volume,source,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (etf_id, "2026-12-21", 640, 650, 630, 640, 640.0, 100, "yfinance", "2026-12-21T00:00:00+00:00"),
        )
        conn.commit()
    finally:
        conn.close()

    sent: list[str] = []
    monkeypatch.setattr(notify, "send_telegram_message", lambda text: sent.append(text))
    morning = datetime(2026, 12, 22, 9, 0, tzinfo=SYDNEY)

    r1 = notify.notify_target_hit(db_path=db_path, now_sydney=morning, send=True)
    r2 = notify.notify_target_hit(db_path=db_path, now_sydney=morning, send=True)
    assert len([r for r in r1 if r["status"] == "sent"]) == 1
    assert all(r["status"] == "duplicate" for r in r2)
    assert len(sent) == 1
