# Study 21 runbook (tester not yet run)

The EA (`mql5/Study21_Candles.mq5`) compiles with 0 errors / 0 warnings. The tester run needs the MT5 terminal on the MetaQuotes-Demo server
(the Study 17 data server) with NO other instance using the same data folder.

1. Copy `Study21_Candles.mq5` into `<terminal data>\MQL5\Experts\` and compile it in MetaEditor (or `MetaEditor64.exe /compile:...`).
2. Run the two fixed configurations (Model=4 real ticks, ExecutionMode=0, H1, 2018.01.01 - 2026.12.16, 0.01 lot):
   `terminal64.exe /config:<repo>\results\study21\tester_EURUSD.ini` and the same for `tester_USDJPY.ini`
   (or the same settings by hand in the Strategy Tester window).
3. The EA writes `Study21_<SYMBOL>.csv` to `<terminal data>\..\Common\Files\`; copy both into `results/study21/`, and copy the two tester
   reports (HTML) and the tester journal for each run into `results/study21/`.
4. If the journal shows real ticks did NOT cover the whole window, apply the pre-committed rule: `--window_start <first date with real ticks for both symbols>`.
5. `python src/study21_engine_xcheck.py --report` writes `FINDINGS.md` and `results.json`; then `python src/readme_counts.py --write`.
