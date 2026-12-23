# Backtest Report (Phase 5)

Short, decision-aid sanity check (not a promise of returns).

## Setup

- Baseline: invest a fixed $1,000 on the first trading day of each month (plain monthly buying).
- Strategy: on each monthly buy day use the verdict engine (signals A–C, thresholds from `config/thresholds.yaml`).
  - `invest_now` => invest $1,000
  - `invest_half` => invest $500 (or $1,000 if fallback triggered)
  - `wait` => invest $0 (or $1,000 if fallback triggered)
  - fallback: if no buy action for >30 trading days, force a full $1,000 buy (matches 30-day fallback intent).
- Uninvested cash is held as cash with 0% return (conservative). No fees/taxes/slippage modeled.
- Uses adjusted close prices. This is a rough replay, not a full trading simulator.

## Results

| Ticker | Period | Months | Baseline invested | Baseline value | Strategy invested | Strategy value (incl. cash) | Cash held | Baseline avg cost | Strategy avg cost | Value diff vs baseline | Buys full/half/skip/fallback |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| IVV.AX | 2016-12-23 to 2026-12-23 | 121 | 121,000.00 | 277,583.98 | 69,500.00 | 221,918.82 | 51,500.00 | 32.69 | 30.58 | -20.05% | 19/37/33/32 |
| VOO | 2016-12-23 to 2026-12-21 | 121 | 121,000.00 | 258,571.07 | 72,000.00 | 212,524.23 | 49,000.00 | 314.70 | 296.10 | -17.81% | 23/34/32/32 |
| VTI | 2016-12-23 to 2026-12-21 | 121 | 121,000.00 | 250,648.09 | 73,000.00 | 208,291.75 | 48,000.00 | 174.71 | 164.82 | -16.90% | 25/32/32/32 |
| VTI (2007+ proxy) | 2007-01-03 to 2026-12-21 | 240 | 240,000.00 | 1,038,656.03 | 143,000.00 | 768,732.62 | 97,000.00 | 83.63 | 77.04 | -25.99% | 46/54/70/70 |

## 2008 / 2020 / 2022 coverage

- 2020 and 2022 are covered by the 10-year watchlist history (2016-2026) above.
- 2008 is outside the 10-year window for current watchlist fetches; a long-history VTI proxy (2007+) was replayed to include the 2008 crisis period. See the VTI (2007+ proxy) row.

## Readout

- The strategy should avoid buying at stretched peaks and buy more near deep dips, with similar or better results than plain monthly buying.
- If results look poor or too aggressive/conservative, tune `config/thresholds.yaml` and re-run this backtest before Phase 6.

## Findings (evidence for tuning)

- **Total value:** strategy underperformed plain monthly buying in all replayed windows (-16.9% to -26.0% on value incl. cash). Main driver: long bull-market periods where skipped/waited cash earned 0% while the market rose.
- **Average cost:** strategy achieved lower average cost in all windows (e.g. VOO 296.10 vs 314.70; VTI 2007+ 77.04 vs 83.63), meaning buys were timed at lower prices on average.
- **Behavior:** many `wait`/`invest_half` months (e.g. VOO 32 skips, 34 half-buys out of 121). The 30-day fallback prevented permanent non-investment, but cash drag remained large.
- **Implication (not a change):** thresholds may be too conservative for a "never miss the monthly buy" long-term plan, or the strategy should be evaluated as "same total invested, shifted timing" rather than holding cash. Owner should decide whether to tune thresholds in `config/thresholds.yaml` before Phase 6. No thresholds changed by this backtest.
