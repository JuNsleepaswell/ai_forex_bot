# Study 14: combined vol-forecast-sized trend + carry portfolio (auto-generated)

Gates, sizing, cost, financing and the closing rule are constants at the top of `src/study14_combined.py`, committed (9b92e8f) before any number below existed. Evaluation sample 2008-03-03 .. 2026-08-11 (4808 trading days). All returns are EXCESS over USD cash, net of costs, financing and broker mark-up. Primary arm: **xgb** (XGB vol forecast); control: trailing 21-day vol; arms exposure-matched. Study 9 reproduction: carry net Sharpe 0.406 (required 0.406 +/- 0.02).

## Verdict

| Gate | Rule | Result |
|---|---|---|
| G1 net Sharpe | > 0.5 | **FAIL** (-0.599) |
| G2 max drawdown | better than -25% | **FAIL** (-60.6%) |
| G3 longest underwater | < 60 months | **FAIL** (221 months) |
| G4 sub-periods | net Sharpe > 0 in >= 2/3 | **FAIL** (0/3) |
| G5 recency | most recent sub-period net Sharpe > 0.0 | **FAIL** (-0.445) |
| G6 demeaned Sharpe | > 0.2 | **FAIL** (-0.848) |
| G7 vol forecast vs control | delta >= 0.1 full sample and in >= 2/3 sub-periods | **FAIL** (full -0.011; sub-periods -0.080, +0.046, +0.003) |
| G8 passive benchmark | net Sharpe > benchmark | **FAIL** (-0.599 vs -0.092) |
| G9 deflated Sharpe | > 0.95 | **FAIL** (0.0000; N = 69) |

**CLOSED: the combined-portfolio path is closed (G1: Sharpe (net) -0.599 vs > 0.5; G5: most recent sub-period Sharpe -0.445 vs > 0.0; G8: Sharpe -0.599 vs passive benchmark -0.092; G9: deflated Sharpe 0.000 vs > 0.95).** Pre-committed closing rule: failure of any of G1, G5, G8, G9.

## Primary arm vs control, gross and net side by side

| Arm | Gross Sharpe | Net Sharpe | Ann. return (net) | Ann. vol | Max DD | Longest underwater (months) |
|---|---|---|---|---|---|---|
| xgb (primary) | +0.242 | -0.599 | -4.27% | 7.13% | -60.6% | 221 |
| control | +0.289 | -0.588 | -4.05% | 6.90% | -59.4% | 221 |

Primary net P&L decomposition over the sample (sum of daily fractions): gross +0.328, broker mark-up/financing spread -0.823, trading cost -0.320, net -0.814.

## Sub-periods (equal thirds by calendar month)

| Sub-period | Dates | Primary net Sharpe | Control net Sharpe | Delta |
|---|---|---|---|---|
| 1 | 2008-03-03 .. 2014-04-30 | -0.580 | -0.500 | -0.080 |
| 2 | 2014-05-01 .. 2020-06-30 | -0.754 | -0.800 | +0.046 |
| 3 | 2020-07-01 .. 2026-08-11 | -0.445 | -0.448 | +0.003 |

## Report only

- Carry vs trend sleeve monthly return correlation: carry/FX-trend -0.12, carry/ETF-trend +0.01, carry/average-trend -0.07.
- In carry's worst 10% of months (n = 23): carry/FX-trend -0.24, carry/ETF-trend -0.58, carry/average-trend -0.51.

| Sleeve | Net Sharpe (xgb arm, own scale) | Net Sharpe (control) |
|---|---|---|
| carry | -0.201 | -0.198 |
| fx_trend | -0.637 | -0.600 |
| etf_trend | -0.218 | -0.221 |

| Year | Primary net return |
|---|---|
| 2008 | -11.15% |
| 2009 | +4.49% |
| 2010 | -2.24% |
| 2011 | -5.40% |
| 2012 | -7.49% |
| 2013 | -1.24% |
| 2014 | -2.25% |
| 2015 | -1.76% |
| 2016 | -7.51% |
| 2017 | -5.14% |
| 2018 | -13.99% |
| 2019 | -1.33% |
| 2020 | -2.61% |
| 2021 | -6.89% |
| 2022 | +6.83% |
| 2023 | -11.79% |
| 2024 | -8.69% |
| 2025 | -3.06% |
| 2026 | -0.53% |

## Deflated Sharpe ratio (G9)

N = 69 = 61 existing registry trials + 8 configurations in this study. Observed per-period Sharpe -0.03773; benchmark SR0 0.03205 (annualised +0.509); variance of the study's configuration Sharpes 1.788e-04; T = 4808, skew -0.39, kurtosis 24.8.

| Configuration | Net Sharpe |
|---|---|
| combined_xgb | -0.599 |
| carry_xgb | -0.201 |
| fx_trend_xgb | -0.637 |
| etf_trend_xgb | -0.218 |
| combined_control | -0.588 |
| carry_control | -0.198 |
| fx_trend_control | -0.600 |
| etf_trend_control | -0.221 |

## Exposure matching and financing

Exposure-match constants applied to the xgb scale (control mean gross / xgb mean gross): carry 1.022, fx_trend 1.099, etf_trend 1.041. Mean gross exposure: xgb 2.5078, control 2.5078.
FX broker mark-up 1.81% p.a. (median of 7 G10 pairs, Study 13a swap table); ETF financing spread 1.5% p.a. (ASSUMPTION; never measured). For the carry sleeve the rate differential is the carry income AND the financing and is included once.

## Amendments (dated, after results; no constant, gate or closing rule changed)

- 2026-12-14: BUG FIX, G8 benchmark. First run: run_benchmark() returned identically zero, so the benchmark Sharpe was NaN and G8 was evaluated against NaN. Cause: the benchmark's trailing 252-day vol was a rolling window over the master calendar, in which ETF returns are NaN on FX-only days (US holidays), so the window never filled. Fix: the vol is computed on each ETF's own calendar and forward-filled. Benchmark definition (constants) unchanged. The first-run primary-arm numbers did not depend on the benchmark and are unchanged. A regression test with holiday gaps was added.

## Limits and assumptions

- The XGB vol forecast is the daily analogue of `vol_forecast.py` (which needs H1 bars unavailable for ETFs): same regressor settings, HAR-style daily features, applied at SLEEVE level, not per instrument.
- Study 9's 12-month vol target is replaced by the arm scale inside the combined portfolio.
- Excess-over-cash basis: ETF trend Sharpe is therefore not directly comparable with the published raw-return 0.46.
- ETF financing spread is an assumption; FX mark-up comes from one broker's Aug-2026 swap snapshot applied to the whole history.
- Costs charge every position change including re-scaling; reversals pay two sides (stricter than trend_futures).
- Study 9's published 'demeaned Sharpe' is vacuous (the Sharpe of a mean-subtracted series is zero by construction); G6 here demeans instrument returns instead.
