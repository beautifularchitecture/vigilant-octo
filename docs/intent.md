# Intent

This is the top-level document. Read this first. Details live in linked files, so open them only when you need them. Technical detail is in tech-stack.md.

## 1. Purpose

A personal tool that helps me invest in ETFs for the long term (5 to 10 years, no plan to sell). It tells me when a good time to add money is, at what price, and how confident it is.

## 2. Scope

- Instruments: ETFs only, on the ASX (e.g. IVV.AX) and US markets (e.g. VOO, VTI).
- Single user, personal use.
- Free data sources only.
- Not a trading tool. No intraday signals, no single stocks.

Tools and data sources: see tech-stack.md, sections 2 and 3.

## 3. Outputs

The app produces these things.

1. Target entry price per ETF: the level where I would be happy to buy.
2. Verdict per ETF: invest now, invest half, or wait, with a confidence percentage.
3. Plain "why" explanation for every verdict: why this status (and why not the others in plain terms), which signals drove it, and what would change the verdict.
4. Optional allocation suggestion (when I enter an amount to invest): a simple split/ratio across watched ETFs based on a chosen long-term risk profile and each ETF's role (for example broad vs narrow). It shows suggested amounts as a decision aid only, not financial advice.

How the price and verdict are calculated: see tech-stack.md, section 4. The allocation suggestion uses simple, transparent rules (see section 4 and open questions).

## 4. Guiding principles

- Long horizon beats timing. I do not need to optimise every penny. Good confidence is enough.
- Keep signals few and simple: trend (200-day average), drawdown from the high, and an overheated gauge. Skip short-term trading charts.
- Waiting can backfire. If no dip comes within 30 days, the regular monthly buy goes ahead.
- Allocation suggestions stay simple and transparent: based on long-term growth/risk preference and ETF role/diversification, not on predictions. No leverage, no short-term trading.
- Explanations must be plain and specific: show why the status was chosen (including why wait / why invest half / why not full amount now) and the main tradeoff.
- Decision aid, not financial advice. I make the final call.

## 5. How news is used

- News is a nudge, not a trigger.
- For broad, diversified ETFs, a big negative event (war, political shock, market crash) combined with a price drop raises the invest confidence, because such dips have historically recovered.
- Sector or single-country ETFs get less of this boost, since recovery can take far longer.
- Extreme euphoria lowers confidence.

News sources and sentiment tools: see tech-stack.md, section 3.

## 6. Cadence

Checked on a regular schedule, such as once a day after each market closes. Not real-time.

Scheduling and notifications: see tech-stack.md, sections 6 and 8.

## 7. How I see it

A simple dashboard showing a price line with the 200-day average, a drawdown chart, the target price, the verdict and a short news panel. Optional alert when the verdict changes.

Interface details: see tech-stack.md, section 7.

## 8. Success looks like

- I can open it and know in under a minute whether to invest now, invest half, or wait.
- Each verdict comes with a plain reason I can understand.
- Backtests on 10+ years of history show the rules behave sensibly.

Testing approach: see tech-stack.md, section 10.

## 9. Known limits

- Free data can be delayed or patchy.
- News sentiment is a weak signal.
- No one can predict recovery time after a crash.

Full list: see tech-stack.md, section 11.

## 10. Open questions

- Which ETFs go on the first watchlist?
- Fixed monthly amount, or varied by verdict?
- How should allocation be suggested (simple risk profiles like conservative/balanced/growth, and how should broad vs narrow ETFs be weighted)?
- Why "invest half" vs a percentage? Should the app suggest an invest percentage (e.g. 0-100%) optimised for best 5–10 year outcome instead of three tiers? If so, what objective/risk constraints and what backtest proves it is better (must remain simple and not financial advice)?
- Should the app ever show a "sell / reduce risk" warning/status when there is major downside risk or a known negative event? Current scope is long-term buy/hold (no plan to sell, not a trading tool). If added, define exact triggers, wording (warning vs sell), and how it avoids becoming trading advice.
- Local only, or hosted later?

## 11. Related documents

- tech-stack.md: tools, libraries and data sources.
- verdict-logic.md: scoring rules, thresholds and target price.
- data-model.md: database tables and daily data flow.
- ux-design.md: screens, look and feel, setup, empty and error states.
- notifications-intent.md: Telegram alerts, triggers and quiet hours.
- build-plan.md: phased steps for building the app with AI.
