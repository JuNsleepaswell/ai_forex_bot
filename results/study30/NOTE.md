# Study 30 NOTE

**Question.** Does a long-or-flat trend filter (equal-weight ensemble of SMA 20/50/100 and TSMOM 20/50/100) on BTC and ETH spot beat buy-and-hold after the costs a Malaysian retail trader pays on an SC-licensed spot exchange, on data the rules never saw?

**Verdict (HOLDOUT, opened once):** BTCUSDT: KILLED; ETHUSDT: KILLED.

**Producing commit (code that generated the holdout output):** `e46980f9d4f6dd328b5327868088d3fe2c0cbad6`.  Gates and constants frozen in `5938191`; the holdout was run exactly once and not rerun.  Any bug found afterwards goes in the bug log and is reported, not silently re-run.

**Data.** Binance official public data, https://data.binance.vision spot daily klines (1d), BTCUSDT and ETHUSDT, monthly zips with sha256 `.CHECKSUM` verified, 2017-08-17 .. 2026-11-30.  Timestamps were normalised per file (milliseconds or microseconds; mixed units = hard fail).  No other site was used.  Raw files are git-ignored (`data/crypto/raw/`).  No missing days (see `data_summary.csv`).

**Limitations.**
- Prices are USDT.  Malaysian exchanges quote MYR.  Strategy and benchmark share the same currency, so the comparison is like for like, but the MYR/USD exposure is a stated, untested limitation.
- Costs are a single all-in per-side rate (BASE 0.50%, CHEAP 0.20%, STRESS 1.00%); no separate spread, slippage model, tax, or withdrawal fees.  Execution at the next open is assumed fillable at that price.
- Long-or-flat spot only; no shorting, leverage or perpetuals.  Cash earns 0%.
- Two assets, one holdout period (2022-2026); crypto-regime dependence cannot be excluded.  Power: the minimum detectable Sharpe difference at 80% power is reported per asset in FINDINGS.
- Six rules form one ensemble chosen before any result; the single-rule tables are descriptive, not a selection.

**2026-12-17 (post-holdout presentation fix only; no result changed).** The G1 rows in FINDINGS.md, holdout_gates.csv and the registry now state the Holm thresholds explicitly (BTCUSDT 0.05, ETHUSDT 0.025) instead of the words "Holm-adjusted threshold". No number, gate, verdict or code changed.
