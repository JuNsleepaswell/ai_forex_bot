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

24 findings. 15 produced materially wrong published numbers. 9 were correctness, disclosure, or reporting-integrity gaps that did not change a gate verdict (#14: dead code; #15: disclosure only; #16: annotation asymmetry; #17: wrong audit narrative, gate correct throughout; #18: sentinel-as-value in Exp 11.4, gate verdict corrected from PASS→N/A; #20: formula error caught before first commit; #21: accounting error found during verification of Bug #19 before publication; #22: query bounds bug, no published numbers at stake when discovered; #24: dead configuration in study13b.py caught before any index data existed).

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
| #19 — ETH 9.1% yield earned on capital that would have been liquidated — **AMENDED** | Critical | **AMENDED (not withdrawn): original entry reported 439 breaches and 23,847% cumulative cash. Both figures were inflated by Bug #21 (injections not credited, causing cascade re-breaches and cumulative sum of uncredited events). Corrected figures: 146 breaches, cumulative injections (flow) 2,628.74%. RESERVE (peak outstanding external cash) is 354.83% — unchanged. Realistic capital 504.8%, net/realistic 2.70% — both unchanged. Gate verdicts unchanged. Severity conditional: Critical under pre-committed single-entry lifecycle (146 breaches; 9.1% yield on capital that requires 504.8%); NOT a retraction under monthly re-margin (0 emergency breaches; yield 9.08% on 150% capital; all gates pass).** | Inflated (single-entry: understates capital by 3.4×, overstates yield-on-capital by 3.4×) |
| #20 — Arm B `realised_raw` omitted spot leg in basis P&L formula | Medium | None committed — caught before first commit; first-run Arm B gate verdicts (all FAIL) were wrong; corrected verdicts: BTC 3/3 PASS, ETH 1/3 PASS | Deflated (erroneous –20% avg would have understated Arm B return) |
| #21 — Margin injections recorded but never credited to the wallet | Critical | Study 12 commit 4ee3499: ETH breach count 439→146; cumulative injections 23,847%→2,628.74% (flow). RESERVE and gate verdicts unchanged. Detected: verification of Bug #19 before corrected numbers were published. | Inflated (breach count and cumulative injection total were overstated due to cascade re-breaches on an uncredited wallet) |
| #22 — MT5 datetime-bounded queries interpreted as server time, not UTC | High | None — audit had not run when discovered; would have truncated every range query window by 3 h, omitting rollover-session data. | Silent truncation (no published number existed yet) |
| #23 — Round-trip commission double-counted as per-side | High | README: EURUSD all-in cost 1.1 pip → at least 0.5 pip (total pending session-weighted spread). "83% above break-even" claim retracted. | Inflated (doubled commission by assuming per-side charging) |
| #24 — Per-instrument gap threshold existed but was never read | Medium | None — caught before NDX100/DJI30 data existed. Would have inflated the index edge by an unknown amount. | Inflated (contaminated Monday-open feature windows at every week boundary) |

---

## Study 13b — Gap Threshold Correction (2026-09-02)

The 40h index threshold was set on the reasoning that ~48h weekend gaps contaminate 182-bar feature windows. Applied, it removed 42,201 of 42,274 NDX100 bars (99.8%), leaving 69. The skip guard caught this before any result was produced.

The reasoning was inconsistent with Study 2, which used a 200h threshold and left FX weekend gaps unmasked. Weekend gaps are scheduled market closures, not data outages; the masking mechanism exists for the latter (broker feed failures, e.g. NZDCAD 430h+ outages). A 48h weekend gap contaminating a 182-bar window applies identically to FX pairs — which Study 2 never masked. So either Study 2's FX results are contaminated too, or weekend gaps are not contamination. The NDX100 histogram shows zero gaps above 100h; the correct threshold for all three instruments is 100h, matching USDJPY. 0 bars removed is the expected and correct outcome. The zero-removal abort was rewritten to fire only when gaps above threshold exist but were not masked (masking logic failure), not on a zero count.

This is an analysis error, not a code bug. No published number was affected — caught by the minimum-bars guard before any result was produced.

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
| ETH perp carry: breach count | **439** (commit 4ee3499) | **146** (Bug #21 fix; cascade eliminated by crediting injections) | crypto_funding / Study 12 Arm A (Bug #21) |
| ETH perp carry: cumulative injections (flow) | **23,847%** (commit 4ee3499) | **2,628.74%** (Bug #21 fix; correctly tracked as flow with credited wallet) | crypto_funding / Study 12 Arm A (Bug #21) |
| ETH perp carry: RESERVE intraday peak | 354.83% | 354.83% **(unchanged — was correctly measured)** | crypto_funding / Study 12 Arm A (Bug #21 verification) |
| ETH perp carry: RESERVE overnight peak | N/A | **336.93%** (balance still outstanding at day close, recovered next morning) | crypto_funding / Study 12 Arm A (drain-timing analysis) |
| ETH perp carry net yield (retracted, single-entry) | **9.1% on 150% capital** | **2.70% on realistic capital (504.8%)** | crypto_funding / Study 12 Arm A (Bug #19) |
| ETH perp carry under monthly re-margin | N/A | **9.08% on 150% capital (0 emergency breaches; A1/A2/A3 all pass)** | crypto_funding / Study 12 Arm A (Bug #19 co-equal result) |

All gate verdicts are unchanged from the last committed run except Exp 4b, which flipped from FAIL to PASS when the Stage 1 data cleaning removed 200 contaminated bars. That pass is a **near-miss** (SP1 delta +0.157 vs gate 0.150; margin 4.8%) on a diagnostic experiment explicitly marked non-tradeable. The ETH 9.1% retraction (Bug #19, amended by Bug #21) stands under the pre-committed single-entry lifecycle: 150% capital does not survive the 2020–2026 sample without 146 emergency injections; realistic capital required is 504.8%; net yield on realistic capital is 2.70%. Under monthly re-margin (co-equal sensitivity with post-hoc disclosure identical to Exp 4b), ETH has 0 emergency breaches and earns 9.08% on 150% capital — all gates pass. Both lifecycles must be reported side by side; neither hides the other.

---

## Multiple-Testing Context

<!--gen:gates-->223<!--/gen--> formal gate comparisons across 13 studies. By the 1-in-20 heuristic (illustrative, not a p-value), roughly <!--gen:fp-->11.2<!--/gen--> false positives are expected among passing gates. 6 studies pass at least one gate; the near-miss Exp 4b is the most marginal. Study 11 (FX value) passed 2 of 11 gates (Exp 11.3 return correlation, Exp 11.5 signal rank correlation); Exp 11.4 is N/A (no break-even exists — Bug #18); standalone value and all blend gates failed. Study 12 (crypto basis and liquidation risk): 6/24 gates pass. Arm A: only BTC and ETH pass A3 (no negative calendar year); all A1 (realistic-capital yield) and A2 (zero breaches) fail across all 6 instruments. ETH Arm A retracts the published 9.1% yield (Bug #19, amended by Bug #21): under pre-committed single-entry lifecycle, 146 emergency breaches; RESERVE intraday peak 354.83%, overnight peak 336.93% (drain typically next-day after spot transfer lands; can persist 2–3 days during consecutive price surges); pessimistic combined capital 504.8% (150% + intraday peak held idle); 2.70% yield is the pessimistic bound on that basis. Revolving-facility reading: 150% deployed + 354.83% overnight-to-multi-day liquidity facility (recurring 146×). Under monthly re-margin (co-equal sensitivity), 0 breaches, yield 9.08% on 150% capital — both findings are the vanishing-buffer structural property viewed from opposite sides. Arm B: BTC passes all 3 gates (all marginal — B1 8.38%/gate 8%, B2 77%/gate 75%, B3 worst year +1.16%; 22 rolls, no March 2020 data; most marginal pass in the pipeline, not deployable on this sample); ETH passes B1 (9.21%) only; B2 (68%) and B3 (worst year –5.61%) fail. Study 13b (9 gates, 2019-01-02–2026-03-03 matched window): DJI30 passes B2 (break-even 0.1× actual, Sharpe +0.567 at 100-pip RT) and B3_MED; fails B3_P99 (−0.030 at 580-pip tail RT). USDJPY fails all 3 gates (Sharpe +0.169 at actual 0.929-pip RT). NDX100 fails all 3 gates (peak Sharpe +0.345 at 0.1× cost; never reaches gate). Not deployable: DJI30 p99 spread (580 pips RT) eliminates the edge under tail conditions; demo-account cost figures are a lower bound on live costs.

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

**Total: <!--gen:tests-->1127<!--/gen--> test items collected (`pytest --collect-only`; count generated by `src/readme_counts.py`, skips included). The per-file table above is hand-maintained and may lag. Prior entry "86 test functions" was a Bug #17-class hand-entered count that tallied only 5 of 9 test files.**
