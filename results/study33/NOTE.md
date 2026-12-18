# Study 33 NOTE

**Question.** After restricting the search to trades where spread + commission is at most 5% of the stop distance, does any of five simple D1 entry rules (trend pullback, 55-day breakout, weekly momentum, carry-filtered pullback, range reversal) beat random entries under the same management and costs?

**Verdict (HOLDOUT, opened once):** C1 trend pullback: KILLED; C2 55-day breakout: KILLED; C3 weekly momentum: KILLED; C4 carry-filtered pullback: KILLED; C5 range reversal: KILLED.

**Producing commit:** `006a9b8c3ca8246fa8cac0fea558d7ea99dc23d1`.  Gates and constants frozen in the gates commit; DEV was run once and shown (descriptive) before the holdout; nothing was changed after seeing either.

**Cost model.** Spreads are the Study 13a medians (prop-firm evaluation account) plus Fusion's measured $4/lot round-trip commission: slightly conservative, because the Fusion spread was never measured.  Swap is the Study 17/27 model-B financing (policy-rate differentials by month plus the median Study 13a mark-up), pro rata by calendar days held, no triple-swap day: it is not the broker's own swap table.  The cost budget uses spread + commission only; swap is charged in P&L on every trade.

**Data.** MetaQuotes-Demo D1 bars (data/study17_demo, git-ignored).  USDCHF was excluded before any result because its D1 file is missing (a data fact, not a result-based choice).  USDJPY has a documented hole 2013-07-01..03 (not repaired).  Gold is reported separately.

**Limitations.** The null allows overlapping trades within a pair; bars and costs come from different venues; about seven holdout years of D1 data means low power (the MDE is in FINDINGS); five pairs are highly correlated through USD; five candidates tested with Holm across five.

**Post-holdout note (2026-12-18, documentation only; no result changed):** C4's +0.61 R in the holdout rests on 22 trades (18 of them USDJPY), is below MIN_TRADES_HOLDOUT (100) and lies inside its MDE of 0.76 R, so it is not evidence of an edge.  The gold no-budget results coincide with gold's 2020-2026 rally and are not evidence of an entry edge.
