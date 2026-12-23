# AGENTS.md

Read this first. This repo is currently a planning/spec-only workspace (no application code yet). Follow the build plan in phases; do not invent features or structure beyond what the docs specify.

## Where to look (source of truth)

- `docs/status.md` — what is done, verified commands/results, and the next phase (resume here).
- `docs/setup-guide.md` — local setup + Telegram setup/testing steps.
- `docs/intent.md` — product purpose, scope, principles, open questions.
- `docs/tech-stack.md` — chosen tools/libs and constraints (Python 3.11+, free data only).
- `docs/data-model.md.md` — SQLite schema, config files, data flow, retention rules.
- `docs/verdict-logic.md.md` — scoring, thresholds, target price, edge cases, backtest expectations.
- `docs/ux-design.md` — screens, tone, visual rules, states.
- `docs/notifications-intent.md` — Telegram alert rules/limits.
- `docs/build-plan.md.md` — phased work order and per-phase done-checks.

Note: some doc filenames use a double `.md.md` suffix (see list above); use the real paths.

## How to work

1. Find the current phase in `docs/build-plan.md.md` and work on that phase only.
2. Read only the docs that phase names; ask before inventing anything not in the docs.
3. Write code and `pytest` tests together; run tests and confirm the phase's done-check before calling it done.
4. Summarise what changed and what is next, then stop.

## Commands (uv; see `pyproject.toml`)

- Install/sync env: `uv sync`
- Phase 0 smoke check: `uv run python main.py`
- Phase 1 DB setup/seed (idempotent): `uv run python -m src.db`
- Phase 2 price fetch (network; idempotent): `uv run python -m src.fetch_prices` (`--market ASX|US` optional)
- Phase 3 indicators (idempotent): `uv run python -m src.indicators` (`--market ASX|US` optional)
- Phase 9 news/sentiment (idempotent): `uv run python -m src.fetch_news`
- Phase 4/9 verdicts (idempotent, includes news signal D when news exists): `uv run python -m src.verdict` (`--market ASX|US` optional)
- Phase 5 backtest (writes `docs/backtest-report.md`): `uv run python -m src.backtest`
- Phase 6/9 dashboard: `uv run streamlit run src/dashboard.py`
- Phase 7/9 scheduler (idempotent, per market): `uv run python -m src.scheduler --market ASX|US`
- Phase 8 Telegram notify (env: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`): `uv run python -m src.notify --test|--check-verdicts|--flush-held`
- Phase 11 backup (dated SQLite copy): `uv run python -m src.backup`
- Run tests: `uv run pytest -q`

## Hard rules (from docs; do not drift)

- Decision aid only; the app never places trades or connects to a brokerage.
- Free data sources only. No paid APIs.
- All scoring thresholds live in `config/thresholds.yaml` (never hard-coded). Watchlist seeds from `config/watchlist.yaml`.
- Secrets (Telegram token, API keys) come from environment variables only; never commit to code/config/logs/DB.
- Use adjusted closing prices. Keep each ETF in its own currency (no FX conversion).
- Indicators stay few/simple: 200-day SMA, drawdown, RSI(14). No extra trading indicators.
- Verdict text is calm/plain, no urgency wording; treat output as a decision aid, not financial advice.

## Layout

- `config/` (`thresholds.yaml`, `watchlist.yaml`)
- `src/` (small single-job modules: fetch, indicators, verdict, notify, dashboard; each runnable with tests) — created, code added by phase.
- `tests/` (pytest, one file per module)
- `docs/` (markdown specs listed above)
- `data/` (SQLite + backups; not committed)
- `pyproject.toml` + `uv.lock` (uv-managed deps/env)

## Conventions / gotchas

- Python 3.11+ with type hints. Dates are ISO `YYYY-MM-DD`; times UTC in storage, Sydney time on screen.
- Log each daily step to `job_run` (per data model). Handle failures quietly: retry, fall back to backup source, mark data stale, never crash the whole run.
- Keep raw and computed data separate (see `docs/data-model.md.md`).
- If a doc is silent or docs disagree, stop and ask (do not guess). Record decisions as a short note in the relevant doc's "Open questions" section.
- `data/` and secrets must not be committed. If you add code/tooling, add a `.gitignore` that covers `data/`, venvs, and local secrets.
