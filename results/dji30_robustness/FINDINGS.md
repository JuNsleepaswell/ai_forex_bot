# DJI30 robustness study -- POST-HOC (auto-generated)

**Label: POST-HOC.** Triggered by Exp 2b: DJI30 was the only ticker whose Sharpe-0.4 break-even exceeded its measured cost, found on a grid and ticker list extended after earlier results. Gates are constants at the top of `src/dji30_robustness.py`, committed (257214d) before any number below existed. Every net Sharpe is the **median across 30 seeds of the per-seed Sharpe** (not the ensemble's). Measured cost: 100 pips RT (1 pip = 0.01 index points). No number here is hand-entered.

## Verdict

| Gate | Rule | Result |
|---|---|---|
| G2 sub-period stability | >= 2/3 sub-periods net Sharpe > 0.0 | **PASS** (2/3) |
| G3 cost at signal time | net Sharpe > 0.4 at p50 AND > 0.0 at p90 | **PASS** (0.478 / 0.252) |
| G4 financing | net Sharpe > 0.4 after swap | **FAIL** (0.297) |
| G5 timing skill | observed > p95 of 500 permutations | **PASS** (0.478 vs 0.454) (marginal pass; margin 0.0233) |

Overall (G2, G3, G4, G5 all required): **FAIL**.

**STUDY FAILS (G4: Sharpe 0.297 after financing vs 0.4 gate).**

Report-only context (generated from results): always-long Sharpe 0.746 > strategy 0.478; deflated Sharpe ratio 0.001 over 17 trials; sibling indices fail (US500 -2.23, NDX100 -0.01); sub-period 3 Sharpe -0.400 (negative).

The swap value is the Study 13a recorded fallback (MT5 terminal unreachable); a re-read from MT5 was deliberately NOT done (decision 2026-12-14), so the verdict rests on the recorded values (swap_long -7.38, swap_short -0.8, mode 5; triple-swap day assumed Friday).

**Closing rule.** The closing rule specified before the results (G2/G3/G5 only) was narrower than the study's own pass rule (G2-G5 all required) and narrower than it should have been. On 2026-12-14, after the results, the failure of the pass rule was ruled to close the H1 directional path on all instruments. No gate, threshold or pass rule was added or changed after the results; only the consequence of the already-pre-committed overall FAIL was decided, and it is recorded here.

## 1. Sibling consistency (report only)

| Ticker | Window | Bars | Cost (pips RT) | Net Sharpe at measured cost | Gross Sharpe |
|---|---|---|---|---|---|
| DJI30 | full OOS (2020-06-22 .. 2026-02-02) | 33120 | 100 | +0.478 | +0.704 |
| US500 | full OOS (2017-05-15 .. 2026-01-21) | 50400 | 130 | -2.230 | +0.331 |
| NDX100 | full OOS (2020-06-23 .. 2026-01-30) | 33120 | 160 | -0.014 | +0.580 |
| US500 | DJI30-matched (2020-06-22 .. 2026-01-21) | 31962 | 130 | -2.048 | +0.785 |

DJI30 is **isolated** among US indices (isolated iff neither sibling has net Sharpe > 0.0 at its own measured cost). US500's cost is the broker's SPX500 row (assumed same instrument).

## 2. Sub-period stability (G2)

| Sub-period | Dates | Bars | Net Sharpe |
|---|---|---|---|
| 1 | 2020-06-22 .. 2022-05-04 | 11040 | +0.746 |
| 2 | 2022-05-04 .. 2024-03-18 | 11040 | +1.057 |
| 3 | 2024-03-18 .. 2026-02-02 | 11040 | -0.400 |

Per calendar year (report only; partial years flagged):

| Year | Bars | Net Sharpe | Note |
|---|---|---|---|
| 2020 | 3149 | +0.627 | partial year |
| 2021 | 5899 | +0.994 |  |
| 2022 | 5903 | +0.792 |  |
| 2023 | 5893 | +0.765 |  |
| 2024 | 5922 | +0.597 |  |
| 2025 | 5860 | -0.597 |  |
| 2026 | 494 | +3.556 | partial year |

## 3. Cost at signal time (G3)

Tick history: 2026-08-11 16:07:50 .. 2026-08-27 09:45:39 (13 days) -- AFTER the OOS window, so signal-time cost is an **hour-of-day-matched proxy** (mixture over the server hours of OOS entry signals; ticks in the first 60s after each hour; 22079 ticks). 3.8% of entry signals fall at hours with no ticks and are dropped (renormalised).

| Statistic | Spread, pips (= RT cost) | Net Sharpe |
|---|---|---|
| Study 13a session median (measured) | 100 | +0.478 |
| Signal-time p50 | 100.0 | +0.478 |
| Signal-time p90 | 200.0 | +0.252 |

Median of all ticks in the tick history: 100.0 pips.

## 4. Financing (G4)

Swap source: Study 13a FINDINGS.md (results/broker_costs), recorded 2026-08; swap_rollover3days not recorded there; MT5 unavailable on the first run (terminal unreachable) and a re-read was deliberately not performed (decision 2026-12-14). swap_long = -7.38, swap_short = -0.8, swap_mode = 5 (interpreted as MT5 SYMBOL_SWAP_MODE_INTEREST_CURRENT: annual % of price, 360-day year; Study 13a flagged this conversion as uncertain). Triple-swap weekday = 4 (ASSUMED Friday; not available).

| Item | Value |
|---|---|
| Median trades per seed | 3926 |
| Median trades held across >= 1 rollover | 488 (12.4%) |
| Bars whose interval spans a rollover | 1462 |
| Median total swap charge, pips | 316050 |
| Median swap per trade, pips | 80.51 |
| Net Sharpe before swap | +0.478 |
| Net Sharpe after swap | +0.297 |

## 5. Timing skill (G5)

500 circular-shift permutations (same trade count, hold distribution, direction mix; seed 20261214). Null statistic = median-over-seeds net Sharpe.

| Statistic | Net Sharpe |
|---|---|
| Observed (DJI30) | +0.478 |
| Null median | -0.169 |
| Null p95 | +0.454 |
| Null min / max | -1.233 / +0.798 |
| Share of permutations >= observed | 0.044 |
| Always-long benchmark | +0.746 |

## 6. Deflated Sharpe ratio (report only)

N trials = 17 (15 Exp 1-5 tickers + NDX100 + DJI30). Trial Sharpes are per-seed-median net Sharpe at each ticker's measured cost, else 0.6 pip RT (table below).

- Observed per-period Sharpe 0.00614; expected-max benchmark SR0 0.02300 (annualised +1.789); variance of trial Sharpes 1.583e-04.
- T = 33120 hourly observations, skew 1.228, kurtosis 68.6.
- **Deflated Sharpe ratio = 0.0010** (probability the true Sharpe exceeds the selection-adjusted benchmark).

| Trial ticker | Cost, pips RT | Net Sharpe |
|---|---|---|
| EURUSD | 0.6 | -0.011 |
| GBPUSD | 0.6 | -0.074 |
| AUDUSD | 0.6 | +0.297 |
| NZDUSD | 0.6 | +0.290 |
| USDCAD | 0.6 | +0.345 |
| USDJPY | 0.929 | -0.348 |
| XAUUSD | 0.6 | +0.483 |
| AUDCAD | 0.6 | +1.716 |
| AUDNZD | 0.6 | +1.966 |
| EURAUD | 0.6 | +1.091 |
| NZDCAD | 0.6 | +1.639 |
| EURGBP | 0.6 | +0.453 |
| CADCHF | 0.6 | +1.457 |
| USDCHF | 0.6 | +0.538 |
| US500 | 130 | -2.230 |
| NDX100 | 160 | -0.014 |
| DJI30 | 100 | +0.478 |

Caveat: trial costs are in each ticker's own 'pip' units and the 0.6-pip default is not each pair's measured cost.

## 7. Session gaps (report only)

Bars whose next OOS bar is > 1.5 h later: **1453 of 33120** (daily/short gap (1.5-12h): 1154, weekend/holiday (>12h): 299). Longest OOS gap 77 h; the feature gap-mask threshold (100 h) masks only data outages, and 0 OOS gaps exceed it. Daily-close and weekend gaps are therefore NOT masked: they are inside the backtest, and a position held across one earns the gap return.

| Quantity (log-return units, median over seeds) | Gap-crossing bars | Other bars |
|---|---|---|
| Gross P&L | +0.0009 | +0.3582 |
| Net P&L at measured cost | -0.0039 | +0.2482 |

Net Sharpe, all bars +0.478; with gap-crossing bars' returns zeroed (costs kept) +0.497.

## Assumptions and limits

- Bar timestamp = bar open (server time); decision = bar close; rollover = server midnight. SUPER and the tick files both lack hour 0.
- Signal-time cost is a proxy (tick history is Aug 2026; OOS ends before that).
- Swap interpretation follows MT5 documentation; no executed trade verified it.
- The backtest has no stop-loss and holds through gaps and rollovers.
