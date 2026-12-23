# AGENTS.md

Read this file first. It tells an AI coding agent how to work on this project. Keep it short and open other docs only when a task needs them.

## What this project is

A personal, single-user app for long-term (5 to 10 year) ETF investing on ASX and US markets. It gives a target entry price, a verdict (invest now, invest half, wait) and a confidence level, using free data only. Full purpose: intent.md.

## Where to look

- Purpose and principles: intent.md.
- Tools, libraries and data sources: tech-stack.md.
- Database tables and daily data flow: data-model.md.
- Scoring rules, thresholds and target price: verdict-logic.md.
- Screens, fonts, colours, empty and error states: ux-design.md.
- Alerts through Telegram: notifications-intent.md.
- Order of work: build-plan.md.

## How to work

1. Find the current phase in build-plan.md. Work on that phase only.
2. Read only the docs that phase names.
3. Write the code and its pytest tests together.
4. Run the tests and check the phase’s done-check before saying it is finished.
5. Summarise what changed and what is next. Then stop and wait.

## Hard rules

- The app never places trades or connects to a brokerage.
- Free data sources only. No paid APIs.
- All scoring thresholds live in thresholds.yaml. Never hard-code them.
- Secrets (Telegram token, API keys) come from environment variables. Never put them in code, config files in the repository, logs or the database.
- Use adjusted closing prices. Keep each ETF in its own currency.
- Do not add features, tables or screens that the docs do not describe. Ask first.
- Keep indicators few and simple: 200-day average, drawdown, RSI. No extra trading indicators.
- Verdict text is calm and plain. No urgency wording. Always treat output as a decision aid, not financial advice.

## Code conventions

- Python 3.11 or newer, with type hints.
- Small modules with one job: fetch, indicators, verdict, notify, dashboard.
- Each module can run on its own and has tests.
- Dates are ISO text, times are UTC in storage and Sydney time on screen.
- Log each daily step to the job\_run table.
- Handle failures quietly: retry, fall back to the backup source, mark data stale, never crash the whole run.

## Project layout

- config/: thresholds.yaml and watchlist.yaml.
- src/: the modules above.
- tests/: pytest tests, one file per module.
- docs/: the markdown documents listed above.
- data/: the SQLite file and backups. Not committed to version control.

## When something is unclear

- If a doc is silent or two docs disagree, stop and ask. Do not guess.
- If a threshold looks wrong, say so with evidence from the backtest, and let the owner change it.
- Record any decision made along the way as a short note in the relevant doc’s open questions section.

## Definition of done for any task

- Tests pass.
- The phase’s done-check in build-plan.md is met.
- No secrets or hard-coded thresholds.
- Docs still match the code. Update them if they do not.
