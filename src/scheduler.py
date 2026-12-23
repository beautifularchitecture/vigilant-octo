"""Phase 7+9 scheduler: run daily pipeline steps in order for a market.

Order (data-model.md section 7): fetch_prices -> compute(indicators) -> fetch_news -> compute(verdicts).
Each step logs a job_run row. Failures are handled per step (no whole-run crash).
"""

from __future__ import annotations

import argparse
from typing import Any, Callable

from src.db import get_connection, setup, utc_now_iso
from src.env import load_env
from src.fetch_news import run_fetch_news
from src.fetch_prices import run_fetch_prices
from src.indicators import run_indicators
from src.notify import run_notify_checks, flush_held_notifications
from src.verdict import run_verdicts


def _log_job_run(*, job: str, market: str | None, started_at: str, status: str, error: str | None, db_path=None) -> None:
    conn = get_connection() if db_path is None else get_connection(db_path)
    try:
        finished_at = utc_now_iso()
        conn.execute(
            """
            INSERT INTO job_run (job, market, started_at, finished_at, status, error, created_at)
            VALUES (:job, :market, :started_at, :finished_at, :status, :error, :created_at)
            """,
            {
                "job": job,
                "market": market,
                "started_at": started_at,
                "finished_at": finished_at,
                "status": status,
                "error": error,
                "created_at": finished_at,
            },
        )
        conn.commit()
    finally:
        conn.close()


def _run_logged_step(*, label: str, job: str, market: str | None, fn: Callable[[], Any], db_path=None) -> dict[str, Any]:
    started = utc_now_iso()
    try:
        result = fn()
        _log_job_run(job=job, market=market, started_at=started, status="ok", error=None, db_path=db_path)
        print(f"[ok] {label} market={market}")
        return {"step": label, "job": job, "market": market, "status": "ok", "error": None, "result": result}
    except Exception as e:  # noqa: BLE001 - must not crash whole run
        err = str(e)
        _log_job_run(job=job, market=market, started_at=started, status="failed", error=err, db_path=db_path)
        print(f"[failed] {label} market={market}: {err}")
        return {"step": label, "job": job, "market": market, "status": "failed", "error": err, "result": None}


def run_daily_pipeline(market: str | None = None, db_path=None) -> list[dict[str, Any]]:
    """Run pipeline for one market. fetch_prices/fetch_news log their own job_run rows internally."""
    results: list[dict[str, Any]] = []
    started = utc_now_iso()
    try:
        fetch_result = run_fetch_prices(market=market, db_path=db_path)
        print(f"[ok] fetch_prices market={market}")
        results.append({"step": "fetch_prices", "job": "fetch_prices", "market": market, "status": "ok", "error": None, "result": fetch_result})
    except Exception as e:  # noqa: BLE001
        err = str(e)
        _log_job_run(job="fetch_prices", market=market, started_at=started, status="failed", error=err, db_path=db_path)
        print(f"[failed] fetch_prices market={market}: {err}")
        results.append({"step": "fetch_prices", "job": "fetch_prices", "market": market, "status": "failed", "error": err, "result": None})

    results.append(_run_logged_step(
        label="compute_indicators", job="compute", market=market,
        fn=lambda: run_indicators(market=market, db_path=db_path), db_path=db_path,
    ))

    # fetch_news (logs its own job_run). market-agnostic but run per pipeline invocation.
    started_news = utc_now_iso()
    try:
        news_result = run_fetch_news(db_path=db_path)
        print(f"[ok] fetch_news market={market}")
        results.append({"step": "fetch_news", "job": "fetch_news", "market": market, "status": "ok", "error": None, "result": news_result})
    except Exception as e:  # noqa: BLE001
        err = str(e)
        _log_job_run(job="fetch_news", market=market, started_at=started_news, status="failed", error=err, db_path=db_path)
        print(f"[failed] fetch_news market={market}: {err}")
        results.append({"step": "fetch_news", "job": "fetch_news", "market": market, "status": "failed", "error": err, "result": None})

    results.append(_run_logged_step(
        label="compute_verdicts", job="compute", market=market,
        fn=lambda: run_verdicts(market=market, db_path=db_path), db_path=db_path,
    ))

    # Notify (best-effort; skip if Telegram not configured)
    def notify_step():
        try:
            flushed = flush_held_notifications(db_path=db_path)
        except Exception:
            flushed = 0
        try:
            return {"flushed": flushed, "checks": run_notify_checks(db_path=db_path)}
        except Exception as e:
            # Missing env vars or Telegram error should not fail the whole pipeline.
            return {"flushed": flushed, "skipped": str(e)}
    results.append(_run_logged_step(
        label="notify", job="notify", market=market,
        fn=notify_step, db_path=db_path,
    ))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run daily ETF pipeline (Phase 7+9 scheduler).")
    parser.add_argument("--market", choices=["ASX", "US"], help="Run for one market only (default: ASX then US)")
    args = parser.parse_args()
    load_env()
    setup()  # creates the database on a fresh install; safe to repeat

    markets = [args.market] if args.market else ["ASX", "US"]
    all_results: list[dict[str, Any]] = []
    for m in markets:
        print(f"=== Pipeline start market={m} ===")
        all_results.extend(run_daily_pipeline(market=m))
    failed = [r for r in all_results if r["status"] != "ok"]
    print(f"=== Done. steps={len(all_results)} failed={len(failed)} ===")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
