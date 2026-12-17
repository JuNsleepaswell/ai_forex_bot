# Stock hurdle table NOTE

**What this is.** A descriptive feasibility check: how accurate must a directional model be, at each holding horizon (1d, 1w, 1m), just to break even after the costs a Malaysian retail trader pays on US ETFs and US large caps?  It is NOT a strategy test, has no gates, and is not counted in the gate tally or the registry.

**Data source.** Tiingo end-of-day API (free account; key read only from the environment variable `TIINGO_API_KEY`, never printed, logged or committed).  Download date(s): 2026-12-17.  Tiingo's terms allow personal/internal use and forbid redistribution, so raw prices are stored under `data/stocks/raw/` (git-ignored; `tests/test_stock_hurdle.py` fails if any raw price file is tracked) and ONLY derived statistics are committed.

**Adjustment method.** adjClose (Tiingo: close adjusted for splits and cash dividends; returns are total-return style); adjOpen/adjHigh/adjLow used only for the OHLC sanity check.  1w and 1m returns use the adjClose of the last trading day of each calendar week (Mon-Sun) / month; the unfinished final week and month are dropped; a return is computed only between consecutive periods (daily: between trading days at most 4 calendar days apart).  Exchange holidays are not gaps; runs of 4 or more missing weekdays and days missing relative to the SPY calendar are logged in FINDINGS and never filled.

**Bursa.** No free source with terms allowing download was found, so Bursa rows read "no data (no free source with terms allowing download)".  No Bursa line is estimated from assumptions.  (Cost inputs on file for a future Bursa run: brokerage 2 x 0.08% + clearing 2 x 0.03% + stamp duty 2 x 0.10% = 0.42%; 8% SST on brokerage, 2 x 0.08% x 8% = 0.0128%, would be extra.  Not used.)

**Costs (all-in % of trade value; the owner's broker price-list inputs, Dec 2026, not verified fills).**
US base, on a US$2,000 trade: commission 2 x 0.03% = 0.060%; platform fee 2 x US$0.99 = 0.099%; Malaysian stamp duty 2 x 0.10% = 0.200%; 8% SST on commission and platform fee = 0.0127% (INCLUDED); FX conversion spread 2 x 0.25% = 0.500%.  Total BASE = 0.872%; the FX conversion spread is 57% of the BASE cost, so an investor who converts once and holds USD faces roughly the CHEAP column; STRESS = 2x = 1.743%; CHEAP = half = 0.436% (reference only).

**Caveats.**
- The formula assumes accuracy is independent of move size and moves are symmetric; real models can do better or worse on big moves.
- Volatility clustering makes the sample-size column (n_needed, in calendar years of bars: 252 days, 52 weeks or 12 months a year) optimistic; bars are treated as independent.
- The large-cap list (AAPL, MSFT, AMZN, JPM, XOM, JNJ, KO) is a survivor list of companies that are large today: it overstates typical stock behaviour.  The ETF list is also chosen with hindsight.
- Costs are inputs from broker price lists (Dec 2026), not verified fills; the Malaysian stamp duty and SST treatment is the owner's stated input.  Round-trip cost is fixed per trade regardless of horizon; no financing, dividends tax or withholding tax is modelled.
- Total-return style adjusted prices include reinvested dividends, so |r| is marginally larger than price-only moves.
- The 50.9% reference is a forex number; equity accuracy may differ in either direction.
- This is a feasibility check, not a strategy test.  "Potentially reachable" means only that the break-even accuracy is not obviously out of reach.
