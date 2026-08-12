# Execution Study -- Findings

Five experiments on the XGBoost directional edge (H1 FX, 14-15 pairs).
Pre-committed gates are stated in `src/execution_study.py` before any
results were computed. All Sharpe figures are medians across 30 random
seeds; IQR reported where applicable.

---

## Research Findings

| Experiment | Method | Pre-committed gate | Result |
|---|---|---|---|
| **Exp 1 -- Signal decay curve** | Spearman IC and cumulative gross pip edge at h in {1,2,4,8,12,24,48} bars, 30 seeds, 15 pairs | Gross edge at h>=4 > 2.5 pips on >=5 pairs | **PASSES**. 11/15 pairs pass. Best cross-pair horizon h=12, median cumulative edge +4.70 pips. |
| **Exp 2 -- Cost sensitivity** | Cost sweep [0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.8, 2.2] pips at best_h=12 min hold, 30 seeds | Break-even cost >= 0.8 pips | **FAILS**. Break-even: none. Structurally inaccessible at retail cost. |
| **Exp 3 -- Conviction filtering** | OOS predictions bucketed by |P(up)-0.5|; top decile / quintile / tercile at 1.8-pip cost | Net Sharpe > 0.4 at 1.8 pip, >=30 trades | **FAILS**. Best threshold: none; calendar distribution spread (ok). |
| **Exp 4 -- Vol forecast sizing** | Three sizing regimes (constant, rolling-21 RV, XGB RV forecast) on consensus signals; identical cost; sub-periods: full OOS thirds | Sharpe delta >= 0.15, DD lower, full sample + >=2/3 sub-periods | **FAILS**. Sharpe delta = +0.251; max DD not improved; sub-period wins 3/3. |
| **Exp 5 -- Vol regime conditioning** | Directional signal split by XGB RV forecast tercile; fleet + per-pair Sharpe | Net Sharpe > 0.4 in >=1 tercile, >=30 trades, same tercile wins on >=8 pairs | **FAILS**. Best tercile: T3 (fleet Sharpe -1.854); wins on 13/15 pairs. |

---

## What This Rules Out

- **The gross edge does compound at longer horizons (Exp 1 passes), but that does not rescue the net edge.** 11/15 pairs show median cumulative pip edge > 2.5 pips at h>=4 bars; cross-pair median at h=12 is +4.70 pips. This rules out "the 0.43-pip/bar figure is a pure 1-bar artifact" — the signal is genuine. However, Exp 2 immediately shows that even with a 12-bar minimum hold, no tested cost level achieves net Sharpe >= 0.4. The strategy cannot amortise costs over longer holds because the gross edge at h=12 is still consumed by the 1.8-pip round-trip at entry and exit.

- **Net edge is not achievable at any tested cost level.** Fleet median net Sharpe at the lowest tested cost (0.4 pip) is +0.18 — below the 0.4 gate. This rules out the directional strategy across the entire realistic cost range. Even if a venue offered sub-0.4-pip effective cost (ECN raw + commission), the fleet Sharpe would not reach the threshold.

- **Conviction filtering makes things worse, not better.** Top-decile bars have positive gross (+0.75 pips/trade) and positive net (+0.57 pips/trade) metrics in isolation, but the selectivity backtest produces Sharpe -2.23. The reason: high-conviction signals are scattered (not consecutive), so each trade pays full entry and exit cost. Restricting to the top decile while still in the same signal structure creates constant churn at 1.8-pip cost. Selectivity does not separate profitable from unprofitable trades at the bar level.

- **The vol forecast improves Sharpe vs. rolling RV (+0.251, above the 0.15 delta sub-gate) and wins on all 3 sub-periods, but does not reduce max drawdown.** All three sizing regimes (constant, rolling-21 RV, vol forecast) lose 100% of capital. A sizing overlay cannot rescue a signal that is net-negative in expectation; it can only change the rate of loss. Exp 4 rules out vol-forecast sizing as a path to monetisation for this specific directional edge.

- **High-vol regime wins on 13/15 pairs (cross-pair consistency gate met), but fleet net Sharpe in that regime is -1.854.** The directional signal is uniformly loss-making in every vol tercile; the high-vol tercile is merely the least bad. Regime conditioning does not isolate a profitable subsample across the fleet. Two individual instruments (XAUUSD, US500) show positive Sharpe in specific terciles, but these are not consistent fleet-level effects and do not pass the pre-committed gate.

---

## Methodology

- Walk-forward: 360d train / 30d test / 24-bar purge (identical to main xgb_walkforward.py harness)
- Seeds: 30 random states per walk-forward window. Metrics report median and IQR across seeds.
- Pairs tested: EURUSD, GBPUSD, AUDUSD, NZDUSD, USDCAD, USDJPY, XAUUSD, AUDCAD, AUDNZD, EURAUD, NZDCAD, EURGBP, CADCHF, USDCHF, US500
- Baseline cost: 1.8 pip round-trip
- No parameter adjustments after seeing OOS results.

*Results written to `results/execution_study/`. Plots: exp1_decay_grid.png, exp2_cost_sweep.png. CSVs: exp1_decay.csv, exp2_cost_sweep.csv, exp3_deciles.csv, exp3_selectivity.csv, exp4_vol_sizing.csv, exp5_vol_regime.csv.*
