# Pipeline Audit — Stage 0 Report

**Date:** 2026-08-13  
**Audited by:** Systematic check ordered by blast radius.  
**Ground rules:** findings reported before fixing; no pre-committed gate changed; every automatable check becomes a permanent test in `tests/`.

**Standing rule (added 2026-08-25):** Whenever two independent calculations of the same quantity exist, assert they agree — do not pick one silently. This has now caused four false-confidence failures in this project: circular chain-link validation (Study 12), uncredited margin injections (Study 12), sentinel-as-value break-even (Study 11), and broker offset inflation by machine local offset (Study 13a). The pattern is always the same: Method A is buggy, Method B would have caught it, but the code printed Method A without ever comparing. Required pattern: compute both, print both raw values, `assert abs(a - b) <= tolerance else raise`.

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
| Exp 5 fleet Sharpe (best tercile) | −0.217 | −0.220 | −0.003 | Negligible. US500 fold 67 contributes ~0.5% of fleet signal; the 50 removed bars leave no detectable trace at fleet level. FAIL unchanged |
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

The Exp 5 fleet T3 Sharpe moved from −0.217 to −0.220 (delta −0.003) — within rounding noise. The hypothesis that the +4.44% gap return was inflating T3 Sharpe is not confirmed by the data at fleet level: 50 bars from one pair's one fold represent too small a fraction of the aggregate signal pool to be measurable. Gate verdict does not change.

#### Threshold sensitivity: GAP_MASK_MIN_H at 150–1400h (2026-08-19)

`GAP_MASK_MIN_H = 200.0` is a free parameter chosen after inspecting NZDCAD and US500 gap sizes. To test whether the Exp 4b pass is an artifact of this specific threshold, the study was re-run at seven threshold values spanning 150h to 1400h. The 1400h value is the control — the US500 gap (1324h) falls below it so nothing is masked; the result should match the pre-masking baseline (+0.145).

**Gap inventory (NZDCAD and US500 only — no other ticker has a gap > 150h):**

| Ticker | Gap size | OOS position | Gap period | Sub-period |
|--------|----------|-------------|------------|------------|
| NZDCAD | 430h | ~3,190 into OOS | Jan 2012 | **SP1** |
| NZDCAD | 445h | ~8,109 into OOS | Nov 2012 | **SP1** |
| NZDCAD | 217h | ~34,735 into OOS | Mar 2017 | SP2 |
| US500  | 1324h | ~48,344 into OOS | Jul–Sep 2025 | SP3 |

Note: OOS starts ~8,640 bars into each ticker's dataset. SP1 covers the first ~30,000 OOS bars; SP2 the next ~30,000; SP3 the last ~30,000.

**Full threshold sweep — bars removed and SP1 gate result (7 thresholds, 4 distinct data scenarios):**

| Threshold | Scenario | NZDCAD removed | US500 removed | Total | SP1 delta | Gate (≥0.150) | Verdict |
|-----------|----------|---------------|---------------|-------|-----------|---------------|---------|
| 150h | A | 150 (3 gaps) | 50 (1 gap) | 200 | +0.1572 | PASS | **PASS** |
| 200h | A | 150 (3 gaps) | 50 (1 gap) | 200 | +0.1572 | PASS | **PASS** *(baseline)* |
| 250h | B | 100 (2 gaps; 217h excluded) | 50 (1 gap) | 150 | +0.1572 | PASS | **PASS** |
| 300h | B | 100 (2 gaps; 217h excluded) | 50 (1 gap) | 150 | +0.1572 | PASS | **PASS** |
| 500h | **C** | 0 (all NZDCAD gaps excluded) | 50 (1 gap) | 50 | **+0.1448** | FAIL | **FAIL** |
| 1000h | C | 0 (all NZDCAD gaps excluded) | 50 (1 gap) | 50 | +0.1448 | FAIL | **FAIL** |
| 1400h | **D** | 0 | 0 | 0 | +0.1448 | FAIL | **FAIL** *(control)* |

Scenarios A=B within each group (same gaps masked); A=B=150h–300h share the same NZDCAD masking. Scenarios C and D both confirm SP1 = +0.1448 — the control (D) matches the known pre-masking baseline ✓.

**Conclusion: the pass depends on masking two specific NZDCAD gaps.**

The Exp 4b pass holds only while the 430h (OOS pos ~3,190) and 445h (OOS pos ~8,109) NZDCAD gaps are masked. Both fall in sub-period 1. At threshold 500h+ those gaps are not masked (430h < 500h, 445h < 500h) and SP1 drops back to +0.1448, failing the gate. Unmasking only the 217h NZDCAD gap (threshold 250h–300h) has no effect because that gap falls in SP2, outside the SP1 evaluation window. The US500 masking does not affect SP1 (US500 gap at OOS pos ~48,344 is in SP3).

The initial 150–300h sweep was non-discriminating: the 430h and 445h gaps were masked at every threshold in that range, so SP1 was structurally incapable of changing. Reporting stability across 150–300h as robustness evidence was incorrect; those thresholds did not constitute an independent test.

**Fragility:** Removing 200 bars (150 from NZDCAD + 50 from US500) shifted SP1 by +0.0124 (8.3% of gate). The 100 bars from the two NZDCAD SP1-region gaps did the work; the 50 US500 bars contributed nothing to SP1. A sub-period Sharpe delta that moves 8.3% of gate on 100 bars from a single pair is unstable independent of whether the masking is methodologically justified.

**Updated framing for Exp 4b:** The pass is contingent on masking two specific NZDCAD gaps that fall in sub-period 1. The masking is methodologically correct (contaminated bars after a 430–445h data gap should not enter the evaluation). But the fact that removing exactly those bars moves a failing SP1 from +0.145 to +0.157 — and the threshold that caused that removal was chosen during the Stage 1 audit after the pre-masking result was known — makes the pass not credibly independent of the data cleaning choice.

**Script:** `scripts/exp4b_threshold_sensitivity.py` — reproduces all scenarios (A–D). Runtime: ~20 min for scenario B (NZDCAD re-fit at 250h); scenarios C and D load existing caches directly (seconds).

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

### 3.2 Multiple-testing context

The gates are threshold comparisons (Sharpe delta ≥ 0.15, beat-HAR in majority of windows, etc.), not t-tests with p-values. No formal null distributions were fitted, so the phrase "expected false positives" is a heuristic — not a computed statistical expectation. The 5% rule is a rough calibration device to communicate scale.

With that caveat: if 31 thresholds are independently applied to data with no real edge and each fires 5% of the time by chance, the corresponding heuristic count is about 1–2 incidental passes. Observing exactly 2 passes across 31 formal gate evaluations provides no evidence against the no-edge null. The count is the real finding; the multiplication is illustrative only.

**Within execution_study (6 tests):** with a Bonferroni-style adjustment the effective per-test threshold shrinks from 0.05 to roughly 0.008. Exp 4b cleared its Sharpe-delta gate by 0.007 — 4.8% of the threshold — after a data-cleaning step moved it across the line. A marginal pass on a diagnostic experiment does not survive any multiplicity adjustment.

**vol_forecast ticker-set selection:** The instrument set was not pre-committed. DEFAULT_TICKERS in the source is `["AUDUSD", "EURUSD", "XAUUSD"]`; the published run used `EURUSD,GBPUSD,XAUUSD` — a non-default set chosen after the default set (which contains AUDUSD at Spearman 0.3013 ≈ 0.30 gate) already existed. The favourable ticker set was chosen with some knowledge of per-ticker performance. Two ticker-set evaluations against the same gate makes the pass less informative than a single pre-committed evaluation would be.

### 3.3 Implications for passing studies

**Exp 4b (execution_study):**
- 1 pass out of 6 execution_study gate evaluations, which themselves followed 19 informal xgb_walkforward explorations.
- The pass margin is 4.8% of threshold, which flipped from a pre-masking FAIL by a data-cleaning step (gap masking, 200 contaminated bars removed).
- Exp 4b is explicitly labelled a diagnostic experiment (exposure-normalisation method, not a tradeable rule).
- Conclusion: the pass does not constitute a replicable finding. The verdict is sensitive to a small data change and the margin is below any reasonable significance threshold after multiple-testing adjustment.

**vol_forecast (main run):**
- Passes on 3 tickers (Spearman 0.56, 0.60, 0.44). The margins are large relative to the HAR baseline, which is a positive sign.
- The instrument set was not pre-committed. `DEFAULT_TICKERS = ["AUDUSD", "EURUSD", "XAUUSD"]` existed before the published run used a different set (`EURUSD,GBPUSD,XAUUSD`). The default set contains AUDUSD, which scores 0.3013 — a 0.001 margin from the 0.30 gate. The fact that the published set excludes the instrument that barely clears the gate is a selection signal.
- To resolve this empirically, vol_forecast was re-run on the full universe of 14 FX/metals SUPER tickers (all non-US500 SUPER datasets). The full Spearman distribution is in §3.4 below.
- Conclusion: the individual Spearman margins are large, but the ticker set was chosen with knowledge of per-ticker performance. The strength of the finding depends on the full-universe result.

### 3.4 vol_forecast — full-universe Spearman distribution

*Interpretation stated before running:* if most tickers clear 0.30 comfortably, the three-ticker selection did not drive the result and the finding strengthens. If only the published three do well, the result is a ticker-selection artifact and must be reported as such.

*Run command:* `python src/vol_forecast.py --tickers AUDCAD,AUDNZD,AUDUSD,CADCHF,EURAUD,EURGBP,EURUSD,GBPUSD,NZDCAD,NZDUSD,USDCAD,USDCHF,USDJPY,XAUUSD`

Full results. Gate criterion: XGB log-target beats HAR-RV R² in >50% of windows. Sorted by Spearman descending. The dashed line marks Spearman = 0.30 (informal reference; the formal gate is beat-HAR%).

| Ticker | XGB_log Spearman | Beat HAR% | Formal gate |
|---|---|---|---|
| EURGBP | +0.629 | 94% | PASS |
| GBPUSD | +0.600 | 90% | PASS |
| CADCHF | +0.589 | 93% | PASS |
| USDCAD | +0.566 | 89% | PASS |
| EURUSD | +0.564 | 86% | PASS |
| USDCHF | +0.563 | 89% | PASS |
| XAUUSD | +0.444 | 73% | PASS |
| USDJPY | +0.344 | 54% | PASS |
| EURAUD | +0.333 | 70% | PASS |
| AUDUSD | +0.301 | 53% | PASS *(Spearman +0.001 above 0.30)* |
| — — — Spearman 0.30 — — — | | | |
| AUDCAD | +0.281 | 53% | PASS |
| NZDCAD | +0.280 | 61% | PASS |
| NZDUSD | +0.259 | 48% | **FAIL** |
| AUDNZD | +0.183 | 37% | **FAIL** |
| **Fleet (12/14 pass)** | | | **OVERALL GATE: PASSES** |

**Interpretation.** 12 of 14 instruments independently pass the beat-HAR gate. Two fail: AUDNZD (37% of windows) and NZDUSD (48%). Both are NZD-cross pairs; the others — including all three published tickers — pass by comfortable margins. AUDCAD and NZDCAD fall below Spearman 0.30 but still pass the formal gate (their beat-HAR rates are 53% and 61%). AUDUSD (the instrument that prompted the ticker-selection concern, Spearman 0.3013) passes the gate with 53% beat rate. The published three-ticker set (EURUSD, GBPUSD, XAUUSD) sits in the upper portion of the Spearman distribution but is not cherry-picked from a failing universe.

**Conclusion.** The full-universe result strengthens the vol_forecast finding. The result is not a three-ticker artifact. The two failures (AUDNZD, NZDUSD) are concentrated in NZD crosses, which are correlated and structurally harder to predict from the common feature set. The fleet gate passes on 12/14 instruments. The ticker-selection concern in §3.3 is resolved empirically: the published set did not depend on selecting only the passing instruments from a larger universe that mostly failed.

### Stage 3 Summary

| Item | Count / Result |
|---|---|
| Total formal gate evaluations | **31** |
| Informal pre-gate explorations (xgb_walkforward) | **19** |
| Grand total configurations evaluated | **50** |
| Heuristic false-positive count (1 in 20 per test × 31) | **~1–2** (not a p-value; illustrative only) |
| Observed formal passes | **2** (Exp 4b near-miss; vol_forecast) |
| Exp 4b survives multiplicity adjustment | **No** — 4.8% margin on a diagnostic experiment |
| vol_forecast finding strength | **ROBUST** — 12/14 tickers pass; finding not driven by ticker selection (§3.4) |

---

## Stage 4 — Backtest Mechanics

**Date:** 2026-08-18

### 4.1 P&L function enumeration — every function computing returns across all nine studies

For each study: fill timing, cost structure, cost assertion status, and whether the cost label matches the effective cost.

---

#### Study 1 — execution_study (`src/execution_study.py`)

**`_backtest(closes, sigs, spread_log)`** — primary function for Exp 1, 2, 3.

- Fill timing: H1 same-bar close. Signal derived at close[t]; position enters at close[t]; P&L realised from close[t] to close[t+1]. This is "next-bar return" for the position (not price impact on entry bar), but the entry price is the signal-bar close. Standard for H1 research backtests where the intent is to measure one-bar-forward return from the signal timestamp.
- Cost: `spread_log = PIPS_PER_SIDE × pip_size / avg_close`, charged per unit position change. `PIPS_PER_SIDE = BASELINE_PIPS_RT / 2 = 0.9 pips`. Round trip (0→1→0): `2 × PIPS_PER_SIDE = 1.8 pips`. ✓ Matches label.
- Assertion: Bug #10 assertion present — `abs(implied_pips_side - PIPS_PER_SIDE) / PIPS_PER_SIDE < 0.05`. ✓

**`_backtest_scaled(closes, sigs, scale, spread_log, avg_close=None)`** — vol-scaled variant.

- Status: **Dead code**. No experiment calls this function. Exp 4, 4b, and 5 all contain inline P&L loops duplicating the logic of `_backtest`. `_backtest_scaled` is defined but never invoked.
- Bug #14 (fixed 2026-08-18): The function previously had no cost assertion. A caller using `spread_log = BASELINE_PIPS_RT × pip_size / avg_close` (double cost) would be silently wrong. Fix: optional `avg_close` parameter added; when passed, asserts `implied_pips_side ≈ PIPS_PER_SIDE` (within 5%). The assertion fires only if `avg_close` is provided — the function still accepts calls without it. Since the function is dead code, the assertion is a forward guard against future misuse rather than a fix to any published number.
- **Published numbers affected:** None — the function was never called.

**Exp 4 / 4b / 5 inline P&L** — three separate loops, each containing the same fill + cost structure as `_backtest` but written inline. No shared cost assertion. If any of these loops drifts from the correct cost formula, no test catches it. This is a latent duplication risk (documented in Stage 0.4); not corrected here.

**Test coverage:** `tests/test_cost_accounting.py::TestExecutionStudyCostAssertions` — 9 tests, all pass after Bug #14 fix.

---

#### Study 2 — vol_forecast (`src/vol_forecast.py`)

- Phase 1: forecasting accuracy only. No position or P&L computed. No fill timing or cost applicable.
- Phase 2: diagnostic sizing. Annualised Sharpe is computed from demeaned log returns scaled by vol forecast. No cost charged (Phase 2 is diagnostic; no formal gate). No cost assertion.
- **No cost accounting issue.**

---

#### Study 3 — xgb_walkforward (`src/xgb_walkforward.py`)

**`_backtest_window(closes, sigs, spread_cost=SPREAD_COST)`**

- Fill timing: same-bar H1 close. Documented in docstring: "sigs[i] = position during [close[i], close[i+1]]." ✓ Same convention as execution_study.
- Cost: `SPREAD_COST = 0.00018`, labeled "1.8 pips baseline." Charged per flip: `net[i] -= spread_cost × |s - prev|`. Round trip (0→1→0): `0.00018 × 1 + 0.00018 × 1 = 0.00036`. At a representative EURUSD avg_close ≈ 1.10, pip_size = 0.0001: `0.00036 / 0.0001 × 1.10 ≈ 3.96 pips` — approximately **3.6 pips effective RT** vs 1.8 pip stated. Same Bug #10 pattern.
- **No formal gate.** xgb_walkforward is exploratory and informed the execution_study parameter choices (documented in Stage 3.1). The cost overcharge makes results appear **worse than they are** — a conservative error that does not inflate conclusions.
- **No fix applied.** The cost label "1.8 pips baseline" is misleading; effective RT is ~3.6 pips. This is noted for completeness; the study has no published gate to retract.
- **No cost assertion present.**

---

#### Study 4 — trend_futures (`src/trend_futures.py`)

**`backtest_one(log_r, signal, cost_rt)`**

- Fill timing: **next-bar**. `active_sig = signal.shift(1)`. Signal at close[t]; position entered at close[t+1]. ✓ No look-ahead.
- Cost: `COST_LOW = 0.0010`, labeled "0.10% round-trip." Charged per flip: `cost_vec = flip.astype(float) × cost_rt × sz_act`. A complete entry then exit (0→1→0) fires two flips: total cost `2 × 0.10% = 0.20%` effective RT.
- **Label ambiguity, conservative direction.** The gate (portfolio net Sharpe > 0.4 at 0.10% labeled cost, which is 0.20% actual RT) is met at a **more stringent** effective cost than the label implies. The published pass remains valid — it passes at a higher cost than stated.
- **No cost assertion present.**

---

#### Study 5 — bond_trend (`src/bond_trend_test.py`)

Uses the same `backtest_one` function as trend_futures (imported or duplicated). `COST_RT = 0.0010`.

- Fill timing: **next-bar** via `signal.shift(1)`. ✓
- Cost: identical label ambiguity — 0.20% effective RT vs 0.10% label. Conservative.
- **No cost assertion present.**

---

#### Study 6 — crypto_funding (`src/crypto_funding_research.py`)

No active trading. Buy-and-hold carry extraction.

- Fill timing: initial position entered at study start (one entry, no exits). Fill timing is not material to the P&L calculation.
- Cost: `RT_COST = 0.44%` charged as an annual flow drag: `rt_annual = RT_COST / HOLD_YEARS`. Applied as: `net_yield = gross_yield - rt_annual`.
- **Stock vs flow treatment: correct.** Entry cost is a one-time stock; amortised as annual flow drag over the holding period is the appropriate treatment for a buy-and-hold strategy. Funding payments are received as a flow (8-hourly settlement on Binance), accumulated into `gross_yield`. The asymmetry is intentional and correct.
- **No cost assertion present** (no per-bar position changes; assertion structure is not applicable).

---

#### Study 7 — lowfreq_carry_momentum (`src/lowfreq_carry_momentum.py`)

**`_backtest(weights, returns, carry_income, cost_per_side)`**

- Fill timing: **monthly**. Weights rebalanced once per month at month-end close. Next-period returns are applied at the subsequent month-end. ✓ No look-ahead.
- Cost (trading): `flip_cost × cost_per_side` charged as a stock on each rebalancing event. Correct treatment — cost is incurred at the point of position change.
- Carry income: `gross_rets += carry_income`. Monthly rate differential multiplied by position weight, added as a flow to each period's return. ✓ Carry is a flow, cost is a stock — correctly separated.
- **Bug #10 assertion present.** The carry-income pass-through and cost structure have explicit tests in `tests/test_cost_accounting.py`.

---

#### Study 8 — pairs_walkforward_d1 (`src/pairs_walkforward_d1.py`)

**`simulate_window(feats, pip_a, pip_b)`**

- Fill timing: **D1 same-bar close**, with next-bar P&L. Signal at z[i] (close of bar i); entry at close[i]; P&L realised from spread[i+1]−spread[i]. Effectively next-bar return from entry bar. Same convention as execution_study but at D1 frequency.
- Cost: spread in pips per leg per side, charged at entry and exit. Correct treatment for a mean-reversion strategy with discrete entry/exit events.
- **No cost assertion present.** The cost is charged per trade (stock), not per unit position change — the assertion structure from `_backtest` is not directly applicable.

---

#### Study 9 — DRL (`src/drl_training_pro.py`)

Not reproducible (documented Stage 0.1). No P&L function auditable; excluded from cost accounting.

---

### 4.2 Bug #14 — `_backtest_scaled` missing cost assertion

**Reported:** Stage 0 (as intentional failing test in `tests/test_cost_accounting.py`).

**Root cause:** `_backtest_scaled` lacked any assertion that `spread_log` was built from `PIPS_PER_SIDE` (half the round-trip pip cost) rather than from `BASELINE_PIPS_RT` (the full round-trip). A caller using the full RT value would silently charge double cost.

**Fix applied (2026-08-18):** Optional `avg_close: float | None = None` parameter added. When provided, the function asserts `implied_pips_side ≈ PIPS_PER_SIDE` within 5%:

```python
if avg_close is not None:
    pip_sz = _pip_size(avg_close)
    implied_pips_side = spread_log * avg_close / pip_sz
    assert abs(implied_pips_side - PIPS_PER_SIDE) / PIPS_PER_SIDE < 0.05, ...
```

**Dead code note:** `_backtest_scaled` is defined but not called by any experiment. Exp 4, 4b, and 5 each contain an inline P&L loop. The assertion is a forward guard, not a correction to any published result.

**Published numbers affected:** None.

**Test:** `tests/test_cost_accounting.py::TestExecutionStudyCostAssertions::test_backtest_scaled_has_cost_assertion` — now passes.

---

### 4.3 xgb_walkforward cost overcharge

**Finding:** `SPREAD_COST = 0.00018` is charged per position change (per flip). A round trip costs `2 × 0.00018 = 0.00036`. At EURUSD ≈ 1.10, that is approximately **3.6 pips effective RT** vs the stated "1.8 pips baseline."

**Direction:** Conservative. Results appear worse at 3.6 pips than they would at 1.8 pips. The exploratory study informs parameter selection; it has no formal gate. No conclusion is overstated.

**Fix:** Not applied. xgb_walkforward is an exploratory script with no published gate. The label should be corrected to "~3.6 pips effective RT" or the cost logic should be changed to match the label — but this is a documentation fix, not a research fix.

---

### 4.4 trend_futures and bond_trend cost label ambiguity

**Finding:** `cost_rt = 0.0010` is labeled "0.10% round-trip" but is charged per flip. A complete entry+exit charges `2 × 0.10% = 0.20%` effective RT.

**Direction:** Conservative. Both studies pass their gates at the higher effective cost. The published Sharpe figures are computed at the more stringent cost, not the labeled cost.

**Fix:** Not applied to code. The ambiguity is in the label, not the logic. A label correction ("0.10% per side, 0.20% RT") would be more accurate; the gate conclusion is unchanged.

---

### 4.5 Fill timing — summary by study

| Study | Fill timing | Look-ahead risk |
|---|---|---|
| execution_study | H1 same-bar close (signal and entry both at close[t]; P&L = close[t+1]−close[t]) | None — P&L is next-bar return from entry price |
| xgb_walkforward | H1 same-bar close (identical convention) | None |
| trend_futures | **Next-bar** (signal.shift(1); position enters at close[t+1]) | None ✓ |
| bond_trend | **Next-bar** (signal.shift(1)) | None ✓ |
| crypto_funding | Buy-and-hold; single entry at study start | None |
| lowfreq_carry_momentum | Monthly close; next period returns | None ✓ |
| pairs_walkforward_d1 | D1 same-bar close (signal at z[i]; P&L = spread[i+1]−spread[i]) | None — P&L is next-bar return |
| DRL | Not reproducible | N/A |

**Note on same-bar close fill (execution_study, xgb_walkforward, pairs_walkforward_d1):** The signal is derived at close[t] and the position is entered at close[t]. The P&L is the return from close[t] to close[t+1]. This is not look-ahead — the model cannot predict close[t] using close[t] since close[t] is the input feature, not a future price. However, in a live implementation, the signal fires at bar close and the fill would realistically occur at close+epsilon or at the next tradable price. This is a standard research-vs-live convention gap, not a data leakage issue.

---

### 4.6 Stock vs flow — carry income and crypto funding

**Study 7 — lowfreq_carry_momentum:**
- Carry income = monthly rate differential × position weight. This is a **flow**: accrues continuously while the position is held, correctly added to each period's gross return.
- Trading cost = `flip_cost × cost_per_side` applied at rebalancing events. This is a **stock**: incurred at the point of position change, correctly charged per event.
- The two are combined correctly: `net_ret = (gross_ret + carry_income) - trading_cost`. ✓

**Study 6 — crypto_funding_research:**
- Funding payments (8-hourly settlement) = **flow**: received as a periodic yield, accumulated into annualised gross_yield.
- RT cost `RT_COST = 0.44%` amortised to `rt_annual = RT_COST / HOLD_YEARS` = **flow drag**: appropriate for a buy-and-hold strategy where the entry cost is a one-time stock but the comparison metric is annual yield. Treating a one-time stock as an annual flow drag understates the cost in the early years and overstates it in later years relative to exact present-value accounting — but for a hold-to-maturity carry study, the amortised treatment is the standard convention and does not materially affect the conclusion. ✓

---

### Stage 4 Summary

| Study | P&L function | Fill timing | Effective RT cost | Label matches? | Cost assertion |
|---|---|---|---|---|---|
| execution_study | `_backtest` | H1 same-bar close | 1.8 pips | ✓ | Bug #10 assertion ✓ |
| execution_study | `_backtest_scaled` | H1 same-bar close | 1.8 pips | ✓ | Bug #14 fixed ✓ (dead code) |
| vol_forecast | None (Phase 1/2 diagnostic) | N/A | N/A | N/A | N/A |
| xgb_walkforward | `_backtest_window` | H1 same-bar close | ~3.6 pips (double label) | ✗ conservative | None |
| trend_futures | `backtest_one` | Next-bar | 0.20% RT (double label) | ✗ conservative (see Phase 2) | None |
| bond_trend | `backtest_one` | Next-bar | 0.20% RT (double label) | ✗ conservative (see Phase 2) | None |
| crypto_funding | Buy-and-hold flow | Single entry | 0.44% amortised | ✓ | None (N/A) |
| lowfreq_carry | `_backtest` | Monthly close | Per-event stock | ✓ | Bug #10 assertion ✓ |
| pairs_walkforward_d1 | `simulate_window` | D1 same-bar close | Pips per leg | ✓ | None |
| DRL | Not reproducible | N/A | N/A | N/A | N/A |

**All cost errors are conservative** (effective RT exceeds the stated cost). No study overstates its net performance. Gate verdicts for trend_futures and bond_trend were achieved at a higher effective cost than their labels imply — both remain valid.

**Bug #14 fixed.** Dead-code function `_backtest_scaled` now has a cost assertion guarding against future misuse. No published number affected.

---

### Stage 4 Phase 2 — Inline P&L loop assertions and cost label corrections (2026-08-18)

**Inline loop cost assertions (commit 4920921):**

Exps 4, 4b, and 5 each contain an inline P&L loop that was unguarded — the same Bug #10 shape as `_backtest_scaled` before Bug #14. Substituting `_backtest_scaled` was unsafe (loops pre-compute log returns from aligned bar pairs; `_backtest_scaled` re-derives them from consecutive closes). Instead, the identical cost assertion was added to each function:

```python
_pip_sz  = _pip_size(ood["avg_close"])
_implied = ood["spread_log"] * ood["avg_close"] / _pip_sz
assert abs(_implied - PIPS_PER_SIDE) / PIPS_PER_SIDE < 0.05, ...
```

Re-run confirmed: no numbers moved. Exp 4b SP1 delta = +0.157 (unchanged). Test: `tests/test_cost_accounting.py::TestInlineLoopCostAssertions` (3 tests, 12 total — all pass).

**Cost label corrections (commit 4920921):**

Labels corrected without changing logic (all errors were conservative):

| Study | Comment/label before | Comment/label after |
|---|---|---|
| trend_futures `COST_LOW` | "0.10% round-trip" | "0.10% per flip = 0.20% effective RT" |
| trend_futures `COST_HIGH` | "0.20% round-trip" | "0.20% per flip = 0.40% effective RT" |
| bond_trend `COST_RT` | "0.10% round-trip" | "0.10% per flip = 0.20% effective RT" |
| xgb_walkforward `SPREAD_COST` | "1.8 pips baseline" | "~3.6 pip effective RT (charged per flip)" |
| README trend_futures gate | "0.10% cost" | "0.10%/flip (0.20% effective RT)" |

No gate conclusion changed.

---

## Stage 5 — Reporting Integrity

**Date:** 2026-08-18

**Scope:** Assert no number in any FINDINGS.md is hand-written; every figure must trace to the results dict. Cross-check README against every FINDINGS.md — any number appearing in both must match.

### 5.1 FINDINGS.md auto-generation status

Two FINDINGS.md files exist in the repo:

| File | Generator | Auto-generation status |
|---|---|---|
| `FINDINGS.md` (root) | `src/execution_study.py` (FINDINGS.md writer, line ~1728) | Auto-generated. All key metrics (Sharpe deltas, DD gaps, sub-period win counts) produced via f-strings from the `results` dict. |
| `results/lowfreq/FINDINGS.md` | `src/lowfreq_carry_momentum.py::_write_findings` | Auto-generated. Function docstring states "all numbers from results dict -- no hand-written numeric claims." |

No other FINDINGS.md files exist. trend_futures, bond_trend, xgb_walkforward, crypto_funding, pairs_walkforward_d1, and DRL do not produce a FINDINGS.md — README is the primary published record for those studies.

### 5.2 Findings

**S5-1 — Exp 4b near-miss caveats were hand-written in FINDINGS.md (CRITICAL)**

The committed FINDINGS.md (before Phase 2 re-run) contained this text:

> `**PASSES (near-miss)**. Sharpe delta = +0.298; DD gap (fc-back) = +1.70 pp; sub-period wins 2/3. Sub-period 1 delta = +0.157, clearing the 0.150 gate by 0.007 (4.8% of threshold). Verdict is sensitive to small data changes: pre-gap-masking SP1 delta was +0.145...`

The execution_study.py FINDINGS.md writer at the time only generated:

> `**PASSES**. Sharpe delta = +0.298; DD gap (fc-back) = +1.70 pp; sub-period wins 2/3.`

The near-miss detail was hand-written directly into FINDINGS.md and not present in the generating code. The Phase 2 re-run silently erased it.

**Fix:** Added `sp_winning_deltas` (list of Sharpe deltas for passing sub-periods) to the `exp4b_exposure_matched` return dict. The FINDINGS.md writer now computes the minimum winning delta, determines whether it is within 10% of the gate (near-miss threshold), and auto-generates the near-miss margin text including the historical pre-gap-masking context (which is a fixed research note, not a current computation). Near-miss text now appears in both the summary table row and the rule-out bullet if `_e4b_near_miss` is True. No gate verdict changed.

**Published numbers affected:** None. The SP1 delta = +0.157 and margin 4.8% are now auto-generated from the results dict.

---

**S5-2 — Exp 4b README verdict was stale (CRITICAL)**

README line 217 stated:

> `Exp 4b: exposure-matched sizing fails sub-period gate (1/3 periods)`

FINDINGS.md (auto-generated) stated:

> `**PASSES** (near-miss). ... sub-period wins 2/3.`

The README contained the pre-gap-masking result. The Stage 1 data cleaning (removing 200 contaminated bars from NZDCAD + US500) shifted SP1 delta from +0.145 to +0.157, flipping the verdict from FAIL to PASS. The README was never updated.

**Fix:** Updated README line 217 to match the current FINDINGS.md verdict:

> `Exp 4b: exposure-matched sizing PASSES (near-miss) — Sharpe delta +0.298, sub-period wins 2/3; SP1 delta +0.157 clears gate 0.150 by 0.007 (4.8% margin; treat with caution).`

**Published numbers affected:** The gate verdict in the public-facing summary table was wrong (FAIL → PASS). This is the strongest finding of Stage 5 — a verdict flip that survived from before the Stage 1 data cleaning.

---

### 5.3 Cross-check: README vs FINDINGS.md

All numbers that appear in both README and a FINDINGS.md:

| Number | README | FINDINGS.md | Match |
|---|---|---|---|
| Exec study break-even | 0.6 pip | 0.6 pips | ✓ |
| Exec study Exp 1 pairs | 2/15 | 2/15 | ✓ |
| Exp 4b Sharpe delta | +0.298 | +0.298 | ✓ |
| Exp 4b SP1 delta | +0.157 | +0.157 | ✓ (after fix) |
| Carry gross Sharpe | +0.415 | +0.415 | ✓ |
| Carry net Sharpe | +0.406 | +0.406 | ✓ |
| Carry break-even | 25.0 bps/leg | 25.0 bps | ✓ |
| Carry skew | −1.08 | −1.077 | ✓ (2 dp rounding) |
| Carry worst month | −17.4% | −17.4% | ✓ |
| Momentum gross Sharpe | −0.111 | −0.111 | ✓ |
| Momentum net Sharpe | −0.143 | −0.143 | ✓ |
| Exp 4b verdict (before fix) | FAILS | PASSES | **✗ FIXED (S5-2)** |

One mismatch found and corrected (S5-2). All other numbers consistent.

### 5.4 Permanent tests

`tests/test_reporting_integrity.py` (9 tests, all pass):

- `TestWriterUsesResultsDict` (3 tests): assert execution_study FINDINGS.md writer references `e4b_delta_s`, `sp_winning_deltas` variables; assert lowfreq `_write_findings` documents all-from-results-dict.
- `TestReadmeFindingsConsistency` (4 tests): parse and compare carry gross/net Sharpe, carry break-even, and exec break-even between README and FINDINGS.md — fails loudly if they diverge.
- `TestVerdictConsistency` (2 tests): assert README Exp 4b verdict matches FINDINGS.md verdict; assert near-miss margin text is present when FINDINGS.md reports a near-miss pass.

### Stage 5 Summary

| Item | Finding | Fixed |
|---|---|---|
| FINDINGS.md auto-generation | Both files auto-generated by code — no hand-written metrics at time of audit | ✓ |
| Near-miss caveats in FINDINGS.md | Were hand-written; erased by re-run | ✓ — now auto-generated from `sp_winning_deltas` |
| README Exp 4b verdict | Stale FAIL from pre-gap-masking era | ✓ — updated to PASSES (near-miss) |
| All other README/FINDINGS cross-checks | No mismatches | — |

---

## Study 13a — MT5 Broker Cost Audit: Implementation Bugs

**Date:** 2026-08-26

### Bug #22 — MT5 range queries interpret bounds as server pseudo-UTC, not UTC

**File:** `src/broker_cost_audit.py` — every `copy_ticks_range` and `copy_rates_range` call site.

**Severity: HIGH — silently truncates the query window on every symbol.**

**Discovered:** 2026-08-26, via `--check-freshness` canary run.

**Symptom:** `_check_archive_freshness` reported EURUSD, XAUUSD, and GER40 all showing
identical tick/M1/H1 ages of exactly 3.00 h, where 3 = `offset_hours` (UTC+3 broker).
Three unrelated symbols reporting the same age equal to a known system constant is not a
data pattern — it is an artifact of the measurement instrument.

Confirmed by same-run comparison: `copy_rates_from_pos` (no datetime bounds) returned
EURUSD M1 bar aged 54 seconds; `copy_rates_range` with UTC bounds returned the same
symbol aged 3.02 h. Same bar, same age conversion, different query method. The only
variable was the bounds.

**Root cause:** MT5 `copy_ticks_range` and `copy_rates_range` interpret their `from` / `to`
arguments in SERVER local time, not UTC. Passing raw UTC bounds `[now-24h, now]` actually
requests `[server_now - 27h, server_now - 3h]`, so the newest returnable record is always
exactly `offset_hours` old, on every symbol, regardless of actual archive freshness.

**Audit impact:** Every call site in the pipeline was affected:
- `_fetch_ticks` — the main audit tick source for spread statistics. As written, every
  symbol's session medians silently omitted the most recent 3 hours of ticks, including
  the run-up to rollover (the exact window where spreads widen most).
- `_load_atr_history` — H1 ATR history also truncated by 3 hours.
- `_warm_symbol_history` — coverage checks under-counted ticks for every symbol.
- `_detect_broker_offset` — the M1 refresh trigger used wrong bounds.
- `_check_archive_freshness` — the canary itself was reporting a lie.

**Fix:** Added `_to_server_bounds(from_utc, to_utc, offset_hours) -> tuple` helper that
shifts both bounds by `+offset_hours` before any range query.  Applied at all affected
call sites — `copy_ticks_range`, `copy_rates_range`, and `history_deals_get`:

- `_fetch_ticks` — main tick source
- `_load_atr_history` — H1 ATR bars
- `_warm_symbol_history` — coverage check
- `_detect_broker_offset` — M1 refresh trigger
- `_check_archive_freshness` — freshness canary (tick, M1, H1)
- `_survey_commission_model` — 365-day deal history (hidden by wide window; last 3 h excluded)
- `_probe_commission_trade` — 5-minute deal readback (critical: deals stamped in server
  pseudo-UTC; UTC query window landed 3 h in the past and found nothing)

The incomplete first fix was discovered when probe trades on XAUUSD and NDX100 both
returned retcode 10009 (filled and closed cleanly) but deal readback returned empty —
exactly the same offset pattern as the earlier freshness canary.

Tests: `TestServerBoundsConversion` (3 tests):
- `test_fetch_ticks_passes_server_bounds` — copy_ticks_range gets shifted bounds
- `test_probe_history_deals_passes_server_bounds` — history_deals_get gets shifted bounds
- `test_probe_retries_once_on_price_off` — 10021 retry logic

**Published numbers affected:** None — Study 13a has not yet produced final published
numbers. The bug would have caused the main audit's spread statistics and ATR to silently
exclude the last 3 hours of each day.

---

**Standing rule added (2026-08-26):** When independent subjects (different symbols)
produce identical measurements that equal a known constant in the system, suspect the
instrument before the subjects. Three symbols reporting "3.00 h stale" where 3 is the
broker UTC offset is not a coincidence — it is the query bounds being wrong. This pattern
(numerical artifact disguised as a measurement) has now appeared multiple times in this
project. The tell: independent things should not produce exactly the same number.

---

### Finding — Commission per-side vs per-round-trip (2026-08-26)

**Confirmed:** Commission is charged **once per round trip**, on the DEAL_ENTRY_IN leg only.

**Evidence (raw deal dump, `--dump-deals`, 2026-08-26):**

| Position | Symbol | Leg | Ticket | Entry | Commission |
|---|---|---|---|---|---|
| 69694529 | XAUUSD | IN  | 77573133 | DEAL_ENTRY_IN  | -0.0500 (0.01 lot = $5.00/lot) |
| 69694529 | XAUUSD | OUT | 77573145 | DEAL_ENTRY_OUT | 0.0000 |
| 69694552 | NDX100 | IN  | 77573161 | DEAL_ENTRY_IN  | 0.0000 |
| 69694552 | NDX100 | OUT | 77573177 | DEAL_ENTRY_OUT | 0.0000 |
| 69700649 | GER40  | IN  | 77579816 | DEAL_ENTRY_IN  | 0.0000 |
| 69700649 | GER40  | OUT | 77579834 | DEAL_ENTRY_OUT | 0.0000 |

XAUUSD: IN leg bears the full $5/lot; OUT leg is zero. GER40 and NDX100: both legs zero (spread-only).

**Prior formula error:** The cost model used `rt_pts = spread_pts + 2 * comm_pts`, assuming commission
was charged on both legs. This doubled the commission and produced a false EURUSD all-in cost of 1.1 pip
(0.1 pip spread + 1.0 pip commission). The README stated "83% above the 0.6 pip break-even."

**Correct formula:** `rt_pts = spread_pts + comm_pts`. Commission is already per-RT; no factor of 2.

**Corrected EURUSD all-in cost:**
- Spread: ~0.1 pip (floating; measured on a prop-firm evaluation account's server, likely simulated execution -- correction 2026-12-16)
- Commission: $5/lot per RT = 5 points = 0.5 pip (tick_val=$1/pt, tick_sz=pt=0.00001)
- All-in: **0.6 pip** — exactly at the 0.6 pip break-even, not 83% above it.

**Implication:** The directional edge is still not reachable on a live account (demo spreads are
narrower than live; 0.6 pip is a lower bound). But the margin is at break-even, not 83% above it.
The previously published figure was wrong and has been corrected in the README.

**Fix applied:** `_survey_commission_model` now groups deals by `position_id` and sums commission
across all legs per position. The old `d.commission != 0.0` filter silently dropped zero-commission
legs and made a per-RT charge look like a per-side charge. The new logic is correct regardless of
which leg the broker charges. `_probe_commission_trade` uses the same per-position grouping.

Tests: `TestCommissionPerRoundTrip` (3 tests):
- `test_per_rt_broker_sums_both_legs` — pins the per-RT semantics with a known IN/OUT pair
- `test_zero_commission_instrument_excluded_from_sym_commission` — zero RT sum excluded from survey
- `test_mixed_positions_each_rt_summed_independently` — two positions with commission on different legs

---

## Bug #30 -- Study 13a XAUUSD round-trip cost (519.28 points) contained a 500-point commission term; Studies 27 and 33 also counted the FX commission twice (found 2026-12-18; corrected by recompute 2026-12-18)

**Root cause.**  Study 13a converted the $5/lot round-trip commission to points with the tick value the (prop-firm evaluation) server reported: `comm_pts = commission * tick_size / (tick_value * point)`.  For FX that is right.  For gold the server reports tick_value 0.01 where a 100-oz lot with a 0.01 tick is worth $1 per tick (XAUUSDmicro, a 10-oz lot, reports the same 0.01; silver 5000 oz reports 0.5 where $5 is expected), so the gold commission came out as 500 points instead of 5 and the round trip as 19.28 + 500 = 519.28 instead of 24.28.  The XAUUSD median SPREAD (19.28 points, $0.19, from hundreds of thousands of ticks) was never wrong.  The raw deal dump shows the commission is $0.05 on a 0.01-lot deal ($5/lot).  A consistency check over the 42 symbols in the 13a inventory (`tick_value == contract size x tick size x profit-currency rate`) flags exactly three: XAUUSD (100x), XAUUSDmicro (10x), XAGUSD (10x); 22 FX symbols pass, 2 crypto pass, 9 zero-commission symbols are unaffected, 6 CHF-profit symbols could not be checked (no CHF D1 file).

**Second error (FX double count).**  The 13a FX round-trip figures already contain the $5/lot commission (EURUSD 6.00 = 1.00 spread + 5.00 commission).  Studies 27 and 33 described them as "median round-trip spread" and added their own $4/lot commission, counting the commission twice (about +0.4 pip per trade).  Studies 17 and 18, which use the 13a figure as a round-trip cost, were correct for FX.

**Not verifiable from files:** raw ticks, contract size and the probe position's profit were not saved and the account has expired; the conclusion rests on the arithmetic, the 13a symbol descriptions and the deal dump.  No live terminal query was made.

**Fix (owner-approved 2026-12-18).**  `src/bug30_cost_fix.py` separates spread from commission in the 13a table and converts commission by contract size (`results/bug30/cost_table_corrected.csv`).  Frozen study files are NOT edited (their constants blocks and freeze tests stand); `src/bug30_recompute.py` runs the unchanged study code twice, with the published constants and with corrected cost inputs, and `src/bug30_report.py` writes `results/bug30/BEFORE_AFTER.md`.  The `original` runs reproduce every saved result exactly.  Dated amendments are appended to the affected studies' FINDINGS/NOTE; the hurdle table (descriptive, gold rows only) is regenerated.

**Affected and recomputed:** Study 13a (gold, gold micro, silver rows and cost/ATR labels), Study 17, Study 18, Study 27 (gold and the FX double count), Study 29 (R1), Study 33 (FX double count; gold report-only), the hurdle table, and the gold rows of the Study 34 selective-prediction check.  Study 34's own gates (GBPUSD) are unaffected.

**Gate and verdict consequences.**  No verdict flips.  One gate changes: Study 27 Test A G5 PASS -> FAIL (the old pass compared a net Sharpe of -6.1 with a null whose 95th percentile was -6.4, both inflated by the same oversized costs); Test A is KILLED before and after.  Study 17 S2 -6.515 -> -2.634 and Study 18 S2 -2.629 -> -0.874 (CNN) / -6.237 -> -1.611 (XGBoost) still FAIL; Study 18 S1 stays 0/7 and S4 is cost-free; Study 29 R1 stays 0/7 in all windows; Study 33's five FX candidates fail all gates before and after, verdicts unchanged.  Study 33 gold: the 5% budget no longer rejects gold, report-only and unchanged in status.  Descriptive changes: Study 13a gold cost/ATR 0.458 -> 0.021 (unviable -> viable@median); hurdle-table gold H4 break-even 0.851 -> 0.518.

**Resolution (owner-approved 2026-12-18): published results overwritten with the corrected runs.**  Regenerated from corrected cost inputs: Study 17, Study 18 (from the regenerated predictions, which reproduced the published gates exactly), Study 27, the hurdle table, and the Study 13a Cost-to-ATR table and p99 ranking (arithmetically; the account has expired).  Study 29 R1 (the cost-dependent gate) was recomputed from its saved per-instrument gross edges; its fleet net-Sharpe row still reflects the original costs because recomputing it needs the retrained window models (not on disk) -- it is report-only and is marked in `results/study29/FINDINGS.md`.  README auto-lines for these studies carry the marker "(Bug #30 corrected; originals in results/bug30/BEFORE_AFTER.md)".  The gate registry row for Study 27 records Test A G5 PASS -> FAIL; the gate count is unchanged.  `results/bug30/BEFORE_AFTER.md` and the dated `BUG30_AMENDMENT.md` files keep the originals.

**Open items (not resolved by Bug #30):**
1. CHF-profit symbols (USDCHF, EURCHF, GBPCHF, AUDCHF, CADCHF, NZDCHF) are UNVERIFIED: the tick-value consistency check needs a CHF rate and there is no CHF D1 data on disk; their commission-in-points figures are left as published.
2. Oil (USOIL, UKOIL): contract size is UNKNOWN (no description or spec on disk).  Both are zero-commission (spread-only), so the commission bug does not apply, but the contract size behind their reported tick value (0.001) is unverified.
3. Study 29's fleet net-Sharpe row is not recomputed (see above).
4. Study 13a's gold swap-in-percent conversion (swap_mode 1, 'assumes par-price': -34,008% / +7,915% a year) is not meaningful for a $/oz instrument; it is not used by any study (gold carry is 0 in Studies 17, 18, 27 and 33).

---

## Bug #31 (CONFIRMED 2026-12-29) -- pre-2014-11-24 H1 and M15 timestamps are one hour earlier than the 2015+ convention

**Status: CONFIRMED on all 13 FX pairs (H1 and M15; ECB 14:15 Berlin check, switch week 2014-11-24); corrected and re-run with owner approval; no verdict changes.** See `results/bug31/BUG31_AMENDMENT.md`, `results/bug31/BEFORE_AFTER.md`, `src/bug31_clock.py`, `tests/test_bug31_clock.py`. Cheap bound: commit 1f91d5a. Retired: `src/live_audusd_xgb.py` model (trained on mixed-clock data). The evidence below is the original suspicion record; the corrections inside it stand.

**What:** `data/*_H1.csv` (and `*_M15.csv`; `*_H4.csv` and `*_D1.csv` carry the same labelling, see correction below) for 2010-01 to about 2014-11 look one hour out relative to 2015-01 onward. Detected while reviewing weekly open and close hours after the history rewrite.

**Evidence (read-only; `data/EURUSD_H1.csv`):**
1. ECB EUR/USD reference rate (14:15 Berlin; `eurofxref-hist.csv` from the ECB, same check as `validate_clock` in `src/study27_asian_sweep.py`, high-low range, EU-DST server rule): the H1 bar that contains the rate is found at **shift -1 hour** in every year 2010-2014 (hit rate 1.000, 0.973, 0.992, 0.996, 0.969) and at **shift 0** from 2015 on (1.000, 1.000, 0.992, ... 1.000). At shift 0 in 2010-2014 the hit rate is only 0.53-0.57. Month by month the switch is 2014-11: the last days that need -1 are 2014-11-26 and the first that need 0 are 2014-11-27 (both hit on most days around it). The always-US-DST rule gives the same -1 shift (second best).
2. Friday last-bar hour: 2010-2014 22:00 in 14-38 of 52 weeks a year, depending on the year; from 2015 on 23:00 except about three DST-mismatch weeks a year (last off-pattern ordinary week 2014-11-21).
3. First-Friday (NFP) hour of maximum mean |return|: mostly 14 in 2010-2014 and 15 from 2015 (noisy: about 12 events a year).
4. The weekly open hour is 00:00 in every year, so the pattern is NOT a simple constant relabelling of the whole week; the mechanism is unresolved. CORRECTED 2026-12-29: the H4 and D1 files are NOT inconsistent with H1; they reproduce H1 exactly at the same labels before and after the switch (EURUSD, GBPUSD, USDJPY, XAUUSD: open/close/high/low match 1.00 at label shift 0 and 0.0-0.6 at shifts of +-1 hour), so the pre-switch H1, M15, H4 and D1 files all share the one-hour label offset and there is no H1-versus-H4/D1 look-ahead or lag in the merges.

**Not yet established:** the cause; whether other pairs behave identically (the Friday-close pattern appears in all 15 FX H1 files, the ECB check was run on EURUSD only); the exact switch date; whether H1/H4/D1 merges in `SUPER_dataset` are affected.

**Possibly affected (not re-run, not quantified):**
- Studies built on `*_SUPER_dataset.csv`, which is built from H1, H4 and D1 files by `src/02_multiframe_feature_engineering.py` and contains the hour-of-day features `Hour_Sin`, `Hour_Cos` and the H4-to-H1 and D1-to-H1 merges: the execution study (Exp 1-5; `Hour_Sin`/`Hour_Cos` are in `CANDIDATE_FEATURES`; walk-forward windows from about 2011), Study 13b (`study13b_data.py`), the DRL and multi-timeframe scripts (`04`, `05`, `09`), and the deployed live models trained on those features.
- `pairs_walkforward.py` reads H1 files but has no hour-of-day or session logic; both legs share the same offset.
- NOT affected: Studies 17, 18, 21, 22, 23, 27, 29, 37 and the hurdle table (they use `data/study17_demo`, 2018 onward, validated by Study 27), Study 13b (2019 onward), the ETF trend and carry studies. CORRECTION 2026-12-29: `vol_forecast.py` IS exposed (it reads `data/{ticker}_SUPER_dataset.csv` from 2010, with the hour features); the first version of this entry said it was not.

**Proposed next steps (awaiting approval):** run the ECB check on all pairs and on M15; locate the switch date; compare the H1 and H4/D1 alignment before and after the switch; then decide between a documented offset correction and a start-date restriction (2015-01 onward) for hour-dependent studies.

**Class:** A clock or label convention that changes inside one data file; same family as Bug #22 and Bug #29.
