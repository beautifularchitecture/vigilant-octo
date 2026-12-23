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
2. Verdict per ETF: invest now, invest a little (small amount / partial buy), or wait, with a confidence percentage.
3. Plain "why" explanation for every verdict: why this status was chosen (including why wait / why invest half / why invest now), which signals drove it, and what would change the verdict.
4. Optional allocation suggestion (when I enter an amount to invest): a simple split/ratio across watched ETFs based on a chosen long-term risk profile and each ETF's role (for example broad vs narrow). It shows suggested amounts as a decision aid only, not financial advice.

How the price and verdict are calculated: see tech-stack.md, section 4. The allocation suggestion uses simple, transparent rules (see section 4 and open questions).

## 4. Guiding principles

- Long horizon beats timing. I do not need to optimise every penny. Good confidence is enough.
- Keep signals few and simple: trend (200-day average), drawdown from the high, and an overheated gauge. Skip short-term trading charts.
- Waiting can backfire. If no dip comes within 30 days, the regular monthly buy goes ahead.
- Allocation suggestions stay simple and transparent: based on long-term growth/risk preference and ETF role/diversification, not on predictions. No leverage, no short-term trading.
- Explanations must be plain and specific: show why the status was chosen and the main tradeoff.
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
- Local only, or hosted later?
- Owner context (2026-12-24): Australian tax resident; invests about A$1,000–5,000 a month, varying.
- Decided (2026-12-24): CBA.AX removed from the default watchlist, as it is a single stock.
- Undecided (2026-12-24): mostly ETFs, but the owner may consider individual stocks (e.g. TSMC, CBA). This conflicts with section 2 ("no single stocks"), which stays in force until stock-specific rules are defined. The ETF verdict rules must not be applied to stocks.
- Decided (2026-12-24, owner delegated): the home screen is a monthly plan in A$ that invests the full amount and records purchases. Default mix VAS.AX 40 / VGS.AX 60, editable; IVV.AX, VOO, VTI are watch-only.
- Decided (2026-12-24): AI layer uses LangChain with any OpenAI-compatible provider (OpenRouter `openrouter/free` by default), not deepagents. It explains only, and never receives holdings or amounts.
- Decided (2026-12-24): the risk warning is "worth reviewing", never "sell". Invest-percentage (0-100%) is not built; the backtest gives no basis for it.
- Decided (2026-12-24, owner asked): a Discover screen scans the ASX ETFs in `config/discover.yaml`. It orders by fit with the plan, not by price signal, and never ranks by expected return. Unchecked fees show as "check provider".

## 11. Intent additions (2026-12-23 07:40:07 UTC)

- **Explain status clearly:** every status must explain why it was chosen, including why wait / why invest half / why invest now.
- **Explain "invest half" (label: "Invest a little"):** means invest only a small amount (partial buy), not full now and not wait completely. Show why this small amount was suggested. Keep logic/meaning the same (no major change); only wording is clearer. Evaluate a transparent invest-percentage recommendation (0–100%) optimised for best 5–10 year outcome, backed by backtest evidence and clear risk constraints (decision aid, not financial advice).
- **Long-term with downside-risk warning:** intention remains long-term (5–10 years), but if there is meaningful risk or a known reason price is likely to go down, surface a clear risk warning. Define whether this is a warning or a "reduce risk/sell" status, with explicit triggers and wording that does not become trading advice or place trades.

## 12. Intent additions (2026-12-23 08:02:49 UTC)

- **Optional LLM/agent layer (deepagents):** add an optional agent-assisted layer with a model-provider abstraction. Start with OpenRouter free models configured via environment variables; keep providers swappable later.
- **Use for explanations and news/risk context:** use the LLM/agent to improve plain-language “why this status” explanations, news/risk summarization, and sentiment context.
- **Deterministic baseline remains:** the existing rule-based signals/verdict stay the baseline. LLM output is advisory only, must show uncertainty/limits, and must not be treated as a price prediction or financial advice. Keep fallback to the non-LLM path when unavailable.

## 13. Intent additions (2026-12-23 08:03:29 UTC)

- **Appearance mode:** support `System` (default), `Light`, and `Dark` view modes. Keep calm styling and readable contrast in both modes (verdict colors/text remain clear).

## 14. Related documents

- tech-stack.md: tools, libraries and data sources.
- verdict-logic.md: scoring rules, thresholds and target price.
- data-model.md: database tables and daily data flow.
- ux-design.md: screens, look and feel, setup, empty and error states.
- notifications-intent.md: Telegram alerts, triggers and quiet hours.
- build-plan.md: phased steps for building the app with AI.
