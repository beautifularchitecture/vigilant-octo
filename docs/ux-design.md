# UX and Look and Feel

Part of the project docs. Top-level purpose is in intent.md. Charts and interface tooling are in tech-stack.md, section 7.

## 1. Design goals

- Answer in under a minute: invest now, invest a little, or wait.
- Calm, not jumpy. No flashing tickers, no red alarm colours for normal dips.
- Every verdict shows a plain reason.
- Desktop first, readable on a phone.

## 2. Screens

### Screen 1: Home (Watchlist)

- One card per ETF (e.g. IVV.AX, VOO, VTI).
- Each card shows: ticker, current price, verdict badge, confidence percentage, target entry price.
- Cards sorted by verdict: invest now first, then invest a little, then wait.
- Optional "amount to invest" input: shows a suggested ratio/amount split across watched ETFs based on the selected risk profile (decision aid only, not advice).
- Top bar: last updated time, market status for ASX and US.

### Screen 2: ETF Detail

- Header: ticker, name, price, verdict badge, confidence.
- Block A, Verdict and reason: clear plain-language reason behind the current status (why this status was chosen), including the main tradeoff / why not full amount now. Example: “Price is 8% below its high and near the 200-day average, so adding a little is reasonable but not a full buy.”
- Block B, Target entry price: the price level, plus how far today’s price is from it.
- Block C, Price chart: line with the 200-day average. Range toggle: 1Y, 5Y, 10Y, Max.
- Block D, Drawdown chart: depth below the previous high.
- Block E, Overheated gauge: RSI as a simple dial or bar.
- Block F, News panel: three to five recent headlines with a sentiment dot and an “event” tag where relevant.
- Optional toggle: candlestick view of the price chart.

### Screen 3: News and Events

- List of recent headlines across all watched ETFs.
- Filters: topic (war, rates, tariffs, oil), sentiment, date.
- Event flags pinned at top, such as rate decisions.

### Screen 4: History

- Table of past verdicts per ETF with date, price and verdict.
- Simple chart of verdicts against price, to see how calls aged.

### Screen 5: Settings

- Edit the watchlist.
- Monthly investment amount and the 30-day fallback rule.
- Allocation preference (simple long-term risk profile, e.g. conservative/balanced/growth) used to suggest a split when an amount is entered.
- Notification choices: email or Telegram, only on verdict change.
- Appearance: System (default), Light, Dark.
- Update schedule.

## 3. Navigation

- Left sidebar on desktop: Home, News, History, Settings.
- Tapping a card opens the ETF Detail screen.
- On phone the sidebar becomes a bottom bar.
- Progressive disclosure: the Home card shows the answer; the Detail screen shows the why; deeper numbers sit behind expandable sections.

## 4. Colour

- Background: soft off-white (#F7F8FA). Optional dark mode with near-black (#12151A).
- Text: dark slate (#1F2937), secondary grey (#6B7280).
- Primary accent: calm blue (#2563EB).
- Verdict colours:
  - Invest now: green (#16A34A).
  - Invest a little (partial buy): amber (#D97706).
  - Wait: slate blue-grey (#64748B), deliberately not red.
  - Reduce risk / consider selling (if enabled): muted amber/red tone (to be finalised) — never flashing; always with text label and plain reason.
- Chart lines: price in blue, 200-day average in amber, drawdown in a soft grey-blue fill.
- Never rely on colour alone. Verdict badges always carry text.

## 5. Typography

- Font family: Inter (free, Google Fonts). Fallback: system sans-serif.
- Numbers: Inter with tabular figures so prices line up.
- Sizes:
  - Page title: 28 px, semibold.
  - Section heading: 20 px, semibold.
  - Body: 16 px, regular.
  - Small and captions: 13 px, grey.
  - Big price and verdict: 32 px, semibold.

## 6. Layout and spacing

- 8 px spacing grid.
- Content max width about 1100 px, centred.
- Home cards in a responsive grid: three across on desktop, one on phone.
- Cards: white, 12 px rounded corners, light shadow.
- Generous whitespace. One main idea per block.

## 7. Components

- Verdict badge: rounded pill with colour and text.
- Confidence: small horizontal bar with the percentage.
- Target price chip: “Wait for $X” with the gap to today’s price.
- Sentiment dot: green, grey or amber. Avoid red.
- Info tooltips on terms like drawdown and RSI, written in plain words.

## 8. Charts

- Built with Plotly for hover and zoom.
- Keep to a line chart, drawdown chart and RSI gauge. Candlesticks are optional.
- Shade the target entry level as a thin dashed line.
- Mark past verdict changes with small dots.

## 9. Tone of text

- Plain and calm. “Looks like a reasonable time to add” rather than “BUY NOW”.
- Always show a short disclaimer on the Detail screen: this is a decision aid, not financial advice.

## 10. Accessibility

- Contrast ratio at least 4.5 to 1 for text.
- Text always paired with colour.
- Keyboard navigable, charts with a text summary underneath.

## 11. Build notes

- Streamlit supports the sidebar, cards (containers), tabs and expanders. Custom fonts and colours go through its theme settings and a small CSS block.
- If Streamlit feels limiting later, the same screens can move to a React front end without changing the design.

## 12. First-time setup flow

Shown once, on the very first run, before the Home screen.

1. Welcome: one sentence on what the app does and a reminder that it is a decision aid, not financial advice.
2. Add ETFs: search box plus quick picks (IVV.AX, VOO, VTI). Each ETF is tagged broad or narrow, with a short tooltip on why it matters.
3. Monthly amount and fallback: enter the regular monthly amount and confirm the 30-day fallback rule.
4. Connect Telegram: step-by-step card (create a bot with BotFather, paste the token, send the bot one message). A “Send test message” button confirms it works. This step can be skipped and done later in Settings.
5. Load history: a progress bar while 10 years of prices download. Home opens when at least 250 days are loaded.

Setup can be reopened any time from Settings.

## 13. Empty states

- Home with no ETFs: a friendly card, “Add your first ETF to get started”, with a single Add button.
- ETF Detail while history loads: charts show grey placeholders and the verdict reads “Loading history”.
- Fewer than 250 days of data: verdict badge shows “Not enough data yet” and the reason explains how many days are still needed.
- News screen with nothing new: “No major news in the last 7 days.”
- History screen on day one: “Verdicts will appear here after the first daily run.”

## 14. Loading states

- Use skeleton placeholders shaped like the final cards and charts, not spinners.
- Show “Last updated” time on every screen so stale data is obvious.
- A manual Refresh button on Home, disabled while a run is in progress.

## 15. Error states

- Price source failed: a calm banner, “Couldn’t fetch the latest prices. Showing data from \[date\].” Backup source (Stooq) is tried automatically.
- Data older than 3 days: verdict badge gets a small “Stale data” tag and confidence drops, as set in verdict-logic.md.
- News source failed: the news panel shows “News unavailable” and the verdict runs without the news adjustment.
- Telegram send failed: a notice in Settings with a Retry button. Failures are logged in notification\_log (data-model.md).
- Unknown ticker when adding: inline message, “We couldn’t find that ticker. ASX tickers need .AX on the end.”
- Errors never use red full-screen alerts. Use an amber banner with plain words and one clear action.

## 16. Confirmations and small details

- Removing an ETF asks for confirmation and keeps its history unless the user chooses to delete it.
- Changing thresholds in Settings shows a short note that the verdict will recalculate on the next run.
- Date and time shown in Sydney time, with the market’s own close time in small text.
- Prices show the currency symbol of the ETF (AUD or USD).
