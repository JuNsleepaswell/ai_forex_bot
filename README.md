# Quantitative Research Pipeline

The H1 FX directional signal (XGBoost, 15 pairs) has a measurable gross edge
of roughly 0.18 pip per bar. It breaks even at **0.6 pips round-trip** — narrowly
below the ~0.8-0.9 pip cost of a retail raw-spread ECN account. The signal is
real; execution is the bottleneck.

This is a systematic research pipeline for testing whether trading strategies
survive realistic transaction costs and out-of-sample validation. Seven
independent studies, each with pre-committed acceptance criteria defined before
results were computed.

---

## Bugs Found and Fixed

Each produced materially wrong results before the fix. Inclusion here is the
point — finding them before deployment is the outcome the validation framework
was built for.

### 1 — Random-episode start invalidating DRL OOS numbers

**What:** Early DRL episodes started at a random bar in the full dataset,
including bars inside the training window. Apparent OOS performance was
inflated because some "test" episodes ran on in-sample data.  
**Detected:** Code review when formalising the walk-forward split.  
**Cost if undetected:** Would have advanced a strategy to live testing on
entirely fabricated out-of-sample numbers.

### 2 — Macro-data lookahead

**What:** An economic-calendar feature used the release value at the bar
timestamp before the release was published. The ingestion script back-filled
values for all bars after the event, including the first bar.  
**Detected:** Manual inspection of feature timestamps against known release
schedules.  
**Cost if undetected:** Model exploiting information that does not exist at
decision time; live performance near-random.

### 3 — Live / backtest FLAT-exit mismatch (found in production logs)

**What:** The backtest exits a position on any signal change once the minimum
hold expires, including FLAT (signal = 0). The live trader had:

```python
if can_exit and signal != 0 and signal != pos_dir:  # wrong
```

The `signal != 0` guard silently prevented flat-exits in live, causing the
live system to hold through losing periods the backtest would have closed.  
**Detected:** Comparing live position lifetimes against the backtest
position-lifetime distribution after reading production logs.  
**Cost if undetected:** Systematic and compounding live / backtest divergence;
would have been invisible in any pre-run review.

### 4 — Broker timezone offset (session filter firing 2–3 h early)

**What:** MT5 server timestamps are in broker local time (UTC+2/+3 DST). The
London/NY session overlap filter assumed UTC, so it fired 2–3 hours early.  
**Detected:** Comparing `symbol_info_tick().time` to `datetime.utcnow()` at
startup; divergence > 1 h → offset detected.  
**Cost if undetected:** Systematic trading outside the intended liquidity
window, higher spreads, worse fills.

### 5 — Stale-bar reprocessing loop

**What:** On slow ticks the polling loop fetched the same closed bar twice and
fired duplicate signals on one candle.  
**Detected:** Duplicate timestamps in the signal audit trail.  
**Cost if undetected:** Doubled position sizes on reprocessed bars; order
state corruption.

### 6 — Degenerate GARCH benchmark

**What:** The GARCH model used as the volatility-forecasting baseline was
producing near-flat forecasts — parameter estimates were hitting the
stationarity boundary (α + β ≈ 1), making the model an integrated GARCH
that effectively predicts constant variance. The persistence benchmark
outperformed it trivially on every instrument.  
**Detected:** Plotting GARCH forecast variance alongside a rolling-window
persistence forecast; the GARCH was a flatter line.  
**Cost if undetected:** The volatility study would have reported a "win over
GARCH" that was actually a win over a broken baseline, not a real comparison.

### 7 — Daily-RV measurement noise diagnosed via AC(1)

**What:** The volatility pipeline was first built against single-bar daily
|log-return| as the target. OOS Spearman was 0.003–0.093 across all
instruments and all forecasters, including trivial lag-1 persistence. This
looked like a code bug.  
**Detected:** Computing AC(1) of the target series — AC(1) = 0.12–0.23,
confirming the signal barely exists in single-bar data. Spearman of 0.05 is
correct, not a bug.  
**Fix:** Switched to Andersen-Bollerslev daily RV — sum of 22 hourly
|log-returns| per calendar day from H1 bars. AC(1) rose to 0.50–0.70 and
OOS Spearman to 0.30–0.55 on the same instruments.  
**Cost if undetected:** The volatility study would have been abandoned as
broken code rather than correctly attributed to measurement noise in the
target variable, and the H1 construction would never have been tried.

### 8 — Spurious vol-forecast alignment (540–720 bars/ticker introduced in Exp 5)

**What:** The vol-forecast-to-H1-bar join in Experiment 5 used
`valid_align = ~np.isnan(align.astype(float))`. `pd.Index.reindex()` returns
integer indexer with -1 for "not found", not NaN. `-1.astype(float) = -1.0`,
`~np.isnan(-1.0) = True`, so bars with NO vol forecast match were treated as
valid and received `vf["vol_fc"][-1]` — the last vol forecast value, from the
final OOS window (2026 data).  
**Detected:** Diagnostic script `src/execution_study_diagnostics.py` counted
540–720 spurious bars per ticker (0.6–0.8% of OOS). Spurious bars were the
earliest OOS bars, before HAR monthly warmup; they received a 2026 vol level
and were assigned to the wrong tercile.  
**Cost if undetected:** Experiment 5 tercile analysis would reflect a small but
real contamination: 0.6–0.8% of bars using future vol information.

### 9 — Exp 1 `edge_pips × h` inflation turned a FAIL into a published PASS

**What:** Experiment 1 computed per-trade pip edge as `edge_pips * h`, where
`edge_pips` is already the expected pip gain from one h-bar hold. Multiplying
by h again inflated values by exactly h× — at h=12, every pair's gross pip
figure was 12× its true value. This caused 11/15 pairs to appear to pass the
2.5-pip gate when the correct count was 2/15.  
**Detected:** Diagnostic script confirmed the exact 12.0× ratio on every pair
at h=12. AUDCAD: code reported 13.094 pips; correct value was 1.091 pips.  
**Cost if undetected:** The execution study would have committed a false PASS —
claiming a multi-bar pip edge that does not exist, and potentially advancing the
strategy to live testing on fabricated out-of-sample performance.

### 10 — Cost charged at 2× (round-trip spread applied per leg)

**What:** `sp_log` was built from `BASELINE_PIPS_RT = 1.8` (the full
round-trip cost), but applied against `|delta_pos|` at every position change.
Since a round trip involves two position changes of size 1 (entry and exit),
the cost per trade was 2 × 1.8 = 3.6 pips instead of 1.8. This made the
strategy appear ~2× more expensive than it actually is.  
**Detected:** A live assertion comparing `total_cost / n_round_trips` against
`BASELINE_PIPS_RT`; the diagnostic printed 3.6 pip/trade and flagged the
discrepancy.  
**Cost if undetected:** Exp 2 would have reported "no break-even at any tested
cost" when the true break-even is 0.6 pip RT; Exp 5 fleet Sharpe read −1.854
instead of roughly −0.34, making a just-below-gate result look catastrophic.

### 12 — Carry income excluded from FX carry portfolio returns

**What:** `_backtest` computed portfolio gross return as `(w × spot_log_return).sum()`,
omitting the interest rate differential income that constitutes the core of the FX
carry premium. Total return for a carry position is spot return **plus** carry income
`(local_rate - USD_rate) / 12 / 100`. Without carry income the backtest measures only
the uncovered-interest-parity spot component, which is near-zero or slightly negative
over long samples (consistent with UIP), causing carry gross Sharpe to read -0.066
over 2000-2026.  
**Detected:** Check 2 decomposition — computed carry income separately, confirmed it
was +3.095%/yr (Sharpe +8.01 by construction); confirmed spot component was -0.175%/yr.
Total with carry income: Sharpe +0.405. Diagnostic confirmed no sign-convention bug in
FX quote inversion (USD-base pairs correctly inverted); the missing income was the sole cause.  
**Cost if undetected:** The carry study would have reported gross Sharpe -0.066 and
concluded "FX carry has failed over 2000-2026 even before costs" — contradicting 40 years
of empirical carry literature and drawing the wrong conclusion from a coding omission.

### 13 — Cache key omits feature list (execution study)

**What:** `_config_hash` in `execution_study.py` built its cache key from
`(n_estimators, N_SEEDS, PURGE_BARS, FORWARD_BARS, LONG_THR, SHORT_THR,
TRAIN_HOURS, TEST_HOURS, device)` — omitting `CANDIDATE_FEATURES`. If the
feature list changes, the function returns the existing cache file instead
of re-running the model. Stale OOS predictions from the old feature set are
silently used without any warning.  
**Detected:** Stage 0 cache-key audit.  
**Status:** Not yet fixed. Cache would need to be invalidated and the study
re-run. `tests/test_cache_keys.py::TestExecutionStudyCacheKey::test_candidate_features_in_hash_key`
will fail until resolved.  
**Cost if undetected:** Any feature engineering change would appear to have no
effect on reported results, because the cached predictions never update.

### 14 — `_backtest_scaled` missing Bug #10 cost assertion

**What:** `_backtest` in `execution_study.py` contains a live assertion that
`avg_cost_per_unit ≈ cost_per_side` (guard against the Bug #10 pattern of
charging round-trip cost per leg). `_backtest_scaled`, which handles
vol-targeted experiments, has no equivalent assertion. Incorrect cost
accounting in that path would go undetected.  
**Detected:** Stage 4 cost-accounting audit.  
**Status:** Not yet fixed. `tests/test_cost_accounting.py::TestExecutionStudyCostAssertions::test_backtest_scaled_has_cost_assertion`
will fail until resolved.  
**Cost if undetected:** A future Bug #10-class regression in `_backtest_scaled`
would not be caught by any live check, potentially producing wrong net Sharpes
in the vol-targeting experiments (Exp 4, Exp 4b, Exp 5).

### 11 — Break-even scan returned first crossing instead of last

**What:** The `exp2_cost_sweep` loop scanned `COST_SWEEP` in ascending order
and stopped at the first entry where median Sharpe ≥ gate:

```python
if med >= GATE_E3_SHARPE and breakeven_cost is None:
    breakeven_cost = pips  # stops immediately -- always the cheapest level
```

Since Sharpe is well above the gate at the cheapest cost (0.1 pip → Sharpe
+1.14), the loop set `breakeven_cost = 0.1` on the very first iteration and
never updated it. The intended break-even is the *highest* cost before Sharpe
falls below the gate, which is 0.6 pip.  
**Detected:** The reported value equalled the sweep floor across two different
sweep ranges (0.4 with the original sweep, 0.1 after extending the sweep
downward), making the boundary pattern obvious.  
**Cost if undetected:** Break-even reported as 0.1 pip (or 0.4 pip with the
original sweep) instead of 0.6 pip — misrepresenting the true execution
constraint by a factor of 6×.

---

## Research Findings

| Study | Method | Pre-committed gate | Result |
|---|---|---|---|
| **Volatility forecasting — H1 XGBoost** | HAR-RV features + XGBoost on Andersen-Bollerslev daily RV | OOS Spearman ≥ 0.30 vs HAR-RV and persistence | **PASSES.** Spearman 0.44–0.60 on EURUSD, GBPUSD, XAUUSD (run with --tickers EURUSD,GBPUSD,XAUUSD; DEFAULT_TICKERS uses AUDUSD — see note); beats HAR-RV on all three instruments. Trend-artifact validation (always-long, demeaned, 500 random-entry permutations) confirms timing skill, not directional bias. Note: original README cited 0.46–0.60; XAUUSD Spearman is 0.444 on re-run (corrected 2026-08-13). |
| **XGBoost directional — execution study** | Walk-forward 12m/1m/24-bar purge; 30 seeds; 15 pairs; 5 experiments (see FINDINGS.md) | Per-experiment gates pre-committed | Exp 1: 2/15 pairs show multi-bar gross edge. Exp 2: break-even 0.6 pip RT (gate: 0.8 pip; FAILS). Exp 3: conviction filtering fails. Exp 4: vol-forecast sizing fails DD gate (normalisation artifact; see Exp 4b). Exp 4b: exposure-matched sizing PASSES (near-miss) — Sharpe delta +0.298, sub-period wins 2/3; SP1 delta +0.157 clears gate 0.150 by 0.007 (4.8% margin; treat with caution). Exp 5: vol regime conditioning fails. |
| **Cross-asset trend following — 27 ETFs** | Ensemble MA 50/200 + 252-day momentum, vol-targeted sizing, 2004–2026 | Net Sharpe > 0.4 at 0.10%/flip (0.20% effective RT), ≥ 3 asset classes positive | Full-sample gate passes (Sharpe +0.46). Cost note: COST_LOW=0.0010 is charged per position flip; a complete entry+exit fires two flips, so effective RT = 0.20%. Gate was passed at this stricter cost. Sub-period decomposition: 2004–2010 drove the result (Sharpe +0.76); 2011–2017 and 2018–2024 both +0.27. Commodity and real-asset classes contribute only in the early sub-period. |
| **Bond trend — skill vs duration exposure** | B&H comparison, demeaned test, rate-regime split (2004–2021 vs 2022–2024), short-side P&L decomposition | Beat B&H on Sharpe; demeaned Sharpe > 0.3; positive in both rate regimes | 1 of 9 bond ETFs passes all three gates (BNDX). The bond "trend edge" in the full-sample run is duration exposure to a 40-year bull market: demeaned Sharpe collapses to ≈0 on 8 of 9 instruments; short side loses money on 6 of 9. |
| **Crypto funding capture — BTC/ETH/SOL/BNB/XRP/AVAX** | Delta-neutral long spot / short perp, Binance 8h funding, 2020–2026 | Net yield on 150%-capital > 8%/yr, no negative calendar year | ETH is the only instrument passing both gates (9.1% net on capital, no negative year). BTC misses the yield gate by 38 bps. SOL: −38% funding yield in 2022. BNB: 0% positive periods in 2022. Edge is heavily concentrated in 2021 bull market; 2025 gross compressed to 4–5%/yr on BTC and ETH. |
| **FX / ETF pairs cointegration** | Engle-Granger, rolling OLS hedge, z-score entry; 91 FX pairs + 66 ETF pairs | ≥ 30 OOS trades; net return > 0 | 0 pairs advance. Cointegration holds in < 15% of OOS windows for any pair tested. Signal is real in-sample; it is not persistent enough to trade systematically. |
| **DRL directional — H1 FX** | RecurrentPPO (sb3_contrib), multi-timeframe features, custom reward shaping | Net Sharpe > 0.4 OOS | Does not pass. Value function fails to learn a stable policy at H1 resolution; noise in the reward signal overwhelms the critic update. **NOT REPRODUCIBLE:** RL training is non-deterministic; `drl_training_pro.py` uses RecurrentPPO from sb3_contrib; backtester (`06_drl_stress_tester.py`) expects model paths without run timestamps (`pro_lstm_AUDUSD_final.zip`) but saved models include them (`pro_lstm_AUDUSD_20260308_2132_final.zip`); re-training would not produce byte-identical results. |
| **FX carry and momentum — G10 monthly** | Carry: long top-yield third, short bottom-yield third, total return = spot + carry income (rate diff / 12); momentum: 12-1 month spot cross-sectional; vol-targeted 10% annual; OECD 3M interbank rates from FRED (see proxy notes in `results/lowfreq/FINDINGS.md`) | Carry: net Sharpe > 0.3, >=2/3 sub-periods positive, demeaned Sharpe > 0.2. Momentum: net Sharpe > 0.3, >=2/3 sub-periods positive, both legs positive | Both FAIL. Carry: gross Sharpe +0.415; net Sharpe +0.406 (passes gate); 3/3 sub-periods positive (passes gate); demeaned Sharpe -0.000 (FAILS gate — the premium is persistent carry income, not timing skill). Break-even 25.0 bps/leg. Skew -1.08, worst month -17.4% (crash-risk distribution with positive return — genuine carry premium, not sustainable without absorbing tail risk). Momentum: gross Sharpe -0.111; net -0.143; long leg negative, short leg positive; sub-period wins 1/3; no positive break-even. Note: carry income was initially omitted from portfolio returns (Bug #12), causing carry gross Sharpe to read -0.066; fixed before final results. |

---

## Engineering Highlights

### Walk-forward validation with purge gaps

All backtests use a strict train / test / purge structure. A gap of 5–24 bars
separates the training cutoff from the first OOS bar, sized to the longest
rolling lookback in the feature set. This prevents realized-volatility features,
moving averages, and cointegration residuals from leaking across the boundary.

### Live / backtest feature reconciliation (1×10⁻⁶ tolerance)

`reconcile_features.py` recomputes every feature offline from the same bar data
the live system used, then diffs the values. Any divergence above 1×10⁻⁶
relative error is flagged FAIL. This surfaced a floating-point mismatch between
the pandas_ta Wilder EMA and the manual rolling implementation used in training.

### MT5 live deployment harness

`src/10_live_trader.py` / `src/live_audusd_xgb.py` implement production-grade
handling that backtests cannot test:

- **Broker-state resync** — reads open positions from MT5 on every reconnect;
  does not assume the in-memory position register survived the disconnect.
- **Stale-bar detection** — tracks `last_processed_bar_time`; skips signal
  logic if the fetched bar matches the prior poll cycle.
- **Dynamic filling-mode resolution** — reads `symbol_info().filling_mode`
  bitmask at startup; selects IOC, FOK, or RETURN based on broker capability
  rather than hardcoding one mode.
- **ATR-based stops** — stop distance computed from current ATR, not a fixed
  pip value, so risk scales with realized volatility.
- **Prop-firm risk limits** — daily drawdown floor, trailing high-water-mark,
  configurable daily reset at the broker-confirmed reset hour (not assumed UTC).

---

## Methodology Notes

**Pre-committed gates.** Every script states its acceptance criteria at the
top before any results are shown. The gate is not adjusted after seeing the
numbers.

**Gross and net side-by-side.** All tables show both. A gross edge with
negative net is a research finding — the signal exists, execution is the
bottleneck — not a failure to be buried.

**Benchmark validation before use.** Benchmarks are verified against trivial
baselines before being declared valid comparisons. The GARCH benchmark was
caught producing degenerate forecasts. `vol_forecast.py` also runs
always-long, always-short, and 500 random-entry permutations alongside the
main result so timing skill can be separated from directional drift.

**Demeaned tests.** The bond trend and crypto funding studies subtract the
full-sample mean daily return and re-run the strategy. If Sharpe collapses,
the result was drift (bull-market exposure), not timing skill. This is
diagnostic — it uses future information — but it is the right tool for
distinguishing passive exposure from active edge.

**Sub-period stability.** Results are reported for three equal-length
sub-periods (2004–2010, 2011–2017, 2018–2024). A strategy that passes the
full-sample gate but fails in two of three sub-periods is a regime trade,
not a persistent edge.

**Short-side P&L decomposition.** For directional strategies, P&L is split by
position direction. A genuine trend system earns on both sides; a buy-and-hold
proxy earns only on the long side.

---

## Repository Layout

```
src/
  vol_forecast.py              H1 volatility forecasting — XGBoost vs HAR-RV
  trend_futures.py             Cross-asset ETF trend following (27 instruments)
  trend_robustness.py          Sub-period / vol-filter / liquid-core checks
  bond_trend_test.py           Bond trend: skill vs duration exposure
  crypto_funding_research.py   Delta-neutral funding capture (Binance archive)
  xgb_walkforward.py           XGBoost directional walk-forward harness
  pairs_walkforward*.py        FX / ETF cointegration scans
  drl_training_pro.py          DRL training (PPO / A2C)
  10_live_trader.py            MT5 live trader — DRL
  live_audusd_xgb.py           MT5 live trader — XGBoost
  reconcile_features.py        Live / backtest feature diff (1×10⁻⁶ tolerance)

data/futures/                  yfinance ETF daily OHLCV cache
data/crypto/                   Binance USDT-perp funding rate archive
results/                       Walk-forward equity curves and output tables
```

---

*All results use historical data or MT5 demo accounts. No live capital was risked.*
