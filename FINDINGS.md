# Execution Study -- Findings

Five experiments on the XGBoost directional edge (H1 FX, 14-15 pairs).
Pre-committed gates are stated in `src/execution_study.py` before any
results were computed. All Sharpe figures are medians across 30 random
seeds; IQR reported where applicable.

---

## Research Findings

| Experiment | Method | Pre-committed gate | Result |
|---|---|---|---|
| **Exp 1 -- Signal decay curve** | Spearman IC and cumulative gross pip edge at h in {1,2,4,8,12,24,48} bars, 30 seeds, 15 pairs | Gross edge at h>=4 > 2.5 pips on >=5 pairs | **FAILS**. 2/15 pairs pass. Best cross-pair horizon h=8, median cross-pair edge +0.44 pips. |
| **Exp 2 -- Cost sensitivity** | Cost sweep [0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.8, 2.2] pips at best_h=1 min hold, 30 seeds | Break-even cost >= 0.8 pips | **FAILS**. Break-even: 0.4 pips. Structurally inaccessible at retail cost. |
| **Exp 3 -- Conviction filtering** | OOS predictions bucketed by |P(up)-0.5|; top decile / quintile / tercile at 1.8-pip cost | Net Sharpe > 0.4 at 1.8 pip, >=30 trades | **FAILS**. Best threshold: none; calendar distribution spread (ok). |
| **Exp 4 -- Vol forecast sizing** | Three sizing regimes (constant, rolling-21 RV, XGB RV forecast) on consensus signals; identical cost; sub-periods: full OOS thirds | Sharpe delta >= 0.15, DD lower, full sample + >=2/3 sub-periods | **FAILS**. Sharpe delta = +0.151; max DD INCONCLUSIVE (control arm ruins); sub-period wins 3/3. |
| **Exp 5 -- Vol regime conditioning** | Directional signal split by XGB RV forecast tercile; fleet + per-pair Sharpe | Net Sharpe > 0.4 in >=1 tercile, >=30 trades, same tercile wins on >=8 pairs | **FAILS**. Best tercile: T3 (fleet Sharpe -0.341); wins on 11/15 pairs. |

---

## What This Rules Out

- **Signal is a single-bar microstructure effect.** The gross edge at h=1 bar does not compound to > 2.5 pips of cumulative edge at h>=4 bars on >=5 pairs. The +0.18 pip/bar figure disappears within 1-2 bars for most instruments. This means the edge is a one-bar predictability of uncertain origin, not a multi-bar momentum effect that longer holds can amortise. Longer holds do not solve the cost problem.

- **Standard ECN execution is insufficient.** Break-even requires 0.4-pip round-trip spread -- below the 0.8-pip threshold achievable on a raw-spread ECN account. This rules out any retail execution path for the directional strategy. Only market-maker or co-location arrangements could access this cost structure.

- **Conviction filtering does not rescue the net edge.** Trading only the highest-confidence predictions (top decile, quintile, tercile) does not produce net Sharpe > 0.4 at 1.8-pip cost. This rules out selectivity as a free improvement -- the model does not produce a useful conviction signal that separates profitable from unprofitable trades.

- **Exp 4 INCONCLUSIVE -- control arm ruins.** The unlevered constant-sizing control reaches -100% max DD over the fleet-concatenated OOS period. The comparison between vol-forecast and backward-RV sizing is therefore meaningless: we cannot distinguish 'forecast is better' from 'both strategies fail at slightly different rates.' The experiment must be redesigned with a benchmark that survives.

- **Volatility regime does not partition the directional edge.** The signal does not come alive in a specific vol regime consistently across >=8 pairs. This rules out 'trade only in high (or low) vol' as a rescue strategy. The dead-on-average result is dead in all regimes.

---

## Methodology

- Walk-forward: 360d train / 30d test / 24-bar purge (identical to main xgb_walkforward.py harness)
- Seeds: 30 random states per walk-forward window. Metrics report median and IQR across seeds.
- Pairs tested: EURUSD, GBPUSD, AUDUSD, NZDUSD, USDCAD, USDJPY, XAUUSD, AUDCAD, AUDNZD, EURAUD, NZDCAD, EURGBP, CADCHF, USDCHF, US500
- Baseline cost: 1.8 pip round-trip
- No parameter adjustments after seeing OOS results.

*Results written to `results/execution_study/`. Plots: exp1_decay_grid.png, exp2_cost_sweep.png. CSVs: exp1_decay.csv, exp2_cost_sweep.csv, exp3_deciles.csv, exp3_selectivity.csv, exp4_vol_sizing.csv, exp5_vol_regime.csv.*
