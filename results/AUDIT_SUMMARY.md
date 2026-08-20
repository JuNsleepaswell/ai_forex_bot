# Pipeline Audit — Executive Summary

**Date:** 2026-08-18  
**Detail:** [results/AUDIT.md](AUDIT.md)

---

## What Was Checked

Five audit stages, covering the full pipeline from raw data to published numbers.

| Stage | Scope |
|---|---|
| 0 — Pipeline verification | End-to-end reproducibility, determinism, cache correctness |
| 1 — Data integrity | Gap analysis, flat-bar contamination, survivorship bias |
| 2 — Feature construction | Purge-gap adequacy, rolling-window causality, label shift |
| 3 — Train/test discipline | Multiple-testing count, vol_forecast full-universe replication |
| 4 — Backtest mechanics | Every P&L function across all 9 studies; fill timing; cost labels |
| 5 — Reporting integrity | FINDINGS.md auto-generation; README vs FINDINGS cross-check |

---

## Bugs Found and Fixed

20 findings. 14 produced materially wrong published numbers. 6 were correctness, disclosure, or reporting-integrity gaps that did not change a gate verdict (#14: dead code; #15: disclosure only; #16: annotation asymmetry; #17: wrong audit narrative, gate correct throughout; #18: sentinel-as-value in Exp 11.4, gate verdict corrected from PASS→N/A; #20: formula error caught before first commit).

| Bug | Severity | Published number affected | Direction of error |
|---|---|---|---|
| #1 — DRL OOS on in-sample data | Critical | DRL Sharpe (not reproducible) | Inflated |
| #2 — Macro-data lookahead | Critical | Execution study features | Inflated |
| #3 — Live/backtest FLAT-exit mismatch | High | Live P&L (live system, not backtest) | Undisclosed divergence |
| #4 — Cost sweep stop-at-first vs highest break-even | High | Exec study Exp 2 break-even: 0.1 pip → 0.6 pip | Understated (wrong direction) |
| #5 — Concatenation construction / DD inflation | High | Exec study Exp 4 max DD gap: inflated by leverage mismatch | Overstated problem |
| #6 — Cointegration window-state bleed | Medium | Pairs study false positives | Inflated |
| #7 — Pairs z-score lookahead | Medium | Pairs study edge | Inflated |
| #8 — XGB vol-regime alignment (spurious 2026 vol) | Medium | Exec study Exp 5 fleet Sharpe: −1.854 → −0.220 | Deflated |
| #9 — DRL episode start randomisation | Medium | DRL (not reproducible) | Inflated |
| #10 — Cost charged at RT rate instead of per-side | Medium | All `_backtest` functions (caught by assertion) | Conservative in studies; assertion prevents future misuse |
| #11 — Break-even sweep stops at first entry ≥ gate | Medium | Same as #4 | Understated |
| #12 — Carry income omitted from portfolio returns | High | Study 9 carry gross Sharpe: −0.066 → +0.415 | Severely deflated |
| #13 — vol_forecast DEFAULT_TICKERS mismatch | Low | README Spearman range: 0.46–0.60 → 0.44–0.60 | Overstated (XAUUSD was 0.444 not 0.46) |
| #14 — `_backtest_scaled` lacked cost assertion | Low | None (forward guard only) | No number changed |
| #15 — Study 9 data-gap disclosure and saturated universe undisclosed | Medium | January 2026 recovery claim qualified; drop-out dates corrected | Recovery is specific to degenerate-universe tail |
| #16 — Near-miss annotation applied only to failures | Low | None — no gate verdicts changed | Asymmetry in reporting: equally marginal passes were unlabelled |
| #17 — AUDIT.md hand-entered Exp 5 delta with fabricated causal explanation | High | Narrative only — Exp 5 gate verdict unchanged | Wrong delta (−0.141 vs true −0.003); mechanism invented to explain non-existent effect |
| #18 — Exp 11.4 sentinel-as-value: None break-even encoded as 0.0 bps PASS | Low | Study 11 gate tally: 3 pass → 2 pass (Exp 11.4 is N/A, not PASS) | Inflated (PASS when no break-even exists) |
| #19 — ETH 9.1% yield earned on capital that would have been liquidated 439 times | Critical | Study 12 Arm A ETH: published 9.1% net/150% retracted; realistic capital is 504.8% (not 150%); net on realistic capital is 2.70% | Inflated (understates capital required by 3.4×; overstates yield-on-capital by 3.4×) |
| #20 — Arm B `realised_raw` omitted spot leg in basis P&L formula | Medium | None committed — caught before first commit; first-run Arm B gate verdicts (all FAIL) were wrong; corrected verdicts: BTC 3/3 PASS, ETH 1/3 PASS | Deflated (erroneous –20% avg would have understated Arm B return) |

---

## Published Numbers That Changed

| Number | Before fix | After fix | Study |
|---|---|---|---|
| Exec study Exp 2 break-even | 0.1 pip | **0.6 pip** | execution_study (Bug #4/#11) |
| Study 9 carry gross Sharpe | −0.066 | **+0.415** | lowfreq_carry_momentum (Bug #12) |
| Study 9 carry net Sharpe | negative | **+0.406** | lowfreq_carry_momentum (Bug #12) |
| Exec study Exp 5 fleet Sharpe | −1.854 | **−0.220** | execution_study (Bug #8) |
| vol_forecast XAUUSD Spearman | claimed 0.46 | **0.444** | vol_forecast (Bug #13) |
| Exp 4b verdict (README) | FAILS (1/3 sub-period wins) | **PASSES near-miss (2/3)** | Stage 1 gap-masking + Stage 5 fix |
| ETH perp carry net yield (retracted) | **9.1% on 150% capital** | **2.70% on realistic capital (504.8%)** | crypto_funding / Study 12 Arm A (Bug #19) |

All gate verdicts are unchanged from the last committed run except Exp 4b, which flipped from FAIL to PASS when the Stage 1 data cleaning removed 200 contaminated bars. That pass is a **near-miss** (SP1 delta +0.157 vs gate 0.150; margin 4.8%) on a diagnostic experiment explicitly marked non-tradeable. The ETH 9.1% retraction (Bug #19) is a new change in this commit: the 150% capital basis does not survive the 2020–2026 sample without 439 external top-ups; the realistic capital required is 504.8% of notional.

---

## Multiple-Testing Context

48 formal gate comparisons across 12 studies. By the 1-in-20 heuristic (illustrative, not a p-value), roughly 2–3 false positives are expected among passing gates. 5 studies pass at least one gate; the near-miss Exp 4b is the most marginal. Study 11 (FX value) passed 2 of 11 gates (Exp 11.3 return correlation, Exp 11.5 signal rank correlation); Exp 11.4 is N/A (no break-even exists — Bug #18); standalone value and all blend gates failed. Study 12 (crypto basis and liquidation risk): 6/24 gates pass. Arm A: only BTC and ETH pass A3 (no negative calendar year on notional); all A1 (realistic-capital yield) and A2 (zero breaches) fail across all 6 instruments. ETH Arm A retracts the published 9.1% yield (Bug #19). Arm B: BTC passes all 3 gates (marginal — B1 8.38% vs gate 8%, B2 77% vs gate 75%, B3 worst year +1.16%); ETH passes B1 (9.21%) only; B2 (68% positive rolls) and B3 (worst year –5.61%) fail.

---

## What Is Not Verified

| Item | Reason |
|---|---|
| DRL study | Non-reproducible: RL training is stochastic; saved model filenames don't match loader expectations |
| trend_futures, bond_trend, xgb_walkforward, crypto_funding, pairs_walkforward_d1 | No FINDINGS.md; published through README only. README numbers were checked against source code and Stage 0 re-runs, but there is no automated README↔generator cross-check for these five studies |
| Historical note in Exp 4b near-miss text | Pre-masking value +0.145 and the +0.012 shift are fixed strings tied to the c03736ca run; will need updating if underlying data or config changes |

---

## Permanent Tests Added

| File | Tests | Covers |
|---|---|---|
| `tests/test_data_integrity.py` | 23 | Gaps, flat bars, NZDCAD/US500 masking, staleness |
| `tests/test_cost_accounting.py` | 12 | Bug #10/#14 cost assertions in every P&L path |
| `tests/test_reporting_integrity.py` | 9 | FINDINGS.md auto-generation, README/FINDINGS cross-check, Exp 4b verdict consistency |
| `tests/test_reproducibility.py` | 14 | Study 9 byte-identical re-run, environment capture |

| `tests/test_value_study.py` | 14 | Study 11 temporal truncation, REER lag, carry income, universe restriction, BIS area mapping, staleness guards |
| `tests/test_crypto_basis.py` | 14 | Study 12 margin ratio formula, liquidation threshold, funding-treatment branching, hourly-high breach detection, sentinel-as-value guard for no-data rolls, contract calendar last-Friday, basis formula, ETH repro arithmetic, Arm B per-roll cost, hold-period cost ordering, staleness guard, price sanity, realistic-capital reserve, event-study window completeness |

**Total: 268 test functions collected (pytest --collect-only); 263 pass, 5 skipped on standard run; 264 pass, 4 skipped with --run-slow. Last verified 2026-08-20. Prior entry "86 test functions" was a Bug #17-class hand-entered count that tallied only 5 of 9 test files.**
