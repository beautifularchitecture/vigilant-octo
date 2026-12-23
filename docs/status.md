# Status

Living record of what is implemented and what comes next. Update this when a phase is completed.

## Current state

- **Current phase:** Phase 11 prepared (hosting artifacts in repo). **Deployment still required for done-check.** (Backtest tuning decision still pending owner review.)
- Repo now includes DB, price fetch, indicators, verdict engine (with news signal D), backtest report, Streamlit dashboard (setup/history/settings), scheduler, Telegram notifications, RSS news/sentiment, and backup/hosting docs.
- New intent additions (docs/intent.md 11-13) have been propagated into docs (UX/verdict/notifications/data-model/tech-stack/build-plan) as intent notes; implementation still needs spec decisions.
- Date of this update: 2026-12-23.

## Completed phases

### Phase 0 — Project skeleton (done)
- uv-managed project (`pyproject.toml`, `uv.lock`, `.venv` via `uv sync`).
- Layout: `config/`, `src/`, `tests/`, `docs/`, `data/` (`.gitignore` covers DB/venvs/.env).
- Config: `config/thresholds.yaml` (starting values from `docs/verdict-logic.md.md`), `config/watchlist.yaml` (CBA.AX, IVV.AX, VAS.AX, VOO, VTI).
- Entrypoint: `main.py` loads both config files and prints hello.
- Done-check: `uv run python main.py` passes; smoke tests pass.

### Phase 1 — Database (done)
- `src/db.py` creates `data/vigilant_octo.db` and all 8 tables from `docs/data-model.md.md` (`etf`, `price_daily`, `indicator_daily`, `news_item`, `verdict`, `notification_log`, `settings`, `job_run`) with documented uniques/indexes and `created_at` (UTC ISO) on every table.
- Seeds `etf` from `config/watchlist.yaml` (idempotent, `INSERT OR IGNORE` on ticker).
- Done-check: `uv run python -m src.db` run twice without errors; second run inserts 0; tables match doc.

### Phase 2 — Price fetching (done)
- `src/fetch_prices.py` fetches 10y daily prices via `yfinance` (primary), falls back to Stooq on failure/empty; stores adjusted prices in `price_daily` (idempotent on `etf_id,date`); logs one `job_run` per market (`fetch_prices`).
- Deps added: `yfinance`, `pandas`, `requests`.
- Real run result (2026-12-23): IVV.AX 2528 rows, VOO 2511, VTI 2511 (yfinance). Re-run inserted 0 for all. `job_run` rows logged (ASX/US, ok).
- Gotcha: Stooq fallback has no separate adjusted-close field; module stores Stooq `Close` as `adj_close` and records `source='stooq'` (best-effort fallback).

### Phase 3 — Indicators (done)
- `src/indicators.py` computes/stores `indicator_daily` from `price_daily` (adjusted close), idempotent.
- Indicators: `sma_200` (200-trading-day), `pct_from_sma_200` (%), `high_12m`/`low_12m` (252-trading-day rolling), `drawdown_12m` (%; negative when below high), `rsi_14` (Wilder).
- Done-check: tests match hand-checked values for one ETF on 3 sample dates (`tests/test_indicators.py`). Real run inserted 2528/2511/2511 rows; re-run inserted 0.

### Phase 4 — Verdict engine, no news (done)
- `src/verdict.py` computes score/verdict/confidence/target price/reason from signals A–C using `config/thresholds.yaml` (signal D = 0/neutral until Phase 9). Saves to `verdict` (idempotent).
- Handles edge cases: <250 trading days => `not_enough_data`; stale data (>3 days) reduces confidence and marks reason; if price below every target candidate => verdict forced to `invest_now`; 30-day wait/invest_half fallback note appended to reason.
- Done-check: `tests/test_verdict.py` covers every threshold boundary + target/fallback/edge cases + DB save. Real run saved verdicts (IVV.AX wait 30/65%, VOO invest_half 50/90%, VTI invest_half 50/90%); re-run inserted 0.

### Phase 5 — Backtest (done)
- `src/backtest.py` replays verdict logic on monthly buy dates vs plain monthly buying ($1000/month, first trading day). Uninvested cash held at 0% (conservative). Uses adjusted closes from DB; also fetches VTI 2007+ proxy for 2008 coverage.
- Report: `docs/backtest-report.md`.
- Result (evidence): strategy had lower average cost in all windows but lower total value (cash drag in bull markets). No thresholds changed; owner should decide on tuning before Phase 6.
- Done-check: `uv run python -m src.backtest` produced report; `tests/test_backtest.py` passes.

### Phase 6 — Dashboard, first version (done)
- `src/dashboard.py` (Streamlit) + `.streamlit/config.toml` theme. Sidebar nav (Home/News/History/Settings; non-Home pages are placeholders for later phases).
- Home: cards per ETF (ticker, price, verdict badge, confidence, target entry), sorted by verdict; top bar shows last-updated/market dates; optional amount-to-invest split suggestion (simple transparent weights, decision aid only).
- ETF Detail: header, verdict+reason, target price + gap, price chart with 200DMA + target line (1Y/5Y/10Y/Max), drawdown chart, RSI gauge, disclaimer. News panel placeholder (Phase 9).
- Done-check: `uv run python -m py_compile src/dashboard.py` passes; data load verified against real DB; `uv run streamlit run src/dashboard.py --server.headless true` starts. Home renders a card per ETF and Detail shows reason + target price.

### Phase 7 — Scheduler (done)
- `src/scheduler.py` runs daily pipeline per market in data-flow order: `fetch_prices` -> `compute` (indicators) -> `compute` (verdicts). Per-step job_run logging; failures captured per step (no whole-run crash).
- Cron examples (Linux): run after ASX/US closes (adjust for DST/holidays manually). Example:
  - `15 17 * * 1-5 cd /path/to/repo && uv run python -m src.scheduler --market ASX`
  - `15 17 * * 1-5 cd /path/to/repo && uv run python -m src.scheduler --market US`
- Done-check (simulated 2 unattended runs): ran `uv run python -m src.scheduler --market US` twice; both succeeded, rows idempotent (inserted 0), job_run entries recorded for both runs (fetch_prices+compute+compute per run).

### Phase 8 — Telegram alerts (done)
- `src/notify.py`: Telegram send via Bot API (`requests`), secrets from env only (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`). Verdict-change trigger checks latest vs previous verdict per ETF; dedupe via `notification_log` (same state key not resent). Quiet hours (Sydney, default 22:00–07:00) hold messages as `held_for_quiet_hours`; `--flush-held` sends when outside quiet hours. `--test` sends a test message.
- Done-check: tests confirm verdict change sends exactly one message and quiet hours hold then flush (`tests/test_notify.py`).
- Note: other triggers from intent (target hit, event, fallback, data_problem) are not wired yet; verdict-change is implemented/tested.

### Phase 9 — News and sentiment (done)
- `config/news_feeds.yaml` + `src/fetch_news.py`: RSS fetch via `feedparser`, VADER sentiment per headline, keyword topic/event-flag rules, stored in `news_item` (idempotent by URL). `job_run` logged.
- `src/verdict.py`: Signal D now uses recent (7-day) news for the ETF market/both. Broad negative event + drawdown >= 8% gives +10; euphoria (positive sentiment + RSI>70) gives -10; narrow ETF gets no positive boost; adjustment clamped to +/-10. When news table has data but no recent relevant news, confidence gets the missing-news penalty per spec; when no news has ever been fetched, no penalty (news module inactive).
- `src/scheduler.py`: pipeline order now `fetch_prices -> compute_indicators -> fetch_news -> compute_verdicts`.
- Dashboard: News screen and ETF detail news panel show recent headlines/sentiment/flags.
- Done-check: `tests/test_news.py` proves fake crash/major-negative event + 8% drop raises a broad ETF score by exactly 10 (and <=10 cap); no boost for narrow ETF; no drop => no boost. Also feed storage idempotent. Full suite passes.
- Real smoke: `uv run python -m src.fetch_news` inserted 46 items (status ok).

### Phase 10 — Polish (done)
- `src/dashboard.py`: first-time setup wizard (quick picks/custom ETF, monthly amount/fallback/risk profile, Telegram test-with-session-only credentials, load-history pipeline button). Home/Detail empty+error states, stale-data tag, Refresh button, History screen (table + verdict-vs-price chart), Settings screen (watchlist add/remove with confirm, preferences, reopen setup). Secrets are never stored in DB.
- `src/db.py`: small helpers (`ensure_db`, settings get/set, upsert/deactivate ETF) used by UI.
- Done-check (end-to-end fresh install, no code edits): fresh temp DB + UI-equivalent setup path (`upsert_etf` + settings + `run_fetch_prices/run_indicators/run_verdicts`) produced a stored verdict for VOO (`invest_half`, 90%). `uv run pytest -q` => 71 passed (plus 2 third-party vaderSentiment DeprecationWarnings).

### Phase 11 — Hosting (prepared, deployment needed)
- `src/backup.py`: dated SQLite backup using SQLite online backup API (`uv run python -m src.backup`). Test: `tests/test_backup.py`.
- `docs/setup-guide.md`: hosting recommendation (Oracle Always Free / any always-on Linux VM), cron examples (ASX/US + weekly backup), secret-handling rules.
- Secrets remain env-only (`.env` example provided; `.env` gitignored; OpenCode permission denies reading `.env`).
- Done-check NOT fully verifiable here: “daily job runs without your laptop being on” requires deploying to an always-on host and confirming cron runs.

## How to run / verify

```bash
uv sync
uv run pytest -q                  # full test suite (72 passed at Phase 11 prep)
uv run python main.py             # Phase 0 smoke
uv run python -m src.db           # Phase 1 DB setup/seed (idempotent)
uv run python -m src.fetch_prices # Phase 2 fetch (network, idempotent) [--market ASX|US]
uv run python -m src.indicators   # Phase 3 indicators (idempotent) [--market ASX|US]
uv run python -m src.fetch_news   # Phase 9 RSS news+sentiment (idempotent)
uv run python -m src.verdict      # Phase 4/9 verdicts incl. news signal D (idempotent) [--market ASX|US]
uv run python -m src.backtest     # Phase 5 backtest -> docs/backtest-report.md (network for 2008 proxy)
uv run streamlit run src/dashboard.py  # Phase 6/9 dashboard
uv run python -m src.scheduler --market ASX|US  # Phase 7/9 daily pipeline
# Phase 8 notify (needs TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)
uv run python -m src.notify --test
uv run python -m src.notify --check-verdicts
uv run python -m src.notify --flush-held
# Phase 11 backup
uv run python -m src.backup
```

## Key implementation choices / gotchas

- Thresholds live in `config/thresholds.yaml`; do not hard-code.
- Indicator units: `pct_from_sma_200` and `drawdown_12m` are percentages; drawdown is negative when below high (e.g. `-10.0` = 10% below). 12-month window = 252 trading days.
- Signal A/B/C boundary behavior is locked by `tests/test_verdict.py` (explicit edge cases).
- News/sentiment (signal D) not implemented yet; confidence penalty for “news missing” not applied in Phase 4.
- Data files (`data/*.db`) and secrets are gitignored; do not commit.

## Next steps (resume here)

1. **Review backtest / threshold tuning (owner decision)**: `docs/backtest-report.md` shows lower avg cost but lower total value vs plain monthly buying (cash drag). If you want to tune `config/thresholds.yaml`, re-run `uv run python -m src.backtest`.
2. **Phase 11 — Hosting (optional)** (`docs/build-plan.md.md`): choose a free option, move secrets safely, weekly DB backup. Read: `docs/tech-stack.md` section 10, `docs/data-model.md.md` section 8.
3. **New intent spec decisions before implementation**:
   - Intent 1 (undecided): keep 3-tier verdicts with "Invest a little" label and optional % label, or move to transparent 0–100% model (needs formula + 5–10y backtest objective/risk constraints).
   - Intent 2B (direction chosen): define "reduce risk / consider selling" triggers/scope/wording and how it fits long-term strategy (no auto-trades).
   - Intent 3B (direction chosen): define detailed "why this status" UI/reason structure.
   - Intent 12: define deepagents/provider interface, OpenRouter env config, first LLM tasks, and fallback/eval rules.
   - Intent 13: implement appearance mode (`System` default/Light/Dark) when picked up.
4. **Optional enhancement**: tune remaining Telegram trigger rules/digest defaults as needed (triggers are wired in code; scheduler notify step is best-effort).

## Open decisions (see docs)

- `docs/intent.md`: allocation suggestion weights/risk profiles; watchlist; fixed vs verdict-scaled amount; local vs hosted; 0–100% model choice; 2B trigger details; 3B structure; LLM scope.
- `docs/verdict-logic.md.md`: ASX vs US thresholds; monthly amount scaling; allocation-weight rules; intent 1/2B/3B/12 details.
- `docs/build-plan.md.md`: does backtest change thresholds before Phase 6? which free host for Phase 11? intent 1/2B/12 scope.
