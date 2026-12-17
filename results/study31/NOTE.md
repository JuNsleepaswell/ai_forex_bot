# Study 31 NOTE

**Question.** Do two famous published timing rules (Faber's 10-month SMA on SPY and on five asset classes; Antonacci's Global Equities Momentum) beat buy-and-hold on data their authors never saw, after the costs a Malaysian retail investor pays?  Long-only US ETFs or cash, monthly decisions, no leverage, no shorting.

**Verdict (HOLDOUT, opened once per rule):** R1 FABER-SPY: KILLED; R2 FABER-5: KILLED; R3 GEM: KILLED.

**Producing commit (code that generated the holdout output):** `a35d77026a9a6a20875ad1a58c2b1bd170d01658`.  Gates and constants frozen in `89c6a63`.  There is no development window; any bug found afterwards goes in the bug log and is reported, not silently re-run.

**Data.** Tiingo end-of-day API (free account; key from the environment variable `TIINGO_API_KEY` only, never printed, logged or committed), adjOpen/adjClose (adjusted for splits and cash dividends).  Download date(s): 2026-12-17.  First bars: SPY 1993-01-29, EFA 2001-08-17, IEF 2002-07-26, VNQ 2004-09-29, GSG 2006-07-21, ACWX 2008-03-31, AGG 2003-09-26, BIL 2007-05-30.  Raw prices are git-ignored (Tiingo personal-use terms) and a test fails if any is tracked; only derived statistics are committed.

**Rule verification and deliberate differences.**
- (a) Rule definitions were verified against secondary copies of the Faber paper (May 2006 working paper, Journal of Wealth Management spring 2007; 10-month SMA at month-end, cash = 90-day T-bills, no costs) and secondary sources for Antonacci's GEM (Dual Momentum Investing, 2014); the primary PDFs were not reachable.
- (b) Deliberate difference: trades execute at the next month's first-day open, versus the paper's signal-close execution.
- (c) BASE charges FX conversion on every trade, which is pessimistic for USD-to-USD switches; REALISTIC (half of BASE) is closer for an investor who converts once and holds USD.
- R3 uses ACWX (MSCI ACWI ex-US) as the foreign leg to match the published rule; R2 uses GSG for the paper's GSCI.  GSG's index label changed over time (S&P GSCI Total Return in 2017 filings, Excess Return in 2023) and its structure changed in 2014; not tested.
- Cash is a real purchase of BIL: SPY to cash is 2 sides.  Sharpe is on monthly returns in excess of BIL.

**Limitations.** Dividends are gross of the 30% US withholding tax for Malaysians (affects strategy and benchmark similarly, not identically).  Returns are in USD, not MYR.  The monthly sample is small, so power is low (minimum detectable Sharpe differences are in FINDINGS).  BIL's open prints are noisy at the 0.01% level.  Max drawdown is measured on monthly returns, so intra-month drawdowns are not seen.  The three rules share data (SPY), so their results are correlated; Holm is conservative for that.

**2026-12-17 (post-holdout clarification only; no result changed).** Column definitions in FINDINGS.md: "switches (incl. entry)" counts every holding month in which ANY trade occurs, including drift rebalancing back to target weights and the entry on the first month, not only signal changes (so R2 and the monthly-rebalanced benchmarks show about one switch per month); "time in cash" is the share of holding months with any BIL weight > 0 (for R2 a month counts as soon as one of the five sleeves is in BIL).
