# vigilant-octo

Personal, single-user decision aid for long-term (5–10 year) ETF investing (ASX/US). It produces a target entry price, a verdict (`invest now` / `invest a little` (small amount) / `wait`), and a confidence level using free data only. **Decision aid, not financial advice. The app never places trades.**

This repo is being built in phases. See `docs/build-plan.md.md` for the plan and `AGENTS.md` for agent working rules.

## Status

- Phase 0 (skeleton): runnable entrypoint + config loading.
- Phase 1 (database): SQLite schema created + watchlist seeded.
- Phase 2 (price fetching): yfinance fetch with Stooq fallback, adjusted prices stored, `job_run` logged (idempotent).
- Phase 3 (indicators): 200DMA, % from 200DMA, 12m high/low, drawdown, RSI(14) stored in `indicator_daily` (idempotent).
- Phase 4 (verdict engine, no news): score/verdict/confidence/target/reason from signals A–C (config thresholds), saved to `verdict` (idempotent).
- Phase 5 (backtest): replay + plain-monthly comparison report at `docs/backtest-report.md` (threshold tuning decision pending owner review).
- Phase 6 (dashboard): Streamlit Home + ETF Detail (charts/RSI/reason/target).
- Phase 7 (scheduler): daily pipeline runner (`fetch -> indicators -> news -> verdict -> notify` best-effort) per market with per-step job_run logging/failure handling.
- Phase 8 (Telegram alerts): verdict-change notifications with dedupe + Sydney quiet-hours hold/flush; test message command.
- Phase 9 (news/sentiment): RSS news fetch + VADER sentiment + event flags; Signal D nudges score (max +/-10); News screen/panel in dashboard.
- Phase 10 (polish): first-run setup wizard, History/Settings screens, refresh/empty/error states; fresh install can be set up end-to-end from the UI.

## Setup

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

## Run

```bash
# Phase 0: skeleton smoke check
uv run python main.py

# Phase 1: create DB/tables and seed ETFs (idempotent)
uv run python -m src.db

# Phase 2: fetch 10y daily prices (yfinance, Stooq fallback; idempotent)
uv run python -m src.fetch_prices
# optional: --market ASX|US

# Phase 3: compute indicators from stored prices (idempotent)
uv run python -m src.indicators
# optional: --market ASX|US

# Phase 9: fetch RSS news + sentiment (idempotent)
uv run python -m src.fetch_news

# Phase 4/9: compute/store latest verdicts (includes news signal D when news exists)
uv run python -m src.verdict
# optional: --market ASX|US

# Phase 5: backtest (writes docs/backtest-report.md)
uv run python -m src.backtest

# Phase 6: dashboard
uv run streamlit run src/dashboard.py

# Phase 7: run daily pipeline (per market; idempotent)
uv run python -m src.scheduler --market US
uv run python -m src.scheduler --market ASX
# or both: uv run python -m src.scheduler

# Phase 8: Telegram notifications (requires TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)
uv run python -m src.notify --test
uv run python -m src.notify --check-verdicts
uv run python -m src.notify --flush-held

# Phase 11: backup DB (dated copy)
uv run python -m src.backup
```

Phase 0 expected: prints a hello message and confirms `config/thresholds.yaml` and `config/watchlist.yaml` loaded.
Phase 1 expected: creates `data/vigilant_octo.db`, prints the 8 tables, and seeds ETFs from `config/watchlist.yaml` (second run inserts 0).

## Tests

```bash
uv run pytest -q
```

## Config

- `config/watchlist.yaml` — ETFs to track (seeds the DB).
- `config/thresholds.yaml` — all scoring/decision thresholds (never hard-code thresholds).
- `config/news_feeds.yaml` — RSS feeds for news/sentiment (free sources only).

Secrets (e.g. Telegram token) must come from environment variables, not files in the repo.

## Docs

- `docs/setup-guide.md`
- `docs/status.md`
- `docs/intent.md`
- `docs/tech-stack.md`
- `docs/data-model.md.md`
- `docs/verdict-logic.md.md`
- `docs/ux-design.md`
- `docs/notifications-intent.md`
- `docs/build-plan.md.md`

## Daily use

`scripts/start.sh` (or `scripts/start.sh --update` to fetch new data first), then press **Update data**. "This month" suggests what to buy; record purchases there. Alerts and AI explanations are optional: see `docs/setup-guide.md` section 10.
