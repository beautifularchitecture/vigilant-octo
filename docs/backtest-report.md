# Backtest Report (Phase 5)

Short, decision-aid sanity check (not a promise of returns).

## Setup

- Baseline: invest a fixed $1,000 on the first trading day of each month (plain monthly buying).
- Strategy: on each monthly buy day use the verdict engine (signals A–C, thresholds from `config/thresholds.yaml`).
  - `invest_now` => invest $1,000 plus all cash saved earlier (a fallback buy does the same)
  - `invest_half` => invest $500 (or $1,000 if fallback triggered)
  - `wait` => invest $0 (or $1,000 if fallback triggered)
  - fallback: if no buy action for >30 trading days, force a full $1,000 buy (matches 30-day fallback intent).
- Uninvested cash is held as cash with 0% return (conservative). No fees/taxes/slippage modeled.
- Uses adjusted close prices. This is a rough replay, not a full trading simulator.

## Results

| Ticker | Period | Months | Baseline invested | Baseline value | Strategy invested | Strategy value (incl. cash) | Cash held | Baseline avg cost | Strategy avg cost | Value diff vs baseline | Buys full/half/skip/fallback |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| IVV.AX | 2016-12-23 to 2026-12-23 | 121 | 121,000.00 | 277,583.97 | 120,000.00 | 273,589.32 | 1,000.00 | 32.69 | 33.01 | -1.44% | 19/37/33/32 |
| VOO | 2016-12-27 to 2026-12-23 | 121 | 121,000.00 | 259,672.86 | 120,000.00 | 257,326.38 | 1,000.00 | 314.71 | 316.19 | -0.90% | 23/34/32/32 |
| VTI | 2016-12-27 to 2026-12-23 | 121 | 121,000.00 | 250,777.59 | 120,000.00 | 248,802.49 | 1,000.00 | 174.72 | 175.35 | -0.79% | 25/32/32/32 |
| VTI (2007+ proxy) | 2007-01-03 to 2026-12-23 | 240 | 240,000.00 | 1,039,229.96 | 239,000.00 | 1,033,713.03 | 1,000.00 | 83.63 | 83.80 | -0.53% | 46/54/70/70 |

## 2008 / 2020 / 2022 coverage

- 2020 and 2022 are covered by the 10-year watchlist history (2016-2026) above.
- 2008 is outside the 10-year window for current watchlist fetches; a long-history VTI proxy (2007+) was replayed to include the 2008 crisis period. See the VTI (2007+ proxy) row.

## Readout

- The strategy should avoid buying at stretched peaks and buy more near deep dips, with similar or better results than plain monthly buying.
- If results look poor or too aggressive/conservative, tune `config/thresholds.yaml` and re-run this backtest before Phase 6.

## Findings (2026-12-24)

- Saved cash is now spent at the next full buy. The earlier report left it unspent, which overstated the gap (-17% to -26%).
- The price rules still returned slightly less than plain monthly buying (-0.5% to -1.4%), with a slightly higher average cost.
- Decision: the monthly plan always invests the full amount. Price signals only tilt which ETF gets more.
- The tilt itself is not backtested.
