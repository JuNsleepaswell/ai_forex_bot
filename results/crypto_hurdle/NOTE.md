# Crypto hurdle table NOTE

**What this is.** A descriptive feasibility check: how accurate must a directional model be, at each holding horizon, just to break even after Malaysian-exchange costs on BTC and ETH?  It decides whether a CNN / chart-learning study on crypto is worth running.  It is NOT a strategy test, has no gates, and is not counted in the gate tally or the registry.

**Data.** Binance official public data, https://data.binance.vision spot klines (1d and 1h), BTCUSDT and ETHUSDT, monthly zips with sha256 `.CHECKSUM` verified through the Study 30 loader (`src/study30_data.py`: timestamp units ms/us per file, ordering, duplicates, OHLC sanity; gaps logged, never filled).  One deviation from the strict daily loader: some hourly bars in early 2018 (exchange maintenance, e.g. BTCUSDT 2018-02-09) carry open times off the hour grid (e.g. 09:28:14.789); they are DROPPED and logged in `off_grid_1h_<asset>.csv` (never snapped to the grid), so they behave as gaps.  Likewise zero-volume bars with open = high = low = close (exchange downtime, last price carried forward) are dropped and logged in `empty_bars_1h_<asset>.csv`.  4h bars are built from 1h (UTC-aligned) and 1w bars from 1d (Monday 00:00 UTC start); a resampled bar is kept only if every source bar exists.  Returns are computed between adjacent bars only.  No other site was used.  Raw files are git-ignored.

**Conclusion (owner decision, 2026-12-17).** Crypto chart-learning/CNN study not pursued: at BASE cost no horizon has p_be <= 55%; the only near-reachable cells (weekly, CHEAP) need 41-70 years of data to detect.

**Costs.** Round-trip = 2 x the Study 30 per-side all-in costs: CHEAP 0.40%, BASE 1.00%, STRESS 2.00%.  No separate spread, slippage, tax or funding.

**Caveats.**
- The formula p_be = 0.5 + c / (2 m) assumes accuracy is independent of move size and that up and down moves are symmetric with the same mean size.  Real models can do better or worse on big moves, and the mean |r| is dominated by fat-tailed days; the median and quartiles of |r| are shown so that skew is visible.
- Prices are USDT.  Malaysian exchanges quote MYR; the MYR/USD exposure is a stated, untested limitation (same as Study 30).
- Overlapping or autocorrelated bars are not an issue for p_be itself, but the sample-size column treats bars as independent, which is generous at short horizons where volatility clusters.
- The 50.9% reference is a forex number (best pooled out-of-sample accuracy in Studies 18/29); crypto accuracy may differ in either direction.
- Calendar years 2017 and 2026 are partial; years with fewer than 30 return bars are marked `thin_year` in `hurdle_by_year.csv` and left out of the year-extreme summary.
- This is a feasibility check, not a strategy test.  A cell flagged "potentially reachable" means only that the break-even accuracy is not obviously out of reach, not that any model reaches it.
