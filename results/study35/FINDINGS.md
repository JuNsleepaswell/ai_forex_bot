# Study 35 -- point-in-time LLM on central-bank statements: FINDINGS

Auto-generated from `results/study35/gates.json` by `src/study35_report.py` (run commit `c2dca94`; labels SHA-256 `4e83f9141ac05120`; baseline SHA-256 `b62c5f99b6c72662`). No number in this file is hand-entered.

Hypothesis (frozen): post-announcement drift over 1-5 days that a small LLM can read from statement tone; not the immediate reaction.

## Verdict (primary: 126 scored events, 2024-04-01 .. 2026-11-30)

**KILLED**  (CONFIRMED needs G1-G4 at one horizon; NOT CONFIRMED = G1 passes somewhere but no horizon passes all four; KILLED = G1 fails at both horizons)

| Horizon | Gate | Value | Threshold | Result |
|---|---|---|---|---|
| 1d | G1 | accuracy 0.468 (n=126); recentred p = 0.7808 | Holm threshold 0.0500 (rank 2) | FAIL |
| 1d | G2 | LLM 0.447 minus baseline 0.511 = -0.064 on 47 common events; p = 0.8604 | p < 0.05 and >= 25 common events | FAIL |
| 1d | G3 | mean net return -7.34 bp (n=126) | > 0 | FAIL |
| 1d | G4 | mean net return -7.34 bp | > null p95 +5.92 bp (null mean -1.09) | FAIL |
| 5d | G1 | accuracy 0.556 (n=126); recentred p = 0.1234 | Holm threshold 0.0250 (rank 1) | FAIL |
| 5d | G2 | LLM 0.489 minus baseline 0.511 = -0.021 on 47 common events; p = 0.6783 | p < 0.05 and >= 25 common events | FAIL |
| 5d | G3 | mean net return -0.13 bp (n=126) | > 0 | FAIL |
| 5d | G4 | mean net return -0.13 bp | > null p95 +10.22 bp (null mean -4.90) | FAIL |

Trades with a missing carry month (counted as zero carry): 1d 0, 5d 0.

### Minimum detectable effects (80% power, one-sided 0.05; report-only)

| Horizon | G1 accuracy MDE | G2 paired-difference MDE | G3/G4 net-return MDE (bp) |
|---|---|---|---|
| 1d | 0.112 | 0.173 | 10.65 |
| 5d | 0.111 | 0.175 | 24.72 |

## Report-only (no gate)

### Label distribution

| Group | Bank | binary H / D | three-way H / N / D |
|---|---|---|---|
| scored | Fed | 6 / 15 | 1 / 2 / 18 |
| scored | ECB | 5 / 16 | 2 / 1 / 18 |
| scored | BoE | 7 / 14 | 4 / 0 / 17 |
| scored | BoJ | 9 / 12 | 2 / 4 / 15 |
| scored | RBA | 12 / 9 | 6 / 0 / 15 |
| scored | BoC | 9 / 12 | 3 / 0 / 18 |
| scored | All | 48 / 78 | 18 / 7 / 101 |
| buffer | Fed | 0 / 2 | 0 / 1 / 1 |
| buffer | ECB | 1 / 1 | 0 / 1 / 1 |
| buffer | BoE | 0 / 2 | 0 / 0 / 2 |
| buffer | BoJ | 0 / 2 | 0 / 0 / 2 |
| buffer | All | 1 / 7 | 0 / 2 / 6 |
| contaminated | Fed | 11 / 4 | 7 / 3 / 5 |
| contaminated | ECB | 8 / 7 | 3 / 0 / 12 |
| contaminated | BoE | 2 / 13 | 2 / 0 / 13 |
| contaminated | BoJ | 0 / 15 | 0 / 3 / 12 |
| contaminated | All | 21 / 39 | 12 / 6 / 42 |

### LLM binary label vs the actual policy decision (scored events; decision read from each statement, cited in `results/study35/baseline.csv`)

| Bank | hike H/D | cut H/D | hold H/D | directional events | agree (hike=H, cut=D) |
|---|---|---|---|---|---|
| Fed | 1/0 | 2/4 | 3/11 | 7 | 5/7 |
| ECB | 2/0 | 0/8 | 3/8 | 10 | 10/10 |
| BoE | 1/0 | 1/5 | 5/9 | 7 | 6/7 |
| BoJ | 5/0 | 0/0 | 4/12 | 5 | 5/5 |
| RBA | 5/0 | 3/0 | 4/9 | 8 | 5/8 |
| BoC | 1/0 | 5/4 | 3/8 | 10 | 5/10 |
| **All** | 15/0 | 11/21 | 22/57 | 47 | 36/47 |

### Per bank (primary labels)

1d hold:

| bank | n | accuracy | mean net bp | mean gross pips | mean net pips |
|---|---|---|---|---|---|
| BoC | 21 | 0.48 | -13.3 | -16.5 | -18.7 |
| BoE | 21 | 0.57 | -10.2 | -10.0 | -13.2 |
| BoJ | 21 | 0.33 | -26.8 | -39.8 | -41.3 |
| ECB | 21 | 0.43 | +8.0 | +9.9 | +8.2 |
| Fed | 21 | 0.48 | -5.5 | -3.5 | -5.7 |
| RBA | 21 | 0.52 | +3.9 | +4.0 | +2.8 |

5d hold:

| bank | n | accuracy | mean net bp | mean gross pips | mean net pips |
|---|---|---|---|---|---|
| BoC | 21 | 0.57 | -13.0 | -12.1 | -18.1 |
| BoE | 21 | 0.43 | -14.4 | -13.7 | -19.6 |
| BoJ | 21 | 0.62 | -11.8 | -14.3 | -19.2 |
| ECB | 21 | 0.43 | -9.1 | -8.1 | -11.0 |
| Fed | 21 | 0.52 | -0.6 | +6.5 | -0.1 |
| RBA | 21 | 0.76 | +48.0 | +34.1 | +31.1 |

### Per pair

1d hold:

| pair | n | accuracy | mean net bp | mean gross pips | mean net pips |
|---|---|---|---|---|---|
| AUDUSD | 21 | 0.52 | +3.9 | +4.0 | +2.8 |
| EURUSD | 42 | 0.45 | +1.2 | +3.2 | +1.3 |
| GBPUSD | 21 | 0.57 | -10.2 | -10.0 | -13.2 |
| USDCAD | 21 | 0.48 | -13.3 | -16.5 | -18.7 |
| USDJPY | 21 | 0.33 | -26.8 | -39.8 | -41.3 |

5d hold:

| pair | n | accuracy | mean net bp | mean gross pips | mean net pips |
|---|---|---|---|---|---|
| AUDUSD | 21 | 0.76 | +48.0 | +34.1 | +31.1 |
| EURUSD | 42 | 0.48 | -4.8 | -0.8 | -5.6 |
| GBPUSD | 21 | 0.43 | -14.4 | -13.7 | -19.6 |
| USDCAD | 21 | 0.57 | -13.0 | -12.1 | -18.1 |
| USDJPY | 21 | 0.62 | -11.8 | -14.3 | -19.2 |

### Accuracy and net return by confidence tercile (first-token probability of the chosen label)

1d: low n=42 acc 0.48 net -10.5 bp; mid n=42 acc 0.48 net -6.3 bp; high n=42 acc 0.45 net -5.3 bp
5d: low n=42 acc 0.52 net +2.6 bp; mid n=42 acc 0.62 net +7.4 bp; high n=42 acc 0.52 net -10.4 bp

### Three-way run (neutral = no trade; report-only)

- 1d: 119 trades (7 neutral, no trade), accuracy 0.538, mean net return +3.13 bp
- 5d: 119 trades (7 neutral, no trade), accuracy 0.555, mean net return +2.81 bp

### Leak-buffer sensitivity: events from 2024-01-01 (134 events; report-only, no verdict)

| Horizon | Gate | Value | Threshold | Result |
|---|---|---|---|---|
| 1d | G1 | accuracy 0.478 (n=134); recentred p = 0.7238 | Holm threshold 0.0500 (rank 2) | FAIL |
| 1d | G2 | LLM 0.458 minus baseline 0.500 = -0.042 on 48 common events; p = 0.7655 | p < 0.05 and >= 25 common events | FAIL |
| 1d | G3 | mean net return -6.29 bp (n=134) | > 0 | FAIL |
| 1d | G4 | mean net return -6.29 bp | > null p95 +5.94 bp (null mean -0.70) | FAIL |
| 5d | G1 | accuracy 0.560 (n=134); recentred p = 0.0941 | Holm threshold 0.0250 (rank 1) | FAIL |
| 5d | G2 | LLM 0.500 minus baseline 0.500 = +0.000 on 48 common events; p = 0.5513 | p < 0.05 and >= 25 common events | FAIL |
| 5d | G3 | mean net return +0.33 bp (n=134) | > 0 | PASS |
| 5d | G4 | mean net return +0.33 bp | > null p95 +9.64 bp (null mean -4.84) | FAIL |

### In-cutoff 2022-2023 events (60 events; the model was TRAINED on this period, so this is contaminated and NOT a result; report-only)

| Horizon | Gate | Value | Threshold | Result |
|---|---|---|---|---|
| 1d | G1 | accuracy 0.683 (n=60); recentred p = 0.0006 | Holm threshold 0.0250 (rank 1) | PASS |
| 1d | G2 | LLM 0.697 minus baseline 0.515 = +0.182 on 33 common events; p = 0.0499 | p < 0.05 and >= 25 common events | PASS |
| 1d | G3 | mean net return +32.97 bp (n=60) | > 0 | PASS |
| 1d | G4 | mean net return +32.97 bp | > null p95 +22.79 bp (null mean +11.18) | PASS |
| 5d | G1 | accuracy 0.600 (n=60); recentred p = 0.0688 | Holm threshold 0.0500 (rank 2) | FAIL |
| 5d | G2 | LLM 0.667 minus baseline 0.485 = +0.182 on 33 common events; p = 0.0486 | p < 0.05 and >= 25 common events | PASS |
| 5d | G3 | mean net return +25.18 bp (n=60) | > 0 | PASS |
| 5d | G4 | mean net return +25.18 bp | > null p95 +25.70 bp (null mean +5.22) | FAIL |

Stats-run notes: trades overlap and are not netted; a decision's two horizons share a cluster; the report-only sections contain many cells (banks, pairs, terciles, sensitivity sets), so a single cell, for example one bank at one horizon, is not evidence.
Carry rates were fetched through the Study 14/17 loader at run time (FRED), as in Studies 27 and 33.

## Amendments

- 2026-12-18: Owner-approved change BEFORE any label was generated: G3 and G4 use the mean net RETURN per trade in basis points of notional (net of costs and swap), not pooled pips; pips per pair stay report-only. The constants block, the registry rows and the freeze-test pin were updated; nothing else changed.
