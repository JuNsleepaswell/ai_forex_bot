# Study 32 NOTE

**Question.** Do rule-based stock-selection ETFs (iShares MSCI factor ETFs: MTUM momentum, QUAL quality, VLUE value, USMV min vol, and an equal-weight blend) beat holding SPY, measured only on data after each ETF launched?  If professional rule-based stock picking cannot beat the index, a homemade retail bot is very unlikely to.

**Verdict (HOLDOUT, opened once):** R1 MTUM: KILLED; R2 QUAL: KILLED; R3 VLUE: KILLED; R4 USMV: KILLED; R5 MULTI: KILLED.

**Producing commit (code that generated the holdout output):** `347f05f1f3c2c782a5e0f837dec7d7f6ece25705`.  Gates and constants frozen in `b26b55f`.  There is no development window; any bug found afterwards goes in the bug log and is reported, not silently re-run.

**Data.** Tiingo end-of-day API (free account; key from the environment variable `TIINGO_API_KEY` only, never printed, logged or committed), adjOpen/adjClose (adjusted for splits and cash dividends).  Download date(s): 2026-12-17.  First bars: MTUM 2013-04-18, QUAL 2013-07-18, VLUE 2013-04-18, USMV 2011-10-20, SPY 1993-01-29, BIL 2007-05-30.  Raw prices are git-ignored (Tiingo personal-use terms) and a test fails if any is tracked; only derived statistics are committed.  Pre-launch index history is ignored.

**Reading the design.**
- Costs cancel for R1-R4 (one entry each, the same as SPY), so R1-R4 are pure selection tests; only R5 pays monthly rebalancing costs.
- Holm is valid under dependence and is conservative here: the five rules are highly correlated with SPY and with each other.  The step-down thresholds in ascending-p order are 0.01, 0.0125, 0.0167, 0.025, 0.05.
- Sharpe is on monthly returns in excess of BIL; the regression t-statistics are reported with Newey-West (6 lags) and with plain OLS standard errors.

**Index and methodology changes (limitations; no fund was dropped or swapped).**
- MTUM: the index changed on 2020-11-23 from the MSCI USA Momentum Index to the MSCI USA Momentum SR Variant Index (confirmed, iShares).
- QUAL and VLUE: an index change on 2015-09-01 is reported by one secondary source (unverified).
- USMV: none found.

**Limitations.** US-domiciled ETFs (30% dividend withholding for Malaysians, the same for SPY); USD returns, not MYR; about 11-15 years of monthly data means low power (minimum detectable Sharpe differences are in FINDINGS); one fund family (iShares MSCI factors) only; the four funds are survivors by construction (all still exist in 2026); fund expense ratios are already inside the prices.
