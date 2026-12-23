# AGENTS.md

Personal ETF decision aid (ASX/US): Python, SQLite, Streamlit, Telegram. Build-plan phases 0–10 plus a monthly plan and optional AI explanations exist; Phase 11 (hosting) is not deployed.

## Source of truth

- Resume from `docs/status.md`; update it when a phase completes. Phases and done-checks: `docs/build-plan.md.md`.
- Specs in `docs/`: `intent.md`, `tech-stack.md`, `data-model.md.md`, `verdict-logic.md.md`, `ux-design.md`, `notifications-intent.md`, `setup-guide.md`. Some really end in `.md.md`.
- Owner is an Australian investor and a beginner: explain every term on screen (`src/glossary.py`). The monthly plan always invests; signals only tilt it.
- Not built: single-company analysis, 0–100% invest score, deepagents.

## Working rules

- Work on one phase/task at a time; write `pytest` tests with the code; then summarise and stop.
- If docs are silent or disagree on intended behaviour, ask. Record decisions under the relevant doc's "Open questions".

## Commands

- `uv sync`
- All tests: `uv run pytest -q`. One test: `uv run pytest tests/test_verdict.py -q -k <name>`. No linter, type checker or CI is configured.
- Modules run as `uv run python -m src.<name>`: `db`, `fetch_prices`, `indicators`, `fetch_news`, `verdict`, `scheduler`, `notify`, `backup`, `backtest`.
- `fetch_prices`, `indicators`, `verdict`, `scheduler` accept `--market ASX|US`.
- Dashboard: `uv run streamlit run src/dashboard.py`
- `main.py` is only the Phase 0 config-loading smoke check; `src/scheduler.py` is the pipeline (prices → indicators → news → verdicts → notify).

## Side effects to avoid

- Without `db_path`, functions use the real `data/vigilant_octo.db`. Tests must pass a `tmp_path` DB and monkeypatch network and Telegram calls (including the scheduler's news and notify steps).
- The `scheduler`, `notify` and dashboard entry points load `.env`, so running them can send real Telegram messages and use the AI key. `notify --dry-run` sends and records nothing.
- `backtest` needs network and overwrites the tracked `docs/backtest-report.md`.

## Data gotchas

- No migrations: schema is `CREATE TABLE IF NOT EXISTS` in `src/db.py`. Changing a column or `CHECK` list (verdict, job, trigger) does not affect existing DBs.
- Prices, indicators and verdicts are upserted; Stooq never overwrites, and today's bar is dropped until the market closes.
- `purchase` rows are the owner's tax records; never delete them in cleanup code.
- `watchlist.yaml` only inserts new tickers; editing or removing an entry does not change existing DB rows.
- Per-ETF fetch failures do not raise: the scheduler can print `[ok] fetch_prices` while `job_run` says `partial`/`failed`.

## Hard rules

- Decision aid only: never place trades or connect to a brokerage. Verdict text stays calm and plain, with no urgency wording.
- Free data sources only; no paid APIs.
- Scoring thresholds belong in `config/thresholds.yaml`, not code.
- Secrets come from env vars only; never in code, config, logs or DB. `opencode.jsonc` denies reading `.env`; do not work around it.
- Use adjusted closes; keep each ETF in its own currency (no FX).
- The AI layer (`src/llm.py`) only explains: it never changes numbers and never receives holdings or amounts.
- Indicators stay at 200-day SMA, drawdown, RSI(14).
- Dates are ISO `YYYY-MM-DD`; store times in UTC, show Sydney time.
- Log daily steps to `job_run`; a failing step must not crash the whole run.

## Tooling

- The `developing-with-streamlit` skill under `.agents/` and `.claude/` is a symlink into `.venv/lib/python3.14/`; it is broken until `uv sync`, or if the venv uses another Python version.
