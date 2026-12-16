# Study 13b — H1 Directional Signal on Low-Cost Instruments

**Generated:** 2026-09-02 14:47 UTC  
**Pipeline gates:** 9 (3×B2 + 3×2 B3). Pipeline count: 57 (was 48).
**Data window:** matched window (start=2019-01-02, end=2026-03-03)

---

## Framing

This is Study 2's H1 directional signal re-tested on instruments where Study 13a
measured round-trip cost materially below EURUSD. **No new edge is hypothesised.**
The signal architecture, walk-forward parameters, and feature set are unchanged.

Study 13a's cost ranking identifies where costs are lower. It does not imply the
edge is correspondingly larger there. An ATR-scaling test conducted before
implementation showed the edge is approximately a **fixed pip quantity regardless
of volatility**. B2 measures the operative question directly.

---

## ATR-Scaling Analysis — Pre-Implementation Finding

Before committing any gate, we tested whether the H1 edge scales with instrument
volatility using Study 2's 15-pair results.

**Result: The edge does not scale with ATR.**

| Test | Pearson r | p | Spearman r | p |
|---|---|---|---|---|
| edge_pips ~ ATR14_pips, h=4 | +0.9696 | <0.001 | +0.2393 | 0.390 |
| edge_pips ~ ATR14_pips, h=8 | +0.8673 | <0.001 | −0.0893 | 0.752 |
| (edge/ATR) ~ ATR14_pips, h=4 | −0.4374 | 0.103 | **−0.6393** | **0.010** |
| (edge/ATR) ~ ATR14_pips, h=8 | −0.2643 | 0.341 | **−0.5500** | **0.034** |

The Pearson +0.97 at h=4 is an outlier artifact: XAUUSD (ATR=382 pips) and US500
(ATR=870 pips) sit 26× and 60× outside the FX cluster (ATR 9–23 pips). The Spearman
+0.24 (p=0.39) shows no monotonic relationship. FX-only Pearson: +0.15 (p=0.64).
The (edge/ATR)~ATR Spearman is significantly **negative** (p=0.010 at h=4): high-ATR
instruments have proportionally *smaller* normalised edges. ATR normalisation would
systematically flatter NDX100 and DJI30 for an arithmetic reason unrelated to signal
quality. The signal gate (B1) was dropped on this basis.

The edge is a fixed pip quantity, not a volatility-proportional one. NDX100 and DJI30
are not expected to produce larger absolute pip edges than FX pairs. What Study 13a
found is that their costs are lower in absolute pips. Whether the fixed edge exceeds
the lower cost is exactly what B2 tests.

**15-pair scatter at h=4** (sorted by ATR):

| Ticker | ATR14 (pips) | edge (pips) | edge/ATR |
|---|---|---|---|
| EURGBP | 9.91 | +0.4085 | 0.0412 |
| CADCHF | 11.21 | +0.6661 | 0.0594 |
| USDCHF | 12.29 | +0.4216 | 0.0343 |
| NZDUSD | 12.80 | +0.2607 | 0.0204 |
| AUDNZD | 13.06 | +0.7471 | 0.0572 |
| AUDUSD | 13.12 | +0.3872 | 0.0295 |
| AUDCAD | 13.57 | +0.8577 | 0.0632 |
| NZDCAD | 13.79 | +0.6604 | 0.0479 |
| EURUSD | 14.56 | +0.3210 | 0.0220 |
| USDCAD | 14.69 | +0.3605 | 0.0245 |
| USDJPY | 15.36 | +0.2986 | 0.0194 |
| GBPUSD | 18.58 | +0.1148 | 0.0062 |
| EURAUD | 22.80 | +0.8847 | 0.0388 |
| XAUUSD | 381.99 | +2.3516 | 0.0062 ← outlier (H1_ATR unit confirmed price units, not log-return) |
| US500 | 870.17 | +10.5879 | 0.0122 ← outlier (H1_ATR unit confirmed price units, not log-return) |

FX-only median (edge/ATR, 12 pairs, h=4): 0.037. Leakage tripwire: 5.0× = 0.185.

---

## Cost Inputs from Study 13a

> Costs from demo account, 12 days tick history. Live spreads are typically wider.
> All net results are upper bounds on live performance.

| Instrument | RT@median (pips) | RT@p99 (pips) | Comm (pips) | ATR_active (pips) |
|---|---|---|---|---|
| USDJPY | 0.929 | 2.197 | 0.797 | 22.4 |
| NDX100 | 160.000 | 300.000 | 0.000 | 5838.8 |
| DJI30 | 100.000 | 580.000 | 0.000 | 7297.5 |

---

## Gap Masking

| Instrument | Threshold (h) | Bars removed | % of dataset |
|---|---|---|---|
| USDJPY | 100.0 | 0 | 0.0% |
| NDX100 | 100.0 | 0 | 0.0% |
| DJI30 | 100.0 | 0 | 0.0% |

All three instruments use 100h threshold, consistent with Study 2's treatment of FX pairs.
This targets data outages only (e.g. broker feed failures). Weekend closures (~48–65h)
are scheduled market structure; Study 2 left FX weekend gaps unmasked on the same logic.
NDX100/DJI30 histogram shows 0 gaps > 100h in the 2019–2026 sample — 0 bars removed
is correct. The guard fires only if gaps above threshold are detected but not masked.

---

## USDJPY Reproduction Check (Precondition)

Expected h=8 edge: [0.1, 0.35] pips (Study 2 ref: 0.192 pips)
Observed h=8 edge: +0.1917 pips
Result: **PASS**

---

## Leakage Tripwire

- **USDJPY**: OK (edge/ATR = 0.0057, tripwire = 0.185)
- **NDX100**: OK (edge/ATR = 0.0145, tripwire = 0.185)
- **DJI30**: OK (edge/ATR = 0.0389, tripwire = 0.185)

---

## Experiment B2 — Cost Sensitivity (Break-even per Instrument)

Gate: break-even cost <= actual median RT cost (GATE_B2_COST_MULT = 1.0x)
AND strategy achieves net Sharpe >= gate at actual 1.0x cost (prevents false-pass pattern).

| Instrument | Actual RT@med (pips) | Break-even (pips) | Break-even mult | Gate B2 |
|---|---|---|---|---|
| USDJPY | 0.929 | 0.093 | 0.1x | FAIL |
| NDX100 | 160.000 | N/A | N/A | FAIL |
| DJI30 | 100.000 | 10.000 | 0.1x | PASS |

---

## Experiment B3 — Net Sharpe at Actual Cost

Gates: Sharpe >= 0.4 at median cost, >= 0.4 at p99, >= 30 OOS trades. P99 is reported first.

| Instrument | Scenario | RT (pips) | Net Sharpe | OOS Trades | Gate B3 |
|---|---|---|---|---|---|
| USDJPY | P99 | 2.197 | -0.588 | 2424 | FAIL |
| USDJPY | MED | 0.929 | +0.169 | 2424 | FAIL |
| NDX100 | P99 | 300.000 | -0.224 | 2294 | FAIL |
| NDX100 | MED | 160.000 | +0.056 | 2294 | FAIL |
| DJI30 | P99 | 580.000 | -0.030 | 2230 | FAIL |
| DJI30 | MED | 100.000 | +0.567 | 2230 | PASS |

---

## Gate Summary

| Gate | Instrument | Scenario | Result | Margin |
|---|---|---|---|---|
| B2 | USDJPY | — | FAIL | 0.90x headroom |
| B3_P99 | USDJPY | P99 | FAIL | -0.988 |
| B3_MED | USDJPY | MED | FAIL | -0.231 |
| B2 | NDX100 | — | FAIL | N/A |
| B3_P99 | NDX100 | P99 | FAIL | -0.624 |
| B3_MED | NDX100 | MED | FAIL | -0.344 |
| B2 | DJI30 | — | PASS | 0.90x headroom |
| B3_P99 | DJI30 | P99 | FAIL | -0.430 |
| B3_MED | DJI30 | MED | PASS | +0.167 |

---

## Limitations

1. **Prop-firm evaluation account costs.** All Study 13a cost figures came from a prop-firm evaluation account's server (since expired; likely simulated execution, not a retail broker's real fills; correction 2026-12-16).
   Live spreads are typically wider, especially at the p99 tail.
2. **Spread history: 12 days.** Seasonal variation is not captured; p99 figures
   understate true tail costs.
3. **Single broker.** Cost structure varies across brokers.
4. **Data window mismatch.** The reproduction check uses the full Study 2 USDJPY
   window (2010–2026). Final B2/B3 comparison uses the matched 2019-01-02 –
   2026-03-03 window shared with NDX100 and DJI30 (7.7 years).
5. **Index CFD artifact risk.** NDX100 and DJI30 are derived instruments that
   gap at cash opens. If an index passes while USDJPY fails, investigate the
   gap structure before treating it as a finding.
