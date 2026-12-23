# Data Model

Database design for the app. Purpose is in intent.md. Database choice (SQLite) and libraries are in tech-stack.md, section 5. Scoring rules that fill these tables are in verdict-logic.md.

## 1. Principles

- One SQLite file, created by a setup script.
- Store raw data and computed data separately, so indicators can be recalculated without refetching prices.
- Every table has a created\_at timestamp (UTC).
- Dates are stored as ISO text (YYYY-MM-DD). Prices as decimal numbers, never rounded in storage.
- Secrets (Telegram token, API keys) are never stored in the database.

## 2. Tables

### etf

The watchlist.

- id: integer, primary key.
- ticker: text, unique (e.g. IVV.AX, VOO).
- name: text.
- market: text, ASX or US.
- currency: text, AUD or USD.
- etf\_type: text, broad or narrow.
- active: integer, 1 or 0.
- notify: integer, 1 or 0.

### price\_daily

Raw adjusted prices.

- etf\_id: foreign key to etf.
- date: text.
- open, high, low, close, adj\_close: decimals.
- volume: integer.
- source: text (yfinance or stooq).
- Unique on etf\_id and date.

### indicator\_daily

Computed values per ETF per day.

- etf\_id, date.
- sma\_200: decimal.
- pct\_from\_sma\_200: decimal.
- high\_12m, low\_12m: decimals.
- drawdown\_12m: decimal.
- rsi\_14: decimal.
- Unique on etf\_id and date.

### news\_item

- id: integer, primary key.
- published\_at: text.
- source: text.
- title: text.
- url: text, unique.
- topic: text (war, rates, tariffs, oil, crash, other).
- sentiment: decimal, from minus 1 to plus 1.
- event\_flag: text, nullable (rate\_decision, war, crash, political\_shock).
- market: text, ASX, US or both.

### verdict

One row per ETF per day, kept forever for the History screen.

- etf\_id, date.
- score: integer, 0 to 100.
- verdict: text (invest\_now, invest\_half, wait, not\_enough\_data). UI label for `invest_half` is “Invest a little”. Future intent 2B may add a risk-warning verdict (name/trigger undecided; no auto-trade).
- confidence: integer, 40 to 90.
- target\_price: decimal.
- reason: text.
- signal\_a, signal\_b, signal\_c, signal\_d: integers, the points from each signal.
- stale\_data: integer, 1 or 0.
- Unique on etf\_id and date.

### notification\_log

- id: integer, primary key.
- sent\_at: text.
- etf\_id: nullable.
- trigger: text (verdict\_change, target\_hit, event, fallback, data\_problem).
- message: text.
- status: text (sent, failed, held\_for\_quiet\_hours).
- Used to stop duplicates, see notifications-intent.md.

### settings

Key and value pairs.

- key: text, primary key.
- value: text.
- Examples: monthly\_amount, fallback\_days, risk\_profile (conservative/balanced/growth), quiet\_hours\_start, quiet\_hours\_end, digest\_mode, appearance\_mode (`system` default / `light` / `dark`), theme (legacy).
- Future (intent 12): LLM/agent settings may store non-secret config only (enabled flag, provider name, model id). API keys/tokens remain environment variables only.

### job\_run

- id: integer, primary key.
- job: text (fetch\_prices, compute, fetch\_news, notify).
- market: text.
- started\_at, finished\_at: text.
- status: text (ok, partial, failed).
- error: text, nullable.

## 3. Relationships

- etf has many price\_daily, indicator\_daily and verdict rows.
- news\_item links to ETFs by market and topic, not by a direct key.
- notification\_log points to etf when relevant.

## 4. Indexes

- price\_daily, indicator\_daily and verdict: index on etf\_id and date.
- news\_item: index on published\_at.

## 5. Config file (not in the database)

- thresholds.yaml holds every scoring threshold from verdict-logic.md.
- watchlist.yaml seeds the etf table on first run.

## 6. Retention

- Keep prices and verdicts forever.
- News items older than 12 months can be deleted.
- notification\_log and job\_run older than 6 months can be deleted.

## 7. Daily data flow

1. fetch\_prices writes price\_daily.
2. compute reads price\_daily, writes indicator\_daily.
3. fetch\_news writes news\_item.
4. compute verdicts reads indicators and news, writes verdict (deterministic baseline).
5. notify reads verdict, writes notification\_log, sends Telegram.
6. Each step writes a job\_run row.

Future (intent 12): an optional LLM/agent explanation/sentiment step may run after news/verdict inputs are available; it must not block or replace the baseline verdict and must fall back cleanly when unavailable.

## 8. Backup

- Copy the SQLite file to a dated backup once a week.
- The whole database can be rebuilt from price history, so losing it is annoying, not fatal.

## 9. Open questions

- Do we store the user’s actual holdings and buy dates later? Not in version one.

## Additions (2026-12-24)

- `purchase`: id, etf_id, date, units, price, brokerage, created_at. Entered by the owner; kept even when an ETF is removed.
- `llm_note`: id, etf_id, date, kind, text, model, created_at; unique (etf_id, date, kind). Cache of AI explanations.
- `price_daily` and `indicator_daily` are upserted so revised adjusted closes are picked up (Stooq only fills gaps). An unfinished trading day is not stored.
- Settings keys: monthly_amount, targets (JSON), brokerage_aud, fallback_days, notify_verdict_changes.
