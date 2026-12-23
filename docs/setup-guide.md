# Setup Guide

Practical setup for running the project locally (Phase 0–8). This is a personal decision-aid app; it never places trades and is not financial advice.

## Prerequisites

- Python 3.11+ (repo currently runs with uv-managed env)
- [uv](https://docs.astral.sh/uv/)
- Internet access for price fetching (yfinance/Stooq) and Telegram
- A Telegram account (only if you want alerts)

## 1) Install dependencies

From the repo root:

```bash
cd /home/supermind/Code/the-beautiful-architecture/vigilant-octo
uv sync
```

## 2) Configure watchlist and thresholds

- `config/watchlist.yaml` — ETFs to track (default: `IVV.AX`, `VOO`, `VTI`).
- `config/thresholds.yaml` — all scoring/decision thresholds (do not hard-code thresholds in code).

## 3) Initialize the database

```bash
uv run python -m src.db
```

Creates `data/vigilant_octo.db` and seeds the `etf` table from `config/watchlist.yaml`. Safe to run multiple times.

## 4) Fetch prices and compute verdicts

```bash
uv run python -m src.fetch_prices    # 10y daily prices (yfinance, Stooq fallback)
uv run python -m src.indicators      # SMA200, 12m high/low, drawdown, RSI
uv run python -m src.verdict         # score/verdict/confidence/target/reason
```

Optional market filter for fetch/indicators/verdict: `--market ASX` or `--market US`.

Or run the full daily pipeline (recommended):

```bash
uv run python -m src.scheduler --market ASX
uv run python -m src.scheduler --market US
# or both markets: uv run python -m src.scheduler
```

The scheduler is idempotent and logs each step to `job_run`.

## 5) Run the dashboard

```bash
uv run streamlit run src/dashboard.py
```

Open the local URL shown by Streamlit. Home shows ETF cards; Detail shows reason, target price, charts, and RSI.

## 6) Tests / smoke checks

```bash
uv run python main.py     # Phase 0 smoke check (loads config files)
uv run pytest -q          # full test suite
```

## 7) Telegram notifications (optional, Phase 8)

### Create bot and get credentials

1. In Telegram, open **@BotFather**.
2. Send `/newbot` and follow the prompts.
3. Copy the bot token BotFather gives you (keep it secret; rotate with BotFather if leaked).
4. Open your new bot chat and send it any message (e.g. `hi`).
5. Get your chat ID:

```bash
curl -s "https://api.telegram.org/bot<YOUR_BOT_TOKEN>/getUpdates"
```

Find `"chat":{"id": ...}` in the response.

### Set environment variables (never commit secrets)

```bash
export TELEGRAM_BOT_TOKEN="your-bot-token"
export TELEGRAM_CHAT_ID="your-chat-id"
```

Keep secrets in env vars or a local `.env` you source manually. `.env` is gitignored; do not put secrets in code, YAML config, logs, or the database.

### Send a test message

```bash
uv run python -m src.notify --test
```

Expected: `Test message sent.` and a Telegram message arrives.

### Check verdict-change notifications

```bash
uv run python -m src.notify --check-verdicts
```

This sends only when a verdict changed for an ETF (and dedupes repeated state). Quiet hours (Sydney, default 22:00–07:00) hold messages as `held_for_quiet_hours`.

### Flush held quiet-hours messages

```bash
uv run python -m src.notify --flush-held
```

## 8) Scheduler (daily runs)

Run after each market close (adjust for DST/holidays). Example cron:

```cron
15 17 * * 1-5 cd /path/to/repo && uv run python -m src.scheduler --market ASX
15 17 * * 1-5 cd /path/to/repo && uv run python -m src.scheduler --market US
```

## Troubleshooting

- **`No active ETFs found` / empty dashboard:** run `uv run python -m src.db` then fetch/compute pipeline.
- **Price fetch fails:** rerun; yfinance is primary and Stooq is fallback. Check network access.
- **`Not enough data` verdict:** ETF needs at least 250 trading days of history.
- **Telegram test fails:** confirm env vars are set in the same shell, bot token is valid, and you sent the bot a first message.
- **No verdict-change notification:** notifier only sends on verdict changes; first run may have no previous verdict to compare.

## Safety / rules

- Decision aid only, not financial advice.
- The app never places trades or connects to a brokerage.
- Free data sources only.
- Secrets stay in environment variables.
