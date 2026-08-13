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

*Stage 1 (data integrity), Stage 2 (feature construction/leakage), Stage 3 (train/val/test discipline), Stage 4 (backtest mechanics), Stage 5 (reporting integrity) pending.*
