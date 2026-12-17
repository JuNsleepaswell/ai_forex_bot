# Study 26 -- top-of-book imbalance on CME 6E / M6E futures: NOT RUN

**Status (2026-12-17): closed as NOT RUN, by the owner's decision. No gate was evaluated; no verdict exists.**

- The study was first specified on Dukascopy FX ticks. Dukascopy's Terms of Use bar scraper / robot / bot access to its site data without prior express written consent and do not expressly allow bulk tick download, so nothing was downloaded. A permission request may be sent later.
- It was then re-specified on licensed CME data from Databento (GLBX.MDP3, mbp-1). That data was not purchased. No cost estimate was requested and nothing was downloaded.
- The 24 gates (O1-O4 x 2 instruments x 3 horizons) were registered before any data and are now **N/A** in `results/gate_registry.csv`: never evaluated, neither pass nor fail, not counted in the gate total.
- **Kept:** the frozen constants block and its freeze test, the spending guard and estimate stage (`src/study26_futures_imbalance.py`, `tests/test_study26_futures_imbalance.py`). **Never written:** the analysis engine, so there is no result to report.
- If the study is reopened (permission granted or data purchased), the constants block is still the pre-registration; the cost estimate must be reported before any download.
