# Execution Study -- Findings

Five main experiments plus one diagnostic (Exp 4b) on the XGBoost
directional edge (H1 FX, 14-15 pairs). Pre-committed gates are stated
in `src/execution_study.py` before any results were computed. All Sharpe
figures are medians across 30 random seeds; IQR reported where applicable.

---

## Research Findings

| Experiment | Method | Pre-committed gate | Result |
|---|---|---|---|
| **Exp 1 -- Signal decay curve** | Spearman IC and cumulative gross pip edge at h in {1,2,4,8,12,24,48} bars, 30 seeds, 15 pairs | Gross edge at h>=4 > 2.5 pips on >=5 pairs | **FAILS**. 2/15 pairs pass. Best cross-pair horizon h=8, median cross-pair edge +0.44 pips. |
| **Exp 2 -- Cost sensitivity** | Cost sweep [0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.6, 0.8, 1.0, 1.4, 1.8, 2.2] pips at best_h=1 min hold, 30 seeds | Break-even cost >= 0.8 pips | **FAILS**. Break-even: 0.6 pips. Structurally inaccessible at retail cost. |
| **Exp 2b -- Refined break-even (measurement, no gate)** | Fine sweep 0.10-0.90 pips RT in 0.05 steps at best_h=1 min hold, two crossing levels | none (reported against Study 13a measured cost) | Fleet crossing at Sharpe 0.4: 0.637 pips RT; at Sharpe 0.0: >= 0.90 (above grid) pips RT. See Exp 2b section. |
| **Exp 3 -- Conviction filtering** | OOS predictions bucketed by |P(up)-0.5|; top decile / quintile / tercile at 1.8-pip cost | Net Sharpe > 0.4 at 1.8 pip, >=30 trades | **FAILS**. Best threshold: none; calendar distribution spread (ok). |
| **Exp 4 -- Vol forecast sizing** | Three sizing regimes (constant, rolling-21 RV, XGB RV forecast) on consensus signals; identical cost; sub-periods: full OOS thirds | Sharpe delta >= 0.15, DD lower, full sample + >=2/3 sub-periods | **FAILS**. Sharpe delta = +0.230; max DD not improved; sub-period wins 2/3. |
| **Exp 4b -- Exposure-matched sizing (diagnostic)** | Same signals; both scale arrays normalised by per-instrument full-sample mean so mean exposure = 1.0 before MAX_SCALE clip; sub-periods: full OOS thirds | Sharpe delta >= 0.15, DD no worse by > 2.0 pp, full sample + >=2/3 sub-periods | **PASSES**  (marginal pass). Sharpe delta = +0.298; DD gap (fc-back) = +1.70 pp; sub-period wins 2/3. Sub-period 1 delta = +0.157, clearing the 0.15 gate by +0.007 (4.8% of threshold). Verdict is sensitive to small data changes. |
| **Exp 5 -- Vol regime conditioning** | Directional signal split by XGB RV forecast tercile; fleet + per-pair Sharpe | Net Sharpe > 0.4 in >=1 tercile, >=30 trades, same tercile wins on >=8 pairs | **FAILS**. Best tercile: T3 (fleet Sharpe -0.220); wins on 10/15 pairs. |

---

## Exp 2b -- Refined break-even (measurement only; adds no gate)

Exp 2's sweep resolves the Sharpe-0.4 crossing only to the grid step (reported 0.6 pips; the next grid point is the first below the level). Exp 2b sweeps 0.10-0.90 pips RT in 0.05-pip steps over the same OOS predictions (15 instruments x 30 seeds, min hold 1) and interpolates linearly between grid points. Break-even = highest cost at which the median net Sharpe is still at or above the level (Bug #11). A crossing outside the grid is shown as a bound, never a number (Bug #18).

**Post-hoc disclosures.** (1) The grid was first committed as 0.40-0.90 pips; after the first run showed several Sharpe-0.4 crossings below 0.40, it was extended down to 0.10 for all tickers. (2) NDX100, DJI30 were added to Exp 2b only (not Exp 1-5; no other published number moves) with an index-scale grid tail (1-300 pips, 1 pip = 0.01 index points) because their measured cost is index-scale; they are excluded from the pooled fleet median. Neither change alters any gate; both were made after seeing results.

- **Fleet (a): Sharpe 0.4 crossing = 0.637 pips RT.**
- **Fleet (b): Sharpe 0.0 (zero-profit) crossing = >= 0.90 (above grid) pips RT.**

| Pair | (a) Sharpe 0.4 crossing, pips RT | (b) Sharpe 0 crossing, pips RT | Study 13a measured median RT, pips |
|---|---|---|---|
| EURUSD | 0.291 | 0.592 | 0.600 |
| GBPUSD | < 0.10 (below grid) | 0.519 | n/a |
| AUDUSD | 0.527 | 0.812 | n/a |
| NZDUSD | 0.530 | 0.787 | n/a |
| USDCAD | 0.559 | 0.856 | n/a |
| USDJPY | 0.318 | 0.646 | 0.929 |
| XAUUSD | >= 0.90 (above grid) | >= 0.90 (above grid) | n/a |
| AUDCAD | >= 0.90 (above grid) | >= 0.90 (above grid) | n/a |
| AUDNZD | >= 0.90 (above grid) | >= 0.90 (above grid) | n/a |
| EURAUD | >= 0.90 (above grid) | >= 0.90 (above grid) | n/a |
| NZDCAD | >= 0.90 (above grid) | >= 0.90 (above grid) | n/a |
| EURGBP | 0.620 | 0.765 | n/a |
| CADCHF | >= 0.90 (above grid) | >= 0.90 (above grid) | n/a |
| USDCHF | 0.679 | >= 0.90 (above grid) | n/a |
| US500 | < 0.10 (below grid) | >= 0.90 (above grid) | n/a |
| NDX100 | 48.547 | 156.212 | 160.000 |
| DJI30 | 134.433 | >= 300.00 (above grid) | 100.000 |

Break-even compared with Study 13a measured median round-trip cost (break-even >= measured cost means the sweep's net Sharpe is still above the level at the measured cost):

- EURUSD, Sharpe-level S=0.4: break-even 0.291 < measured 0.600.
- EURUSD, Sharpe-level S=0: break-even 0.592 < measured 0.600 (near-miss; margin 0.0079).
- EURUSD: median net Sharpe at the measured cost 0.600 pip = -0.011.
- USDJPY, Sharpe-level S=0.4: break-even 0.318 < measured 0.929.
- USDJPY, Sharpe-level S=0: break-even 0.646 < measured 0.929.
- USDJPY: median net Sharpe at the measured cost 0.929 pip = n/a (measured cost outside the 0.10-0.90 grid).
- NDX100, Sharpe-level S=0.4: break-even 48.547 < measured 160.000.
- NDX100, Sharpe-level S=0: break-even 156.212 < measured 160.000 (near-miss; margin 3.7880).
- NDX100: median net Sharpe at the measured cost 160.000 pip = -0.014.
- DJI30, Sharpe-level S=0.4: break-even 134.433 >= measured 100.000.
- DJI30, Sharpe-level S=0: true break-even >= 300.00 (grid bound), i.e. break-even >= measured 100.000.
- DJI30: median net Sharpe at the measured cost 100.000 pip = +0.478.

**Decision rule:** tickers with a Study 13a measured cost whose Sharpe-0.4 break-even is >= that cost: **DJI30**.

Caveats carried over, not resolved here: (i) the measured cost is a 12-day tick median from a prop-firm evaluation account's server (Study 13a; since expired; likely simulated execution, not a retail broker's real fills), the sweep is 2010-2026 history; (ii) the sweep charges a constant cost per side and no slippage, adverse selection or spread-at-signal effect (the live study measures those); (iii) a pip is 0.0001/0.01 by price level, so pooled-fleet 'pips' for XAUUSD and US500 are not FX pips.

---

## What This Rules Out

- **Signal is a single-bar microstructure effect.** The gross edge at h=1 bar does not compound to > 2.5 pips of cumulative edge at h>=4 bars on >=5 pairs. The +0.18 pip/bar figure disappears within 1-2 bars for most instruments. This means the edge is a one-bar predictability of uncertain origin, not a multi-bar momentum effect that longer holds can amortise. Longer holds do not solve the cost problem.

- **Break-even is 0.6 pip round-trip -- standard ECN execution is insufficient.** The fleet median net Sharpe crosses 0.4 only at 0.6 pip RT cost. The pre-committed gate requires 0.8 pips (achievable on a raw-spread ECN account). This rules out any retail execution path. Only market-maker or co-location arrangements could access this cost structure.

- **Conviction filtering does not rescue the net edge.** Trading only the highest-confidence predictions (top decile, quintile, tercile) does not produce net Sharpe > 0.4 at 1.8-pip cost. This rules out selectivity as a free improvement -- the model does not produce a useful conviction signal that separates profitable from unprofitable trades.

- **Volatility forecast does not improve position sizing under all gate criteria.** The calendar-time equal-weight portfolio (15 instruments, common timestamps) gives the constant-sizing control a survivable max DD -- the concatenation construction bug is fixed. Gate criteria that fail: vol-forecast sizing does not reduce max drawdown. The DD gap is a normalisation artifact: the vol-forecast arm runs at fleet-mean scale 1.82x vs 1.06x for the backward-RV arm, hitting the MAX_SCALE=3.0 cap 4.57% of bars vs 0.28% (16x more often). Rescaling scale_fc by mean(scale_back)/mean(scale_fc) = 0.5849 to give both arms identical average gross exposure collapses the 17.79 pp DD gap to +1.44 pp (fc -47.09% vs back -48.53%; fc marginally better). The committed gate was evaluated on the raw unmatched scales and the gate result is unchanged. The vol-forecast arm fails the DD gate because it runs at 1.71x the leverage of the backward arm, not because of inferior forecast timing.

- **Exposure-matched forecast sizing passes gate criteria (Exp 4b) -- marginal pass, treat with caution.** When both sizing arms are normalised to mean exposure 1.0 per instrument before the MAX_SCALE clip, vol-forecast sizing beats backward-RV21 on Sharpe (delta = +0.298) and DD gap is within tolerance (+1.70 pp), with sub-period wins 2/3. The Exp 4 gate failure was a leverage normalisation artifact. Note: this normalisation uses full-sample OOS means and is diagnostic -- not a tradeable rule. **The pass is fragile and post-hoc:** Sub-period 1 cleared the 0.15 Sharpe-delta gate by +0.007 (4.8% of threshold). The gap-masking step that moved the verdict was specified during the Stage 1 audit after the initial results were known (config hash 6b97d016 → c03736ca); removing 200 contaminated bars shifted Sub-period 1 by +0.012 across the threshold -- the pre-masking value was +0.145, missing the gate by 0.005. A gate cleared by +0.007 on a diagnostic experiment via a post-hoc cleaning step is not a robust finding. See AUDIT.md Stage 1 Correction 3 for threshold-sensitivity results.

- **Volatility regime does not partition the directional edge.** Best tercile fleet Sharpe = -0.220 (T3). After fixing the spurious alignment bug (README bug #8), which inflated early OOS bars with a 2026 vol level, the best-tercile fleet Sharpe is materially better than the pre-fix figure but still below the gate (0.4). The signal does not come alive in any specific vol regime consistently across >= 8 pairs. This rules out 'trade only in high (or low) vol' as a rescue strategy.

---

## Methodology

- Walk-forward: 360d train / 30d test / 24-bar purge (identical to main xgb_walkforward.py harness)
- Seeds: 30 random states per walk-forward window. Metrics report median and IQR across seeds.
- Pairs tested: EURUSD, GBPUSD, AUDUSD, NZDUSD, USDCAD, USDJPY, XAUUSD, AUDCAD, AUDNZD, EURAUD, NZDCAD, EURGBP, CADCHF, USDCHF, US500
- Baseline cost: 1.8 pip round-trip
- No parameter adjustments after seeing OOS results.
- Training device: CPU, outer-parallel (n_jobs=1 per fit, joblib n_jobs=20 threading across windows; XGBoost releases GIL so threads execute C++ tree building concurrently). Benchmark on EURUSD (126 windows x 30 seeds): CPU n_jobs=1/outer=20 → 15.4 s; CPU n_jobs=-1/outer=1 → 89.3 s; GPU device=cuda → 582.5 s (38x slower than CPU parallel for ~6k-row windows). GPU not adopted.
- Backend reproducibility verified: threading vs loky on 6 EURUSD windows (30 seeds each) gives max absolute probability difference = 0.0 (bitwise identical). No gate outcome changes across backends.

*Results written to `results/execution_study/`. Plots: exp1_decay_grid.png, exp2_cost_sweep.png, exp2b_fine_sweep.png. CSVs: exp1_decay.csv, exp2_cost_sweep.csv, exp2b_fine_sweep.csv, exp2b_pair_breakeven.csv, exp3_deciles.csv, exp3_selectivity.csv, exp4_vol_sizing.csv, exp5_vol_regime.csv.*
