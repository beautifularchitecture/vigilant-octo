"""Phase 8 Telegram notifications.

Secrets come from env vars only: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID.
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import requests

from src.db import get_connection, utc_now_iso

SYDNEY = ZoneInfo("Australia/Sydney")
TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"


def _env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def is_quiet_hours(now_sydney: datetime | None = None, quiet_start: str = "22:00", quiet_end: str = "07:00") -> bool:
    now = now_sydney or datetime.now(SYDNEY)
    start_h, start_m = map(int, quiet_start.split(":"))
    end_h, end_m = map(int, quiet_end.split(":"))
    start = time(start_h, start_m)
    end = time(end_h, end_m)
    t = now.timetz().replace(tzinfo=None)
    if start <= end:
        return start <= t < end
    return t >= start or t < end  # crosses midnight


def format_message(*, ticker: str, verdict: str, confidence: int, target_price: float | None, reason: str, currency: str = "USD") -> str:
    labels = {
        "invest_now": "invest now",
        "invest_half": "invest half",
        "wait": "wait",
        "not_enough_data": "not enough data",
    }
    sym = "A$" if currency == "AUD" else "$"
    target = f"{sym}{target_price:,.2f}" if target_price is not None else "n/a"
    msg = (
        f"{ticker}: {labels.get(verdict, verdict)} ({confidence}% confidence). "
        f"Target entry: {target}. {reason} "
        "Decision aid, not financial advice."
    )
    return msg


def send_telegram_message(text: str, *, token: str | None = None, chat_id: str | None = None) -> None:
    token = token or _env("TELEGRAM_BOT_TOKEN")
    chat_id = chat_id or _env("TELEGRAM_CHAT_ID")
    resp = requests.post(
        TELEGRAM_API.format(token=token),
        json={"chat_id": chat_id, "text": text},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API error: {data}")


def _log_notification(conn, *, etf_id: int | None, trigger: str, message: str, status: str, sent_at: str | None = None) -> None:
    ts = sent_at or utc_now_iso()
    conn.execute(
        """
        INSERT INTO notification_log (sent_at, etf_id, trigger, message, status, created_at)
        VALUES (:sent_at, :etf_id, :trigger, :message, :status, :created_at)
        """,
        {"sent_at": ts, "etf_id": etf_id, "trigger": trigger, "message": message, "status": status, "created_at": ts},
    )
    conn.commit()


def _already_sent_for_state(conn, *, etf_id: int, trigger: str, state_key: str) -> bool:
    # Duplicate protection: same ETF+trigger+state_key already sent or held.
    row = conn.execute(
        """
        SELECT 1 FROM notification_log
        WHERE etf_id = ? AND trigger = ? AND status IN ('sent','held_for_quiet_hours')
          AND message LIKE ?
        ORDER BY id DESC LIMIT 1
        """,
        (etf_id, trigger, f"%[{state_key}]%"),
    ).fetchone()
    return row is not None


def notify_verdict_changes(*, db_path=None, now_sydney: datetime | None = None, quiet_start: str = "22:00", quiet_end: str = "07:00", send: bool = True) -> list[dict[str, Any]]:
    """Send message when verdict changes for an ETF. One message per ETF/state (deduped)."""
    conn = get_connection() if db_path is None else get_connection(db_path)
    results: list[dict[str, Any]] = []
    try:
        etfs = conn.execute("SELECT id, ticker, currency, notify FROM etf WHERE active=1 AND notify=1 ORDER BY ticker").fetchall()
        for etf in etfs:
            etf_id = int(etf["id"])
            rows = conn.execute(
                "SELECT date, verdict, confidence, target_price, reason FROM verdict WHERE etf_id=? ORDER BY date DESC LIMIT 2",
                (etf_id,),
            ).fetchall()
            if len(rows) < 2:
                continue
            latest, prev = rows[0], rows[1]
            if latest["verdict"] == prev["verdict"]:
                continue
            state_key = f"verdict:{prev['verdict']}->{latest['verdict']}@{latest['date']}"
            if _already_sent_for_state(conn, etf_id=etf_id, trigger="verdict_change", state_key=state_key):
                results.append({"ticker": etf["ticker"], "status": "duplicate", "state": state_key})
                continue
            body = format_message(
                ticker=etf["ticker"], verdict=latest["verdict"], confidence=int(latest["confidence"]),
                target_price=None if latest["target_price"] is None else float(latest["target_price"]),
                reason=latest["reason"], currency=etf["currency"],
            )
            message = f"{body} [{state_key}]"
            quiet = is_quiet_hours(now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end)
            if quiet:
                _log_notification(conn, etf_id=etf_id, trigger="verdict_change", message=message, status="held_for_quiet_hours")
                results.append({"ticker": etf["ticker"], "status": "held_for_quiet_hours", "state": state_key})
                continue
            if send:
                send_telegram_message(body)
            _log_notification(conn, etf_id=etf_id, trigger="verdict_change", message=message, status="sent")
            results.append({"ticker": etf["ticker"], "status": "sent", "state": state_key})
        return results
    finally:
        conn.close()


def flush_held_notifications(*, db_path=None, now_sydney: datetime | None = None, quiet_start: str = "22:00", quiet_end: str = "07:00", send: bool = True) -> int:
    """Send notifications held during quiet hours (when now is outside quiet hours)."""
    if is_quiet_hours(now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end):
        return 0
    conn = get_connection() if db_path is None else get_connection(db_path)
    sent = 0
    try:
        rows = conn.execute(
            "SELECT id, etf_id, trigger, message FROM notification_log WHERE status='held_for_quiet_hours' ORDER BY id"
        ).fetchall()
        for row in rows:
            body = row["message"].rsplit(" [", 1)[0]
            if send:
                send_telegram_message(body)
            conn.execute(
                "UPDATE notification_log SET status='sent', sent_at=?, created_at=? WHERE id=?",
                (utc_now_iso(), utc_now_iso(), row["id"]),
            )
            sent += 1
        conn.commit()
        return sent
    finally:
        conn.close()


def send_test_message() -> None:
    send_telegram_message("ETF decision aid: test message. Decision aid, not financial advice.")


def _sent_today_for_etf(conn, *, etf_id: int, now_sydney: datetime | None = None) -> bool:
    now = now_sydney or datetime.now(SYDNEY)
    day = now.date().isoformat()
    row = conn.execute(
        """
        SELECT 1 FROM notification_log
        WHERE etf_id = ? AND status IN ('sent','held_for_quiet_hours')
          AND date(sent_at) = ?
        LIMIT 1
        """,
        (etf_id, day),
    ).fetchone()
    return row is not None


def _notify_simple(*, conn, etf, trigger: str, state_key: str, body: str, now_sydney, quiet_start, quiet_end, send: bool) -> dict[str, Any]:
    etf_id = int(etf["id"])
    if _already_sent_for_state(conn, etf_id=etf_id, trigger=trigger, state_key=state_key):
        return {"ticker": etf["ticker"], "trigger": trigger, "status": "duplicate", "state": state_key}
    if _sent_today_for_etf(conn, etf_id=etf_id, now_sydney=now_sydney):
        return {"ticker": etf["ticker"], "trigger": trigger, "status": "daily_limit", "state": state_key}
    message = f"{body} [{state_key}]"
    if is_quiet_hours(now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end):
        _log_notification(conn, etf_id=etf_id, trigger=trigger, message=message, status="held_for_quiet_hours")
        return {"ticker": etf["ticker"], "trigger": trigger, "status": "held_for_quiet_hours", "state": state_key}
    if send:
        send_telegram_message(body)
    _log_notification(conn, etf_id=etf_id, trigger=trigger, message=message, status="sent")
    return {"ticker": etf["ticker"], "trigger": trigger, "status": "sent", "state": state_key}


def notify_target_hit(*, db_path=None, now_sydney=None, quiet_start="22:00", quiet_end="07:00", send=True) -> list[dict[str, Any]]:
    conn = get_connection() if db_path is None else get_connection(db_path)
    results = []
    try:
        etfs = conn.execute("SELECT id,ticker,currency,notify FROM etf WHERE active=1 AND notify=1 ORDER BY ticker").fetchall()
        for etf in etfs:
            row = conn.execute(
                """SELECT p.adj_close, v.date, v.verdict, v.confidence, v.target_price, v.reason
                   FROM verdict v JOIN price_daily p ON p.etf_id=v.etf_id AND p.date=v.date
                   WHERE v.etf_id=? ORDER BY v.date DESC LIMIT 1""",
                (int(etf["id"]),),
            ).fetchone()
            if not row or row["target_price"] is None:
                continue
            price = float(row["adj_close"]); target = float(row["target_price"])
            if price > target:
                continue
            state_key = f"target_hit:{row['date']}@{target:.2f}"
            body = format_message(ticker=etf["ticker"], verdict=row["verdict"], confidence=int(row["confidence"]),
                                  target_price=target, reason=f"Price is at or below target entry ({price:.2f} <= {target:.2f}).", currency=etf["currency"])
            results.append(_notify_simple(conn=conn, etf=etf, trigger="target_hit", state_key=state_key, body=body,
                                          now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end, send=send))
        return results
    finally:
        conn.close()


def notify_fallback(*, db_path=None, now_sydney=None, quiet_start="22:00", quiet_end="07:00", send=True) -> list[dict[str, Any]]:
    conn = get_connection() if db_path is None else get_connection(db_path)
    results = []
    try:
        etfs = conn.execute("SELECT id,ticker,currency,notify FROM etf WHERE active=1 AND notify=1 ORDER BY ticker").fetchall()
        for etf in etfs:
            row = conn.execute(
                "SELECT date, verdict, confidence, target_price, reason FROM verdict WHERE etf_id=? ORDER BY date DESC LIMIT 1",
                (int(etf["id"]),),
            ).fetchone()
            if not row or "Fallback reminder" not in (row["reason"] or ""):
                continue
            state_key = f"fallback:{row['date']}"
            body = format_message(ticker=etf["ticker"], verdict=row["verdict"], confidence=int(row["confidence"]),
                                  target_price=None if row["target_price"] is None else float(row["target_price"]),
                                  reason="Regular monthly buy reminder: no dip came within the fallback window. Consider the regular buy (no auto-trade).",
                                  currency=etf["currency"])
            results.append(_notify_simple(conn=conn, etf=etf, trigger="fallback", state_key=state_key, body=body,
                                          now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end, send=send))
        return results
    finally:
        conn.close()


def notify_data_problem(*, db_path=None, now_sydney=None, quiet_start="22:00", quiet_end="07:00", send=True) -> list[dict[str, Any]]:
    conn = get_connection() if db_path is None else get_connection(db_path)
    results = []
    try:
        row = conn.execute(
            """SELECT id, job, market, status, error, started_at FROM job_run
               WHERE status IN ('failed','partial') ORDER BY id DESC LIMIT 1"""
        ).fetchone()
        if not row:
            return results
        state_key = f"data_problem:{row['job']}:{row['started_at']}"
        existing = conn.execute(
            "SELECT 1 FROM notification_log WHERE etf_id IS NULL AND trigger='data_problem' AND status IN ('sent','held_for_quiet_hours') AND message LIKE ? LIMIT 1",
            (f"%[{state_key}]%",),
        ).fetchone()
        if existing:
            return [{"trigger": "data_problem", "status": "duplicate", "state": state_key}]
        body = f"Data problem: {row['job']} ({row['market'] or 'all'}) status={row['status']}. Check logs. Decision aid, not financial advice."
        message = f"{body} [{state_key}]"
        if is_quiet_hours(now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end):
            _log_notification(conn, etf_id=None, trigger="data_problem", message=message, status="held_for_quiet_hours")
            return [{"trigger": "data_problem", "status": "held_for_quiet_hours", "state": state_key}]
        if send:
            send_telegram_message(body)
        _log_notification(conn, etf_id=None, trigger="data_problem", message=message, status="sent")
        return [{"trigger": "data_problem", "status": "sent", "state": state_key}]
    finally:
        conn.close()


def notify_major_event(*, db_path=None, now_sydney=None, quiet_start="22:00", quiet_end="07:00", send=True) -> list[dict[str, Any]]:
    conn = get_connection() if db_path is None else get_connection(db_path)
    results = []
    try:
        etfs = conn.execute("SELECT id,ticker,currency,market,notify FROM etf WHERE active=1 AND notify=1 ORDER BY ticker").fetchall()
        for etf in etfs:
            row = conn.execute(
                """SELECT title, event_flag, published_at, market FROM news_item
                   WHERE event_flag IS NOT NULL AND (market = ? OR market = 'both')
                   ORDER BY published_at DESC LIMIT 1""",
                (etf["market"],),
            ).fetchone()
            if not row:
                continue
            state_key = f"event:{row['event_flag']}:{str(row['published_at'])[:10]}"
            body = f"{etf['ticker']}: major event ({row['event_flag']}). {row['title'][:140]}. Decision aid, not financial advice."
            results.append(_notify_simple(conn=conn, etf=etf, trigger="event", state_key=state_key, body=body,
                                          now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end, send=send))
        return results
    finally:
        conn.close()


def run_notify_checks(*, db_path=None, now_sydney=None, quiet_start="22:00", quiet_end="07:00", send=True) -> list[dict[str, Any]]:
    results = []
    results.extend(notify_verdict_changes(db_path=db_path, now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end, send=send))
    results.extend(notify_target_hit(db_path=db_path, now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end, send=send))
    results.extend(notify_fallback(db_path=db_path, now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end, send=send))
    results.extend(notify_major_event(db_path=db_path, now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end, send=send))
    results.extend(notify_data_problem(db_path=db_path, now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end, send=send))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Telegram notifications (Phase 8+).")
    parser.add_argument("--test", action="store_true", help="Send a test message")
    parser.add_argument("--check-verdicts", action="store_true", help="Check verdict changes and notify")
    parser.add_argument("--check-all", action="store_true", help="Check all triggers (verdict/target/fallback/event/data problem)")
    parser.add_argument("--flush-held", action="store_true", help="Send held quiet-hours messages")
    parser.add_argument("--dry-run", action="store_true", help="Do not call Telegram API; record/send logic only where safe")
    args = parser.parse_args()

    if args.test:
        if args.dry_run:
            print("Dry run: would send test message")
        else:
            send_test_message()
            print("Test message sent.")
        return
    if args.flush_held:
        n = flush_held_notifications(send=not args.dry_run)
        print(f"Flushed held notifications: {n}")
        return
    if args.check_all:
        results = run_notify_checks(send=not args.dry_run)
        for r in results:
            print(r)
        if not results:
            print("No notifications.")
        return
    if args.check_verdicts:
        results = notify_verdict_changes(send=not args.dry_run)
        for r in results:
            print(r)
        if not results:
            print("No verdict-change notifications.")
        return
    parser.print_help()


if __name__ == "__main__":
    main()
