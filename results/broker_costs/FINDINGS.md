# Study 13a — MT5 Broker Cost Audit

**Correction (2026-12-16): the account behind every figure in this study was a prop-firm evaluation account (it has since expired), not a retail broker's demo. Its server's execution is likely simulated rather than a retail broker's real fills, so the spread, commission and swap figures may not represent what a retail account pays. Nothing below was recomputed; see `results/study20/FINDINGS.md` for which verdicts depend on them.**

**Bug #30 correction (2026-12-18):** the XAUUSD, XAUUSDmicro and XAGUSD round-trip costs below were corrected (commission converted through the contract size instead of the server-reported tick value, which is wrong for these three symbols): XAUUSD 519.28 -> 24.28 points, XAUUSDmicro 513.96 -> 63.96, XAGUSD 110 -> 101; XAUUSD cost/ATR 0.458 -> 0.021 (label viable@median).  Only the Cost-to-ATR table and the p99 ranking were re-derived (arithmetically from the recorded spreads and ATRs; the account has expired and 13a cannot be re-run); the rank-shift table and any other derived text for these three symbols are SUPERSEDED by `results/bug30/cost_table_corrected.csv`.  FX figures already include the $5/lot commission and are unchanged.  Originals: `results/bug30/BEFORE_AFTER.md`.

**Generated:** 2026-08-27 06:50 UTC  
**Scope:** Measurement only. No gates, no strategy. Pipeline count: 48 (unchanged).

---

## Broker Server Offset

| Field | Value |
|---|---|
| Detected offset | UTC+3 |
| Detection UTC | 2026-08-27T06:45:41.155157 |
| Tick staleness (min) | -179.8 |
| Bar cross-check offset | 3 |
| Agreement | True |

---

## Symbol Inventory

| Symbol | Description | Base | Profit | Stops Level | Freeze Level | Vol Min | Vol Step | Tick Value | Tick Size | Swap Mode | Swap Long | Swap Short |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| EURUSD | Euro vs US Dollar | EUR | USD | 0 | 0 | 0.01 | 0.01 | 1.0 | 1e-05 | 1 | -11.3136 | 1.3768 |
| GBPUSD | Great Britain Pound vs US Dollar | GBP | USD | 0 | 0 | 0.01 | 0.01 | 1.0 | 1e-05 | 1 | -4.584 | -4.2192 |
| USDCHF | US Dollar vs Swiss Franc | USD | CHF | 0 | 0 | 0.01 | 0.01 | 1.2412800079441921 | 1e-05 | 1 | 3.7248 | -14.0796 |
| USDJPY | US Dollar vs Japanese Yen | USD | JPY | 0 | 0 | 0.01 | 0.01 | 0.6275218534485464 | 0.001 | 1 | 0.3008 | -23.9604 |
| USDCAD | US Dollar vs Canadian Dollar | USD | CAD | 0 | 0 | 0.01 | 0.01 | 0.7200720072007201 | 1e-05 | 1 | 3.4888 | -15.534 |
| AUDUSD | Australian Dollar vs US Dollar | AUD | USD | 0 | 0 | 0.01 | 0.01 | 1.0 | 1e-05 | 1 | -1.2972000000000001 | -4.6056 |
| AUDNZD | Australian Dollar vs New Zealand Dollar | AUD | NZD | 0 | 0 | 0.01 | 0.01 | 0.5948500000000001 | 1e-05 | 1 | 0.5808 | -13.032 |
| AUDCAD | Australian Dollar vs Canadian Dollar | AUD | CAD | 0 | 0 | 0.01 | 0.01 | 0.7200720072007201 | 1e-05 | 1 | 1.5976 | -12.366 |
| AUDCHF | Australian Dollar vs Swiss Franc | AUD | CHF | 0 | 0 | 0.01 | 0.01 | 1.2412800079441921 | 1e-05 | 1 | 3.6408 | -11.9388 |
| AUDJPY | Australian Dollar vs Japanese Yen | AUD | JPY | 0 | 0 | 0.01 | 0.01 | 0.6275218534485464 | 0.001 | 1 | 2.2048 | -20.4984 |
| CHFJPY | Swiss Frank vs Japanese Yen | CHF | JPY | 0 | 0 | 0.01 | 0.01 | 0.6275218534485464 | 0.001 | 1 | -15.9444 | -3.5423999999999998 |
| EURGBP | Euro vs Great Britain Pound  | EUR | GBP | 0 | 0 | 0.01 | 0.01 | 1.3589700000000002 | 1e-05 | 1 | -8.8044 | 0.8048 |
| EURAUD | Euro vs Australian Dollar | EUR | AUD | 0 | 0 | 0.01 | 0.01 | 0.71844 | 1e-05 | 1 | -20.5236 | 4.5312 |
| EURCHF | Euro vs Swiss Franc | EUR | CHF | 0 | 0 | 0.01 | 0.01 | 1.2412800079441921 | 1e-05 | 1 | 1.7471999999999999 | -12.4632 |
| EURJPY | Euro vs Japanese Yen | EUR | JPY | 0 | 0 | 0.01 | 0.01 | 0.6275218534485464 | 0.001 | 1 | -7.4508 | -17.6664 |
| EURNZD | Euro vs New Zealand Dollar | EUR | NZD | 0 | 0 | 0.01 | 0.01 | 0.5948500000000001 | 1e-05 | 1 | -11.5812 | -2.9508 |
| EURCAD | Euro vs Canadian Dollar | EUR | CAD | 0 | 0 | 0.01 | 0.01 | 0.7200720072007201 | 1e-05 | 1 | -6.858 | -5.1876 |
| GBPCHF | Great Britain Pound vs Swiss Franc | GBP | CHF | 0 | 0 | 0.01 | 0.01 | 1.2412800079441921 | 1e-05 | 1 | 6.7064 | -18.1116 |
| GBPJPY | Great Britain Pound vs Japanese Yen | GBP | JPY | 0 | 0 | 0.01 | 0.01 | 0.6275218534485464 | 0.001 | 1 | 3.2344 | -34.0284 |
| CADCHF | Canadian Dollar vs Swiss Franc | CAD | CHF | 0 | 0 | 0.01 | 0.01 | 1.2412800079441921 | 1e-05 | 1 | 0.2432 | -8.9316 |
| CADJPY | Canadian Dollar vs Japanese Yen (1 lot = 100,000 CAD) | CAD | JPY | 0 | 1 | 0.01 | 0.01 | 0.6275218534485464 | 0.001 | 1 | 0.9392 | -11.2884 |
| GBPAUD | British Pound vs Australian Dollar (1 lot = 100,000 GBP) | GBP | AUD | 0 | 1 | 0.01 | 0.01 | 0.71844 | 1e-05 | 1 | -14.7432 | -2.6304 |
| GBPCAD | Great Britain Pound vs Canadian Dollar (1 lot = 100,000 GBP) | GBP | CAD | 0 | 1 | 0.01 | 0.01 | 0.7200720072007201 | 1e-05 | 1 | 1.7872 | -16.5684 |
| GBPNZD | Great British Pound vs New Zealand Dollar (1 lot = 100,000 GBP) | GBP | NZD | 0 | 1 | 0.01 | 0.01 | 0.5948500000000001 | 1e-05 | 1 | -8.0532 | -24.7308 |
| NZDCAD | New Zealand Dollar vs Canadian Dollar (1 lot = 100,000 NZD) | NZD | CAD | 0 | 1 | 0.01 | 0.01 | 0.7200720072007201 | 1e-05 | 1 | -3.5112 | -6.0936 |
| NZDCHF | New Zealand Dollar vs Swiss Franc (1 lot = 100,000 NZD) | NZD | CHF | 0 | 1 | 0.01 | 0.01 | 1.2412800079441921 | 1e-05 | 1 | 1.232 | -7.044 |
| NZDJPY | New Zealand Dollar vs Japanese Yen (1 lot = 100,000 NZD) | NZD | JPY | 0 | 1 | 0.01 | 0.01 | 0.6275218534485464 | 0.001 | 1 | 0.8104 | -11.6172 |
| NZDUSD | New Zealand Dollar vs US Dollar (1 lot = 100,000 NZD) | NZD | USD | 0 | 0 | 0.01 | 0.01 | 1.0 | 1e-05 | 1 | -4.3344 | -0.3852 |
| XAGUSD | Silver Spot (1 Lot = 5000 oz) | USD | USD | 0 | 1 | 0.01 | 0.01 | 0.5 | 0.001 | 1 | -17.9172 | 1.2952 |
| XAUUSD | Gold Spot (1 Lot = 100 oz) | USD | USD | 0 | 1 | 0.01 | 0.01 | 0.01 | 0.01 | 1 | -93.1728 | 21.6848 |
| XAUUSDmicro | Gold Spot (1 Lot = 10 oz) | USD | USD | 0 | 1 | 0.01 | 0.01 | 0.01 | 0.01 | 1 | -93.1728 | 21.6848 |
| DJI30 | US Wall Street 30 Cash Index | USD | USD | 0 | 0 | 0.01 | 0.01 | 0.05 | 0.01 | 5 | -7.38 | -0.8 |
| FTSE100 | UK 100 Cash Index   | GBP | GBP | 0 | 0 | 0.01 | 0.01 | 0.135897 | 0.01 | 5 | -7.38 | -0.8 |
| GER40 | Germany 40 Cash Index | EUR | EUR | 0 | 0 | 0.01 | 0.01 | 0.2913525 | 0.01 | 5 | -7.38 | -0.8 |
| JP225 | Japan 225 Cash Index  | JPY | JPY | 0 | 0 | 0.01 | 0.01 | 0.0006275218534485465 | 0.01 | 5 | -7.38 | -0.8 |
| NDX100 | US Tech 100 Cash Index | USD | USD | 0 | 0 | 0.01 | 0.01 | 0.2 | 0.01 | 5 | -7.38 | -0.8 |
| SPX500 | US SPX 500 Cash Index | USD | USD | 0 | 0 | 0.01 | 0.01 | 0.5 | 0.01 | 5 | -7.38 | -0.8 |
| STX50 | EU Stocks 50 Cash Index | EUR | EUR | 0 | 0 | 0.01 | 0.01 | 0.116541 | 0.01 | 5 | -7.38 | -0.8 |
| UKOIL | Crude Oil Brent - Spot | USD | USD | 0 | 0 | 0.01 | 0.01 | 0.001 | 0.001 | 1 | 108.56 | -308.544 |
| USOIL | Crude Oil West Texas - Spot | USD | USD | 0 | 0 | 0.01 | 0.01 | 0.001 | 0.001 | 1 | 99.905 | -287.772 |
| BTCUSD | Bitcoin vs US Dollar | USD | USD | 5 | 0 | 0.01 | 0.01 | 0.01 | 0.01 | 5 | -40.0 | 0.0 |
| ETHUSD | Ethereum vs US Dollar | USD | USD | 5 | 0 | 0.01 | 0.01 | 0.01 | 0.01 | 5 | -40.0 | 0.0 |

---

## Tick History Validation

**Validation design — baseline-only (Option B):**  
Rollover validation (22:00–02:00 server) fires 03:00–07:00 KL. Baseline validation (09:00–11:00 server) fires 14:00–16:00 KL.  
Baseline-only is not a reduced Option C. It is the more informative test per unit of effort:

- The London session supplies most of the non-rollover cost-to-ATR ranking. If the archive is unreliable, London is where it matters.
- If live and historical London medians agree within 10%, that is evidence the archive is not systematically normalised — which raises confidence in rollover figures without proving them.
- If London diverges, the entire archive is suspect and rollover is moot: everything needs live sampling.

Decision made on cost-benefit grounds before results. It cannot be revisited after baseline results are known — adding rollover after a favourable baseline result would be post-hoc gate selection.

**Rollover scope release:** Rollover statistics are sourced from `copy_ticks_range` tick history.  
> **Source: copy_ticks_range — NOT live-validated. May understate true widening during rollover events. Treat rollover figures with caution.**

> **NOTE:** Baseline validation not yet run. London-session tick-history accuracy unverified. Run `--validate-baseline` before interpreting spread statistics.


---

## Spread by Session

> Rollover = 23:30–00:29 server time. Never included in weighted average. Session-weighted average uses Asian/London/Overlap/NY/Thin with weights 7.5/5.0/4.0/3.0/3.5 hours.

**EURUSD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 1.00 | 1.00 | 3.00 | 12.00 | 13.00 | 22873 | 14 |  |
| Asian | 1.00 | 1.00 | 5.00 | 30.00 | 84.00 | 109379 | 13 |  |
| London | 1.00 | 1.00 | 5.00 | 5.00 | 13.00 | 99920 | 12 |  |
| Overlap | 1.00 | 1.00 | 3.00 | 3.00 | 32.00 | 112312 | 11 |  |
| NY | 1.00 | 1.00 | 3.00 | 11.00 | 70.00 | 126816 | 11 |  |
| Thin | 1.00 | 1.00 | 3.00 | 3.00 | 20.00 | 133200 | 11 |  |

Session-weighted median: **1.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**GBPUSD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 1.00 | 1.00 | 7.00 | 11.00 | 56.00 | 30243 | 14 |  |
| Asian | 3.00 | 1.00 | 9.00 | 92.00 | 206.00 | 173141 | 13 |  |
| London | 2.00 | 1.00 | 8.00 | 8.00 | 94.00 | 157283 | 12 |  |
| Overlap | 1.00 | 1.00 | 6.00 | 6.00 | 58.00 | 161266 | 11 |  |
| NY | 1.00 | 1.00 | 6.00 | 11.00 | 128.00 | 158816 | 11 |  |
| Thin | 1.00 | 1.00 | 6.00 | 7.00 | 70.00 | 165134 | 11 |  |

Session-weighted median: **1.87 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.53**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**USDCHF**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 3.00 | 1.00 | 3.00 | 33.00 | 62.00 | 16761 | 14 |  |
| Asian | 3.00 | 1.00 | 27.00 | 83.00 | 276.00 | 85548 | 13 |  |
| London | 2.00 | 1.00 | 4.00 | 4.00 | 32.00 | 72908 | 12 |  |
| Overlap | 2.00 | 1.00 | 3.00 | 3.00 | 33.00 | 93118 | 11 |  |
| NY | 2.00 | 1.00 | 3.00 | 33.00 | 212.00 | 96553 | 11 |  |
| Thin | 2.00 | 1.00 | 3.00 | 3.00 | 33.00 | 105960 | 11 |  |

Session-weighted median: **2.33 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.29**  

**USDJPY**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 3.00 | 1.00 | 8.00 | 16.00 | 38.00 | 31111 | 14 |  |
| Asian | 2.00 | 1.00 | 10.00 | 55.00 | 169.00 | 165416 | 13 |  |
| London | 1.00 | 1.00 | 9.00 | 9.00 | 37.00 | 136114 | 12 |  |
| Overlap | 1.00 | 1.00 | 7.00 | 7.00 | 35.00 | 130410 | 11 |  |
| NY | 1.00 | 1.00 | 7.00 | 35.00 | 138.00 | 135876 | 11 |  |
| Thin | 1.00 | 1.00 | 7.00 | 8.00 | 34.00 | 149931 | 11 |  |

Session-weighted median: **1.33 pts** (excluded: none)  
Rollover / weighted-median ratio: **2.26**  

**USDCAD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 3.00 | 2.00 | 5.00 | 16.00 | 39.00 | 28205 | 14 |  |
| Asian | 4.00 | 2.00 | 17.00 | 54.00 | 152.00 | 143776 | 13 |  |
| London | 4.00 | 3.00 | 6.00 | 6.00 | 35.00 | 118848 | 12 |  |
| Overlap | 4.00 | 2.00 | 5.00 | 5.00 | 35.00 | 124891 | 11 |  |
| NY | 3.00 | 2.00 | 5.00 | 33.00 | 55.00 | 136188 | 11 |  |
| Thin | 3.00 | 2.00 | 4.00 | 5.00 | 35.00 | 149966 | 11 |  |

Session-weighted median: **3.72 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.81**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**AUDUSD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 2.00 | 1.00 | 3.00 | 13.00 | 33.00 | 19638 | 14 |  |
| Asian | 2.00 | 1.00 | 6.00 | 59.00 | 114.00 | 108959 | 13 |  |
| London | 2.00 | 1.00 | 3.00 | 3.00 | 32.00 | 103908 | 12 |  |
| Overlap | 2.00 | 1.00 | 2.00 | 2.00 | 32.00 | 101967 | 11 |  |
| NY | 1.00 | 1.00 | 2.00 | 31.00 | 98.00 | 106687 | 11 |  |
| Thin | 1.00 | 1.00 | 2.00 | 3.00 | 32.00 | 121950 | 11 |  |

Session-weighted median: **1.72 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.16**  

**AUDNZD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 11.00 | 7.00 | 17.00 | 29.00 | 86.00 | 30730 | 14 |  |
| Asian | 13.00 | 7.00 | 118.00 | 332.00 | 416.00 | 176072 | 13 |  |
| London | 11.00 | 7.00 | 18.00 | 19.00 | 45.00 | 168210 | 12 |  |
| Overlap | 11.00 | 7.00 | 15.00 | 15.00 | 45.00 | 163306 | 11 |  |
| NY | 11.00 | 7.00 | 15.00 | 39.00 | 319.00 | 153102 | 11 |  |
| Thin | 9.00 | 7.00 | 15.00 | 17.00 | 45.00 | 178730 | 11 |  |

Session-weighted median: **11.35 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.97**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**AUDCAD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 10.00 | 8.00 | 14.00 | 29.04 | 62.00 | 31697 | 14 |  |
| Asian | 11.00 | 8.00 | 30.00 | 133.00 | 170.00 | 173622 | 13 |  |
| London | 10.00 | 8.00 | 14.00 | 15.00 | 43.00 | 157936 | 12 |  |
| Overlap | 10.00 | 8.00 | 12.00 | 12.00 | 42.00 | 163340 | 11 |  |
| NY | 10.00 | 8.00 | 12.00 | 39.00 | 130.00 | 159043 | 11 |  |
| Thin | 10.00 | 8.00 | 12.00 | 14.00 | 45.00 | 181868 | 11 |  |

Session-weighted median: **10.33 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.97**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**AUDCHF**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 8.00 | 7.00 | 10.00 | 28.00 | 56.00 | 28333 | 14 |  |
| Asian | 8.00 | 7.00 | 43.00 | 108.00 | 196.00 | 152756 | 13 |  |
| London | 8.00 | 7.00 | 10.00 | 11.00 | 38.00 | 138885 | 12 |  |
| Overlap | 8.00 | 7.00 | 9.00 | 9.00 | 39.00 | 153031 | 11 |  |
| NY | 8.00 | 7.00 | 9.00 | 38.00 | 161.00 | 144076 | 11 |  |
| Thin | 8.00 | 7.00 | 9.00 | 10.00 | 39.00 | 171012 | 11 |  |

Session-weighted median: **8.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**AUDJPY**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 9.00 | 7.00 | 15.00 | 28.00 | 46.00 | 41965 | 14 |  |
| Asian | 10.00 | 7.00 | 20.00 | 139.00 | 187.00 | 223185 | 13 |  |
| London | 9.00 | 7.00 | 15.00 | 16.00 | 43.00 | 194408 | 12 |  |
| Overlap | 9.00 | 7.00 | 13.00 | 14.00 | 42.00 | 181941 | 11 |  |
| NY | 9.00 | 7.00 | 13.00 | 39.00 | 143.00 | 178957 | 11 |  |
| Thin | 8.00 | 7.00 | 13.00 | 15.00 | 40.00 | 210039 | 11 |  |

Session-weighted median: **9.17 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.98**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**CHFJPY**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 10.00 | 6.00 | 19.00 | 28.00 | 113.00 | 43309 | 14 |  |
| Asian | 12.00 | 6.00 | 41.00 | 291.00 | 706.00 | 219414 | 13 |  |
| London | 10.00 | 6.00 | 21.00 | 23.00 | 45.00 | 173210 | 12 |  |
| Overlap | 10.00 | 6.00 | 17.00 | 18.00 | 45.00 | 179154 | 11 |  |
| NY | 9.00 | 6.00 | 18.00 | 41.00 | 493.00 | 177498 | 11 |  |
| Thin | 8.00 | 6.00 | 18.00 | 19.00 | 90.00 | 206546 | 11 |  |

Session-weighted median: **10.22 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.98**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**EURGBP**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 5.00 | 5.00 | 7.00 | 26.00 | 67.00 | 24142 | 14 |  |
| Asian | 6.00 | 5.00 | 39.00 | 69.00 | 198.00 | 125808 | 13 |  |
| London | 5.00 | 5.00 | 7.00 | 7.00 | 92.00 | 94120 | 12 |  |
| Overlap | 5.00 | 5.00 | 6.00 | 6.00 | 44.00 | 108008 | 11 |  |
| NY | 5.00 | 5.00 | 6.00 | 36.00 | 122.00 | 93717 | 11 |  |
| Thin | 5.00 | 5.00 | 7.00 | 7.00 | 69.00 | 118193 | 11 |  |

Session-weighted median: **5.33 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.94**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**EURAUD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 10.00 | 7.00 | 16.00 | 29.00 | 48.00 | 40541 | 14 |  |
| Asian | 11.00 | 7.00 | 26.00 | 188.00 | 269.00 | 213455 | 13 |  |
| London | 10.00 | 7.00 | 17.00 | 19.00 | 44.00 | 195353 | 12 |  |
| Overlap | 10.00 | 7.00 | 14.00 | 15.00 | 45.00 | 203343 | 11 |  |
| NY | 10.00 | 7.00 | 14.00 | 39.00 | 197.00 | 206453 | 11 |  |
| Thin | 9.00 | 7.00 | 14.00 | 16.00 | 42.00 | 226404 | 11 |  |

Session-weighted median: **10.17 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.98**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**EURCHF**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 7.00 | 5.00 | 9.00 | 36.00 | 74.00 | 18091 | 14 |  |
| Asian | 8.00 | 5.00 | 73.00 | 100.00 | 493.00 | 113629 | 13 |  |
| London | 8.00 | 5.00 | 11.00 | 11.00 | 40.00 | 93980 | 12 |  |
| Overlap | 7.00 | 5.00 | 8.00 | 8.00 | 38.00 | 111479 | 11 |  |
| NY | 6.00 | 5.00 | 8.00 | 37.00 | 269.00 | 103424 | 11 |  |
| Thin | 6.00 | 5.00 | 8.00 | 9.00 | 56.00 | 108694 | 11 |  |

Session-weighted median: **7.26 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.96**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**EURJPY**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 8.00 | 5.00 | 11.00 | 31.00 | 41.00 | 32585 | 14 |  |
| Asian | 9.00 | 5.00 | 28.00 | 104.00 | 369.00 | 185942 | 13 |  |
| London | 8.00 | 6.00 | 13.00 | 13.00 | 39.00 | 161494 | 12 |  |
| Overlap | 8.00 | 6.00 | 10.00 | 10.00 | 40.00 | 181226 | 11 |  |
| NY | 8.00 | 5.00 | 10.00 | 37.00 | 228.00 | 192392 | 11 |  |
| Thin | 8.00 | 5.00 | 11.00 | 11.00 | 89.00 | 190683 | 11 |  |

Session-weighted median: **8.33 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.96**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**EURNZD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 14.00 | 9.00 | 21.00 | 50.00 | 189.00 | 37543 | 14 |  |
| Asian | 16.00 | 9.00 | 47.00 | 434.00 | 656.00 | 203229 | 13 |  |
| London | 15.00 | 9.00 | 25.00 | 28.00 | 122.00 | 189228 | 12 |  |
| Overlap | 13.00 | 9.00 | 20.00 | 21.00 | 121.00 | 196506 | 11 |  |
| NY | 13.00 | 9.00 | 20.00 | 110.00 | 578.00 | 188533 | 11 |  |
| Thin | 12.00 | 9.00 | 19.00 | 21.00 | 121.00 | 205317 | 11 |  |

Session-weighted median: **14.26 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.98**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**EURCAD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 9.00 | 7.00 | 13.00 | 29.00 | 43.00 | 38469 | 14 |  |
| Asian | 9.00 | 7.00 | 23.00 | 113.00 | 254.00 | 199820 | 13 |  |
| London | 9.00 | 7.00 | 15.00 | 17.00 | 43.00 | 180952 | 12 |  |
| Overlap | 9.00 | 7.00 | 13.00 | 13.00 | 43.00 | 202343 | 11 |  |
| NY | 9.00 | 7.00 | 13.00 | 37.00 | 154.00 | 196702 | 11 |  |
| Thin | 9.00 | 7.00 | 12.00 | 13.00 | 73.00 | 211347 | 11 |  |

Session-weighted median: **9.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**GBPCHF**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 10.00 | 6.00 | 15.00 | 28.00 | 111.00 | 39706 | 14 |  |
| Asian | 11.00 | 7.00 | 45.00 | 198.00 | 393.00 | 209165 | 13 |  |
| London | 11.00 | 7.00 | 16.00 | 17.00 | 88.00 | 180625 | 12 |  |
| Overlap | 10.00 | 6.00 | 14.00 | 14.00 | 54.00 | 207042 | 11 |  |
| NY | 9.00 | 6.00 | 14.00 | 39.00 | 278.00 | 192864 | 11 |  |
| Thin | 9.00 | 6.00 | 14.00 | 15.00 | 65.00 | 214158 | 11 |  |

Session-weighted median: **10.26 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.97**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**GBPJPY**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 16.00 | 11.00 | 29.00 | 32.00 | 124.00 | 60173 | 14 |  |
| Asian | 18.00 | 11.00 | 35.00 | 229.00 | 464.00 | 304774 | 13 |  |
| London | 16.00 | 12.00 | 28.00 | 34.00 | 205.00 | 252874 | 12 |  |
| Overlap | 16.00 | 11.00 | 25.00 | 28.00 | 110.00 | 263365 | 11 |  |
| NY | 16.00 | 11.00 | 25.00 | 45.00 | 235.00 | 259860 | 11 |  |
| Thin | 14.00 | 10.00 | 25.00 | 30.00 | 131.00 | 291155 | 11 |  |

Session-weighted median: **16.35 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.98**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**CADCHF**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 8.00 | 7.00 | 9.00 | 28.00 | 68.00 | 25433 | 14 |  |
| Asian | 8.00 | 7.00 | 36.00 | 95.00 | 204.00 | 129659 | 13 |  |
| London | 8.00 | 7.00 | 10.00 | 10.00 | 39.00 | 113585 | 12 |  |
| Overlap | 8.00 | 7.00 | 9.00 | 9.00 | 38.00 | 142215 | 11 |  |
| NY | 8.00 | 7.00 | 9.00 | 37.00 | 166.00 | 132640 | 11 |  |
| Thin | 8.00 | 7.00 | 9.00 | 9.00 | 45.00 | 152030 | 11 |  |

Session-weighted median: **8.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**CADJPY**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 8.00 | 7.00 | 13.00 | 28.00 | 44.00 | 38706 | 14 |  |
| Asian | 9.00 | 7.00 | 19.00 | 98.00 | 222.00 | 200718 | 13 |  |
| London | 9.00 | 7.00 | 14.00 | 15.00 | 43.00 | 166577 | 12 |  |
| Overlap | 8.00 | 7.00 | 12.00 | 13.00 | 42.00 | 171527 | 11 |  |
| NY | 8.00 | 7.00 | 13.00 | 38.00 | 121.00 | 167041 | 11 |  |
| Thin | 8.00 | 7.00 | 12.00 | 13.00 | 40.00 | 188911 | 11 |  |

Session-weighted median: **8.54 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.94**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**GBPAUD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 12.00 | 7.00 | 23.00 | 28.00 | 102.00 | 46031 | 14 |  |
| Asian | 14.00 | 7.00 | 45.00 | 285.00 | 348.00 | 242639 | 13 |  |
| London | 13.00 | 7.00 | 22.00 | 25.00 | 149.00 | 217791 | 12 |  |
| Overlap | 12.00 | 7.00 | 19.00 | 20.00 | 92.00 | 228281 | 11 |  |
| NY | 11.00 | 7.00 | 19.00 | 38.00 | 223.00 | 216186 | 11 |  |
| Thin | 11.00 | 7.00 | 19.00 | 23.00 | 109.00 | 240956 | 11 |  |

Session-weighted median: **12.59 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.95**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**GBPCAD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 10.00 | 6.00 | 19.00 | 27.00 | 134.00 | 44587 | 14 |  |
| Asian | 12.00 | 7.00 | 33.00 | 220.00 | 338.00 | 230902 | 13 |  |
| London | 11.00 | 7.00 | 20.00 | 22.00 | 144.00 | 203322 | 12 |  |
| Overlap | 10.00 | 7.00 | 18.00 | 18.00 | 89.00 | 228427 | 11 |  |
| NY | 10.00 | 7.00 | 18.00 | 37.00 | 209.00 | 210058 | 11 |  |
| Thin | 10.00 | 7.00 | 18.00 | 19.00 | 150.00 | 228011 | 11 |  |

Session-weighted median: **10.87 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.92**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**GBPNZD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 16.00 | 8.00 | 30.00 | 31.00 | 207.00 | 45128 | 14 |  |
| Asian | 20.00 | 9.00 | 197.00 | 559.00 | 778.00 | 241635 | 13 |  |
| London | 19.00 | 8.00 | 33.00 | 36.00 | 185.00 | 217036 | 12 |  |
| Overlap | 16.00 | 8.00 | 28.00 | 29.00 | 115.00 | 230524 | 11 |  |
| NY | 15.00 | 8.00 | 26.00 | 41.71 | 582.00 | 214330 | 11 |  |
| Thin | 15.00 | 8.00 | 27.00 | 30.00 | 137.00 | 236138 | 11 |  |

Session-weighted median: **17.67 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.91**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**NZDCAD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 9.00 | 7.00 | 11.00 | 28.00 | 70.00 | 27167 | 14 |  |
| Asian | 9.00 | 7.00 | 73.00 | 197.00 | 267.00 | 157653 | 13 |  |
| London | 9.00 | 7.00 | 13.00 | 13.00 | 41.00 | 147291 | 12 |  |
| Overlap | 8.00 | 7.00 | 11.00 | 11.00 | 41.00 | 153071 | 11 |  |
| NY | 8.00 | 7.00 | 11.00 | 37.00 | 225.00 | 142183 | 11 |  |
| Thin | 8.00 | 7.00 | 11.00 | 11.00 | 41.00 | 158955 | 11 |  |

Session-weighted median: **8.54 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.05**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**NZDCHF**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 8.00 | 7.00 | 10.00 | 28.00 | 72.00 | 26145 | 14 |  |
| Asian | 8.00 | 7.00 | 39.00 | 134.00 | 176.00 | 145760 | 13 |  |
| London | 8.00 | 7.00 | 10.00 | 11.00 | 39.00 | 136265 | 12 |  |
| Overlap | 8.00 | 7.00 | 9.00 | 10.00 | 39.00 | 151941 | 11 |  |
| NY | 8.00 | 7.00 | 10.00 | 37.00 | 144.00 | 138083 | 11 |  |
| Thin | 8.00 | 7.00 | 9.00 | 10.00 | 40.00 | 159115 | 11 |  |

Session-weighted median: **8.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**NZDJPY**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 10.00 | 7.00 | 14.00 | 29.00 | 78.00 | 36579 | 14 |  |
| Asian | 10.00 | 7.00 | 23.00 | 216.00 | 307.00 | 201213 | 13 |  |
| London | 10.00 | 7.00 | 15.00 | 17.00 | 44.00 | 178687 | 12 |  |
| Overlap | 9.00 | 7.00 | 13.00 | 14.00 | 43.00 | 173424 | 11 |  |
| NY | 9.00 | 7.00 | 14.00 | 39.00 | 255.00 | 161831 | 11 |  |
| Thin | 8.00 | 7.00 | 14.00 | 14.00 | 41.00 | 184438 | 11 |  |

Session-weighted median: **9.39 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.06**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**NZDUSD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 2.00 | 1.00 | 3.00 | 14.00 | 53.00 | 16487 | 14 |  |
| Asian | 2.00 | 1.00 | 32.00 | 115.00 | 190.00 | 98422 | 13 |  |
| London | 2.00 | 1.00 | 4.00 | 4.00 | 33.00 | 97987 | 12 |  |
| Overlap | 2.00 | 1.00 | 3.00 | 3.00 | 33.00 | 99548 | 11 |  |
| NY | 2.00 | 1.00 | 3.00 | 31.00 | 161.00 | 94560 | 11 |  |
| Thin | 1.00 | 1.00 | 3.00 | 3.00 | 33.00 | 103285 | 11 |  |

Session-weighted median: **1.85 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.08**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**XAGUSD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 100.00 | 100.00 | 100.00 | 100.00 | 131.00 | 64625 | 14 |  |
| Asian | 100.00 | 100.00 | 100.00 | 100.00 | 1497.00 | 324031 | 13 |  |
| London | 100.00 | 100.00 | 100.00 | 100.00 | 131.00 | 296194 | 12 |  |
| Overlap | 100.00 | 100.00 | 100.00 | 100.00 | 131.00 | 215372 | 11 |  |
| NY | 100.00 | 100.00 | 100.00 | 131.00 | 182.00 | 266033 | 11 |  |
| Thin | 100.00 | 100.00 | 100.00 | 100.00 | 131.00 | 341998 | 11 |  |

Session-weighted median: **100.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**XAUUSD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 17.00 | 15.00 | 20.00 | 20.00 | 168.00 | 128778 | 14 |  |
| Asian | 22.00 | 17.00 | 49.00 | 51.00 | 511.00 | 716596 | 13 |  |
| London | 20.00 | 16.00 | 23.00 | 35.00 | 168.00 | 614618 | 12 |  |
| Overlap | 17.00 | 15.00 | 20.00 | 30.00 | 168.00 | 400055 | 11 |  |
| NY | 17.00 | 15.00 | 20.00 | 162.00 | 490.00 | 467163 | 11 |  |
| Thin | 17.00 | 15.00 | 20.00 | 20.00 | 168.00 | 636844 | 11 |  |

Session-weighted median: **19.28 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.88**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**XAUUSDmicro**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 12.00 | 12.00 | 12.00 | 12.00 | 13.00 | 128780 | 14 |  |
| Asian | 16.00 | 12.00 | 43.00 | 44.00 | 504.00 | 718194 | 13 |  |
| London | 15.00 | 12.00 | 16.00 | 29.00 | 65.00 | 615894 | 12 |  |
| Overlap | 12.00 | 12.00 | 12.00 | 24.00 | 105.00 | 400040 | 11 |  |
| NY | 12.00 | 12.00 | 12.00 | 12.00 | 337.00 | 467122 | 11 |  |
| Thin | 12.00 | 12.00 | 12.00 | 12.00 | 143.00 | 636800 | 11 |  |

Session-weighted median: **13.96 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.86**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**DJI30**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 100.00 | 100.00 | 200.00 | 300.00 | 2176.00 | 60409 | 14 |  |
| Asian | 100.00 | 100.00 | 200.00 | 880.00 | 5280.00 | 192001 | 13 |  |
| London | 100.00 | 100.00 | 200.00 | 200.00 | 1100.00 | 92193 | 12 |  |
| Overlap | 100.00 | 100.00 | 200.00 | 200.00 | 2180.00 | 120462 | 11 |  |
| NY | 100.00 | 100.00 | 200.00 | 1100.00 | 10980.00 | 192764 | 11 |  |
| Thin | 100.00 | 100.00 | 200.00 | 200.00 | 1871.00 | 319099 | 11 |  |

Session-weighted median: **100.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**FTSE100**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 70.00 | 70.00 | 70.00 | 270.00 | 870.00 | 8070 | 14 |  |
| Asian | 70.00 | 70.00 | 600.00 | 600.00 | 870.00 | 104631 | 13 |  |
| London | 70.00 | 70.00 | 70.00 | 70.00 | 1893.00 | 76281 | 12 |  |
| Overlap | 70.00 | 70.00 | 70.00 | 70.00 | 870.00 | 101824 | 11 |  |
| NY | 70.00 | 70.00 | 70.00 | 870.00 | 2343.00 | 79635 | 11 |  |
| Thin | 70.00 | 70.00 | 70.00 | 70.00 | 870.00 | 75683 | 11 |  |

Session-weighted median: **70.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**GER40**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 200.00 | 200.00 | 200.00 | 1600.00 | 1600.00 | 14736 | 14 |  |
| Asian | 400.00 | 200.00 | 850.00 | 850.00 | 2594.00 | 76623 | 13 |  |
| London | 400.00 | 200.00 | 400.00 | 400.00 | 1800.00 | 53199 | 12 |  |
| Overlap | 200.00 | 200.00 | 200.00 | 200.00 | 1600.00 | 174770 | 11 |  |
| NY | 200.00 | 200.00 | 200.00 | 1600.00 | 6286.00 | 127429 | 11 |  |
| Thin | 200.00 | 200.00 | 200.00 | 200.00 | 1895.00 | 113031 | 11 |  |

Session-weighted median: **308.70 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.65**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**JP225**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 1000.00 | 1000.00 | 1000.00 | 1000.00 | 2000.00 | 22289 | 14 |  |
| Asian | 1000.00 | 1000.00 | 1000.00 | 1000.00 | 2000.00 | 221238 | 13 |  |
| London | 1000.00 | 1000.00 | 1000.00 | 1000.00 | 2000.00 | 188454 | 12 |  |
| Overlap | 1000.00 | 1000.00 | 1000.00 | 1000.00 | 2000.00 | 96795 | 11 |  |
| NY | 1000.00 | 1000.00 | 1000.00 | 2000.00 | 2000.00 | 123541 | 11 |  |
| Thin | 1000.00 | 1000.00 | 1000.00 | 1000.00 | 2000.00 | 156519 | 11 |  |

Session-weighted median: **1000.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**NDX100**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 160.00 | 160.00 | 300.00 | 300.00 | 1289.00 | 162838 | 14 |  |
| Asian | 160.00 | 160.00 | 300.00 | 300.00 | 1190.00 | 764609 | 13 |  |
| London | 160.00 | 160.00 | 300.00 | 300.00 | 1060.00 | 559979 | 12 |  |
| Overlap | 160.00 | 160.00 | 300.00 | 300.00 | 1060.00 | 448835 | 11 |  |
| NY | 160.00 | 160.00 | 300.00 | 340.00 | 3415.00 | 493233 | 11 |  |
| Thin | 160.00 | 160.00 | 300.00 | 300.00 | 1434.00 | 754107 | 11 |  |

Session-weighted median: **160.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**SPX500**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 80.00 | 80.00 | 130.00 | 130.00 | 580.00 | 28415 | 14 |  |
| Asian | 80.00 | 80.00 | 130.00 | 130.00 | 530.00 | 140986 | 13 |  |
| London | 80.00 | 80.00 | 130.00 | 130.00 | 530.00 | 75619 | 12 |  |
| Overlap | 80.00 | 80.00 | 130.00 | 130.00 | 530.00 | 76109 | 11 |  |
| NY | 80.00 | 80.00 | 130.00 | 530.00 | 875.00 | 102506 | 11 |  |
| Thin | 80.00 | 80.00 | 130.00 | 130.00 | 580.00 | 145851 | 11 |  |

Session-weighted median: **80.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**STX50**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 150.00 | 150.00 | 200.00 | 200.00 | 400.00 | 17788 | 14 |  |
| Asian | 150.00 | 150.00 | 600.00 | 600.00 | 600.00 | 44431 | 13 |  |
| London | 150.00 | 150.00 | 200.00 | 200.00 | 200.00 | 27616 | 12 |  |
| Overlap | 150.00 | 150.00 | 200.00 | 200.00 | 350.00 | 126203 | 11 |  |
| NY | 150.00 | 150.00 | 200.00 | 350.00 | 900.00 | 93751 | 11 |  |
| Thin | 150.00 | 150.00 | 200.00 | 200.00 | 400.00 | 104229 | 11 |  |

Session-weighted median: **150.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**UKOIL**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 45.00 | 45.00 | 45.00 | 51.00 | 121.00 | 36309 | 14 |  |
| Asian | 50.00 | 45.00 | 100.00 | 100.00 | 144.00 | 79751 | 13 |  |
| London | 50.00 | 50.00 | 51.00 | 61.00 | 120.00 | 74147 | 12 |  |
| Overlap | 50.00 | 50.00 | 51.00 | 51.00 | 122.00 | 116080 | 11 |  |
| NY | 50.00 | 45.00 | 51.00 | 61.00 | 257.00 | 102320 | 11 |  |
| Thin | 45.00 | 45.00 | 45.00 | 51.00 | 246.00 | 139297 | 11 |  |

Session-weighted median: **49.24 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.91**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**USOIL**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 45.00 | 45.00 | 45.00 | 45.00 | 120.00 | 44370 | 14 |  |
| Asian | 50.00 | 45.00 | 100.00 | 100.00 | 161.00 | 112345 | 13 |  |
| London | 50.00 | 50.00 | 50.00 | 50.00 | 120.00 | 100424 | 12 |  |
| Overlap | 50.00 | 50.00 | 50.00 | 50.00 | 120.00 | 139349 | 11 |  |
| NY | 50.00 | 45.00 | 50.00 | 50.00 | 120.00 | 125139 | 11 |  |
| Thin | 45.00 | 45.00 | 45.00 | 45.00 | 162.00 | 169554 | 11 |  |

Session-weighted median: **49.24 pts** (excluded: none)  
Rollover / weighted-median ratio: **0.91**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**BTCUSD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 2008.00 | 2000.00 | 3406.00 | 3804.00 | 5000.00 | 235168 | 14 |  |
| Asian | 2001.00 | 2000.00 | 3373.00 | 3729.00 | 5000.00 | 1610262 | 13 |  |
| London | 2002.00 | 2000.00 | 3371.00 | 3722.00 | 8806.00 | 1122639 | 12 |  |
| Overlap | 2001.00 | 2000.00 | 3370.00 | 3722.00 | 5313.00 | 913200 | 11 |  |
| NY | 2008.00 | 2000.00 | 3413.00 | 3843.00 | 5000.00 | 741045 | 11 |  |
| Thin | 2004.00 | 2000.00 | 3373.00 | 3729.00 | 8736.00 | 903855 | 11 |  |

Session-weighted median: **2002.59 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.

**ETHUSD**

| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |
|---|---|---|---|---|---|---|---|---|
| Rollover | 51.00 | 51.00 | 51.00 | 51.00 | 150.00 | 186030 | 14 |  |
| Asian | 51.00 | 51.00 | 51.00 | 51.00 | 256.00 | 1267332 | 13 |  |
| London | 51.00 | 51.00 | 51.00 | 51.00 | 182.00 | 829015 | 12 |  |
| Overlap | 51.00 | 51.00 | 51.00 | 51.00 | 317.00 | 708236 | 11 |  |
| NY | 51.00 | 51.00 | 51.00 | 51.00 | 257.00 | 606549 | 11 |  |
| Thin | 51.00 | 51.00 | 51.00 | 51.00 | 359.00 | 767987 | 11 |  |

Session-weighted median: **51.00 pts** (excluded: none)  
Rollover / weighted-median ratio: **1.00**  
> Rollover ratio near 1.0 — tick history may not preserve the rollover spread spike. Cross-check with live sampling if not done.


---

## Cost-to-ATR Ratios

> EURUSD is the reference (known-closed from Study 2).  
> **Primary ranking uses active-session ATR (London+Overlap+NY hours 08:00–19:59 server local).**  
> 24h ATR retained alongside for reference.  
> EURUSD ratio@median = 0.0519 (active). EURUSD ratio@p99 = 0.1039 (active).  
> **Spread type 'fixed':** spread_float=False or p99 ≈ median. Fixed-spread instruments marked '(provisional)'.  
> **Tail p99/med** = spread_p99 / session-weighted median spread.  
> **ratio_p99** = (spread_p99 + commission_pts) / ATR_active.  
> **EURUSD-rel@p99** = ratio_p99 / eurusd_ratio_p99. This is the honest cost comparison under adverse execution conditions.  
> Label 'unviable' (ratio_active > 0.10) is descriptive only — not a gate.

| Symbol | Spread type | RT pts | Spread p99 | Spread max | Tail p99/med | ATR 24h med | ATR active med | Ratio@24h | Ratio@active | EURUSD-rel@med | Ratio@p99 | EURUSD-rel@p99 | Bars/day | Opp-adj | Comm source | Label |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ETHUSD | fixed | 3151.00 | 51.00 | 359.00 | 1.0 | 2498.00 | 2337.14 | 1.261 | 1.348 | 25.95× | 1.348 | 12.98× | 23.6 | 1.284 | category_avg:Crypto (from ['BTCUSD']) | unviable (provisional) |
| XAGUSD | fixed | 101.00 | 100.00 | 1497.00 | 1.0 | 216.93 | 210.00 | 0.466 | 0.481 | 9.26× | 0.481 | 4.63× | 21.7 | 0.499 | category_avg:Metals (from ['XAUUSD']) | unviable (provisional) |
| AUDNZD | floating | 19.76 | 125.00 | 416.00 | 11.0 | 101.00 | 103.57 | 0.196 | 0.191 | 3.67× | 1.288 | 12.40× | 22.5 | 0.191 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| CADCHF | floating | 12.03 | 38.00 | 204.00 | 4.8 | 74.64 | 67.79 | 0.161 | 0.177 | 3.42× | 0.620 | 5.97× | 22.5 | 0.177 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| NZDCHF | floating | 12.03 | 49.37 | 176.00 | 6.2 | 73.79 | 72.64 | 0.163 | 0.166 | 3.19× | 0.735 | 7.08× | 22.5 | 0.166 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| AUDCAD | floating | 17.27 | 43.00 | 170.00 | 4.2 | 113.29 | 110.86 | 0.152 | 0.156 | 3.00× | 0.451 | 4.34× | 22.5 | 0.156 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| USOIL | floating | 49.24 | 100.00 | 162.00 | 2.0 | 368.86 | 326.86 | 0.133 | 0.151 | 2.90× | 0.306 | 2.94× | 22.8 | 0.149 | verified zero — spread-only (confirmed) | unviable |
| EURCHF | floating | 11.29 | 81.00 | 493.00 | 11.2 | 81.93 | 76.00 | 0.138 | 0.149 | 2.86× | 1.119 | 10.77× | 22.5 | 0.149 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| NZDCAD | floating | 15.49 | 73.00 | 267.00 | 8.5 | 107.36 | 104.43 | 0.144 | 0.148 | 2.85× | 0.766 | 7.37× | 22.5 | 0.148 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| UKOIL | floating | 49.24 | 100.00 | 257.00 | 2.0 | 366.00 | 334.00 | 0.135 | 0.147 | 2.84× | 0.299 | 2.88× | 21.2 | 0.157 | verified zero — spread-only (confirmed, category:Energy) | unviable |
| EURGBP | floating | 9.01 | 43.00 | 198.00 | 8.1 | 67.50 | 61.50 | 0.133 | 0.146 | 2.82× | 0.759 | 7.31× | 22.5 | 0.146 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| AUDCHF | floating | 12.03 | 55.00 | 196.00 | 6.9 | 85.07 | 83.50 | 0.141 | 0.144 | 2.77× | 0.707 | 6.80× | 22.5 | 0.144 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| GBPCHF | floating | 14.29 | 62.00 | 393.00 | 6.0 | 125.93 | 117.11 | 0.113 | 0.122 | 2.35× | 0.564 | 5.43× | 22.5 | 0.122 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| EURCAD | floating | 15.94 | 37.00 | 254.00 | 4.1 | 151.29 | 134.57 | 0.105 | 0.118 | 2.28× | 0.327 | 3.14× | 22.5 | 0.118 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| NZDJPY | floating | 17.36 | 43.00 | 307.00 | 4.6 | 154.50 | 155.50 | 0.112 | 0.112 | 2.15× | 0.328 | 3.15× | 22.5 | 0.111 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| STX50 | floating | 150.00 | 600.00 | 900.00 | 4.0 | 1422.14 | 1360.71 | 0.105 | 0.110 | 2.12× | 0.441 | 4.24× | 20.6 | 0.120 | verified zero — spread-only (confirmed, category:Indices) | unviable |
| GBPCAD | floating | 17.81 | 42.00 | 338.00 | 3.9 | 187.86 | 169.00 | 0.095 | 0.105 | 2.03× | 0.290 | 2.79× | 22.5 | 0.105 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| CADJPY | floating | 16.51 | 38.00 | 222.00 | 4.4 | 162.43 | 159.36 | 0.102 | 0.104 | 1.99× | 0.288 | 2.78× | 22.5 | 0.104 | category_avg:FX Crosses (from ['EURJPY']) | unviable |
| USDCAD | floating | 10.66 | 30.00 | 152.00 | 8.1 | 117.29 | 103.29 | 0.091 | 0.103 | 1.99× | 0.358 | 3.44× | 22.5 | 0.103 | category_avg:FX Majors (from ['AUDUSD']) | unviable |
| BTCUSD | floating | 5102.59 | 3738.00 | 8806.00 | 1.9 | 56716.14 | 51187.93 | 0.090 | 0.100 | 1.92× | 0.134 | 1.29× | 23.6 | 0.095 | history_deals_get | viable@median |
| EURNZD | floating | 22.67 | 117.00 | 656.00 | 8.2 | 237.14 | 236.04 | 0.096 | 0.096 | 1.85× | 0.531 | 5.11× | 22.5 | 0.096 | category_avg:FX Crosses (from ['EURJPY']) | viable@median |
| GBPNZD | floating | 26.08 | 235.00 | 778.00 | 13.3 | 273.43 | 272.00 | 0.095 | 0.096 | 1.85× | 0.895 | 8.61× | 22.5 | 0.096 | category_avg:FX Crosses (from ['EURJPY']) | viable@median |
| AUDJPY | floating | 17.14 | 40.00 | 187.00 | 4.4 | 179.29 | 179.89 | 0.096 | 0.095 | 1.83× | 0.267 | 2.57× | 22.5 | 0.095 | category_avg:FX Crosses (from ['EURJPY']) | viable@median |
| GBPJPY | floating | 24.32 | 46.00 | 464.00 | 2.8 | 289.50 | 285.04 | 0.084 | 0.085 | 1.64× | 0.189 | 1.82× | 22.5 | 0.085 | category_avg:FX Crosses (from ['EURJPY']) | viable@median |
| EURAUD | floating | 17.14 | 41.00 | 269.00 | 4.0 | 207.71 | 206.29 | 0.082 | 0.083 | 1.60× | 0.233 | 2.24× | 22.5 | 0.083 | category_avg:FX Crosses (from ['EURJPY']) | viable@median |
| GBPAUD | floating | 19.55 | 73.00 | 348.00 | 5.8 | 243.36 | 241.21 | 0.080 | 0.081 | 1.56× | 0.331 | 3.19× | 22.5 | 0.081 | category_avg:FX Crosses (from ['EURJPY']) | viable@median |
| CHFJPY | floating | 18.19 | 103.00 | 706.00 | 10.1 | 245.36 | 243.21 | 0.074 | 0.075 | 1.44× | 0.456 | 4.39× | 22.5 | 0.075 | category_avg:FX Crosses (from ['EURJPY']) | viable@median |
| NZDUSD | floating | 6.85 | 33.00 | 190.00 | 17.9 | 94.64 | 92.14 | 0.072 | 0.074 | 1.43× | 0.412 | 3.97× | 22.5 | 0.074 | category_avg:FX Majors (from ['AUDUSD']) | viable@median |
| SPX500 | floating | 80.00 | 130.00 | 875.00 | 1.6 | 1337.43 | 1109.79 | 0.060 | 0.072 | 1.39× | 0.117 | 1.13× | 22.8 | 0.071 | verified zero — spread-only (confirmed, category:Indices) | viable@median |
| EURJPY | floating | 16.29 | 40.00 | 369.00 | 4.8 | 226.79 | 228.36 | 0.072 | 0.071 | 1.37× | 0.210 | 2.02× | 22.5 | 0.071 | history_deals_get | viable@median |
| AUDUSD | floating | 6.72 | 30.00 | 114.00 | 17.5 | 103.36 | 100.50 | 0.065 | 0.067 | 1.29× | 0.348 | 3.35× | 22.5 | 0.067 | history_deals_get | viable@median |
| USDCHF | floating | 6.35 | 33.00 | 276.00 | 14.2 | 108.64 | 99.07 | 0.058 | 0.064 | 1.23× | 0.374 | 3.60× | 22.5 | 0.064 | category_avg:FX Majors (from ['AUDUSD']) | viable@median |
| JP225 | fixed | 1000.00 | 1000.00 | 2000.00 | 1.0 | 17042.86 | 16996.43 | 0.059 | 0.059 | 1.13× | 0.059 | 0.57× | 22.8 | 0.058 | verified zero — spread-only (confirmed, category:Indices) | viable@median (provisional) |
| GER40 | floating | 308.70 | 850.00 | 6286.00 | 2.8 | 5579.36 | 5366.21 | 0.055 | 0.058 | 1.11× | 0.158 | 1.52× | 22.8 | 0.057 | verified zero — spread-only (confirmed) | viable@median |
| EURUSD | floating | 6.00 | 7.00 | 84.00 | 7.0 | 126.75 | 115.50 | 0.047 | 0.052 | 1.00× | 0.104 | 1.00× | 22.5 | 0.052 | category_avg:FX Majors (from ['AUDUSD']) | viable@median |
| GBPUSD | floating | 6.87 | 11.00 | 206.00 | 5.9 | 159.14 | 146.14 | 0.043 | 0.047 | 0.90× | 0.109 | 1.05× | 22.5 | 0.047 | category_avg:FX Majors (from ['AUDUSD']) | viable@median |
| XAUUSDmicro | floating | 63.96 | 44.00 | 504.00 | 3.2 | 1616.43 | 1561.75 | 0.040 | 0.041 | 0.79× | 0.060 | 0.58× | 22.5 | 0.041 | category_avg:Metals (from ['XAUUSD']) | viable@median |
| USDJPY | floating | 9.29 | 14.00 | 169.00 | 10.6 | 225.50 | 224.07 | 0.041 | 0.041 | 0.80× | 0.098 | 0.94× | 22.5 | 0.041 | category_avg:FX Majors (from ['AUDUSD']) | viable@median |
| FTSE100 | floating | 70.00 | 600.00 | 2343.00 | 8.6 | 1823.29 | 1713.79 | 0.038 | 0.041 | 0.79× | 0.350 | 3.37× | 22.7 | 0.040 | verified zero — spread-only (confirmed, category:Indices) | viable@median |
| NDX100 | floating | 160.00 | 300.00 | 3415.00 | 1.9 | 7003.29 | 5838.79 | 0.023 | 0.027 | 0.53× | 0.051 | 0.49× | 22.8 | 0.027 | verified zero — spread-only (confirmed) | viable@median |
| XAUUSD | floating | 24.28 | 50.00 | 511.00 | 2.6 | 1179.68 | 1132.64 | 0.021 | 0.021 | 0.41× | 0.049 | 0.47× | 21.6 | 0.022 | history_deals_get | viable@median |
| DJI30 | floating | 100.00 | 580.00 | 10980.00 | 5.8 | 9263.07 | 7297.50 | 0.011 | 0.014 | 0.26× | 0.079 | 0.76× | 22.8 | 0.014 | verified zero — spread-only (confirmed, category:Indices) | viable@median |


**Ranked by ratio@p99 (adverse-conditions ordering, ascending — cheapest first):**

| Symbol | Spread type | RT pts@p99 | Ratio@p99 | EURUSD-rel@p99 | Label |
|---|---|---|---|---|---|
| XAUUSD | floating | 55.00 | 0.049 | 0.47× | viable@median |
| NDX100 | floating | 300.00 | 0.051 | 0.49× | viable@median |
| JP225 | fixed | 1000.00 | 0.059 | 0.57× | viable@median (provisional) |
| XAUUSDmicro | floating | 94.00 | 0.060 | 0.58× | viable@median |
| DJI30 | floating | 580.00 | 0.079 | 0.76× | viable@median |
| USDJPY | floating | 21.97 | 0.098 | 0.94× | viable@median |
| EURUSD | floating | 12.00 | 0.104 | 1.00× | viable@median |
| GBPUSD | floating | 16.00 | 0.109 | 1.05× | viable@median |
| SPX500 | floating | 130.00 | 0.117 | 1.13× | viable@median |
| BTCUSD | floating | 6838.00 | 0.134 | 1.29× | viable@median |
| GER40 | floating | 850.00 | 0.158 | 1.52× | viable@median |
| GBPJPY | floating | 53.97 | 0.189 | 1.82× | viable@median |
| EURJPY | floating | 47.97 | 0.210 | 2.02× | viable@median |
| EURAUD | floating | 47.96 | 0.233 | 2.24× | viable@median |
| AUDJPY | floating | 47.97 | 0.267 | 2.57× | viable@median |
| CADJPY | floating | 45.97 | 0.288 | 2.78× | unviable |
| GBPCAD | floating | 48.94 | 0.290 | 2.79× | unviable |
| UKOIL | floating | 100.00 | 0.299 | 2.88× | unviable |
| USOIL | floating | 100.00 | 0.306 | 2.94× | unviable |
| EURCAD | floating | 43.94 | 0.327 | 3.14× | unviable |
| NZDJPY | floating | 50.97 | 0.328 | 3.15× | unviable |
| GBPAUD | floating | 79.96 | 0.331 | 3.19× | viable@median |
| AUDUSD | floating | 35.00 | 0.348 | 3.35× | viable@median |
| FTSE100 | floating | 600.00 | 0.350 | 3.37× | viable@median |
| USDCAD | floating | 36.94 | 0.358 | 3.44× | unviable |
| USDCHF | floating | 37.03 | 0.374 | 3.60× | viable@median |
| NZDUSD | floating | 38.00 | 0.412 | 3.97× | viable@median |
| STX50 | floating | 600.00 | 0.441 | 4.24× | unviable |
| AUDCAD | floating | 49.94 | 0.451 | 4.34× | unviable |
| CHFJPY | floating | 110.97 | 0.456 | 4.39× | viable@median |
| XAGUSD | fixed | 101.00 | 0.481 | 4.63× | unviable (provisional) |
| EURNZD | floating | 125.41 | 0.531 | 5.11× | viable@median |
| GBPCHF | floating | 66.03 | 0.564 | 5.43× | unviable |
| CADCHF | floating | 42.03 | 0.620 | 5.97× | unviable |
| AUDCHF | floating | 59.03 | 0.707 | 6.80× | unviable |
| NZDCHF | floating | 53.40 | 0.735 | 7.08× | unviable |
| EURGBP | floating | 46.68 | 0.759 | 7.31× | unviable |
| NZDCAD | floating | 79.94 | 0.766 | 7.37× | unviable |
| GBPNZD | floating | 243.41 | 0.895 | 8.61× | viable@median |
| EURCHF | floating | 85.03 | 1.119 | 10.77× | unviable |
| AUDNZD | floating | 133.41 | 1.288 | 12.40× | unviable |
| ETHUSD | fixed | 3151.00 | 1.348 | 12.98× | unviable (provisional) |

**Instruments that change rank by 3 or more positions (median → p99):**

| Symbol | Rank@median | Rank@p99 | Δ | Direction |
|---|---|---|---|---|
| GBPNZD | #19 | #39 | +20 | more expensive at p99 |
| FTSE100 | #3 | #23 | +20 | more expensive at p99 |
| XAUUSDmicro | #39 | #22 | -17 | less expensive at p99 |
| USOIL | #34 | #17 | -17 | less expensive at p99 |
| USDCHF | #9 | #25 | +16 | more expensive at p99 |
| UKOIL | #31 | #16 | -15 | less expensive at p99 |
| CHFJPY | #14 | #29 | +15 | more expensive at p99 |
| BTCUSD | #21 | #8 | -13 | less expensive at p99 |
| NZDUSD | #13 | #26 | +13 | more expensive at p99 |
| EURNZD | #20 | #32 | +12 | more expensive at p99 |
| AUDUSD | #10 | #21 | +11 | more expensive at p99 |
| XAGUSD | #41 | #31 | -10 | less expensive at p99 |
| XAUUSD | #40 | #30 | -10 | less expensive at p99 |
| EURCAD | #27 | #18 | -9 | less expensive at p99 |
| GBPCAD | #24 | #15 | -9 | less expensive at p99 |
| CADJPY | #23 | #14 | -9 | less expensive at p99 |
| AUDCAD | #35 | #28 | -7 | less expensive at p99 |
| EURCHF | #33 | #40 | +7 | more expensive at p99 |
| EURGBP | #30 | #37 | +7 | more expensive at p99 |
| NZDJPY | #26 | #19 | -7 | less expensive at p99 |
| GBPJPY | #17 | #10 | -7 | less expensive at p99 |
| NZDCAD | #32 | #38 | +6 | more expensive at p99 |
| AUDCHF | #29 | #35 | +6 | more expensive at p99 |
| JP225 | #8 | #2 | -6 | less expensive at p99 |
| GBPCHF | #28 | #33 | +5 | more expensive at p99 |
| AUDJPY | #18 | #13 | -5 | less expensive at p99 |
| GBPAUD | #15 | #20 | +5 | more expensive at p99 |
| SPX500 | #12 | #7 | -5 | less expensive at p99 |
| EURAUD | #16 | #12 | -4 | less expensive at p99 |
| AUDNZD | #38 | #41 | +3 | more expensive at p99 |
| CADCHF | #37 | #34 | -3 | less expensive at p99 |

**Index spread distributions (tail-to-median):**

| Symbol | Spread type | Median | p95 | p99 | Max | Note |
|---|---|---|---|---|---|---|
| STX50 | floating | 150.00 | 200.00 | 600.00 | 900.00 |  |
| SPX500 | floating | 80.00 | 130.00 | 130.00 | 875.00 |  |
| JP225 | floating | 1000.00 | 1000.00 | 1000.00 | 2000.00 | p5 ≈ median ≈ p99 — fixed quote; demo minimum only |
| GER40 | floating | 200.00 | 850.00 | 850.00 | 6286.00 |  |
| FTSE100 | floating | 70.00 | 600.00 | 600.00 | 2343.00 |  |
| NDX100 | floating | 160.00 | 300.00 | 300.00 | 3415.00 |  |
| DJI30 | floating | 100.00 | 200.00 | 580.00 | 10980.00 |  |

---

## FX Swap Markup vs Interbank

> Three quantities reported separately: (1) raw broker swap, (2) implied annualized rate, (3) markup vs interbank differential.  
> Positive markup_long means broker pays less than interbank on long positions.

| Symbol | Swap Long (raw) | Swap Short (raw) | Mode | Ann Long | Ann Short | Markup Long | Markup Short | Note |
|---|---|---|---|---|---|---|---|---|
| EURUSD | -11.31 | 1.38 | 1 | -4.13% | 0.50% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| GBPUSD | -4.58 | -4.22 | 1 | -1.67% | -1.54% | -1.74% | -1.47% | swap_mode=1 (currency; converted — assumes par-price) |
| USDCHF | 3.72 | -14.08 | 1 | 1.36% | -5.14% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| USDJPY | 0.30 | -23.96 | 1 | 0.11% | -8.75% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| USDCAD | 3.49 | -15.53 | 1 | 1.27% | -5.67% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| AUDUSD | -1.30 | -4.61 | 1 | -0.47% | -1.68% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| AUDNZD | 0.58 | -13.03 | 1 | 0.21% | -4.76% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| AUDCAD | 1.60 | -12.37 | 1 | 0.58% | -4.51% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| AUDCHF | 3.64 | -11.94 | 1 | 1.33% | -4.36% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| AUDJPY | 2.20 | -20.50 | 1 | 0.80% | -7.48% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| CHFJPY | -15.94 | -3.54 | 1 | -5.82% | -1.29% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| EURGBP | -8.80 | 0.80 | 1 | -3.21% | 0.29% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| EURAUD | -20.52 | 4.53 | 1 | -7.49% | 1.65% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| EURCHF | 1.75 | -12.46 | 1 | 0.64% | -4.55% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| EURJPY | -7.45 | -17.67 | 1 | -2.72% | -6.45% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| EURNZD | -11.58 | -2.95 | 1 | -4.23% | -1.08% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| EURCAD | -6.86 | -5.19 | 1 | -2.50% | -1.89% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| GBPCHF | 6.71 | -18.11 | 1 | 2.45% | -6.61% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| GBPJPY | 3.23 | -34.03 | 1 | 1.18% | -12.42% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| CADCHF | 0.24 | -8.93 | 1 | 0.09% | -3.26% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| CADJPY | 0.94 | -11.29 | 1 | 0.34% | -4.12% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| GBPAUD | -14.74 | -2.63 | 1 | -5.38% | -0.96% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| GBPCAD | 1.79 | -16.57 | 1 | 0.65% | -6.05% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| GBPNZD | -8.05 | -24.73 | 1 | -2.94% | -9.03% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| NZDCAD | -3.51 | -6.09 | 1 | -1.28% | -2.22% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| NZDCHF | 1.23 | -7.04 | 1 | 0.45% | -2.57% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| NZDJPY | 0.81 | -11.62 | 1 | 0.30% | -4.24% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| NZDUSD | -4.33 | -0.39 | 1 | -1.58% | -0.14% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| XAGUSD | -17.92 | 1.30 | 1 | -130.80% | 9.45% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| XAUUSD | -93.17 | 21.68 | 1 | -34008.07% | 7914.95% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| XAUUSDmicro | -93.17 | 21.68 | 1 | -340080.72% | 79149.52% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| DJI30 | -7.38 | -0.80 | 5 | N/A | N/A | N/A | N/A | swap_mode=5 (unknown; conversion uncertain) |
| FTSE100 | -7.38 | -0.80 | 5 | N/A | N/A | N/A | N/A | swap_mode=5 (unknown; conversion uncertain) |
| GER40 | -7.38 | -0.80 | 5 | N/A | N/A | N/A | N/A | swap_mode=5 (unknown; conversion uncertain) |
| JP225 | -7.38 | -0.80 | 5 | N/A | N/A | N/A | N/A | swap_mode=5 (unknown; conversion uncertain) |
| NDX100 | -7.38 | -0.80 | 5 | N/A | N/A | N/A | N/A | swap_mode=5 (unknown; conversion uncertain) |
| SPX500 | -7.38 | -0.80 | 5 | N/A | N/A | N/A | N/A | swap_mode=5 (unknown; conversion uncertain) |
| STX50 | -7.38 | -0.80 | 5 | N/A | N/A | N/A | N/A | swap_mode=5 (unknown; conversion uncertain) |
| UKOIL | 108.56 | -308.54 | 1 | 3962.44% | -11261.86% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| USOIL | 99.91 | -287.77 | 1 | 3646.53% | -10503.68% | N/A | N/A | swap_mode=1 (currency; converted — assumes par-price) |
| BTCUSD | -40.00 | 0.00 | 5 | N/A | N/A | N/A | N/A | swap_mode=5 (unknown; conversion uncertain) |
| ETHUSD | -40.00 | 0.00 | 5 | N/A | N/A | N/A | N/A | swap_mode=5 (unknown; conversion uncertain) |

---

## Commission Sources

**Commission model (confirmed 2026-08-26, UTC+3 prop-firm evaluation account server, likely simulated execution):**  
Commission is charged **once per round trip**, on the DEAL_ENTRY_IN leg only.  
The DEAL_ENTRY_OUT leg carries commission=0.0 on every observed position.  
Evidence: XAUUSD probe position 69694529 -- IN deal commission=-0.0500 (0.01 lot = $5/lot), OUT deal commission=0.0000.  GER40 (position 69700649) and NDX100 (position 69694552) both zero on all legs (spread-only).  
Formula: `rt_pts = spread_pts + comm_pts` with no factor-of-2. commission_per_lot in this table is the full round-trip cost per lot.  

**Regressivity note:**  
The flat $5/lot commission is structurally regressive against low-volatility instruments.  
In points, the commission burden equals `$5 * tick_sz / (tick_val * pt)` per round trip.  
For EURUSD (tick_val=$1/pt) this is 5 points = 0.5 pip.  For instruments where each point is worth less per lot, the same $5 translates to far more points -- making it harder to cover commission from a given price move.  
Indices escape this entirely (zero commission); within the FX/Metals category the ranking already shows commission cost-to-ATR, which captures the regressivity directly.  

| Symbol | Commission/lot (RT) | Source | N round trips |
|---|---|---|---|
| EURUSD | 5.00 | category_avg:FX Majors (from ['AUDUSD']) | 1 |
| GBPUSD | 5.00 | category_avg:FX Majors (from ['AUDUSD']) | 1 |
| USDCHF | 5.00 | category_avg:FX Majors (from ['AUDUSD']) | 1 |
| USDJPY | 5.00 | category_avg:FX Majors (from ['AUDUSD']) | 1 |
| USDCAD | 5.00 | category_avg:FX Majors (from ['AUDUSD']) | 1 |
| AUDUSD | 5.00 | history_deals_get | 12 |
| AUDNZD | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| AUDCAD | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| AUDCHF | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| AUDJPY | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| CHFJPY | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| EURGBP | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| EURAUD | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| EURCHF | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| EURJPY | 5.00 | history_deals_get | 1 |
| EURNZD | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| EURCAD | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| GBPCHF | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| GBPJPY | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| CADCHF | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| CADJPY | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| GBPAUD | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| GBPCAD | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| GBPNZD | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| NZDCAD | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| NZDCHF | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| NZDJPY | 5.00 | category_avg:FX Crosses (from ['EURJPY']) | 1 |
| NZDUSD | 5.00 | category_avg:FX Majors (from ['AUDUSD']) | 1 |
| XAGUSD | 5.00 | category_avg:Metals (from ['XAUUSD']) | 1 |
| XAUUSD | 5.00 | history_deals_get | 1 |
| XAUUSDmicro | 5.00 | category_avg:Metals (from ['XAUUSD']) | 1 |
| DJI30 | 0.00 | verified zero — spread-only (confirmed, category:Indices) | 2 |
| FTSE100 | 0.00 | verified zero — spread-only (confirmed, category:Indices) | 2 |
| GER40 | 0.00 | verified zero — spread-only (confirmed) | 1 |
| JP225 | 0.00 | verified zero — spread-only (confirmed, category:Indices) | 2 |
| NDX100 | 0.00 | verified zero — spread-only (confirmed) | 1 |
| SPX500 | 0.00 | verified zero — spread-only (confirmed, category:Indices) | 2 |
| STX50 | 0.00 | verified zero — spread-only (confirmed, category:Indices) | 2 |
| UKOIL | 0.00 | verified zero — spread-only (confirmed, category:Energy) | 1 |
| USOIL | 0.00 | verified zero — spread-only (confirmed) | 1 |
| BTCUSD | 31.00 | history_deals_get | 1 |
| ETHUSD | 31.00 | category_avg:Crypto (from ['BTCUSD']) | 1 |

---

## Crypto Commission Arithmetic Verification

Verification that 3100 pts/lot is correct for BTCUSD and ETHUSD at $31/lot commission.  
Formula: `comm_pts = commission * tick_sz / (tick_val * pt)`

| Symbol | Contract size | Tick value | Tick size | Point | Comm $31 → pts | Note |
|---|---|---|---|---|---|---|
| BTCUSD | 1.0 | 0.01 | 0.01 | 0.01 | 3100.0 |  |
| ETHUSD | 1.0 | 0.01 | 0.01 | 0.01 | 3100.0 | ⚠ commission (3100 pts) exceeds ATR14 median (2498 pts) |

---

## Study 13a — Conclusion

### Finding 1 — Index cost at median vs p99

**3 instrument(s) are cheaper than EURUSD at BOTH median and p99 spread conditions (firm — not provisional):**

| Symbol | EURUSD-rel@median | EURUSD-rel@p99 | Verdict |
|---|---|---|---|
| NDX100 | 0.53× | 0.49× | robust |
| DJI30 | 0.26× | 0.76× | robust |
| USDJPY | 0.80× | 0.94× | robust |

**2 instrument(s) are cheaper at median but NOT at p99 (advantage conditional on execution timing):**

| Symbol | EURUSD-rel@median | EURUSD-rel@p99 | Verdict |
|---|---|---|---|
| GBPUSD | 0.90× | 1.05× | median-only |
| FTSE100 | 0.79× | 3.37× | median-only |

**Provisional (fixed-quote — requires live validation before any conclusion):**

| Symbol | EURUSD-rel@median | EURUSD-rel@p99 | Note |
|---|---|---|---|
| JP225 | 1.13× | 0.57× | provisional |

### Finding 2 — Mechanism

EURUSD RT cost = 6.00 pts (1.00 spread + 5.00 commission). Commission = 83% of total.  
Indices carry zero commission (verified from deal history). Their RT cost is spread-only.  
The gap between indices and FX at median is almost entirely explained by the $5/lot ECN commission applied to FX instruments (including Metals) but not to Indices.

### Finding 3 — Commission regressivity

A flat $5/lot commission is regressive: its burden in points scales inversely with tick value. Instruments where each point is worth little (low tick_val) pay the most commission in ATR-relative terms.

Extreme cases from this universe:

- **ETHUSD**: $31/lot → 3100 pts commission. ATR14 active-session median = 2337 pts. Commission alone exceeds a typical hourly move. Cost-to-ATR = 1.35 (commission component alone), before any spread.
- **EURUSD**: $5/lot → 5 pts commission. ATR14 active = 116 pts. Commission = 4.3% of ATR — meaningful but not overwhelming.
- **DJI30**: $0 commission. Zero regressivity by construction.

### Limitations

- **Demo account**: measured on one prop-firm evaluation account's server (UTC+3; since expired; likely simulated execution, not a retail broker's real fills). Commission structure and spread distribution may differ on live accounts or other brokers.
- **12 trading days of tick history**: spread distributions are short-sample. Major events (Fed decisions, NFP) may not be represented.
- **Rollover bucket not live-validated**: sourced from `copy_ticks_range` archive. The archive may understate rollover spikes.
- **Three provisional fixed-quote symbols**: ETHUSD (spread_float=False), XAGUSD (spread_float=False, p99≈median), JP225 (only two observed spread values: 1000 and 2000 pts). Cost figures for these instruments are based on broker-stated minimum spreads and may not reflect live execution.
- **Single broker**: findings are specific to this broker's instrument list, contract specs, and commission schedule. Another broker's index CFDs may carry commission, or may have different spread behaviour.

### Study 13b recommendation

**Warranted (robust — below EURUSD at both median and p99):** USDJPY, NDX100, DJI30.  
These instruments are genuinely cheaper than EURUSD under both calm and adverse execution conditions. Run the execution-study signal on these instruments to test whether the cost reduction translates to improved net returns.

**Provisional (requires live spread validation first):** JP225.  
Cost looks favourable but spread data is from a fixed-quote demo minimum. Validate with live sampling before running Study 13b on these.

**Not warranted (cheaper at median only):** GBPUSD, FTSE100.  
At p99 spread these instruments exceed EURUSD cost. The median advantage is conditional on favourable execution conditions — not a sufficient basis for Study 13b.

**All other instruments in this universe:** cost-to-ATR at median is above EURUSD. No Study 13b case.

**Study 13a is complete. Pipeline gate count: 48 (unchanged).**
