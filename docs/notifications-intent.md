# Notifications Intent

Second intent document. The main purpose is in intent.md. Tools and libraries are in tech-stack.md, section 8. Screen settings for notifications are in ux-design.md, Screen 5.

## 1. Purpose

Tell me on my phone when something changes that matters for my long-term ETF buying, so I do not have to open the app. Quiet by default. A message should be rare enough that I read it every time.

## 2. Channel

- Telegram bot. Free, works on iPhone, no paid account needed.
- Setup: create a bot with BotFather, get the bot token, send the bot one message to find my chat ID.
- The app sends messages through the Telegram Bot API with a simple web request.
- Token and chat ID live in environment variables or a local secrets file, never in the code or the repository.

### Rejected options

- Apple push: needs a paid Apple developer account.
- WhatsApp: the business API charges per message and free workarounds are fragile.
- Email: kept only as an optional backup.

## 3. What triggers a message

- Verdict change for any watched ETF (for example wait to invest a little / invest now).
- Price reaches or falls below the target entry price.
- Major event flag: rate decision, market crash day, war or political shock, on a watched market. This follows the news rules in intent.md, section 5.
- The 30-day fallback: a reminder that the regular monthly buy is due because no dip came.
- Data problem: the daily run failed or data looks stale.
- Future (intent 2B, details undecided): a “reduce risk / consider selling” risk-warning status/verdict change, with explicit triggers and calm wording. No auto-trades; decision aid only.

## 4. What does not trigger a message

- Normal daily price moves.
- Small score changes that do not change the verdict.
- Repeats of a message already sent for the same state.

## 5. Message style

- Short, calm, plain words. Same tone as the app.
- Always includes: ETF, verdict, confidence percentage, target entry price, one-line reason.
- Example: “VOO: invest now (72% confidence). Price is 9% below its high and near the 200-day average. Target entry: $X.”
- Ends with a short reminder that it is a decision aid, not financial advice.
- No alarm wording and no urgency tricks.
- If a future risk-warning/“reduce risk / consider selling” status is added, message must explain why and state clearly it is not an order to trade.

## 6. Frequency and limits

- At most one message per ETF per day.
- Optional daily digest instead of single alerts, chosen in Settings.
- Quiet hours, for example 10pm to 7am Sydney time. Messages wait until morning.
- Messages follow each market close: ASX close and US close.

## 7. Settings I can change

- Turn each trigger on or off.
- Single alerts or daily digest.
- Quiet hours.
- Which ETFs send alerts.

## 8. Success looks like

- I get a message only when it is worth my attention.
- I can act on a message without opening the app, and open the app only for the why.
- No duplicate or missed alerts.

## 9. Known limits

- Free data can be delayed, so alerts can lag the real market.
- Telegram is a third party, so messages should never contain account details or amounts held.
- If the bot token leaks, anyone could send messages as the bot, so rotate it through BotFather.

## 10. Open questions

- Digest or single alerts as the default?
- Should a failed daily run alert me immediately or wait for the morning?
- If intent 2B is implemented, should “reduce risk / consider selling” alerts be on by default, and what cooldown/dedupe applies?

## 11. Implemented limits (2026-12-24)

- Target reached: at most once per ETF per 14 days. Major event: one message per event type per 7 days (not one per ETF). Data problem: once per job per 3 days.
- Buy reminder: once per fallback period, only when no purchase is recorded.
- Cooldowns are in `thresholds.yaml` under `notifications`. Messages never include holdings or amounts.
