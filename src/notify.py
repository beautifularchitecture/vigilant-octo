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

from src.db import get_connection, get_setting, utc_now_iso
from src.env import load_env
from src.glossary import VERDICT_LABELS
from src.verdict import load_thresholds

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
    sym = "A$" if currency == "AUD" else "$"
    target = f"{sym}{target_price:,.2f}" if target_price is not None else "n/a"
    return (
        f"{ticker}: price signal is now \"{VERDICT_LABELS.get(verdict, verdict)}\" (signal agreement {confidence}%). "
        f"Why: {reason} Nearby lower price level: {target}. "
        "Your monthly plan still applies. Decision aid, not financial advice."
    )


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


def _already_sent_for_state(conn, *, etf_id: int | None, trigger: str, state_key: str) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM notification_log
        WHERE etf_id IS ? AND trigger = ? AND status IN ('sent','held_for_quiet_hours')
          AND message LIKE ?
        LIMIT 1
        """,
        (etf_id, trigger, f"%[{state_key}]%"),
    ).fetchone()
    return row is not None


def _sent_within(conn, *, etf_id: int | None, trigger: str, days: int, now: datetime, like: str = "%") -> bool:
    row = conn.execute(
        """SELECT sent_at FROM notification_log
           WHERE etf_id IS ? AND trigger = ? AND status IN ('sent','held_for_quiet_hours') AND message LIKE ?
           ORDER BY sent_at DESC LIMIT 1""",
        (etf_id, trigger, like),
    ).fetchone()
    return row is not None and now - datetime.fromisoformat(row["sent_at"]) < timedelta(days=days)


def _sent_today_for_etf(conn, *, etf_id: int, now: datetime) -> bool:
    rows = conn.execute(
        "SELECT sent_at FROM notification_log WHERE etf_id = ? AND status IN ('sent','held_for_quiet_hours')",
        (etf_id,),
    ).fetchall()
    today = now.astimezone(SYDNEY).date()
    return any(datetime.fromisoformat(r["sent_at"]).astimezone(SYDNEY).date() == today for r in rows)


def _deliver(conn, *, etf_id: int | None, ticker: str | None, trigger: str, state_key: str, body: str,
             now: datetime, quiet_start: str, quiet_end: str, send: bool) -> dict[str, Any]:
    """Send or hold one message. With send=False nothing is sent and nothing is recorded."""
    result = {"ticker": ticker, "trigger": trigger, "state": state_key}
    if not send:
        return {**result, "status": "dry_run"}
    quiet = is_quiet_hours(now_sydney=now.astimezone(SYDNEY), quiet_start=quiet_start, quiet_end=quiet_end)
    if not quiet:
        send_telegram_message(body)
    status = "held_for_quiet_hours" if quiet else "sent"
    _log_notification(conn, etf_id=etf_id, trigger=trigger, message=f"{body} [{state_key}]", status=status,
                      sent_at=now.astimezone(timezone.utc).replace(microsecond=0).isoformat())
    return {**result, "status": status}


def _connect(db_path):
    return get_connection() if db_path is None else get_connection(db_path)


def _watched(conn) -> list:
    return conn.execute("SELECT id, ticker, currency, market FROM etf WHERE active=1 AND notify=1 ORDER BY ticker").fetchall()


def _latest_verdicts(conn, etf_id: int, limit: int) -> list:
    return conn.execute(
        "SELECT date, verdict, confidence, target_price, reason FROM verdict WHERE etf_id=? ORDER BY date DESC LIMIT ?",
        (etf_id, limit),
    ).fetchall()


def notify_verdict_changes(*, db_path=None, now_sydney: datetime | None = None, quiet_start: str = "22:00", quiet_end: str = "07:00", send: bool = True) -> list[dict[str, Any]]:
    """Send a message when the price signal changes for an ETF."""
    conn = _connect(db_path)
    now = now_sydney or datetime.now(SYDNEY)
    results: list[dict[str, Any]] = []
    try:
        if get_setting(conn, "notify_verdict_changes", "1") == "0":
            return results
        for etf in _watched(conn):
            rows = _latest_verdicts(conn, etf["id"], 2)
            if len(rows) < 2 or rows[0]["verdict"] == rows[1]["verdict"]:
                continue
            latest, prev = rows
            state_key = f"verdict:{prev['verdict']}->{latest['verdict']}@{latest['date']}"
            status = None
            if _already_sent_for_state(conn, etf_id=etf["id"], trigger="verdict_change", state_key=state_key):
                status = "duplicate"
            elif _sent_today_for_etf(conn, etf_id=etf["id"], now=now):
                status = "daily_limit"
            if status:
                results.append({"ticker": etf["ticker"], "status": status, "state": state_key})
                continue
            body = format_message(
                ticker=etf["ticker"], verdict=latest["verdict"], confidence=latest["confidence"],
                target_price=latest["target_price"], reason=latest["reason"], currency=etf["currency"],
            )
            results.append(_deliver(conn, etf_id=etf["id"], ticker=etf["ticker"], trigger="verdict_change", state_key=state_key,
                                    body=body, now=now, quiet_start=quiet_start, quiet_end=quiet_end, send=send))
        return results
    finally:
        conn.close()


def flush_held_notifications(*, db_path=None, now_sydney: datetime | None = None, quiet_start: str = "22:00", quiet_end: str = "07:00", send: bool = True) -> int:
    """Send messages held during quiet hours. With send=False, only count them."""
    if is_quiet_hours(now_sydney=now_sydney, quiet_start=quiet_start, quiet_end=quiet_end):
        return 0
    conn = _connect(db_path)
    sent = 0
    try:
        rows = conn.execute("SELECT id, message FROM notification_log WHERE status='held_for_quiet_hours' ORDER BY id").fetchall()
        if not send:
            return len(rows)
        for row in rows:
            send_telegram_message(row["message"].rsplit(" [", 1)[0])
            conn.execute("UPDATE notification_log SET status='sent', sent_at=? WHERE id=?", (utc_now_iso(), row["id"]))
            conn.commit()
            sent += 1
        return sent
    finally:
        conn.close()


def send_test_message() -> None:
    send_telegram_message("ETF decision aid: test message. Decision aid, not financial advice.")


def notify_target_hit(*, db_path=None, now_sydney=None, quiet_start="22:00", quiet_end="07:00", send=True) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    now = now_sydney or datetime.now(SYDNEY)
    days = load_thresholds()["notifications"]["target_hit_cooldown_days"]
    results = []
    try:
        for etf in _watched(conn):
            row = conn.execute(
                """SELECT p.adj_close, v.date, v.target_price FROM verdict v
                   JOIN price_daily p ON p.etf_id=v.etf_id AND p.date=v.date
                   WHERE v.etf_id=? ORDER BY v.date DESC LIMIT 1""",
                (etf["id"],),
            ).fetchone()
            if not row or row["target_price"] is None or row["adj_close"] > row["target_price"]:
                continue
            state_key = f"target_hit:{row['date']}"
            if _sent_within(conn, etf_id=etf["id"], trigger="target_hit", days=days, now=now):
                results.append({"ticker": etf["ticker"], "trigger": "target_hit", "status": "duplicate", "state": state_key})
                continue
            if _sent_today_for_etf(conn, etf_id=etf["id"], now=now):
                results.append({"ticker": etf["ticker"], "trigger": "target_hit", "status": "daily_limit", "state": state_key})
                continue
            sym = "A$" if etf["currency"] == "AUD" else "$"
            body = (f"{etf['ticker']}: price {sym}{row['adj_close']:,.2f} has reached the lower level "
                    f"{sym}{row['target_price']:,.2f}. This is not a forecast of where it goes next. Decision aid, not financial advice.")
            results.append(_deliver(conn, etf_id=etf["id"], ticker=etf["ticker"], trigger="target_hit", state_key=state_key,
                                    body=body, now=now, quiet_start=quiet_start, quiet_end=quiet_end, send=send))
        return results
    finally:
        conn.close()


def notify_fallback(*, db_path=None, now_sydney=None, quiet_start="22:00", quiet_end="07:00", send=True) -> list[dict[str, Any]]:
    """Remind once per period when no purchase has been recorded for that many days."""
    conn = _connect(db_path)
    now = now_sydney or datetime.now(SYDNEY)
    try:
        days = int(get_setting(conn, "fallback_days") or load_thresholds()["fallback"]["days_waiting"])
        if not conn.execute("SELECT 1 FROM verdict LIMIT 1").fetchone():
            return []
        last = conn.execute("SELECT MAX(date) FROM purchase").fetchone()[0]
        if last and (now.date() - datetime.fromisoformat(last).date()).days < days:
            return []
        if _sent_within(conn, etf_id=None, trigger="fallback", days=days, now=now):
            return []
        body = (f"Monthly investing reminder: no purchase recorded in the last {days} days. "
                "Open the app, check 'This month', and record what you buy. Decision aid, not financial advice.")
        return [_deliver(conn, etf_id=None, ticker=None, trigger="fallback", state_key=f"fallback:{now.date().isoformat()}",
                         body=body, now=now, quiet_start=quiet_start, quiet_end=quiet_end, send=send)]
    finally:
        conn.close()


def notify_data_problem(*, db_path=None, now_sydney=None, quiet_start="22:00", quiet_end="07:00", send=True) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    now = now_sydney or datetime.now(SYDNEY)
    cfg = load_thresholds()["notifications"]
    try:
        since = (now.astimezone(timezone.utc) - timedelta(days=cfg["recent_days"])).isoformat()
        row = conn.execute(
            """SELECT job, market, status FROM job_run
               WHERE status IN ('failed','partial') AND started_at >= ? ORDER BY id DESC LIMIT 1""",
            (since,),
        ).fetchone()
        if not row or _sent_within(conn, etf_id=None, trigger="data_problem", days=cfg["data_problem_cooldown_days"],
                                   now=now, like=f"%[data_problem:{row['job']}:%"):
            return []
        body = (f"Data problem: the {row['job'].replace('_', ' ')} step was {row['status']} ({row['market'] or 'all markets'}). "
                "Some numbers may be out of date. Decision aid, not financial advice.")
        return [_deliver(conn, etf_id=None, ticker=None, trigger="data_problem",
                         state_key=f"data_problem:{row['job']}:{now.date().isoformat()}", body=body, now=now,
                         quiet_start=quiet_start, quiet_end=quiet_end, send=send)]
    finally:
        conn.close()


def notify_major_event(*, db_path=None, now_sydney=None, quiet_start="22:00", quiet_end="07:00", send=True) -> list[dict[str, Any]]:
    """One message per kind of event (not one per ETF), for recent headlines only."""
    conn = _connect(db_path)
    now = now_sydney or datetime.now(SYDNEY)
    cfg = load_thresholds()["notifications"]
    results = []
    try:
        markets = {etf["market"] for etf in _watched(conn)}
        since = (now.astimezone(timezone.utc) - timedelta(days=cfg["recent_days"])).isoformat()
        rows = conn.execute(
            """SELECT title, event_flag, market, source FROM news_item
               WHERE event_flag IS NOT NULL AND published_at >= ? ORDER BY published_at DESC""",
            (since,),
        ).fetchall()
        seen: set[str] = set()
        for row in rows:
            flag = row["event_flag"]
            if flag in seen or (row["market"] != "both" and row["market"] not in markets):
                continue
            seen.add(flag)
            if _sent_within(conn, etf_id=None, trigger="event", days=cfg["event_cooldown_days"], now=now, like=f"%[event:{flag}:%"):
                continue
            body = (f"News to be aware of ({flag.replace('_', ' ')}): {row['title'][:140]} ({row['source']}). "
                    "No action needed because of one headline. Decision aid, not financial advice.")
            results.append(_deliver(conn, etf_id=None, ticker=None, trigger="event", state_key=f"event:{flag}:{now.date().isoformat()}",
                                    body=body, now=now, quiet_start=quiet_start, quiet_end=quiet_end, send=send))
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
    parser.add_argument("--dry-run", action="store_true", help="Show what would be sent; change nothing")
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
