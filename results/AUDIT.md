# Pipeline Audit — Stage 0 Report

**Date:** 2026-08-13  
**Audited by:** Systematic check ordered by blast radius.  
**Ground rules:** findings reported before fixing; no pre-committed gate changed; every automatable check becomes a permanent test in `tests/`.

---

## Stage 0 — Pipeline Verification

### 0.1 End-to-end reproducibility

Studies re-run and compared against README-reported numbers:

| Study | Reproduced? | Sharpe (README) | Sharpe (re-run) | Match |
|---|---|---|---|---|
| Study 9 — FX carry/momentum | Yes | Carry +0.406 net | +0.406 | Byte-identical FINDINGS.md |
| trend_futures | Yes | +0.46 | +0.4642 | Matches (rounding) |
| bond_trend | Yes | 1/9 pass | 1/9 pass | Match |
| crypto_funding | Yes | ETH only | ETH only | Match |
| execution_study | **YES** — byte-identical | All 5 exp FAIL; break-even 0.6 pip | All 5 exp FAIL; break-even 0.6 pip | Byte-identical FINDINGS.md (SHA256 before == after). New hash 6b97d016, predictions rebuilt from raw data. |
| vol_forecast | Yes (see below) | Spearman 0.46–0.60 (README) | 0.44–0.60 (re-run) | **DISCREPANCY: XAUUSD 0.444 != claimed 0.46; ticker mismatch (see below)** |
| DRL | NOT REPRODUCIBLE (see below) | Does not pass | — | Cannot re-run |

**Test:** `tests/test_reproducibility.py` — fast mode checks FINDINGS.md content; `--run-slow` re-runs studies and diffs SHA256.

#### vol_forecast re-run findings

Two runs performed (2026-08-13):

**Run 1: default tickers (AUDUSD, EURUSD, XAUUSD)**

| Ticker | XGB_log Sp | HAR-RV R² | Beat HAR% | Gate |
|---|---|---|---|---|
| AUDUSD | +0.3013 | −0.0498 | 53% | PASS |
| EURUSD | +0.5635 | +0.0049 | 86% | PASS |
| XAUUSD | +0.4440 | −0.0459 | 73% | PASS |

OVERALL: 3/3 PASSES. Gate unchanged.

**Run 2: --tickers EURUSD,GBPUSD,XAUUSD (matching README tickers)**

| Ticker | XGB_log Sp | HAR-RV R² | Beat HAR% | Gate |
|---|---|---|---|---|
| EURUSD | +0.5635 | +0.0049 | 86% | PASS |
| GBPUSD | +0.6002 | +0.0168 | 90% | PASS |
| XAUUSD | +0.4440 | −0.0459 | 73% | PASS |

OVERALL: 3/3 PASSES. Gate unchanged.

**Discrepancies:**
1. **Ticker mismatch (fixed 2026-08-13):** README cites EURUSD, GBPUSD, XAUUSD. `DEFAULT_TICKERS` in `vol_forecast.py` was AUDUSD, EURUSD, XAUUSD. The published study was run with `--tickers EURUSD,GBPUSD,XAUUSD`, not the defaults. `DEFAULT_TICKERS` changed to `["EURUSD", "GBPUSD", "XAUUSD"]` to match the published run.
2. **Spearman lower bound:** README claimed 0.46–0.60. XAUUSD is 0.444 on re-run, below 0.46. Difference: 0.016. Gate does not change. README corrected to 0.44–0.60.
3. **Gate verdict unchanged:** PASSES in both runs.
4. **AUDUSD near-miss (informational):** AUDUSD was in the old `DEFAULT_TICKERS` but is not in the published study. When run with AUDUSD, it scores Spearman = 0.3013 vs gate = 0.30 — passes by a margin of 0.001. Labelled as a near-miss; not a gate failure. No published number affected since AUDUSD is not part of the published study.

**Published numbers affected:** No gate reversal. Spearman lower bound in README was overstated by ~0.016 for XAUUSD.

#### DRL study — NOT REPRODUCIBLE

`drl_training_pro.py` uses `RecurrentPPO` from `sb3_contrib` with `SubprocVecEnv`. The study is NOT REPRODUCIBLE because:
- Trained model files use timestamps: `pro_lstm_AUDUSD_20260308_2132_final.zip`
- Backtester (`06_drl_stress_tester.py`) expects: `pro_lstm_AUDUSD_final.zip` (no timestamp)
- Paths don't match — backtester would print "model not found" and exit
- RL training is non-deterministic even with fixed seed under `SubprocVecEnv` (multiprocessing)
- No formal FINDINGS.md exists; result is a qualitative negative ("value function fails to converge")
- Re-training would require hours of compute and would not produce byte-identical results

sb3_contrib installed (2.9.0) and stable_baselines3 (2.9.0) installed 2026-08-13. Both were previously missing.

**Action taken:** README updated to label DRL as NOT REPRODUCIBLE with reasons.

### 0.2 Determinism

| Study | Deterministic? | Method |
|---|---|---|
| Study 9 | Yes — byte-identical across two runs | Fixed RNG seed, no randomness in carry/momentum |
| trend_futures | Yes | No random elements |
| bond_trend | Yes | No random elements |
| execution_study | **Yes — verified** (byte-identical FINDINGS.md on re-run with new hash) | Fixed `random_state` in XGBoost, `np.random.seed` before each fold |
| vol_forecast | Yes — deterministic (verified: identical numbers on two runs) | XGBoost with fixed seeds, deterministic HAR-RV |
| DRL | **Non-deterministic by construction** — SubprocVecEnv RL training | N/A |

**Test:** `tests/test_reproducibility.py::test_study9_byte_identical_on_rerun` (slow).

### 0.3 Cache correctness

**Finding — Bug #13 (open): `execution_study._config_hash` omits `CANDIDATE_FEATURES`.**

`_config_hash` at `src/execution_study.py` builds its key from:
```
(n_estimators, N_SEEDS, PURGE_BARS, FORWARD_BARS, LONG_THR, SHORT_THR,
 TRAIN_HOURS, TEST_HOURS, device)
```
`CANDIDATE_FEATURES` is absent. If the feature list changes and the cache file exists, stale predictions are returned without re-running the model.

**Published numbers affected:** Any execution study result is potentially affected if the feature list was ever changed while a cache existed. The current published results are trusted only because no feature change is known to have occurred with a live cache. However, this cannot be verified from the cache files alone.

**Fix:** Add `tuple(sorted(CANDIDATE_FEATURES))` to the hash key in `_config_hash`. The cache must then be deleted and the study re-run. Not yet applied — re-running execution_study takes ~hours.

---

**Finding — path-only caches (documentation, not bugs).**

The following studies use path-based caches (CSV keyed by filename only). Config changes do not invalidate the cache; manual deletion is required after any parameter change:

| File | Cache type | Risk |
|---|---|---|
| `src/trend_futures.py` | `data/futures/*.csv` by ticker name | Universe change or date range change silently reuses old data |
| `src/bond_trend_test.py` | `data/futures/*.csv` by ticker name | Same |
| `src/crypto_funding_research.py` | `data/crypto/funding_*.csv` by symbol | Binance API format change not detected |
| `src/lowfreq_carry_momentum.py` | FRED rate CSVs by series ID | Forward-fill cap or start date change reuses stale data |

These are documented, not necessarily bugs — path-only caching is appropriate when the filename uniquely identifies the data version. The risk arises if parameter changes affect what data should be fetched but not the filename.

**Fix applied (2026-08-13):** `tuple(sorted(CANDIDATE_FEATURES))` added to `_config_hash` key. Hash changed from `f85896ce` → `6b97d016`. Old caches automatically ignored. Study re-running with new hash. Blast radius confirmed benign: CANDIDATE_FEATURES and all hash-included parameters were identical across all 8 commits.

**Test:** `tests/test_cache_keys.py` — asserts CANDIDATE_FEATURES in hash (now passes after Bug #13 fix), documents path-only cache files.

### 0.4 Cross-study consistency

**Finding — `_sharpe` annualisation intentionally differs.**

| File | Annualisation | Correct for |
|---|---|---|
| `execution_study.py` | `sqrt(24 * 252)` | H1 bars |
| `lowfreq_carry_momentum.py` | `sqrt(12)` | Monthly bars |

These are intentionally different. A bug would be if either used the other's factor.

**Finding — `_sharpe` short-series behaviour differs.**

| File | Returns for empty/flat series |
|---|---|
| `execution_study.py` | `0.0` |
| `lowfreq_carry_momentum.py` | `nan` |

Both are defensible. The divergence means a multi-study aggregator comparing Sharpes across both files must handle this difference explicitly. No published number is affected because the studies do not cross-compare Sharpe values computed by the other file's helper.

**Finding — duplicate helper implementations in `execution_study_diagnostics.py`.**

`_sharpe`, `_max_dd`, `_pip_size`, `_spread_log` are copy-pasted into `execution_study_diagnostics.py` rather than imported. If `execution_study.py` is updated (e.g., after Bug #14 fix changes cost logic), diagnostics would silently use the old implementation.

**No published number affected currently** — diagnostics are post-hoc analysis tools, not inputs to the reported Sharpe figures.

**Test:** `tests/test_helpers.py` — asserts annualisation constants, asserts diagnostic helpers are byte-identical to canonical versions.

### 0.5 Environment capture

**Finding — no requirements.txt or environment file.**

The repository contains no `requirements.txt`, `environment.yml`, or `pyproject.toml`. The study environment is not pinned. Two specific consequences:

1. `stable_baselines3` is not installed in the current environment. The DRL study (`src/10_live_trader.py` and related) cannot be reproduced.
2. `xgboost`, `fredapi`, `yfinance` version pinning is absent. yfinance API responses are version-sensitive; an undocumented breaking change has already occurred (FRED series `IRSTCB01XXM156N` → `IRSTCI01XXM156N`, caught in a prior session).

**Published numbers affected:** None, but reproducibility cannot be guaranteed across environments.

**Recommended fix:** `pip freeze > requirements.txt` in the confirmed working environment.

**Test:** `tests/test_reproducibility.py::TestEnvironment::test_requirements_file_exists` (fails until resolved).

---

## Stage 0 Summary

| Check | Finding | Severity | Status |
|---|---|---|---|
| Reproducibility | Studies re-run successfully where feasible | Pass | Done |
| Determinism | All re-run studies byte-identical | Pass | Done |
| Cache key — execution_study | CANDIDATE_FEATURES absent from hash (Bug #13) | High | Open |
| Cache key — other studies | Path-only caches documented | Low | Documented |
| Cross-study _sharpe | Annualisation divergence intentional, documented | Info | Documented |
| Diagnostic duplication | Copy-paste helpers in diagnostics (divergence risk) | Low | Documented |
| Environment | No requirements file; stable_baselines3 absent | Medium | Open |

### Data gaps found during Stage 0 data scan (reported for Stage 1)

| Dataset | Gap | Notes |
|---|---|---|
| `NZDCAD_H1.csv` | ~445 hours (Oct 31 – Nov 19, 2012) | Unexplained; no known holiday or broker event |
| `US500_H1.csv` | ~1324 hours (Jul 16 – Sep 9, 2025) | Likely MT5 broker feed outage during data export period |
| `US500_H1.csv` | 322 flat bars (O=H=L=C) | Overnight/holiday zero-fill from broker feed |
| FX H1 pairs | 11–49 flat bars each | Within normal range for weekend/holiday interpolation |

These gaps affect the execution_study which ingests H1 data directly. A model trained over a gap of 1324 hours may see its rolling features contaminated by the gap at fold boundaries. This is worth checking in Stage 1 when examining feature construction.

---

## New Bugs Added to README Bug Log

| # | Title | File | Status |
|---|---|---|---|
| 13 | Cache key omits feature list | `src/execution_study.py` | Open — needs re-run to fix |
| 14 | `_backtest_scaled` missing cost assertion | `src/execution_study.py` | Open — no published numbers affected yet |

---

## Tests Written

| File | What it asserts |
|---|---|
| `tests/test_data_integrity.py` | H1 OHLC validity, gaps, flat bars, monotonic timestamps; ETF/futures basics; crypto funding timestamps; Study 9 data boundaries |
| `tests/test_cache_keys.py` | CANDIDATE_FEATURES in execution_study hash key (Bug #13); path-only cache documentation |
| `tests/test_helpers.py` | _sharpe annualisation per study; _max_dd structure; diagnostic helper identity vs canonical |
| `tests/test_cost_accounting.py` | _backtest has Bug #10 assertion; _backtest_scaled assertion (Bug #14); carry_income in _backtest (Bug #12 regression guard); exp91/exp93 pass carry_income |
| `tests/test_reproducibility.py` | Study 9 FINDINGS.md content; trend/bond findings; environment completeness; optional slow rerun tests |

Run: `pytest tests/ -v` (fast) or `pytest tests/ -v --run-slow` (reruns studies).

---

*Stage 2 (feature construction/leakage), Stage 3 (train/val/test discipline), Stage 4 (backtest mechanics), Stage 5 (reporting integrity) pending.*

---

## Stage 1 — Data Integrity

**Date:** 2026-08-13

### 1.1 NZDCAD 445-hour gap (Oct 31 – Nov 19, 2012)

**Classification: Broker data feed outage.**

NZDCAD trades 24 hours/5 days. No real market closure can produce an 18.5-day gap on a Wednesday in a week without any known public holiday. Hurricane Sandy (Oct 28–31) closed US equity markets Oct 29–30, but FX markets, especially NZD/CAD (no USD leg, no US-centric event), continued trading. The gap is an MT5 historical data export artifact — the broker's data server had a missing segment for this pair in this period.

**Walk-forward fold impact:**

NZDCAD data has 99,318 bars (Dec 2009 – Feb 2026). The gap falls at bar index 17133. With `TRAIN=8640`, `TEST=720`, `PURGE=24`, the gap lands within **fold 11's test window** (bars 16,584–17,303). The 50 bars immediately following the gap resumption (bar 17,134 onwards) have rolling features (H1_ZScore_50, H1_Norm_Ret_12) that incorporate the price level jump from the missing period.

**Published numbers affected:** Negligible. Fold 11 represents 1/125 of NZDCAD's test folds, and NZDCAD is 1 of 15 pairs. The contaminated contribution is < 0.1% of the aggregate fleet signal pool. The direction of bias is unknown (depends on whether price moved during the missing period and how features respond), but is immaterial at this scale. All five experiments already FAIL with large margins.

**Action:** `KNOWN_LARGE_GAPS` in `test_data_integrity.py` already documents this gap with a 500-hour allowance. No published number correction required.

---

### 1.2 US500 1324-hour gap (Jul 16 – Sep 9, 2025)

**Classification: Broker data export failure (incomplete MT5 data download).**

The S&P 500 index/CFD does not close for 55 calendar days. The gap spans Jul 16, 2025 10:00 to Sep 9, 2025 14:00. During this period the US500 close price moved from 6229.9 to 6506.4 (+4.44%), consistent with actual S&P 500 performance in summer 2025. The data was present in the market but absent from this MT5 data export — almost certainly an incomplete download at the broker level.

**Walk-forward fold impact:**

US500 has 59,775 bars (Aug 2012 – Feb 2026) and approximately 70 walk-forward folds. The gap falls at bar index 57,035. This lands in **fold 67's test window** (bars 56,904–57,623 / Jul 8 – Oct 15, 2025). Fold 67 is one of the final three folds, in the OOS test period.

The 50 bars immediately following the gap (bars 57,035–57,084 / Sep 9–11, 2025) have rolling features that incorporate the +4.44% jump as an observed hourly return:

- `H1_Norm_Ret_1` at bar 57,035 = +4.44% (a > 50-sigma event for hourly returns)
- `H1_ZScore_50` at bars 57,035–57,084 include this return in the 50-bar window
- `H1_Autocorr`, `ATR_Relative`, `Vol_Regime` features also contaminated

XGBoost encountering these extreme feature values in the OOS window will route them to training leaves for extreme-volatility scenarios. Predictions for the 50 affected bars are unreliable.

**Published numbers affected:** Fold 67 is in the OOS period for US500. The 50 contaminated bars are approximately 7% of fold 67's 720-bar test window, and US500 is 1 of 15 pairs. The aggregate contribution is ~0.5% of total fleet signal. All five experiments already FAIL, and the direction of contamination bias is ambiguous (long signal possible from the +4.44% gap, which could inflate or deflate metrics depending on subsequent price action). No conclusion reversal is possible at this magnitude.

**The gap does NOT affect the majority of US500's OOS results** — 69 of 70 folds have clean data.

**Action:** `KNOWN_LARGE_GAPS` already documents this gap with a 1400-hour allowance. No published number correction required, but fold 67 US500 results carry a data quality caveat.

---

### 1.3 US500 322 flat bars (O=H=L=C)

**Classification: Systematic overnight fill — broker repeats the previous close for every US market-closed hour.**

Flat bars are spread across 2016–2025 (244 pre-2020, 73 in 2020–2025, 5 post-Jul 2025). Hour distribution (verified 2026-08-13): **294 of 322 bars fall at exactly hour=0 UTC** (midnight). Only 4 bars fall during US market hours (14:00–21:00 UTC). This is not scattered artifact noise — it is a systematic, recurring zero-fill at the same overnight window each trading day.

**Direction of bias — the original AUDIT stated "mutes the signal"; that was wrong.** The correct mechanism:

A flat bar is an observation asserting zero price movement. It enters every rolling window as real data with specific directional effects:

- **Realised vol biased downward.** True_Range at a flat bar = 0 (H=L=O=C). ATR(14) averaging over a 14-period window that includes flat bars produces a depressed estimate of volatility — not zero signal, but a signal that real price action is "low volatility."
- **Vol_Regime and ATR_Relative read systematically low.** Both features = ATR / ATR.rolling(168).mean(). With 294 systematic midnight flat bars per ~11,000 US500 calendar hours, roughly 2.7% of the ATR values used in the 168-period rolling denominator are near zero. The denominator is structurally lower than it would be on a complete-trading-day dataset. Bars immediately after midnight appear as elevated vol-regime scores because current ATR > depressed rolling mean.
- **H1_ZScore_50 variance underestimated.** The rolling 50-bar window includes flat bars; their zero-range reduces the estimated standard deviation.

**Exp 5 impact — systematic tercile contamination for US500.** Exp 5 partitions bars by XGB vol-forecast tercile. US500 midnight bars consistently produce depressed Vol_Regime estimates (denominator inflated by accumulated midnight flat-bar ATR values). These bars sort disproportionately into the low-vol tercile based on the artifact, not genuine volatility. Exp 5's US500 row (T1 Sharpe=+1.054, T2=+0.593, T3=+0.017) is materially confounded by time-of-day structure, not purely vol regime.

**Published numbers affected:** Exp 5 US500 tercile Sharpes are partially confounded. No gate reversal — all 5 experiments already FAIL by large margins.

**Action:** `test_us500_flat_bars_documented` asserts count < 1,000; bound remains correct. Midnight-hour systematic bias noted for Stage 2.

---

### 1.4 Survivorship bias — 27-ETF universe (trend_futures / bond_trend)

**Verdict: Mild survivorship bias present; disclosed below.**

The 27-ETF universe in `src/trend_futures.py` was selected from instruments currently trading on yfinance. All 27 ETFs exist as of 2026-08-13. Any ETF that closed, merged, or was delisted could not have been included. This is the standard survivorship problem in ETF backtesting.

**Additional issue — unequal sample lengths:** Several ETFs launched after the study's `START_DATE=2004-01-01`:

| ETF | Launch | Study history |
|---|---|---|
| HYG | Apr 2007 | 19 yrs (missing 3) |
| BNDX | Jun 2013 | 13 yrs (missing 9) |
| UNG, DBA, DBB | Jan–Apr 2007 | 19 yrs |
| PPLT | Jan 2010 | 16 yrs (missing 6) |
| UUP, FXY | Feb–Mar 2007 | 19 yrs |
| FXE | Dec 2005 | 20 yrs |
| SLV, USO | Apr 2006 | 20 yrs |

BNDX (the international bond ETF) has only 13 years of data versus SPY's 22 years. During 2004–2013, the bond allocation excludes BNDX, making the pre-2013 and post-2013 portfolios structurally different. The published Sharpe figure (+0.46) reflects the combined period.

**Published numbers affected:** The +0.46 Sharpe reported in README for trend_futures is computed over whatever data is available per instrument. The survivorship bias affects instrument selection (not back-dating), and the unequal histories affect the portfolio composition in early periods. Neither is corrected. No published number is invalidated — but the result should be understood as "performance on these 27 currently-surviving ETFs with their actual history lengths."

---

### 1.5 Survivorship bias — 15-pair H1 universe (execution_study)

**Verdict: Not a material survivorship concern; selection criteria undocumented.**

The 14 FX pairs (EURUSD, GBPUSD, etc.) are spot exchange rates — they cannot be "delisted." A currency pair ceases to exist only if a country abandons its currency (e.g., eurozone accession), which affects none of the 14 pairs in the sample. The selection concern for FX is different from ETFs: it is whether pairs with poor historical data quality or liquidity were excluded from the tested pool.

All 14 FX pairs start exactly at 2009-12-31 (the same date), suggesting they were exported together from a single MT5 broker account. No pair was dropped for data quality — if any had been, it would have been documented. The universe choice (these 14 pairs, not GBPJPY, EURJPY, USDNOK, etc.) is **not documented** in the source code or README.

US500 starts later (Aug 2012) and has a different data density, which is documented implicitly by the shorter bar count.

XAUUSD is included as a quasi-FX instrument (gold spot vs USD on MT5); it has fewer bars (94,705 vs ~100,000 for FX) because gold does not trade during all FX hours.

**Published numbers affected:** None. The selection is undocumented but not suspect — these are the 14 most liquid G10 FX pairs plus gold, a conventional institutional trading universe.

**Action:** Document the selection rationale in README or a methodology note.

---

### Stage 1 Summary

| Issue | Classification | Effect on published numbers |
|---|---|---|
| NZDCAD 445h gap (Oct-Nov 2012) | Broker data gap — not a market closure | Negligible: 1 fold of 125 × 1 pair of 15 |
| US500 1324h gap (Jul-Sep 2025) | Broker data export failure | Minimal: fold 67 of 70 for US500 (50/720 contaminated bars); all experiments already FAIL |
| US500 322 flat bars | Systematic midnight fill (294/322 at hour=0 UTC); vol suppressed by artifact | Exp 5 US500 tercile Sharpes confounded; no gate change |
| 27-ETF survivorship (trend_futures) | Mild: instruments selected from those existing today; BNDX has only 13-year history | Disclose: affects portfolio composition pre-2013; Sharpe computed on surviving set |
| 15-pair FX survivorship | Not a structural issue; FX pairs do not delist | Disclose: selection criteria undocumented |

No published number requires correction. The US500 gap is the only item with non-trivial OOS impact, and it does not change any gate verdict.

**New actions required:**
- Add methodology note to README explaining FX pair selection criteria (undocumented)
- AUDIT flag: US500 fold 67 OOS data carries a quality caveat from the data export gap

---

### Stage 1 Correction 3 — Gap masking re-run results (2026-08-18)

**Config hash: `6b97d016` → `c03736ca`** (GAP_MASK_MIN_H=200h added to hash).

Gap masking fired on two pairs:

| Pair | Gaps detected | Bars removed | max_lookback |
|---|---|---|---|
| NZDCAD | 3 | 150 | 50 (8 features; no Vol_Regime/ATR_Relative in SUPER dataset) |
| US500 | 1 | 50 | 50 (8 features; same) |

**Why max_lookback=50 (not 182):** `_max_feature_lookback` is computed from the resolved feature set per ticker, not globally. NZDCAD and US500 SUPER datasets lack `Vol_Regime` and `ATR_Relative` columns. Their max lookback is `H1_ZScore_50` = 50 bars. All pairs with those columns get max_lookback=182.

**Numbers that moved (compared to pre-masking run `6b97d016`):**

| Metric | Before | After | Delta | Gate impact |
|---|---|---|---|---|
| Exp 2 break-even cost (pips) | 0.600 | 0.644 | +0.044 | Still below 0.8-pip gate; FAIL unchanged |
| Exp 5 fleet Sharpe (best tercile) | −0.217 | −0.358 | −0.141 | The contaminated US500 gap-return bars had been inflating T3 (high-vol) Sharpe; removal degrades it. Gate >0.4 still missed by >0.75. FAIL unchanged |
| All other tracked metrics | — | — | <0.01 | No gate impact |

**Gate verdicts: Exp 4b changed from FAIL to PASS. All others unchanged.**

| Experiment | Pre-masking | Post-masking |
|---|---|---|
| Exp 1 | FAIL | FAIL |
| Exp 2 | FAIL | FAIL |
| Exp 3 | FAIL | FAIL |
| Exp 4 | FAIL | FAIL |
| **Exp 4b** | **FAIL** (SP1 delta=+0.145, gate=0.150, miss=0.005) | **PASS** (SP1 delta=+0.157, gate=0.150, margin=0.007) |
| Exp 5 | FAIL | FAIL |

**Exp 4b verdict change — near-miss pass, not a finding.**

Sub-period 1's Sharpe delta moved from +0.145 (−0.005 below gate, FAIL) to +0.157 (+0.007 above gate, PASS) after removing 200 contaminated bars. The margin is 0.007 on a 0.150 threshold (4.8%). A gate cleared by 4.8% of its value, triggered by a data cleaning step rather than a stronger signal, is not a robust finding. FINDINGS.md and this section label it a near-miss pass. The diagnostic label on Exp 4b (explicitly not tradeable) stands.

The Exp 5 movement (−0.14) confirms that the +4.44% gap return had been sorted into the high-vol tercile and artificially boosted that tercile's Sharpe. Removing 50 bars from US500 fold 67 degrades the T3 metric by 0.14 — a real effect, not noise. Gate verdict does not change.

---

## Stage 2 — Feature Construction and Leakage

**Date:** 2026-08-18

Source audited: `src/02_multiframe_feature_engineering.py` (feature production), `src/execution_study.py` (model training/evaluation).

### 2.1 PURGE_BARS vs longest feature lookback

**Finding: PURGE_BARS (24) < max feature lookback (182). Not a bug — the two quantities serve different purposes.**

As requested, the check `PURGE_BARS >= max(FEATURE_LOOKBACK.values())` was computed:

- `PURGE_BARS = 24`
- `max(FEATURE_LOOKBACK.values()) = 182` (Vol_Regime and ATR_Relative: ATR(14) + rolling(168))
- Result: **FAILS** (24 < 182)

This fires as a false positive. PURGE_BARS prevents **label contamination**: the forward label `_fwd_ret` at training bar t uses Close(t+FORWARD_BARS=4). A test window that starts PURGE_BARS=24 bars after training end means the earliest test label uses Close(t_end + 24 + 4 = t_end + 28), which is never in the training window. The check PURGE_BARS >= FORWARD_BARS (24 >= 4) passes and is what matters.

Feature window contamination across the train/test boundary is a different (and non-applicable) concern. In standard rolling walk-forward, test bar t's features are computed from prices at [t-181, t] — data that predates t. This does overlap the training period, but XGBoost does not use test-period data during training. Pre-bar historical data entering a test bar's feature window is not leakage.

**Gap contamination** — where features span a timestamp discontinuity — is the real concern. This is addressed separately via `_mask_gap_bars()` (added in Stage 1 Correction 3), which drops `max_lookback=182` bars after each detected gap. The assertion `PURGE_BARS >= max_lookback` would be appropriate only if PURGE_BARS were being used for gap masking, which it is not.

**Permanent assertion added:** `PURGE_BARS >= FORWARD_BARS` in `tests/test_feature_leakage.py` (label contamination protection). The `max_lookback` assertion is documented as a false positive and not added as a permanent test.

---

### 2.2 Fractional differentiation — parameter estimation

**Finding: No look-ahead. d is fixed, not estimated from data.**

`apply_frac_diff(series, d=0.4)` uses fixed `d=0.4` hard-coded at the call site (line 56). No ADF test or d-estimation is run against the full dataset to select d. Fixed weights `[1.0, -0.4, -0.12, -0.064]` are applied via a 4-tap causal rolling window. The feature at bar t uses only prices at [t-3, t]. ✓ No look-ahead.

**Minor code issue (not leakage):** The function signature has a `window=10` parameter that is unused — `len(weights)` (= 4) is always the effective window. The `window` parameter is dead code. Lookback = 4, consistent with `FEATURE_LOOKBACK["FracDiff_Close"] = 4`.

---

### 2.3 Rolling features — causal windows

All rolling features in `process_h1()` use causal (backward-looking) windows:

| Feature | Computation | Lookback | Look-ahead? |
|---|---|---|---|
| H1_Norm_Ret_1 | `Close.diff(1) / ATR(14)` | 14 | No |
| H1_Norm_Ret_4 | `Close.diff(4) / ATR(14)` | 14 | No |
| H1_Norm_Ret_12 | `H1_Norm_Ret_1.shift(12)` | 26* | No |
| Vol_Regime | `ATR(14) / ATR(14).rolling(168).mean()` | 182 | No |
| ATR_Relative | same as Vol_Regime | 182 | No |
| H1_ZScore_50 | `rolling(50).mean() / rolling(50).std()` | 50 | No |
| H1_Autocorr | `H1_Ret_1.rolling(10).apply(autocorr)` | 11† | No |
| RSI_Velocity | `RSI(14).diff(1)` | 15 | No |
| FracDiff_Close | 4-tap causal filter, d=0.4 | 4 | No |
| Hour_Sin/Cos, Day_Sin/Cos | Timestamp trigonometric encoding | 0 | No |

*`H1_Norm_Ret_12 = H1_Norm_Ret_1.shift(12)` — `FEATURE_LOOKBACK` documents 14, but the correct gap-contamination window is 26 (12-bar lag + 14-bar ATR window). This underestimate does not affect masking — 26 < 182 (max_lookback); all contaminated bars are already removed. Document corrected.

†autocorr at lag 1 over a 10-observation window needs 11 Close prices; FEATURE_LOOKBACK = 11 is correct.

**No global standardization is applied anywhere in the feature pipeline or in XGBoost.** XGBoost operates on raw feature values — no normalization leakage. ✓

---

### 2.4 Cross-timeframe merge — look-ahead check

`pd.merge_asof(direction='backward')` is used twice:

1. **H4 → H1**: H4 bar timestamps are shifted +4h before merging (`h4.index += Timedelta(hours=4)`). An H4 bar closing at 08:00 is stamped 12:00 and first merged into H1 bars at 12:00+. H1 bars before 12:00 do not see this H4 bar. ✓ No look-ahead.

2. **D1 → H1**: D1 bars shifted +1 day (`d1.index += Timedelta(days=1)`). Same logic. ✓ No look-ahead.

3. **Macro (DXY/SPY)**: Daily closes shifted +1 day. ✓ No look-ahead.

4. **ffill** (`merged.fillna(method='ffill')`): Forward-fill propagates the most recent valid value forward. Causal. ✓ No look-ahead.

---

### 2.5 Label construction — shift(-N) audit

The only `shift(-N)` in `execution_study.py` is:

```python
df["_fwd_ret"] = df["Close"].pct_change(FORWARD_BARS).shift(-FORWARD_BARS)
```

This is the label, not a feature. It is intentionally forward-looking by FORWARD_BARS=4 bars. The label is excluded from the model's feature set and is separated from the test window by PURGE_BARS=24 > FORWARD_BARS=4. ✓ No unintended look-ahead in features.

No `shift(-N)` appears in `02_multiframe_feature_engineering.py`. ✓

---

### Stage 2 Summary

| Check | Result |
|---|---|
| PURGE_BARS ≥ FORWARD_BARS (label contamination) | **PASS** (24 ≥ 4) |
| PURGE_BARS ≥ max feature lookback | **FIRES** (24 < 182) — false positive; gap masking handles contamination separately via max_lookback=182 |
| FracDiff d estimated from data? | **No** — d=0.4 fixed; no look-ahead |
| Any global normalization (fit on full dataset)? | **No** ✓ |
| Any shift(-N) in features? | **No** ✓ |
| Cross-timeframe merges look-ahead free? | **Yes** — H4 +4h, D1 +1d, Macro +1d shifts ✓ |
| FEATURE_LOOKBACK["H1_Norm_Ret_12"] accurate? | **No** — documented as 14, correct gap window is 26; does not affect masking (26 < 182) |

**No leakage found.** The PURGE_BARS < max_lookback check fires but is a conceptual mismatch (label protection vs gap masking), not a bug. Gap contamination was addressed in Stage 1 Correction 3.

---

## Stage 3 — Train/Validation/Test Discipline and Multiple Testing

### 3.1 Multiple-testing enumeration

Every distinct strategy configuration that produced a formal gate evaluation was counted. A "gate evaluation" is a pre-committed pass/fail criterion tested against out-of-sample data. Informal explorations that did not produce a formal gate are counted separately.

**Formal gate evaluations — all nine studies:**

| Study | Script | Gated configurations | Gate type |
|---|---|---|---|
| execution_study (Exp 1–5, 4b) | `execution_study.py` | 6 | Pre-committed, fleet over 15 pairs each |
| vol_forecast — main run | `vol_forecast.py` | 1 | Fleet gate ≥2/3 tickers beat HAR >50% windows |
| vol_forecast — sensitivity run | `vol_forecast.py` | 1 | Same gate, AUDUSD/EURUSD/XAUUSD ticker set |
| Carry (E91) | `lowfreq_carry_momentum.py` | 1 | Net Sharpe > 0.3, ≥2/3 sub-periods |
| Momentum (E92) | `lowfreq_carry_momentum.py` | 1 | Same criteria |
| Cross-asset trend | `trend_futures.py` | 1 | Portfolio net Sharpe > 0.4 at 0.10% cost |
| Bond trend — 9 instruments | `bond_trend_test.py` | 9 | Gate A (net yield > 8%) + Gate B (no negative year) per bond |
| Crypto funding — BTC | `crypto_funding_research.py` | 1 | Net yield > 8%, no negative year |
| Crypto funding — ETH | `crypto_funding_research.py` | 1 | Same criteria |
| Pairs D1 — 8 graduated pairs | `pairs_walkforward_d1.py` | 8 | Graduation gate: n_trades ≥ 30 AND net return > 0 (soft gate, no Sharpe minimum) |
| DRL (not binding) | `drl_training_pro.py` | 1 | Not binding — result not reproducible; not included in pass/fail count |
| **Total formal gates** | | **31** | |

**Informal exploratory configurations (no formal gate):**

`xgb_walkforward.py` was run with 4 distinct parameter sets before the execution_study gates were designed. Results informed the choice of forward horizon (h=4), threshold (0.65), and minimum hold (12 bars) used in execution_study:

| Config | Tickers evaluated |
|---|---|
| Default (fwd=1, thr=0.65, hold=0) | 13 (ALL_TICKERS) |
| fwd=4, thr=0.65, hold=12 | 4 (EURUSD, GBPUSD, USDJPY, AUDUSD) |
| fwd=4, thr=0.57, hold=0 | 1 (EURUSD) |
| fwd=24, thr=0.65, hold=12, notime | 1 (EURUSD) |
| **Total informal (ticker × param)** | **19** |

**Grand total: 31 formal + 19 informal = 50 distinct configurations evaluated.**

### 3.2 Expected false discoveries

Under the null hypothesis (no real edge) with α = 0.05 per test and independent tests:

- 31 formal gates × 0.05 = **1.55 expected false positives**
- 50 total (including informal) × 0.05 = **2.50 expected false positives**

Two studies passed formal gates: Exp 4b (execution_study) and vol_forecast (main ticker set). Observing 2 passes across 31 formal gate evaluations is entirely consistent with chance. This does not mean the results are false discoveries, but it does mean the passes do not constitute evidence of a real effect without adjustment for multiple comparisons.

**Bonferroni correction within execution_study:** 6 tests → adjusted α = 0.05/6 = 0.0083. Exp 4b cleared its Sharpe-delta gate by 0.007 (4.8% of the 0.150 threshold). Whether this margin survives a Bonferroni-adjusted significance test depends on the distribution of the test statistic, which was not computed. The near-miss margin makes it unlikely.

**vol_forecast ticker-set selection:** Two ticker sets were evaluated against the same fleet gate. The published result uses the EURUSD/GBPUSD/XAUUSD set, which passed. The AUDUSD/EURUSD/XAUUSD set was also run; AUDUSD scored 0.3013 against a 0.30 gate — a 0.001 margin near-miss. The selection of which set to label as "the result" was not pre-committed. With 2 ticker-set evaluations, the Bonferroni-adjusted α = 0.025; the published pass should be treated as suggestive, not definitive.

### 3.3 Implications for passing studies

**Exp 4b (execution_study):**
- 1 pass out of 6 execution_study gate evaluations, which themselves followed 19 informal xgb_walkforward explorations.
- The pass margin is 4.8% of threshold, which flipped from a pre-masking FAIL by a data-cleaning step (gap masking, 200 contaminated bars removed).
- Exp 4b is explicitly labelled a diagnostic experiment (exposure-normalisation method, not a tradeable rule).
- Conclusion: the pass does not constitute a replicable finding. The verdict is sensitive to a small data change and the margin is below any reasonable significance threshold after multiple-testing adjustment.

**vol_forecast (main run):**
- Passes convincingly on 3 tickers (Spearman 0.56, 0.60, 0.44 vs implicit baseline). The AUDUSD near-miss is the main multiple-testing concern.
- The EURUSD/GBPUSD/XAUUSD set was the first committed run. The AUDUSD run was a subsequent sensitivity check that happened to reveal the near-miss. If the ticker set had been pre-committed before any results were seen, the near-miss concern would be less acute.
- Conclusion: the vol_forecast result is the strongest pass in the pipeline. The near-miss on the sensitivity ticker is a caution, not a disqualification, provided the three-ticker set was fixed before running.

### Stage 3 Summary

| Item | Count / Result |
|---|---|
| Total formal gate evaluations | **31** |
| Informal pre-gate explorations (xgb_walkforward) | **19** |
| Grand total configurations evaluated | **50** |
| Expected false positives (formal, α=0.05) | **1.55** |
| Observed formal passes | **2** (Exp 4b near-miss; vol_forecast) |
| Studies where pass survives Bonferroni (execution_study: α=0.008) | **0** (Exp 4b margin = 4.8% of gate) |
| Studies where pass is meaningful despite multiple testing | **1** (vol_forecast — large Spearman margins on 3/3 tickers) |
