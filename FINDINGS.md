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
| **Exp 3 -- Conviction filtering** | OOS predictions bucketed by |P(up)-0.5|; top decile / quintile / tercile at 1.8-pip cost | Net Sharpe > 0.4 at 1.8 pip, >=30 trades | **FAILS**. Best threshold: none; calendar distribution spread (ok). |
| **Exp 4 -- Vol forecast sizing** | Three sizing regimes (constant, rolling-21 RV, XGB RV forecast) on consensus signals; identical cost; sub-periods: full OOS thirds | Sharpe delta >= 0.15, DD lower, full sample + >=2/3 sub-periods | **FAILS**. Sharpe delta = +0.230; max DD not improved; sub-period wins 2/3. |
| **Exp 4b -- Exposure-matched sizing (diagnostic)** | Same signals; both scale arrays normalised by per-instrument full-sample mean so mean exposure = 1.0 before MAX_SCALE clip; sub-periods: full OOS thirds | Sharpe delta >= 0.15, DD no worse by > 2.0 pp, full sample + >=2/3 sub-periods | **PASSES (near-miss)**. Sharpe delta = +0.298; DD gap (fc-back) = +1.70 pp; sub-period wins 2/3. Sub-period 1 delta = +0.157, clearing the 0.150 gate by 0.007 (4.8% of threshold). Verdict is sensitive to small data changes: pre-gap-masking SP1 delta was +0.145, which missed the gate by 0.005. Removing 200 contaminated bars (NZDCAD + US500 gap masking) shifted SP1 by +0.012 across the threshold. A gate cleared by 0.007 on a diagnostic experiment is not a robust finding. |
| **Exp 5 -- Vol regime conditioning** | Directional signal split by XGB RV forecast tercile; fleet + per-pair Sharpe | Net Sharpe > 0.4 in >=1 tercile, >=30 trades, same tercile wins on >=8 pairs | **FAILS**. Best tercile: T3 (fleet Sharpe -0.220); wins on 10/15 pairs. |

---

## What This Rules Out

- **Signal is a single-bar microstructure effect.** The gross edge at h=1 bar does not compound to > 2.5 pips of cumulative edge at h>=4 bars on >=5 pairs. The +0.18 pip/bar figure disappears within 1-2 bars for most instruments. This means the edge is a one-bar predictability of uncertain origin, not a multi-bar momentum effect that longer holds can amortise. Longer holds do not solve the cost problem.

- **Break-even is 0.6 pip round-trip -- standard ECN execution is insufficient.** The fleet median net Sharpe crosses 0.4 only at 0.6 pip RT cost. The pre-committed gate requires 0.8 pips (achievable on a raw-spread ECN account). This rules out any retail execution path. Only market-maker or co-location arrangements could access this cost structure.

- **Conviction filtering does not rescue the net edge.** Trading only the highest-confidence predictions (top decile, quintile, tercile) does not produce net Sharpe > 0.4 at 1.8-pip cost. This rules out selectivity as a free improvement -- the model does not produce a useful conviction signal that separates profitable from unprofitable trades.

- **Volatility forecast does not improve position sizing under all gate criteria.** The calendar-time equal-weight portfolio (15 instruments, common timestamps) gives the constant-sizing control a survivable max DD -- the concatenation construction bug is fixed. Gate criteria that fail: vol-forecast sizing does not reduce max drawdown. The DD gap is a normalisation artifact: the vol-forecast arm runs at fleet-mean scale 1.82x vs 1.06x for the backward-RV arm, hitting the MAX_SCALE=3.0 cap 4.57% of bars vs 0.28% (16x more often). Rescaling scale_fc by mean(scale_back)/mean(scale_fc) = 0.5849 to give both arms identical average gross exposure collapses the 17.79 pp DD gap to +1.44 pp (fc -47.09% vs back -48.53%; fc marginally better). The committed gate was evaluated on the raw unmatched scales and the gate result is unchanged. The vol-forecast arm fails the DD gate because it runs at 1.71x the leverage of the backward arm, not because of inferior forecast timing.

- **Exposure-matched forecast sizing passes gate criteria (Exp 4b) — near-miss, treat with caution.** When both sizing arms are normalised to mean exposure 1.0 per instrument before the MAX_SCALE clip, vol-forecast sizing beats backward-RV21 on Sharpe (delta = +0.298) and DD gap is within tolerance (+1.70 pp), with sub-period wins 2/3. The Exp 4 gate failure was a leverage normalisation artifact. **The pass is fragile:** Sub-period 1 cleared the 0.150 Sharpe-delta gate by 0.007 (4.8% of the threshold). The verdict flipped from FAIL to PASS when gap-masking removed 200 contaminated bars from NZDCAD and US500 — a data cleaning step, not a meaningful signal. A 0.007 margin on a diagnostic experiment (Exp 4b is explicitly not tradeable) should not be treated as a research finding. Note: this normalisation uses full-sample OOS means and is diagnostic -- not a tradeable rule.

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

*Results written to `results/execution_study/`. Plots: exp1_decay_grid.png, exp2_cost_sweep.png. CSVs: exp1_decay.csv, exp2_cost_sweep.csv, exp3_deciles.csv, exp3_selectivity.csv, exp4_vol_sizing.csv, exp5_vol_regime.csv.*
