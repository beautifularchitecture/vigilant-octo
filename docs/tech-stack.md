# Tech Stack

A personal tool for long-term (5 to 10 year) ETF investing across ASX and US markets. It gives a target entry price, an invest now / invest half / wait verdict, and a confidence level. Free data sources only.

## 1. Language and runtime

- Python 3.11 or newer for all backend logic.
- Package/project management: `uv` (`pyproject.toml` + `uv.lock`); use `uv sync` to create the environment and `uv run ...` to run commands.

## 2. Market data (free)

- yfinance: daily prices for ASX ETFs (ticker plus .AX, e.g. IVV.AX) and US ETFs (e.g. VOO, VTI).
- Stooq: backup price source if Yahoo fails.
- FRED API: free interest rates and economic series (US).
- RBA and Fed websites: rate decisions and statements.

## 3. News and sentiment (free)

- RSS feeds: Reuters, ABC News Australia, RBA and Fed announcements.
- GNews or NewsAPI: free tier for keyword search on topics such as war, oil, tariffs, rates.
- feedparser: reads RSS feeds.
- Sentiment: VADER (simple, fast) or FinBERT (finance-tuned, heavier) to score headlines.
- Event flags: keyword rules for rate decisions, wars, crashes and political shocks.

## 4. Analysis engine

- pandas and numpy: data handling and indicators.
- Indicators kept deliberately small:
  - 200-day moving average and distance from it.
  - Drawdown from the recent and all-time high.
  - Lowest close over the past 12 months.
  - RSI (14-day) as an overheated gauge.
- Target entry price: nearest level below the current price from the 200-day average, a 5% or 10% pullback, and the 12-month low.
- Verdict score: three tiers (invest now, invest half, wait), plus a confidence percentage.
- News adjustment: on a diversified ETF, a big negative event plus a price drop raises invest confidence; extreme euphoria lowers it.
- Safety rule: if no dip occurs within 30 days, the monthly buy proceeds anyway.

## 5. Storage

- SQLite: price history, indicator values, news items, sentiment scores and past verdicts.
- A simple watchlist file (YAML or JSON) listing the ETFs to track.

## 6. Scheduling

- Daily job after market close (cron on Linux or Mac, Task Scheduler on Windows, or GitHub Actions for free cloud runs).
- Separate runs for ASX close and US close.

## 7. User interface

- Streamlit: web dashboard with a line chart plus 200-day average, a drawdown chart, an RSI gauge, the target price, the verdict and a news panel.
- Plotly: interactive charts. Candlestick view as an optional extra only.

## 8. Notifications (optional)

- Telegram bot (free, works on iPhone), created with BotFather and called through the Telegram Bot API with the requests library. Token and chat ID are kept in environment variables. Messages follow the rules in notifications-intent.md. Email via SMTP is an optional backup.

## 9. LLM/agent layer (optional, intent)

- Optional only. The deterministic rule-based verdict/signals remain the baseline and source of truth for scoring.
- Agent framework: deepagents (planned) with a small model-provider abstraction so providers can be swapped.
- Initial provider target: OpenRouter (free models) configured via environment variables (e.g. API key/model id). No secrets in code/config/logs/DB.
- Intended uses: plain-language reason/explanation assist, news/risk summarization, sentiment/context assist. Advisory only; must show uncertainty and fall back to non-LLM path on error/timeout/missing config.
- Not used for trade execution and not presented as price prediction or financial advice.

## 10. Hosting

- Start local on your own machine.
- Later option: Streamlit Community Cloud or a small free-tier VM.

## 11. Testing and quality

- pytest for indicator and verdict logic.
- Backtest the verdict rules on 10+ years of history before trusting them.

## 12. Limits to keep in mind

- Free data can be delayed, patchy or change without notice.
- News sentiment is a weak signal and only nudges the verdict.
- This is a decision aid, not financial advice.
