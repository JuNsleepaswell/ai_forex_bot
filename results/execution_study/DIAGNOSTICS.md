# Execution Study -- Diagnostics

Pre-fix diagnostic run. Records intermediate values for each internal
contradiction, identifies which hypothesis explains the divergence, and
states what code change is required and which published numbers it invalidates.

Diagnostic script: `src/execution_study_diagnostics.py`
Diagnostic run date: 2026-08-12

---

## Contradiction 1 -- Exp 3: net pips/trade (+0.57) vs backtest Sharpe (-2.23)

### Claim
Top-decile bars show "Net pips/trade = +0.57" in the decile table.
The selectivity backtest for the same top-decile threshold gives Sharpe -2.23.
A positive mean net return per trade cannot produce a negative Sharpe.

### Intermediate values (EURUSD, seed 0, top decile)

```
n_OOS_bars:             90,720
Top decile bars:         9,072 (10.0%)
Gross pips/bar (D10):   +0.2036

Decile table formula:
  cost = 1.8 pips × 0.10 (fraction) = 0.18 pips
  net pips/bar (formula) = 0.2036 - 0.18 = +0.0236  <-- reported as +0.57 fleet avg

Actual backtest:
  n_position_changes:  7,527
  n_trades (round trips): 3,763
  total gross pips:   +1,846.90
  total cost pips:   +13,566.60
  total net pips:    -11,719.70
  implied cost/trade:   +3.6053 pips   <-- KEY
  backtest Sharpe:      -2.394
```

### Hypothesis verdict

**(a) cost per bar held, not per round-trip**: The implied cost per trade is 3.6053 pips = 2 × 1.8 pip spread. This is correct for one 1-bar round-trip (1.8 pip entry + 1.8 pip exit). The cost is per round-trip, not per bar held.

**(b) net pips mislabelled (actually gross)**: WRONG. The decile formula DOES subtract cost, but uses `BASELINE_PIPS × fraction_of_bars_in_decile`, which gives 0.18 pips — 20× lower than the actual 3.6-pip round-trip cost.

**(c) different bar sets**: CONFIRMED as the root cause. The decile formula amortises 1.8 pips across ALL bars (treating cost as proportional to the fraction of OOS time in this decile). The backtest correctly charges 1.8 pips at each position change. For scattered top-decile signals (most bars transition between in/out every 1-2 bars), the transition cost per D10 bar is ~1.5 pips, not 0.18.

**Root cause**: The `n_pips` formula (`g_pips - BASELINE_PIPS * fraction`) is a wrong cost model that underestimates actual cost by ~20× for scattered signals.

### What this invalidates
- The "Net pips/trade" column in the Exp 3 decile table is WRONG.
- The selectivity backtest Sharpe values (FAIL, Sharpe -2.23) are CORRECT.
- Gate result is UNCHANGED: Exp 3 FAILS.

### Fix applied
Remove the `n_pips` column from the decile table. Report only "Gross pips/bar"
(renamed from the misleading "Gross pips/trade") to avoid implying net is positive.
Add note in table that net cost depends on signal clustering; see selectivity
backtest below for correct net Sharpe.

---

## Contradiction 2 -- Exp 4: constant sizing arm at -100% max DD

### Claim
All three sizing regimes (constant, rolling RV, vol forecast) show max DD = -100%.
Unlevered constant sizing (scale=1) on FX cannot produce ruin.

### Intermediate values (EURUSD single-pair constant arm)

```
Starting equity:   1.000
Minimum equity:    0.0953  (not zero)
Final equity:      0.0958
Max DD:           -90.62%
Sharpe:           -3.639

Signal stats (EURUSD):
  Fraction flat (sig=0):    72.8%
  Fraction in position:     27.2%
  N position changes:       18,221
  Total cost (pips):       +33,210
  Total gross (pips):       +5,410
  Net (pips):              -27,800

Max single-bar net loss: -1.508%  (bounded; no single-step ruin)
```

### Hypothesis verdict

**(a) unbounded position from vol estimate**: WRONG for the constant arm (scale=1). The constant arm has no vol scaling.

**(b) single-bar loss exceeds 100%**: WRONG. Max single-bar loss is -1.508%. Ruin is slow accumulation.

**(c) per-bar cost bug bleeding from Exp 3**: PARTIAL. The cost formula in Exp 4 correctly uses spread_log × |pos_change|. Total cost (33,210 pips) vs total gross (5,410 pips) shows cost/gross ratio ≈ 6:1, consistent with frequent position changes (18,221 transitions over 90,000 bars = 1 change per ~5 bars) at 1.8 pip each.

**Root cause**: The -100% fleet max DD is a floor artifact. EURUSD alone reaches -90.62%. When 15 pairs are concatenated, the equity path is the product of all 15 pairs' returns. A consistently net-negative fleet over ~1.35M bars compounds to near-zero equity, which `_max_dd()` correctly reports as -100%.

The problem is NOT that constant sizing can ruin in a single step. The problem is that **when both regimes hit the -100% floor, the comparison `mdd_fc > mdd_back` is meaningless** -- both differences resolve to 0. The gate criterion "max DD improved" is INCONCLUSIVE, not a clean FAIL.

### What this invalidates
- The Exp 4 gate logic "max DD improved: False" is technically correct but uninformative when both are at the floor.
- Exp 4 INCONCLUSIVE (not FAILED) on the max DD criterion.
- Gate result changes: Exp 4 FAILS (still) because Sharpe delta alone does not satisfy the gate; all three criteria must pass. But the stated reason changes from "DD not improved" to "DD gate INCONCLUSIVE (floor)".

### Fix applied
Add a floor detection: if both `mdd_fc` and `mdd_back` are within 1 percentage point of -100%, mark the max DD criterion as INCONCLUSIVE rather than False. Log this explicitly. The overall gate still FAILS because all three gate criteria (Sharpe delta, DD, sub-periods) must pass, and the DD criterion cannot be confirmed.

---

## Contradiction 3 -- Exp 1: cumulative pip edge × h vs realised P&L

### Claim
Exp 1 reports +4.70 pips at h=12 (used to declare PASS). Exp 2 shows fleet
net Sharpe +0.18 at 0.4-pip cost with h=12 min hold. These cannot both be true
if "4.70 pips" is a tradeable P&L.

### Intermediate values

```
EURUSD (h=12):
  Code reports (edge_pips × 12):        -0.017 pips   [REPORTED]
  Actual per-trade gross (edge_pips):    -0.001 pips
  Ratio: 12.0×

AUDCAD (h=12):
  Code reports (edge_pips × 12):       +13.094 pips   [REPORTED]
  Actual per-trade gross (edge_pips):    +1.091 pips
  Ratio: 12.0×

NZDCAD (h=12):
  Code reports (edge_pips × 12):        +6.610 pips   [REPORTED]
  Actual per-trade gross (edge_pips):    +0.551 pips
  Ratio: 12.0×
```

The code multiplies by h in: `pip_by_h[h].append(edge_pips * h)`

`edge_pips` is already the expected pip gain from ONE h-bar hold
(= mean(direction × lr_h) × avg_close / pip_size where lr_h is the h-bar
forward log-return). Multiplying by h again has no financial interpretation.

If the intent was "cumulative pip gain from h consecutive 1-bar trades," the
correct formula is: `edge_pips_1 × h` (using the 1-bar return, not the h-bar).
The code uses `edge_pips_h × h`, which conflates two different horizons and
produces an artificial h^1.5 growth factor.

### Pairs passing after correcting (removing × h):

```
Pair       Best h    edge_pips (pips/trade)   Passes >2.5?
AUDCAD     h=48      2.524                    YES (barely)
US500      h=4       12.957*                  YES (different pip scale)
All other pairs: best edge_pips < 2.5
```
(*US500 pip = $0.01 on ~$4000 index; 12.957 US500-pips = ~$0.13 per contract.
Not comparable to FX pips but gate does not exclude US500.)

**Pairs passing gate (>2.5 pips at h>=4): 2/15** (gate requires >=5). Exp 1 FAILS.

### What this invalidates
- Exp 1 gate result changes from PASS to FAIL.
- The FINDINGS.md row for Exp 1 must be corrected: "PASSES. 11/15 pairs pass" → "FAILS. Measurement error: code multiplied edge_pips by h twice."
- Exp 2's best_h=12 was derived from the inflated Exp 1 values. After fix, the best_h may change, affecting Exp 2's reported cost sweep. Exp 2 gate result (FAILS) is not expected to change since even at 0 cost there is minimal gross edge.
- Exp 3, 4, 5 use different signals and are not affected.

### Fix applied
Remove the `× h` multiplier in `pip_by_h[h].append(edge_pips)`.
Add comment explaining: edge_pips is the expected pip gain from one h-bar hold;
no further scaling. Rename the column from "pip med" to "edge pips/trade" to
clarify the unit.

---

## Contradiction 4 -- Cache key contamination

### Claim
NZDUSD cache was built with --fast (n_estimators=30) then used in the full run.
The cache key checks only n_estimators, not N_SEEDS, PURGE_BARS, FORWARD_BARS,
LONG_THR.

### Intermediate values (all caches loaded from disk)

```
Ticker     n_estimators   n_windows
AUDCAD     100            126
AUDNZD     100            126
AUDUSD     100            126
CADCHF     100            126
EURAUD     100            126
EURGBP     100            126
EURUSD     100            126
GBPUSD     100            126
NZDCAD     100            125
NZDUSD     100            126   <-- was 30 during smoke test, rebuilt to 100
USDCAD     100            126
USDCHF     100            126
USDJPY     100            126
US500      100            70
XAUUSD     100            119
```

All caches in place are confirmed at n_estimators=100. The NZDUSD cache was
rebuilt by one of the competing full runs before the final bms7gws5z run used it.
No contamination in the final results.

However, the cache key is still fragile. Changing N_SEEDS, PURGE_BARS,
FORWARD_BARS, or LONG_THR without --no_cache would silently reuse stale data.

### Fix applied
Add a config hash to the cache filename:
`oos_cache_{ticker}_{config_hash}.pkl` where config_hash is a short hex
digest of the tuple (n_estimators, N_SEEDS, PURGE_BARS, FORWARD_BARS,
LONG_THR, SHORT_THR). Delete all existing caches before re-run.

---

## Contradiction 5 -- Exp 5 alignment bug (lookahead assertion)

### Claim
The vol-forecast-to-H1-bar join in Exp 5 used
`valid_align = ~np.isnan(align.astype(float))`.
pd.Index.reindex returns int indexer with -1 for "not found".
-1 cast to float = -1.0 (not NaN), so `~np.isnan(-1.0) = True`.
Bars with NO vol forecast match are included as "valid" and get
`vf["vol_fc"][-1]` (the last vol forecast value, from the final OOS window).

### Intermediate values (per ticker)

```
Ticker     Total OOS   Spurious   Last vol_fc value  Last vol_fc timestamp
EURUSD     90,720      720        0.006454           2026-01-19 17:00
GBPUSD     90,720      720        0.007920           2026-01-19 13:00
AUDUSD     90,720      720        0.009212           2026-01-19 14:00
NZDUSD     90,720      720        0.010858           2026-01-19 22:00
USDCAD     90,720      540        0.005447           2026-03-02 12:00
USDJPY     90,720      540        0.010082           2026-03-02 11:00
XAUUSD     85,680      720        0.026395           2026-02-18 10:00
AUDCAD     90,720      540        0.007035           2026-02-23 14:00
AUDNZD     90,720      720        0.004221           2026-01-21 18:00
EURAUD     90,720      720        0.009589           2026-01-20 06:00
NZDCAD     90,000      720        0.004541           2026-02-03 01:00
EURGBP     90,720      720        0.004583           2026-01-20 09:00
CADCHF     90,720      720        0.005826           2026-01-20 08:00
USDCHF     90,720      720        0.007357           2026-01-20 05:00
US500      50,400      540        0.013339           2026-02-20 10:00
```

Spurious bars are 540-720 per ticker (0.6-0.8% of OOS). These are the
earliest OOS bars (before HAR monthly warmup completes). They incorrectly
receive the LAST vol forecast value (from the final OOS month, 2026).

Spurious inclusions are assigned to a tercile based on the wrong vol forecast.
The contaminated bars (0.6-0.8%) fall in the earliest OOS window (2011).
Their vol_fc[-1] is from 2026 — high post-COVID or high-2025 vol — which
may place them in the wrong tercile (likely T3 given recent high vol values).
Effect is small but present.

**Lookahead check for correctly-aligned bars**: Exact timestamp match confirmed.
The vol forecast at bar t uses only HAR features from bars < t (lags 1, 4, 12,
24, 168 bars back). The forecast target (RV12_fwd) is used only in training,
not in OOS. No lookahead for correctly-aligned bars.

**Exp 4 vs Exp 5**: Exp 4 already had the correct alignment (`_, align =
vf_idx.reindex(timestamps); valid_align = align != -1`). Exp 5 was missed.

### What this invalidates
- Exp 5 results are contaminated for 0.6-0.8% of OOS bars per ticker.
- Gate result (FAILS) is unlikely to change but must be confirmed with clean data.

### Fix applied
Change Exp 5 line: `valid_align = ~np.isnan(align.astype(float))` → `valid_align = align != -1`.
Add assertion: `assert (align[valid_align] >= 0).all()`.

---

## Summary: what changes and what the corrected gate results are expected to be

| Experiment | Published result | Expected corrected result | Changed? |
|---|---|---|---|
| Exp 1 | PASSES (11/15 pairs, code bug × h) | FAILS (2/15 pairs pass) | YES |
| Exp 2 | FAILS | FAILS (best_h changes but still fails) | NO |
| Exp 3 | FAILS | FAILS (decile table fixed, gate unchanged) | NO |
| Exp 4 | FAILS | FAILS (DD criterion INCONCLUSIVE, not False) | NO gate change |
| Exp 5 | FAILS | FAILS (0.6-0.8% contamination fix, confirming) | NO |

All 5 experiments are expected to FAIL after corrections. The only material
change is Exp 1: the published PASS was an arithmetic error, not an edge.
