# Verdict Logic

This is the heart of the app. Purpose is in intent.md. Data sources and libraries are in tech-stack.md, sections 2 to 4. Notification triggers are in notifications-intent.md. All thresholds below are starting values to be tuned by backtesting, and should live in one config file, not in the code.

## 1. Outputs per ETF

- Score from 0 to 100.
- Verdict: invest now, invest half, or wait.
- Confidence percentage.
- Target entry price.
- One-line plain reason.

## 2. Inputs

- Daily closing prices, at least 250 trading days of history. Fewer than 250 days means the verdict is “not enough data”.
- 200-day simple moving average (200DMA).
- 12-month high and 12-month low (closing prices).
- RSI with a 14-day period.
- News event flag and headline sentiment (see section 6).
- ETF type: broad (diversified index, e.g. IVV.AX, VOO, VTI) or narrow (sector or single country).

## 3. Score

Start at 50. Add the points from each signal below. Clamp the final score to 0 to 100.

### Signal A: distance from the 200DMA

- More than 15% above: minus 20.
- 5% to 15% above: minus 10.
- Within 5% either side: 0.
- 5% to 15% below: plus 10.
- More than 15% below: plus 15.

### Signal B: drawdown from the 12-month high

- Less than 3% below the high: minus 10.
- 3% to 8%: 0.
- 8% to 15%: plus 10.
- 15% to 25%: plus 20.
- More than 25%: plus 25 for broad ETFs, plus 10 for narrow ETFs (recovery is less certain).

### Signal C: RSI (overheated gauge)

- Above 75: minus 15.
- 65 to 75: minus 8.
- 35 to 65: 0.
- 25 to 35: plus 8.
- Below 25: plus 12.

### Signal D: news adjustment (small on purpose)

- Broad ETF, major negative event flagged, and drawdown at least 8%: plus 10.
- Euphoria (very positive sentiment and RSI above 70): minus 10.
- Narrow ETF: no positive news boost.
- News can never move the score by more than 10 points.

## 4. Verdict from score

- 65 or above: invest now.
- 40 to 64: invest half.
- Below 40: wait.

## 5. Confidence

- Count how many of the four signals point the same way as the verdict (positive for invest now, neutral or mild for invest half, negative for wait).
- Confidence is that share, scaled to a range of 40% to 90%. Never show above 90%.
- If data is stale or news data is missing, subtract 10 points and say so in the reason.
- Confidence is about agreement between signals, not a promise of returns.

## 6. News rules

- Event flags come from keyword rules: rate decision, war or conflict, tariffs, market crash day, political shock.
- Sentiment is scored per headline and averaged over the last 7 days.
- A negative event only helps a broad ETF if the price has actually fallen. News with no price drop does nothing.
- Source details: tech-stack.md, section 3.

## 7. Target entry price

- Candidates: the 200DMA, 5% below the 12-month high, 10% below the 12-month high, and the 12-month low.
- Pick the highest candidate that is below today’s price. That is the nearest realistic dip.
- If today’s price is already below every candidate, the target is today’s price and the verdict should read invest now.
- Show the gap between today’s price and the target as a percentage.

## 8. Fallback rule

- If the verdict has been wait or invest half for 30 days, the regular monthly buy goes ahead anyway.
- The fallback sends a reminder, not an automatic purchase. The app never trades.

## 9. Reason text

- Built from the two strongest signals, in plain words.
- Example: “Price is 9% below its 12-month high and near the 200-day average.”
- Always ends with the decision-aid reminder on the detail screen, not in every line.

## 10. Edge cases

- Missing price for a day: use the last close and mark data as stale after 3 days.
- ASX and US markets close at different times and have different holidays. Compute each ETF after its own market closes.
- Stock splits and distributions: use adjusted closing prices.
- Currency: prices stay in the ETF’s own currency. No conversion.
- New ETF with under 250 days of history: show “not enough data”.

## 11. Testing and backtesting

- Unit tests for each signal and each threshold boundary, using pytest.
- Backtest on 10 or more years of history, including 2008, 2020 and 2022, comparing against plain monthly buying.
- The goal is not to beat the market every time. It is to avoid buying at stretched peaks and to buy more near deep dips, with similar or better results than plain monthly buying.
- Record every verdict in the database so past calls can be reviewed in the History screen (ux-design.md, Screen 4).

## 12. Open questions

- Should thresholds differ for ASX and US ETFs?
- Should the monthly amount scale with the verdict, or stay fixed?
- For the optional allocation suggestion: what simple risk-profile weights should apply across broad vs narrow ETFs, and should the verdict/confidence adjust the suggested split? (Keep rules transparent; decision aid only.)
