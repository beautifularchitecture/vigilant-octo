# Build Plan

Build the app in small phases, one at a time. Each phase has a goal, tasks, and a done-check. Do not start a phase until the previous done-check passes. Purpose is in intent.md. Stack is in tech-stack.md. Tables are in data-model.md. Scoring is in verdict-logic.md. Screens are in ux-design.md. Alerts are in notifications-intent.md.

## Rules for the AI building this

- Read only the docs a phase names. Ask before inventing anything not in the docs.
- Keep every threshold in thresholds.yaml, never hard-coded.
- Write pytest tests with each phase.
- Never store secrets in code. Use environment variables.
- The app never places trades.

## Phase 0: Project skeleton

- Goal: an empty project that runs.
- Tasks: folder layout, `uv` project setup (`pyproject.toml` + lockfile), config folder with thresholds.yaml and watchlist.yaml, a README with run steps.
- Docs: tech-stack.md sections 1 and 5.
- Done when: `uv run python main.py` prints a hello message and loads both config files.

## Phase 1: Database

- Goal: all tables exist.
- Tasks: setup script that creates the SQLite file and tables, seeds the etf table from the watchlist.
- Docs: data-model.md.
- Done when: the script runs twice without errors and the tables match the doc.

## Phase 2: Price fetching

- Goal: ten years of prices stored for each ETF.
- Tasks: fetch with yfinance, fall back to Stooq, store adjusted prices, log each run in job\_run.
- Docs: tech-stack.md section 2, data-model.md sections 2 and 7.
- Done when: IVV.AX and VOO each have about 2,500 rows and a re-run adds no duplicates.

## Phase 3: Indicators

- Goal: daily indicator rows.
- Tasks: 200-day average, distance from it, 12-month high and low, drawdown, 14-day RSI.
- Docs: verdict-logic.md sections 2 and 3.
- Done when: tests match hand-checked values for one ETF on three sample dates.

## Phase 4: Verdict engine, without news

- Goal: score, verdict, confidence, target price and reason for every ETF.
- Tasks: signals A to C, thresholds from config, target price rule, 30-day fallback, edge cases.
- Docs: verdict-logic.md sections 3, 4, 5, 7, 8, 9 and 10.
- Done when: tests cover every threshold boundary and verdicts are saved to the verdict table.

## Phase 5: Backtest

- Goal: evidence the rules behave sensibly.
- Tasks: replay 10 years including 2008, 2020 and 2022, and compare against plain monthly buying.
- Docs: verdict-logic.md section 11.
- Done when: a short report exists. Tune thresholds here, before adding more features.

## Phase 6: Dashboard, first version

- Goal: see real verdicts on screen.
- Tasks: Streamlit app with the sidebar, Home cards, ETF Detail with price chart, 200-day line, drawdown chart and RSI gauge. Apply fonts and colours.
- Docs: ux-design.md sections 1 to 8.
- Done when: Home shows a card per ETF and Detail shows the reason and target price.

## Phase 7: Scheduler

- Goal: the app updates itself.
- Tasks: daily job after each market close, run steps in the order of the data flow, handle failures.
- Docs: tech-stack.md section 6, data-model.md section 7.
- Done when: two days of unattended runs produce correct rows and job\_run entries.

## Phase 8: Telegram alerts

- Goal: useful messages on the phone.
- Tasks: bot setup, send function, triggers, duplicate protection, quiet hours, test message.
- Docs: notifications-intent.md.
- Done when: a verdict change sends exactly one message and quiet hours hold it until morning.

## Phase 9: News and sentiment

- Goal: news adjusts confidence a little.
- Tasks: RSS fetching, sentiment scoring, event flags, signal D, news panel and News screen.
- Docs: tech-stack.md section 3, verdict-logic.md sections 3 and 6.
- Done when: a test with a fake crash headline and an 8% drop raises a broad ETF’s score by at most 10 points.

## Phase 10: Polish

- Goal: setup, history and settings feel finished.
- Tasks: first-time setup flow, History screen, Settings screen, empty, loading and error states, accessibility checks.
- Docs: ux-design.md sections 2, 9, 10, 12 to 16.
- Done when: a fresh install can be set up end to end without touching the code.

## Phase 11: Hosting, optional

- Goal: run it somewhere always on.
- Tasks: choose a free option, move secrets safely, weekly database backup.
- Docs: tech-stack.md sections 10, data-model.md section 8.
- Done when: the daily job runs without your laptop being on.

## Planned intent additions (needs spec decisions before scheduling)

- **2B risk warning / reduce-risk status:** define triggers, scope, wording, data model/verdict value, UI, and alert behavior. No auto-trades.
- **3B detailed reason:** define reason structure (per-signal/tradeoff) and update verdict reason + detail UI.
- **Appearance mode:** add `System` (default) / `Light` / `Dark` setting and apply across dashboard.
- **Optional LLM/agent layer:** deepagents + provider abstraction, OpenRouter-first env config, advisory explanations/news-risk summary; deterministic baseline remains.
- **Invest % (0–100%) idea (undecided):** decide 3-tier+label vs 0–100% model; if 0–100%, define formula + backtest objective/risk constraints.

## Order at a glance

Skeleton, database, prices, indicators, verdicts, backtest, dashboard, scheduler, Telegram, news, polish, hosting. News comes late on purpose, because it is the weakest signal and the app should already work without it.

## Open questions

- Which free host, if any, for phase 11?
- Does the backtest result change any thresholds before phase 6?
- Intent 1 undecided: keep 3-tier verdicts with “Invest a little” label vs 0–100% invest recommendation model.
- Intent 2B details undecided: triggers/scope/wording for “reduce risk / consider selling”.
- Intent 12 scope undecided: which LLM tasks ship first and what provider/config interface to standardize.
