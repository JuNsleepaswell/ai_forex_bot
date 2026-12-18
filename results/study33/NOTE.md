# Study 33 NOTE

**Question.** After restricting the search to trades where spread + commission is at most 5% of the stop distance, does any of five simple D1 entry rules (trend pullback, 55-day breakout, weekly momentum, carry-filtered pullback, range reversal) beat random entries under the same management and costs?

**Verdict (HOLDOUT, opened once):** C1 trend pullback: KILLED; C2 55-day breakout: KILLED; C3 weekly momentum: KILLED; C4 carry-filtered pullback: KILLED; C5 range reversal: KILLED.

**Producing commit:** `006a9b8c3ca8246fa8cac0fea558d7ea99dc23d1`.  Gates and constants frozen in the gates commit; DEV was run once and shown (descriptive) before the holdout; nothing was changed after seeing either.

**Cost model.** Spreads are the Study 13a medians (prop-firm evaluation account) plus Fusion's measured $4/lot round-trip commission: slightly conservative, because the Fusion spread was never measured.  Swap is the Study 17/27 model-B financing (policy-rate differentials by month plus the median Study 13a mark-up), pro rata by calendar days held, no triple-swap day: it is not the broker's own swap table.  The cost budget uses spread + commission only; swap is charged in P&L on every trade.

**Data.** MetaQuotes-Demo D1 bars (data/study17_demo, git-ignored).  USDCHF was excluded before any result because its D1 file is missing (a data fact, not a result-based choice).  USDJPY has a documented hole 2013-07-01..03 (not repaired).  Gold is reported separately.

**Limitations.** The null allows overlapping trades within a pair; bars and costs come from different venues; about seven holdout years of D1 data means low power (the MDE is in FINDINGS); five pairs are highly correlated through USD; five candidates tested with Holm across five.

**Post-holdout note (2026-12-18, documentation only; no result changed):** C4's +0.61 R in the holdout rests on 22 trades (18 of them USDJPY), is below MIN_TRADES_HOLDOUT (100) and lies inside its MDE of 0.76 R, so it is not evidence of an edge.  The gold no-budget results coincide with gold's 2020-2026 rally and are not evidence of an entry edge.

---

**Amendment 2026-12-18 (Bug #30): cost correction (published figures above are the ORIGINALS and are left unchanged).**  Costs corrected: the FX 13a figures contained the $5/lot commission and Study 33 added $4/lot on top (double count, removed: spread-only 13a figure + $4/lot); gold corrected 519.28 -> 24.28 points.  Holdout mean net R, original -> corrected: C1 -0.0764 -> -0.0713; C2 -0.0906 -> -0.0856; C3 -0.0052 -> -0.0001; C4 +0.6118 -> +0.6163; C5 -0.1633 -> -0.1581.  G1-G4 re-evaluated for all five candidates: every gate FAILS before and after (G1 p-values 0.809/0.851/0.520/0.959 -> 0.793/0.837/0.487/0.953 for C1/C2/C3/C5); verdicts unchanged (C1, C2, C3, C5 KILLED; C4 NOT EVALUABLE, 22 trades).  Gold (report-only): the 5% cost budget no longer rejects gold (cost about 0.3% of the stop), so the with-budget and no-budget runs coincide; the gold results remain report-only and coincide with gold's 2020-2026 rally.  Frozen rules, gates and thresholds are unchanged.  Full original-vs-corrected tables: `results/bug30/BEFORE_AFTER.md`; bug-log entry: `results/AUDIT.md` (Bug #30).
