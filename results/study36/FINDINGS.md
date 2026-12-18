# Study 36 -- FOMC surprise drift of the USD: FINDINGS

Auto-generated from `results/study36/gates.json` by `src/study36_report.py` (run commit `c5cbc37`; events SHA-256 `99fdde6fcedbad88`; source index SHA-256 `94fb825fb4d5487e`). No number in this file is hand-entered.

Data credit: Federal Reserve Bank of San Francisco, Monetary Policy Surprises / U.S. Monetary Policy Event-Study Database; Acosta, Ajello, Bauer, Loria and Miranda-Agrippino (2025), SF Fed Working Paper 2025-30.

Hypothesis (frozen): post-announcement drift of the USD over 1-5 days in the direction of the FOMC surprise; not the same-day reaction.

## Verdict (primary: ME sign, 142 events used of 142 scored, 2010-01-01 .. 2026-11-30)

**NOT CONFIRMED**  (CONFIRMED needs G1-G5 at one horizon; NOT CONFIRMED = G1 passes somewhere but no horizon passes all five; KILLED = G1 fails at both horizons)

| Horizon | Gate | Value | Threshold | Result |
|---|---|---|---|---|
| 1d | G1 | accuracy 0.505 (283 trades, 142 events); recentred p = 0.4244 | Holm threshold 0.0500 (rank 2) | FAIL |
| 1d | G2 | strategy +3.19 bp minus placebo +1.51 bp = +1.68 bp on 142 events; p = 0.3667 | > 0 and p < 0.05 | FAIL |
| 1d | G3 | mean net return +3.19 bp (284 trades) | > 0 | PASS |
| 1d | G4 | mean net return +3.19 bp | > null p95 +7.16 bp (null mean -0.22) | FAIL |
| 1d | G5 | first half +3.07 bp (164 trades), second half +3.36 bp (120 trades) | both > 0, each >= 40 trades | PASS |
| 5d | G1 | accuracy 0.599 (284 trades, 142 events); recentred p = 0.0009 | Holm threshold 0.0250 (rank 1) | PASS |
| 5d | G2 | strategy +11.10 bp minus placebo +17.41 bp = -6.31 bp on 142 events; p = 0.7066 | > 0 and p < 0.05 | FAIL |
| 5d | G3 | mean net return +11.10 bp (284 trades) | > 0 | PASS |
| 5d | G4 | mean net return +11.10 bp | > null p95 +17.75 bp (null mean +3.72) | FAIL |
| 5d | G5 | first half +9.57 bp (164 trades), second half +13.19 bp (120 trades) | both > 0, each >= 40 trades | PASS |

Events excluded for lacking a full 5-day hold: 0. Trades with a missing carry month (counted as zero carry): 1d 0, 5d 0.

### Minimum detectable effects (80% power, one-sided 0.05; report-only)

| Horizon | G1 accuracy MDE | G2 paired-difference MDE (bp) | G3/G4 net-return MDE (bp) |
|---|---|---|---|
| 1d | 0.080 | 13.22 | 11.74 |
| 5d | 0.081 | 29.51 | 23.29 |

## Report-only (no gate)

### Per pair

1d hold:

| pair | n trades | accuracy | mean net bp | mean gross pips | mean net pips |
|---|---|---|---|---|---|
| EURUSD | 142 | 0.48 | -0.8 | +0.5 | -1.1 |
| USDJPY | 142 | 0.53 | +7.1 | +10.9 | +9.3 |

5d hold:

| pair | n trades | accuracy | mean net bp | mean gross pips | mean net pips |
|---|---|---|---|---|---|
| EURUSD | 142 | 0.63 | +10.8 | +17.4 | +12.7 |
| USDJPY | 142 | 0.57 | +11.4 | +18.1 | +13.4 |

### Per half (0 = 2010-2019, 1 = 2020-2026)

1d hold:

| half | n trades | accuracy | mean net bp | mean gross pips | mean net pips |
|---|---|---|---|---|---|
| 0 | 164 | 0.53 | +3.1 | n/a | n/a |
| 1 | 120 | 0.47 | +3.4 | n/a | n/a |

5d hold:

| half | n trades | accuracy | mean net bp | mean gross pips | mean net pips |
|---|---|---|---|---|---|
| 0 | 164 | 0.60 | +9.6 | n/a | n/a |
| 1 | 120 | 0.60 | +13.2 | n/a | n/a |

### Unscheduled (1) vs scheduled (0) meetings

1d hold:

| unscheduled | n trades | accuracy | mean net bp | mean gross pips | mean net pips |
|---|---|---|---|---|---|
| 0 | 268 | 0.51 | +4.1 | n/a | n/a |
| 1 | 16 | 0.44 | -12.7 | n/a | n/a |

5d hold:

| unscheduled | n trades | accuracy | mean net bp | mean gross pips | mean net pips |
|---|---|---|---|---|---|
| 0 | 268 | 0.60 | +10.4 | n/a | n/a |
| 1 | 16 | 0.62 | +22.1 | n/a | n/a |

### Same-day USD reaction (USMPD monetary-event window) vs the sign of ME, and whether the 1- and 5-day drift continues that reaction

- 1d: ME sign agrees with the USD reaction in 104 of 142 events; the drift continues the reaction in 82 of 142 events
- 5d: ME sign agrees with the USD reaction in 104 of 142 events; the drift continues the reaction in 72 of 142 events

### STMT (statement window only) as the surprise: 142 events used (report-only, no verdict)

| Horizon | Gate | Value | Threshold | Result |
|---|---|---|---|---|
| 1d | G1 | accuracy 0.477 (283 trades, 142 events); recentred p = 0.7643 | Holm threshold 0.0500 (rank 2) | FAIL |
| 1d | G2 | strategy -1.93 bp minus placebo +1.51 bp = -3.44 bp on 142 events; p = 0.7465 | > 0 and p < 0.05 | FAIL |
| 1d | G3 | mean net return -1.93 bp (284 trades) | > 0 | FAIL |
| 1d | G4 | mean net return -1.93 bp | > null p95 +7.06 bp (null mean -0.10) | FAIL |
| 1d | G5 | first half +1.88 bp (164 trades), second half -7.13 bp (120 trades) | both > 0, each >= 40 trades | FAIL |
| 5d | G1 | accuracy 0.620 (284 trades, 142 events); recentred p = 0.0001 | Holm threshold 0.0250 (rank 1) | PASS |
| 5d | G2 | strategy +17.27 bp minus placebo +17.41 bp = -0.14 bp on 142 events; p = 0.5082 | > 0 and p < 0.05 | FAIL |
| 5d | G3 | mean net return +17.27 bp (284 trades) | > 0 | PASS |
| 5d | G4 | mean net return +17.27 bp | > null p95 +19.51 bp (null mean +4.61) | FAIL |
| 5d | G5 | first half +11.32 bp (164 trades), second half +25.40 bp (120 trades) | both > 0, each >= 40 trades | PASS |

### Subset |ME| >= 0.01 percentage points (1 bp): 77 events used (report-only, no verdict)

| Horizon | Gate | Value | Threshold | Result |
|---|---|---|---|---|
| 1d | G1 | accuracy 0.565 (154 trades, 77 events); recentred p = 0.0826 | Holm threshold 0.0500 (rank 2) | FAIL |
| 1d | G2 | strategy +9.05 bp minus placebo -2.05 bp = +11.10 bp on 77 events; p = 0.0927 | > 0 and p < 0.05 | FAIL |
| 1d | G3 | mean net return +9.05 bp (154 trades) | > 0 | PASS |
| 1d | G4 | mean net return +9.05 bp | > null p95 +9.56 bp (null mean -1.76) | FAIL |
| 1d | G5 | first half +8.10 bp (74 trades), second half +9.93 bp (80 trades) | both > 0, each >= 40 trades | PASS |
| 5d | G1 | accuracy 0.597 (154 trades, 77 events); recentred p = 0.0221 | Holm threshold 0.0250 (rank 1) | PASS |
| 5d | G2 | strategy +10.37 bp minus placebo +15.42 bp = -5.05 bp on 77 events; p = 0.6123 | > 0 and p < 0.05 | FAIL |
| 5d | G3 | mean net return +10.37 bp (154 trades) | > 0 | PASS |
| 5d | G4 | mean net return +10.37 bp | > null p95 +20.69 bp (null mean -0.73) | FAIL |
| 5d | G5 | first half +21.22 bp (74 trades), second half +0.32 bp (80 trades) | both > 0, each >= 40 trades | PASS |

The report-only sections contain many cells (pairs, halves, subsets), so a single cell is not evidence.
Carry rates were fetched through the Study 14/17 loader at run time (FRED), as in Studies 27, 33 and 35.

## Amendments

- none

## Notes

- 2026-12-18: Positive net and G5 reflect USD drift around FOMC dates in 2010-2026, not the surprise sign; no follow-up rule derived from the placebo.
