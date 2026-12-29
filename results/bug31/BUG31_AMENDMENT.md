# Bug #31 amendment (dated 2026-12-29, written BEFORE any corrected-data result existed)

Nothing in this file changes a gate, a threshold or a closing rule. Published results are kept; corrected results are added next to them.

## What is corrected
Before 2014-11-24 the H1 and M15 bar labels of 13 FX pairs sit one hour earlier than the 2015+ convention (evidence: AUDIT.md Bug #31, tests/test_bug31_clock.py).
`src/bug31_clock.py: correct_clock` adds +1 hour to those labels, drops the Saturday stub bars that the shift exposes (near-zero volume),
leaves XAUUSD unchanged and excludes US500 before 2016-01-01 (unvalidated). H4 and D1 are rebuilt from the corrected H1 (the 2015+ files are
exactly that aggregation; test-verified) and the SUPER datasets are rebuilt with `02_multiframe_feature_engineering.py` unchanged. The rebuild pipeline
reproduces the existing SUPER files to 1e-9 on every column except `DXY_Ret` and `SPY_Ret` (re-downloaded from yfinance, differ by up to 0.03/0.19;
neither is used by any experiment). Original data/ files are never modified; the corrected tree is `data/bug31_corrected/` (not committed).

## Known, not fabricated
A pre-switch week opens at 01:00 (label) after correction: the thin Monday 00:00 bar of the 2015+ files is absent from the pre-switch files and is not
reconstructed. The first H4 bar of such a week has 3 H1 bars, the first D1 bar 23.

## Scope of the rerun (owner-approved 2026-12-29)
Rerun on corrected data: Exp 4b, Exp 2, Exp 2b of the execution study (models retrained on the corrected SUPER files, same seeds, same config),
and `vol_forecast.py` (same 14 tickers as the published run). Exp 1 is computed only because Exp 2 and Exp 2b take its best horizon as an input.
Exp 1, 3, 4, 5: NOT retrained for the record; verdict unchanged, bound shown in commit 1f91d5a (published / from-2015-12 / clean-from-2016-04).
DRL: stays NOT REPRODUCIBLE. The AUDUSD live model is retired (see live_audusd_xgb.py).

## Comparison rule (fixed now)
For each rerun gate: published value, corrected value, verdict change (PASS/FAIL flip). A flip or a change of a near-miss/marginal
annotation is reported in BEFORE_AFTER.md as it is, in either direction.
