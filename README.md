# Quantitative Research Pipeline

## Three Findings

Before any methodology, here is what the research found.

---

### H1 FX directional signal — real edge, unreachable execution

> **Status: CLOSED on all instruments.** <!--gen:h1-->Exp 2b (Sharpe-0.4 break-even vs Study 13a measured cost): EURUSD: break-even 0.291 vs measured 0.6 pips RT; USDJPY: break-even 0.318 vs measured 0.929 pips RT; NDX100: break-even 48.5 vs measured 160 pips RT; DJI30: break-even 134 vs measured 100 pips RT. Does not clear: EURUSD, USDJPY, NDX100; clears: DJI30 (post-hoc). The clearing ticker was then put through the post-hoc DJI30 robustness study, which FAILS (G4: Sharpe 0.297 after financing vs 0.4 gate) -- the H1 directional path is CLOSED on all instruments.<!--/gen--> The verdict was first reached against a stale cost assumption (retail ECN at 0.8–0.9 pip) and was re-examined after the Bug #23 cost correction (Exp 2b in `src/execution_study.py`; post-hoc robustness study `src/dji30_robustness.py`); it stands. **Study 13c (live execution, `src/execution_live_study.py`): built, not run -- closed by the DJI30 robustness study.** The code is kept. No published number below has been changed. (Labelled 13c because "Study 13b" below is the lower-cost-instrument backtest.)

> **Study 14 (combined trend + carry portfolio, post-DJI30):** <!--gen:study14-->Study 14 (combined vol-forecast-sized trend + carry portfolio, `results/study14/FINDINGS.md`): Sharpe (net) -0.599, passive benchmark -0.092, deflated Sharpe 0.000; G1 FAIL, G2 FAIL, G3 FAIL, G4 FAIL, G5 FAIL, G6 FAIL, G7 FAIL, G8 FAIL, G9 FAIL -- path CLOSED (G1: Sharpe (net) -0.599 vs > 0.5; G5: most recent sub-period Sharpe -0.445 vs > 0.0; G8: Sharpe -0.599 vs passive benchmark -0.092; G9: deflated Sharpe 0.000 vs > 0.95)<!--/gen-->
>
> **Study 15 (COT small-trader contrarian, one-day screen):** <!--gen:study15-->Study 15 (retail-positioning contrarian one-day screen, `results/study15/FINDINGS.md`): gross Sharpe -0.131, net -0.419; S1 FAIL, S2 FAIL, S3 FAIL, S4 FAIL -- idea KILLED<!--/gen-->
> **Study 17 (candlestick patterns + D1 trend filter, one-day screen):** <!--gen:study17-->Study 17 (candlestick patterns + D1 trend filter, one-day screen, `results/study17/FINDINGS.md`): gross Sharpe -0.566, net -2.634; S1 FAIL, S2 FAIL, S3 FAIL, S4 FAIL -- idea KILLED (Bug #30 corrected; originals in results/bug30/BEFORE_AFTER.md)<!--/gen-->
> **Study 18 (raw-price 1D CNN, one-screen test):** <!--gen:study18-->Study 18 (raw-price 1D CNN one-screen test, `results/study18/FINDINGS.md`): median-seed gross Sharpe +0.297, net -0.874; S1 FAIL, S2 FAIL, S3 FAIL, S4 FAIL -- idea KILLED (Bug #30 corrected; originals in results/bug30/BEFORE_AFTER.md)<!--/gen-->

> **Hurdle table (descriptive only; no gates, nothing registered):** <!--gen:hurdle-->Hurdle table (descriptive only, `results/hurdle_table/FINDINGS.md`): H4 break-even accuracy 0.518-0.539 across the seven instruments; 7 of 21 instrument-horizon cells have enough non-overlapping trades to detect their own break-even accuracy (80% power, 5%); 0 are unreachable (Bug #30 corrected; originals in results/bug30/BEFORE_AFTER.md)<!--/gen-->

> **Study 19 (LLM reading of central-bank text, Step 0 feasibility; no gates, not registered):** <!--gen:study19-->Study 19 (`results/study19/NOTE.md`): NOT TESTABLE as a trading study -- at most 289 clean (post-cutoff) central-bank release events across all eight banks vs 15166-34101 needed (pooled, 1h/4h/24h); 0 of 60 cells testable<!--/gen-->

> **Study 20 (execution audit on a demo account; NOT RUNNABLE, G1 N/A):** <!--gen:study20-->Study 20 (execution audit on demo, `results/study20/FINDINGS.md`): NOT RUNNABLE (2026-12-16) -- the Study 13a account was a prop-firm evaluation account that has expired; G1 never evaluated (N/A in the registry, not counted); code kept, guard placeholder kept<!--/gen-->

> **Study 21 (independent engine cross-check of Study 17: MQL5 EA in the MT5 Strategy Tester vs the Python backtest; verification, gates X1-X3):** <!--gen:study21-->Study 21 (independent engine cross-check, `results/study21/FINDINGS.md`): **AGREE** -- EURUSD: py 9182 / EA 9188 trades, 100.0% matched, median pips diff 0.000, USDJPY: py 9469 / EA 9477 trades, 100.0% matched, median pips diff 0.000<!--/gen-->

> **Study 22 (intraday momentum in US index CFDs, one screen; gates S1-S5):** <!--gen:study22-->Study 22 (intraday momentum in US index CFDs, one screen, `results/study22/FINDINGS.md`): gross Sharpe -0.265, net -0.780; S1 FAIL, S2 FAIL, S3 FAIL, S4 FAIL, S5 FAIL -- idea KILLED<!--/gen-->

> **Study 23 (retail broker cost re-check, Fusion Markets demo; gate C1):** <!--gen:study23-->Study 23 (retail broker cost re-check, `results/study23/FINDINGS.md`): C1 INCOMPLETE (USDJPY commission 0.65 >= edge 0.53 pips)<!--/gen-->
> **Study 24 (turn-of-the-month effect in US500; gates T1-T5):** <!--gen:study24-->Study 24 (turn-of-the-month effect in US500, one screen, `results/study24/FINDINGS.md`): ToM window +26.8 bp vs baseline +6.4 bp (t +1.84), net Sharpe +0.225; T1 FAIL, T2 FAIL, T3 PASS, T4 PASS, T5 FAIL -- idea KILLED<!--/gen-->
> **Study 25 (shifted turn-of-the-month window on DAX, FTSE 100, Nikkei 225; gates T1-T5 per index):** <!--gen:study25-->Study 25 (shifted turn-of-the-month window on DAX, FTSE 100, Nikkei 225, `results/study25/FINDINGS.md`): NOT CONFIRMED (1 of 3 indices pass T1, T4, T5; DAX t +2.87, T1 PASS/T4 PASS/T5 PASS; FTSE100 t +3.54, T1 PASS/T4 FAIL/T5 PASS; NIKKEI225 t +1.50, T1 FAIL/T4 PASS/T5 FAIL)<!--/gen-->
> **Study 26 (top-of-book imbalance on CME 6E / M6E futures; gates O1-O4 per cell, N/A):** <!--gen:study26-->Study 26 (top-of-book imbalance screen on CME 6E / M6E futures, `results/study26/NOTE.md`): NOT RUN -- licensed CME data not purchased and Dukascopy's terms do not permit automated bulk download (permission request may be sent later); 24 gates registered as N/A, never evaluated<!--/gen-->
> **Study 27 (Asian-range liquidity sweep at the London open, and daily CRT reversal, 7 instruments; gates G1-G5 per test):** <!--gen:study27-->Study 27 (Asian-range sweep at the London open, CRT on D1, `results/study27/FINDINGS.md`): Test A KILLED (8770 trades; G1 FAIL, G2 FAIL, G3 FAIL, G4 FAIL, G5 FAIL); Test B KILLED (4119 trades; G1 FAIL, G2 FAIL, G3 FAIL, G4 FAIL, G5 FAIL) (Bug #30 corrected; originals in results/bug30/BEFORE_AFTER.md)<!--/gen-->
> **Study 28 (smart carry: elastic net and gradient-boosted predictors of G10-vs-USD currency excess returns, 1990-2026 data, out-of-sample 2000-2026; gates M1-M5 per model):** <!--gen:study28-->Study 28 (smart carry: elastic net and gradient-boosted predictors of G10 currency excess returns, OOS 2000-01 to 2026-11, `results/study28/FINDINGS.md`): study verdict KILLED; EN KILLED (net Sharpe -0.417 vs plain carry -0.131; M1 FAIL, M2 FAIL, M3 FAIL, M4 FAIL, M5 FAIL); GB KILLED (net Sharpe -0.525 vs plain carry -0.131; M1 FAIL, M2 FAIL, M3 FAIL, M4 FAIL, M5 FAIL)<!--/gen-->
> **Study 29 (does recency help: Study 18 XGBoost baseline at 3, 6, 12 and 24-month training windows retrained monthly; gates W3-W24, plus a staleness diagnostic in the Study 18 test windows):** <!--gen:study29-->Study 29 (does recency help, `results/study29/FINDINGS.md`): no window passes both conditions -- recency does not rescue the signal; W3 FAIL (R1 0/7, gross Sharpe +1.062), W6 FAIL (R1 0/7, gross Sharpe +1.032), W12 FAIL (R1 0/7, gross Sharpe +0.853), W24 FAIL (R1 0/7, gross Sharpe +0.956).  Part 1 (diagnostic): XGB first-minus-last +0.84 pp accuracy [-0.04, +1.76]; CNN first-minus-last -0.70 pp accuracy [-1.46, +0.09] (Bug #30 corrected; originals in results/bug30/BEFORE_AFTER.md)<!--/gen-->
> **Study 30 (crypto trend following: long-or-flat SMA/TSMOM ensemble on BTCUSDT and ETHUSDT spot vs buy-and-hold, Malaysian-exchange costs, holdout 2022-2026; gates G1-G6 per asset, 12 registered):** see `results/study30/FINDINGS.md` and `results/study30/NOTE.md` (auto-generated; the holdout was run once).
> **Study 31 (published monthly rules on post-publication data: Faber 10-month SMA on SPY and on five ETFs, Antonacci GEM; long-only US ETFs, Malaysian costs; gates G1-G6 per rule, 18 registered):** see `results/study31/FINDINGS.md` and `results/study31/NOTE.md` (auto-generated; the holdout was run once per rule).

> **Study 32 (iShares MSCI factor ETFs MTUM, QUAL, VLUE, USMV and an equal-weight blend vs SPY, post-launch only; gates G1-G4 per rule, 20 registered):** see `results/study32/FINDINGS.md` and `results/study32/NOTE.md` (auto-generated; the holdout was run once).

> **Study 33 (cost-first FX D1 swing search: five entry rules under common management on five FX pairs, spread + commission capped at 5% of the stop, model-B swap charged in P&L; gates G1-G4 per candidate, 20 registered):** see `results/study33/FINDINGS.md`, `results/study33/DEV_FINDINGS.md` and `results/study33/NOTE.md` (auto-generated; DEV run once, holdout run once).

> **Study 34 (one pre-registered confirmation test of a selection-half finding: Study 18 XGBoost, GBPUSD H1, top-1% confidence, windows 14-26; gates A accuracy > break-even and B net pips > 0, 2 registered):** see `results/study34/FINDINGS.md` and `results/study34/NOTE.md` (auto-generated; the confirmation half opened once).

Walk-forward XGBoost on 15 currency pairs, 30 random seeds per window, 24-bar purge gaps between training and test. The signal is real: gross edge confirmed out-of-sample across the fleet.

Break-even is **0.6 pip round-trip**. A retail raw-spread ECN account costs 0.8–0.9 pips — above the threshold. CME Euro FX futures (6E), the best available retail alternative, price at **0.62 pips** at the cheapest realistic commission (AMP Futures, $1.50 RT). The gap between break-even and the best retail futures execution is 3.3%. The edge exists and is not reachable.

**Measured cost update (Study 13a, 2026-08-26):** On a **prop-firm evaluation account's** MT5 server (raw-spread pricing, UTC+3; the account has since expired, and its execution is likely simulated rather than a retail broker's real fills -- correction 2026-12-16, see Limitations), commission is **$5.00/lot per round trip**, charged on the entry leg only — confirmed from raw deal records (XAUUSD position 69694529: IN leg −$0.05 on 0.01 lot, OUT leg $0.00). FX Majors and Metals carry it; Indices are spread-only. For EURUSD the session-weighted median round-trip total is **6 pts** (1 pt spread + 5 pts commission). An earlier revision published 1.1 pips, which double-counted the commission (Bug #23).

**Study 13a ranking result (42 symbols, 12 days tick history):** Across the full universe, three instruments are cheaper than EURUSD at both the session-weighted median spread *and* the 99th-percentile spread: **NDX100** (0.53×/0.49× EURUSD-relative), **DJI30** (0.26×/0.76×), and **USDJPY** (0.80×/0.94×). The index advantage is driven entirely by zero commission: indices have no per-lot fee at this broker; EURUSD's commission component is 83% of its total round-trip cost. Two instruments are cheaper only at the median: GBPUSD (0.90×/1.05×) and FTSE100 (0.79×/3.37× — the FTSE100 p99 spread reaches 600 pts against a 70-pt median, 8.6× tail asymmetry). Commission is regressive on low-volatility instruments: ETHUSD pays a fixed 3,100-pt commission that exceeds its ATR14 median (2,337 pts active-session). Three symbols (ETHUSD, XAGUSD, JP225) carry provisional flags due to fixed or binary spread distributions. Full ranked tables and analysis: `results/broker_costs/FINDINGS.md`.

**Study 13b (H1 directional signal on lower-cost instruments, 2019-01-02 → 2026-03-03, 7.7-year matched window):** Same signal as Study 2, re-tested on the three cheaper instruments. 9 pre-committed gates (3× B2 break-even + 3× 2 B3 net Sharpe). Results: **DJI30 passes B2 and B3 at median cost** (break-even 0.1× actual, Sharpe at actual +0.567, gate ≥ 0.4); fails B3 at p99 cost (Sharpe −0.030 at 580-pip RT — extreme tail spread). **USDJPY fails all three gates** (break-even 0.1×, but Sharpe at actual 0.929-pip cost = +0.169, below gate). **NDX100 fails all three gates** (Sharpe never reaches 0.4 even at 0.1× cost; peak +0.345 at near-zero cost). Signal strength ranking: DJI30 > USDJPY > NDX100. The finding is not deployable as stated: DJI30's p99 spread (580 pips RT) wipes the edge under tail conditions, and the demo-account cost figures are a lower bound on live costs. Full results: `results/study13b/FINDINGS.md`.

Longer holds do not solve this: the signal is a single-bar microstructure effect that decays within 1–2 bars. At h=8 bars the median cross-pair edge is +0.44 pips — below the 2.5-pip gate. Conviction filtering (top decile, quintile, tercile by prediction confidence) does not produce net Sharpe > 0.4 at 1.8-pip cost. The directional path was declared closed; it was re-examined after the Bug #23 cost correction and **remains closed on all instruments** (status above).

---

### Volatility forecasting — clean pass, most robust result

XGBoost on Andersen-Bollerslev daily realised variance (sum of 22 hourly |log-returns| per calendar day) beats HAR-RV in a majority of walk-forward windows on 12 of 14 instruments in the full universe (formal gate: XGB wins >50% of walk-forward windows on HAR-RV R²; AUDNZD fails at 37% of windows, NZDUSD at 48%). Of those 12, 10 also clear OOS Spearman ≥ 0.30 as a secondary check; AUDCAD (Spearman 0.281) and NZDCAD (Spearman 0.280; computed without gap masking — 1,584 of 90,293 OOS bars, 1.75%, have feature windows spanning a >100h data gap) pass the window-count gate but fall below the Spearman floor. On the published three-ticker set (EURUSD, GBPUSD, XAUUSD): Spearman 0.44–0.60.

Trend-artifact tests — always-long benchmark, demeaned series, 500 random-entry permutations — confirm the result reflects timing skill rather than directional bias.

This is the cleanest result in the pipeline: passes all pre-committed gates, holds across instrument types, and survives every bias check run against it.

---

### G10 carry — real premium, not investable at retail scale

Net Sharpe +0.406, annualised log-return +4.68%, break-even 25.0 bps/leg against 1–3 bps real cost. The premium is real and tolerates transaction costs generously. The problems are the tail and the drawdown duration.

Worst year: **2008, –20.4% simple return**. Max drawdown: **–32.7%**. Longest underwater period: **222 months, July 2007 through December 2025**. The strategy recovered to its June 2007 peak level in January 2026 — an 18.5-year wait. **Qualification (Bug #15):** the recovery falls within the period when the portfolio operated at the minimum viable universe of 6 currencies (no flat middle tier; April 2025 onward). Truncating to March 2025 — the last month with a non-degenerate universe — removes the recovery; carry had not reached the June 2007 peak by that date. Net Sharpe in the truncated run is +0.318, above the 0.3 gate. See `results/lowfreq/FINDINGS.md` (Truncation Sensitivity section).

**Demeaned test (corrected by Bug #25).** The originally published "demeaned Sharpe –0.000" subtracted the strategy's *own* mean return, which is zero by construction, and is retracted. Under the corrected definition (each currency's total return, spot plus carry income, minus its own full-sample mean, with the unchanged positions re-run) the demeaned Sharpe is <!--gen:dm_carry-->+0.075<!--/gen--> against the 0.2 gate: it still FAILS, so the gate verdict is unchanged, but for a real reason. Little of the return is time-varying selection skill beyond each currency's average return. (Report-only: demeaning spot alone while keeping the carry income gives <!--gen:dm_spot-->+0.457<!--/gen-->, which is near-automatic because the income is left in.) The earlier claim that this test shows the premium to be "passive tail-risk compensation" is withdrawn: the demeaned test does not measure tail-risk compensation. What the evidence supports is the left-tail profile itself (skew –1.08, worst month –17.4%, 222-month drawdown), which is a descriptive fact, not a tested explanation.

Three crash filters were tested independently (trailing-vol hysteresis exit, 6-month momentum exit, VIX/SPY risk-off exit). All three failed every pre-committed gate (Sharpe > 0.5, max DD > –25%, longest underwater < 36 months, positive in ≥ 2/3 sub-periods). The risk-off filter cut the longest underwater period from 222 to 156 months — still 4× the 36-month gate. The momentum filter improved skew from –1.08 to –0.52 but cut Sharpe to +0.381, below the 0.5 gate. All three filters reduced Sharpe relative to the unfiltered base.

---

**Summary:** Thirteen studies (seven initial + carry/momentum, crash filters, CME pricing, value factor, crypto basis, Study 13b), <!--gen:gates-->238<!--/gen--> formal gate comparisons, 2 study-level passes (vol forecast and ETF trend, both clearing all pre-committed gates). Study 13b: DJI30 passes 2 of 3 gates (B2 and B3 at median cost), fails B3 at p99; USDJPY and NDX100 fail all 3 each — consistent with chance at <!--gen:gates-->238<!--/gen--> gate comparisons (expected ~<!--gen:fp-->11.9<!--/gen--> false positives by the 1-in-20 heuristic). Exp 4b (exposure-matched sizing) shows a passing gate result but is **not counted** as a study-level pass: it is a diagnostic experiment explicitly marked non-tradeable, and its sub-period 1 gate clearance (+0.007 above threshold) was enabled by a gap-masking step that was specified during the Stage 1 audit after the initial results were known (pre-masking SP1 delta was +0.145, missing the gate; post-masking +0.157, clearing it). A gate cleared by a post-hoc cleaning step is not a robust finding. The H1 directional path's "closed" verdict was re-examined after the Bug #23 cost correction and stands (Study 13c: built, not run -- closed by the DJI30 robustness study). As published: the signal clears break-even only at near-zero cost for USDJPY and not at all for NDX100; DJI30 passes median-cost tests but fails the tail. The carry path is closed by drawdown duration, not by the absence of a premium.

---

## What Makes This Repo Unusual

The process is the product.

**Pre-committed gates.** Every acceptance criterion is stated as a code constant before any results are computed. The gate is never moved after seeing the data. Marginal results are labelled: Exp 4b SP1 delta +0.157 vs gate 0.150 (margin 4.8%) is annotated as a marginal pass; AUDUSD vol_forecast Spearman 0.3013 vs gate 0.300 (margin 0.4%) is noted as a near-miss in AUDIT.md. Both figures are derived in code; the Bug #17 scope includes any prose margin, count, or percentage that is hand-entered rather than generated.

**Thirty-one documented bugs, five of which retracted published results; Bug #31 found that H1/M15 bar labels before 2014-11-24 were one hour earlier than from 2015 on (confirmed with the ECB 14:15 reference rate on all 13 FX pairs; no verdict changes on correction, the AUDUSD live model is retired as trained on mixed-clock data); Bug #30 converted the Study 13a gold commission to points with a server-reported tick value that is wrong for gold (0.01 where a 100-oz lot at a 0.01 tick is $1), giving a 519.28-point gold round trip instead of about 24 (spread 19.28 + commission 5), and Studies 27 and 33 counted the FX commission twice (13a's FX figures already include it); the affected results were recomputed with the frozen rules unchanged (`results/bug30/BEFORE_AFTER.md`): no verdict flips, one gate change (Study 27 Test A G5 PASS to FAIL); Bug #29 reused a server-clock rule validated on one dataset (MetaQuotes-Demo tick history, Study 22: US daylight saving until 2022) on another dataset with the same server label (MetaQuotes-Demo H1 bars, `data/study17_demo`: EU daylight saving throughout), putting London hours one hour out in the weeks when US and EU daylight saving differ, in 2018-2022 (caught by a pre-registered clock validation in Study 27 before any result; Study 23's hour weights re-checked, max change 0.0003, verdict unchanged); Bug #28 treated MT5 order timeouts (retcode 10012) as failures although the orders filled late, leaving 7 untracked demo positions during Study 23 (no published number affected); Bug #27 decides an exact-2/3 pin-bar wick tie by floating-point rounding (found by the Study 21 engine cross-check: 7 of 9,182 EURUSD trades differ between the Python and MQL5 engines, 0 of 9,469 on USDJPY, in both directions, no systematic sign; no published verdict changes because Study 17 failed on gross Sharpe, and Study 17's code was deliberately left unchanged and not re-run); Bug #26 fed the still-forming day into Study 18's "H4" inputs (inflated, caught on an implausible result before anything was published); Bug #25 made the Study 9 / 10.1 "demeaned Sharpe" zero by construction, so the published "–0.000" and the "passive tail-risk compensation" reading drawn from it are retracted (gate verdicts unchanged); Bug #17 introduced a fabricated causal narrative; Bug #21 found during self-verification before publication; Bug #22 silently truncated every datetime-bounded MT5 range query by 3 hours; Bug #23 double-counted commission as per-side and published a wrong all-in cost in the README; Bug #24 had dead configuration — GAP_THRESH in study13b.py defined per-instrument gap-masking thresholds that were never read by _collect_oos, meaning indices would have been evaluated with the 200h FX default threshold; caught before any index data existed. (The originally specified index threshold of 40h was itself an error: applying it removed 99.8% of NDX100 bars, since weekend gaps recur every 115-bar trading week and a 182-bar lookback spans more than one gap; threshold corrected to 100h, consistent with Study 2's treatment of FX weekend closures.)** Bug #9 (`edge_pips × h` inflation at h=12) caused 11/15 pairs to appear to pass a gate that only 2 actually pass — a published PASS turned into a FAIL. Bug #10 (cost charged at 2× the round-trip rate per leg) caused Exp 2 to report no break-even at any tested cost when the true figure is 0.6 pip RT. Bug #12 (carry income excluded from portfolio returns) caused the carry study to read gross Sharpe –0.066 — negative, contradicting 40 years of empirical literature — when the correct figure is +0.415. Bug #17 is different in kind: a hand-entered audit table recorded a wrong number (Exp 5 delta −0.141 instead of −0.003), then supplied a plausible mechanism to explain the non-existent effect. The gate verdict was always correct; the narrative was not. Bug #21 (injection crediting missing in `_margin_path`) was found during four-check verification of Bug #19's magnitude: the wallet was never updated on breach, causing cascade re-breaches and an inflated cumulative total (23,847% → 2,628.74%); the RESERVE and gate verdicts were unaffected.

**Five-stage pipeline audit.** Stages: reproducibility, data integrity, feature leakage, train/test discipline, backtest mechanics, and reporting integrity. Every step is documented in [results/AUDIT.md](results/AUDIT.md). <!--gen:tests-->1284<!--/gen--> test items collected by `pytest --collect-only` (count generated by `src/readme_counts.py`; skips are included in the count). Tests cover gap detection, cost accounting in every P&L function, FINDINGS.md auto-generation, README/FINDINGS cross-checks, Study 11 behavioral checks (temporal truncation, REER lag, carry income, universe restriction, BIS area mapping, staleness guards), and Study 12 behavioral checks (margin ratio formula, liquidation threshold, funding treatment, hourly-high breach detection, sentinel-as-value guard, contract calendar, basis formula, staleness guard, price sanity).

**Multiple-testing exposure reported against my own interest.** <!--gen:gates-->238<!--/gen--> formal gate comparisons across the pipeline. By the 1-in-20 heuristic (illustrative, not a p-value), roughly <!--gen:fp-->11.9<!--/gen--> false positives are expected. Six studies contain at least one passing gate (vol forecast, execution Exp 4b, ETF trend, bond BNDX, crypto ETH, Study 13b DJI30); two studies pass all their pre-committed gates (vol forecast and ETF trend). Study 11 passed 2 of 11 gates (Exp 11.3 return correlation, Exp 11.5 signal rank correlation); Exp 11.4 is N/A (no break-even exists); the value standalone and blend gates all failed. Study 12: 6/24 gates pass; ETH 9.1% retracted under single-entry lifecycle (Bug #19, amended by Bug #21 — 146 breaches, RESERVE 354.83%, realistic cap 504.8%, net/realistic 2.70%; under monthly re-margin: 0 breaches, 9.08% on 150% capital). BTC Arm B is the most marginal pass in the pipeline (all three gates marginal; 22 rolls; no March 2020 data). Study 13b: DJI30 passes B2 and B3_MED (+0.567 at 100-pip median RT cost); fails B3_P99 (−0.030 at 580-pip tail cost). USDJPY and NDX100 fail all gates. The most marginal single-gate pass (Exp 4b) cleared its tightest sub-period gate by 4.8% of threshold on a diagnostic experiment explicitly marked non-tradeable. **Post-hoc disclosure:** the gap-masking step that moved the verdict was specified after the initial results were known (pre-masking SP1 delta +0.145, missing the gate by 0.005; post-masking +0.157, clearing it by 0.007). Threshold sensitivity results are in `results/AUDIT.md`.

See [results/AUDIT_SUMMARY.md](results/AUDIT_SUMMARY.md) for the full bug log and audit detail.

---

## Bugs Found and Fixed

These are placed here — before the research findings — because finding them before any capital deployment is what the validation framework was built to do. Four turned published results into retractions.

**Most consequential: #9, #10, #12, #19.** Bug #9 fabricated a multi-bar pip edge that does not exist. Bug #10 understated the execution break-even by a factor of 6×. Bug #12 reversed the sign of the carry strategy's gross Sharpe. Bug #19 (amended by Bug #21) shows the ETH perp carry 9.1% yield was earned on 150% capital that requires 146 emergency injections over the sample (intraday RESERVE 354.83%, overnight 336.93%); yield on 504.8% pessimistic combined capital is 2.70%. Under monthly re-margin, 0 emergency breaches, 9.08% on 150% capital. The two results are the vanishing-buffer structural property viewed from opposite ends.

### 1 — Random-episode start invalidating DRL OOS numbers

**What:** Early DRL episodes started at a random bar in the full dataset, including bars inside the training window. Apparent OOS performance was inflated because some "test" episodes ran on in-sample data.  
**Detected:** Code review when formalising the walk-forward split.  
**Cost if undetected:** Would have advanced a strategy to live testing on entirely fabricated out-of-sample numbers.

### 2 — Macro-data lookahead

**What:** An economic-calendar feature used the release value at the bar timestamp before the release was published. The ingestion script back-filled values for all bars after the event, including the first bar.  
**Detected:** Manual inspection of feature timestamps against known release schedules.  
**Cost if undetected:** Model exploiting information that does not exist at decision time; live performance near-random.

### 3 — Live / backtest FLAT-exit mismatch (found in production logs)

**What:** The backtest exits a position on any signal change once the minimum hold expires, including FLAT (signal = 0). The live trader had:

```python
if can_exit and signal != 0 and signal != pos_dir:  # wrong
```

The `signal != 0` guard silently prevented flat-exits in live, causing the live system to hold through losing periods the backtest would have closed.  
**Detected:** Comparing live position lifetimes against the backtest position-lifetime distribution after reading production logs.  
**Cost if undetected:** Systematic and compounding live / backtest divergence; would have been invisible in any pre-run review.

### 4 — Broker timezone offset (session filter firing 2–3 h early)

**What:** MT5 server timestamps are in broker local time (UTC+2/+3 DST). The London/NY session overlap filter assumed UTC, so it fired 2–3 hours early.  
**Detected:** Comparing `symbol_info_tick().time` to `datetime.utcnow()` at startup; divergence > 1 h → offset detected.  
**Cost if undetected:** Systematic trading outside the intended liquidity window, higher spreads, worse fills.

### 5 — Stale-bar reprocessing loop

**What:** On slow ticks the polling loop fetched the same closed bar twice and fired duplicate signals on one candle.  
**Detected:** Duplicate timestamps in the signal audit trail.  
**Cost if undetected:** Doubled position sizes on reprocessed bars; order state corruption.

### 6 — Degenerate GARCH benchmark

**What:** The GARCH model used as the volatility-forecasting baseline was producing near-flat forecasts — parameter estimates were hitting the stationarity boundary (α + β ≈ 1), making the model an integrated GARCH that effectively predicts constant variance. The persistence benchmark outperformed it trivially on every instrument.  
**Detected:** Plotting GARCH forecast variance alongside a rolling-window persistence forecast; the GARCH was a flatter line.  
**Cost if undetected:** The volatility study would have reported a "win over GARCH" that was actually a win over a broken baseline.

### 7 — Daily-RV measurement noise diagnosed via AC(1)

**What:** The volatility pipeline was first built against single-bar daily |log-return| as the target. OOS Spearman was 0.003–0.093 across all instruments and all forecasters, including trivial lag-1 persistence.  
**Detected:** Computing AC(1) of the target series — AC(1) = 0.12–0.23, confirming the signal barely exists in single-bar data.  
**Fix:** Switched to Andersen-Bollerslev daily RV — sum of 22 hourly |log-returns| per calendar day from H1 bars. AC(1) rose to 0.50–0.70 and OOS Spearman to 0.30–0.55 on the same instruments.  
**Cost if undetected:** The volatility study would have been abandoned as broken code rather than correctly attributed to measurement noise in the target variable.

### 8 — Spurious vol-forecast alignment (540–720 bars/ticker introduced in Exp 5)

**What:** The vol-forecast-to-H1-bar join in Experiment 5 used `valid_align = ~np.isnan(align.astype(float))`. `pd.Index.reindex()` returns integer indexer with -1 for "not found", not NaN. `-1.astype(float) = -1.0`, `~np.isnan(-1.0) = True`, so bars with NO vol forecast match were treated as valid and received `vf["vol_fc"][-1]` — the last vol forecast value, from the final OOS window (2026 data).  
**Detected:** Diagnostic script `src/execution_study_diagnostics.py` counted 540–720 spurious bars per ticker. Spurious bars received a 2026 vol level and were assigned to the wrong tercile.  
**Cost if undetected:** Experiment 5 fleet Sharpe read –1.854 instead of –0.220; the tercile analysis reflected future vol information on the earliest OOS bars.

### 9 — Exp 1 `edge_pips × h` inflation turned a FAIL into a published PASS

**What:** Experiment 1 computed per-trade pip edge as `edge_pips * h`, where `edge_pips` is already the expected pip gain from one h-bar hold. Multiplying by h again inflated values by exactly h× — at h=12, every pair's gross pip figure was 12× its true value. This caused 11/15 pairs to appear to pass the 2.5-pip gate when the correct count was 2/15.  
**Detected:** Diagnostic script confirmed the exact 12.0× ratio on every pair at h=12. AUDCAD: code reported 13.094 pips; correct value was 1.091 pips.  
**Cost if undetected:** The execution study would have committed a false PASS — claiming a multi-bar pip edge that does not exist.

### 10 — Cost charged at 2× (round-trip spread applied per leg)

**What:** `sp_log` was built from `BASELINE_PIPS_RT = 1.8` (the full round-trip cost), but applied against `|delta_pos|` at every position change. Since a round trip involves two position changes of size 1 (entry and exit), the cost per trade was 2 × 1.8 = 3.6 pips instead of 1.8.  
**Detected:** A live assertion comparing `total_cost / n_round_trips` against `BASELINE_PIPS_RT`; the diagnostic printed 3.6 pip/trade.  
**Cost if undetected:** Exp 2 would have reported "no break-even at any tested cost" when the true break-even is 0.6 pip RT. Exp 5 fleet Sharpe would have remained at –1.854 rather than –0.220.

### 11 — Break-even scan returned first crossing instead of last

**What:** The `exp2_cost_sweep` loop scanned `COST_SWEEP` in ascending order and stopped at the first entry where median Sharpe ≥ gate:

```python
if med >= GATE_E3_SHARPE and breakeven_cost is None:
    breakeven_cost = pips  # stops immediately -- always the cheapest level
```

Since Sharpe is well above the gate at low cost, the loop set `breakeven_cost = 0.1` on the first iteration and never updated it. The correct break-even is the *highest* cost before Sharpe falls below the gate — 0.6 pip.  
**Detected:** The reported value equalled the sweep floor across two different sweep ranges.  
**Cost if undetected:** Break-even reported as 0.1 pip instead of 0.6 pip — a 6× understatement.

### 12 — Carry income excluded from FX carry portfolio returns

**What:** `_backtest` computed portfolio gross return as `(w × spot_log_return).sum()`, omitting the interest rate differential income that constitutes the core of the FX carry premium. Without carry income the backtest measures only the UIP spot component, which is near-zero or slightly negative over long samples, causing carry gross Sharpe to read –0.066 over 2000–2026.  
**Detected:** Check 2 decomposition — computed carry income separately (+3.095%/yr, Sharpe +8.01 by construction); confirmed spot component was –0.175%/yr.  
**Cost if undetected:** The carry study would have reported gross Sharpe –0.066 and concluded "FX carry has failed over 2000–2026" — contradicting 40 years of empirical carry literature from a coding omission.

### 13 — Cache key omits feature list (execution study)

**What:** `_config_hash` in `execution_study.py` built its cache key from model hyperparameters but omitted `CANDIDATE_FEATURES`. A feature-list change returns the existing cache file and silently uses stale OOS predictions.  
**Detected:** Stage 0 cache-key audit.  
**Status:** Fixed (commit 9786c47: `tuple(sorted(CANDIDATE_FEATURES))` is in the `_config_hash` key). `tests/test_cache_keys.py::TestExecutionStudyCacheKey::test_candidate_features_in_hash_key` passes. The Exp 2b per-ticker cache key (`_exp2b_config_hash`) also covers `CANDIDATE_FEATURES` and the cost grid; see `tests/test_exp2b.py`.  
**Cost if undetected:** Any feature engineering change would appear to have no effect on reported results.

### 14 — `_backtest_scaled` missing Bug #10 cost assertion

**What:** `_backtest` in `execution_study.py` contains a live assertion that `avg_cost_per_unit ≈ cost_per_side` (guard against the Bug #10 pattern). `_backtest_scaled`, which handles vol-targeted experiments, had no equivalent assertion.  
**Detected:** Stage 4 cost-accounting audit.  
**Fix:** `_backtest_scaled` now raises `AssertionError` if cost deviates from `cost_per_side` by more than 0.1%. `tests/test_cost_accounting.py::TestExecutionStudyCostAssertions::test_backtest_scaled_has_cost_assertion` passes.  
**Cost if undetected:** A future Bug #10-class regression in `_backtest_scaled` would not be caught by any live check.

### 16 — Near-miss annotation applied only to failures (systematic asymmetry)

**What:** `_near_miss_str` in `lowfreq_carry_momentum.py` and `_near_miss` in `carry_crash_filter.py` only annotated results within 10% of a gate when they failed. A pass by 4.8% received no annotation; a failure by the same margin was labelled "near-miss." The asymmetry systematically qualified fragile failures while leaving equally fragile passes unmarked — favouring positive results in presentation.  
**Detected:** Audit of the Exp 4b pass: SP1 delta +0.157 vs gate 0.150 (margin 4.8%) was labelled "PASSES" without qualification. A failure by 4.8% would have been labelled "near-miss (FAILS)."  
**Numbers affected:** No gate verdicts changed. The Exp 4b pass now carries "(marginal pass)" annotation.  
**Fix:** Replaced with symmetric `_marginal_str(actual, gate)`: annotates "(marginal pass; margin X)" above gate and "(near-miss; margin X)" below, both within `NEAR_MISS_FRAC=0.10`.

### 17 — AUDIT.md recorded wrong Exp 5 delta with fabricated causal explanation

**What:** AUDIT.md Stage 1 Correction 3 contained a hand-entered before/after table with Exp 5 fleet Sharpe "After = −0.358, Delta = −0.141". The true re-run value was −0.220 (delta −0.003 — within rounding noise of the pre-masking figure). The document then offered a mechanism explaining the non-existent −0.141 movement: "US500 fold 67 contributed a +4.44% gap return... inflating T3 Sharpe." The mechanism was authored to explain a number that was wrong because it was hand-entered. The Exp 5 gate verdict (FAILS) was correct throughout.  
**Detected:** Re-running Exp 5 and comparing output directly against AUDIT.md. The two-line mismatch triggered systematic verification of all hand-entered numbers.  
**Why it survived initial review:** The explanation made the number feel checked. A plausible mechanism raises confidence in the figure it purports to explain — exactly backwards from what checking requires.  
**Numbers affected:** AUDIT.md Exp 5 delta corrected (−0.003). `results/snapshot.json` corrected (exp5_best_tercile_fleet_sharpe: −0.358 → −0.220). Gate verdict unchanged.  
**Fix:** `scripts/diff_snapshot.py --compare before.json after.json` generates before/after tables machine-from snapshot diffs. Any before/after claim in an audit document must be produced by this script, not hand-entered.  
**Scope note:** This fix covers AUDIT.md. The five studies that publish through README only (vol_forecast, trend, bond, crypto, pairs) have no auto-generated FINDINGS and no machine cross-check — their README numbers remain hand-entered and are the same Bug #17 surface. Any prose margin, count, or percentage is the same exposure: the 4.7%/4.8% margin drift between README sections, discovered 2026-08-19, is one example of the class; a second is the Study 11 write-up that said "2 pass, 9 fail" when the correct tally was "2 pass, 1 N/A, 8 fail"; a third is the test-count prose (2026-08-20) that said "86 test functions, 263 pass" in AUDIT_SUMMARY and "263 permanent regression tests" in README — the actual collection was 268 test functions (263 pass + 5 skip = 268, not 263 functions), and the AUDIT_SUMMARY count of 86 only tallied 5 of 9 test files, omitting test_cache_keys.py, test_helpers.py, and test_feature_leakage.py entirely. Test counts in prose are the same exposure as study numbers: they feel verified because a passing suite produces a green number, but the count of functions and the count of passing functions are different things, and "how many test files exist" is never machine-checked against the prose. `results/execution_study/exp5_vol_regime.csv` was deleted 2026-08-19 because it contained the pre-fix fleet Sharpe (−0.358 vs corrected −0.220 in snapshot.json); keeping a stale artifact that reproduces a retracted number is worse than no file.

### 15 — FINDINGS data-gap disclosure stated wrong drop-out dates; saturated portfolio universe undisclosed

**What:** Three issues in one finding.  
(a) The Data Gap Disclosure in `results/lowfreq/FINDINGS.md` stated CHF was "absent from April 2024 onwards" and NZD "absent from January 2025 onwards." The actual drop-out dates are July 2024 and April 2025 respectively, because `_load_rates` applies `ffill(limit=3)` which forward-fills each series for three months after its last observation. The disclosure described the code's intended behaviour while the code did something different — the same error class as Bug #3.  
(b) The disclosure did not state that from April 2025 the portfolio operates at the minimum viable universe of 6 currencies (N_LONG=3, N_SHORT=3), with no flat middle tier. At that point the ranking no longer selects a subset — it assigns every remaining currency to a long or short position.  
(c) The "222 months underwater, recovered January 2026" claim sits entirely within this saturated period. Truncating to March 2025 (the last non-degenerate month) removes the recovery: carry had not reached its June 2007 peak by that date. Net Sharpe in the truncated run is +0.318.  
**Detected:** Universe-attrition diagnostic (`src/rate_source_diagnostics.py`, `src/carry_universe_sensitivity.py`). Prompted by investigation of CPI series discontinuation for Study 11 planning.  
**Numbers affected:** The January 2026 recovery claim is qualified, not retracted: it is accurate for the full-sample run but is contingent on the 17 months of saturated-universe trading. Net Sharpe remains above the 0.3 gate in truncated runs (+0.318 at 2025-03, +0.345 at 2024-06). Gate verdict (FAILS due to demeaned Sharpe) is unchanged.  
**Fix:** Data Gap Disclosure corrected. Truncation sensitivity table added to FINDINGS. Recovery claim in README and FINDINGS qualified. Staleness guard and minimum-universe assertion added to code (see Commit 4 of this finding).

### 18 — Exp 11.4 break-even: None encoded as 0.0, gate reported PASS

**What:** When `_find_break_even` returns `None` (the strategy's Sharpe never reaches the gate, even at zero cost), `run_exp114_breakeven` stored `0.0` as a sentinel and the gate logic evaluated `not at_endpoint` — which is `True` for a `None` result (no sweep was consumed), reporting PASS. The FINDINGS.md said "Break-even: 0.0 bps  PASS" when no break-even exists.  
**Detected:** Code review — comparing the Exp 11.4 gate definition to what `_find_break_even` returns when Sharpe is always below the gate.  
**Fix:** `run_exp114_breakeven` now returns `has_breakeven=False` when `be is None`. The gate becomes N/A and the detail line says "No break-even exists — strategy fails at zero cost." Gate tally corrected: **Study 11 passed 2 of 11 gates** (not 3).  
**Cost if undetected:** A strategy that fails at zero cost would have been recorded as having a confirmed cost threshold — implying the edge exists but is too thin, rather than that the edge is negative.

### 19 — ETH 9.1% yield earned on capital that would have been liquidated — **AMENDED by Bug #21** (Critical; retracts published result)

**What:** The published ETH net yield on 150% capital (9.1%) was computed by the crypto_funding study without modelling whether the margin account survives real intraday price paths. Study 12 Arm A simulates the full margin path on Binance hourly OHLCV (2020–2026).  
**Corrected figures (after Bug #21 fix — original commit 08ab899 carried uncorrected numbers):**
Under pre-committed single-entry lifecycle: 146 emergency breaches. RESERVE: intraday peak 354.83%, overnight peak 336.93% (drain is next-day after spot transfer lands; can persist 2–3 days during multi-day surges). Pessimistic combined capital (150% + intraday peak held idle): 504.8%; net yield on that basis = 2.70%/yr (pessimistic bound). Revolving-facility reading: 150% deployed + 354.83% overnight-to-multi-day liquidity facility (recurring 146×). Operationally harsher than idle capital: must be mobilised within hours, during stress, up to 3 days at a stretch.
Under monthly re-margin (co-equal result, post-hoc disclosure, same language as Exp 4b): 0 emergency breaches; realistic capital = 150%; net yield = 9.08% — all gates pass. Both findings are the vanishing-buffer structural property viewed from opposite sides.
**Original entry errors (Bug #21):** breach count 439→146 (cascade breaches from uncredited wallet), cumulative injections 23,847%→2,628.74% (improperly summed uncredited events). RESERVE and gate verdicts were unaffected.  
**Detected:** Study 12 Arm A first run, 2026-08-20. Pre-committed trigger: "If Arm A shows the published ETH figure was earned on capital that would have been wiped out at some point in the sample, that retracts a published result."  
**Direction of error:** Inflated under single-entry. The 9.1% understates true capital requirement by 3.4× and overstates yield-on-capital by the same factor.  
**Numbers affected:** The published ETH 9.1% net yield on 150% capital is retracted under single-entry. Under monthly re-margin, 9.08% on 150% capital stands. Both results must be reported; neither hides the other.  
**Fix:** Study 12 Arm A reports yield on three capital bases (notional, 150%, realistic) under both lifecycles. Bug #21 fix (injection crediting) applied in same commit. FINDINGS.md, AUDIT_SUMMARY.md, snapshot.json, and this README updated.

### 20 — Arm B `realised_raw` omitted spot leg in basis P&L formula (Medium; caught before first commit)

**What:** `run_arm_b` computed `realised_raw = (f_entry - s_expiry) / s_entry`, which is only the futures leg of the delta-neutral basis trade (approximating futures-to-spot convergence) without adding the offsetting long-spot gain `(s_expiry - s_entry) / s_entry`. The combined P&L of (long spot + short futures) = `(s_expiry - s_entry + f_entry - f_expiry) / s_entry`, which converges to the locked basis at delivery when `f_expiry → s_expiry`. The wrong formula captured large spot price movements as net losses (BTC went 6× over the sample; missing the spot leg showed BTC Arm B average –20.76%, worst year –94.66%).  
**Detected:** Comparison of locked-basis column (correct; small percentages) to realised column (wrong; hundreds of percent) after first run, before any commit.  
**Direction of error:** Deflated. The erroneous results would have understated Arm B return.  
**Numbers affected:** None committed. First-run FINDINGS.md is corrected before being staged. Corrected gate verdicts: BTC 3/3 PASS (B1 8.38%, B2 77%, B3 worst year +1.16%); ETH 1/3 PASS (B1 9.21%); ETH B2 and B3 FAIL.  
**Fix:** Formula corrected to `(s_expiry - s_entry + f_entry - f_expiry) / s_entry`. See `src/crypto_basis.py`.

### 21 — Margin injections recorded but never credited to the wallet (Critical; found during verification of Bug #19)

**What:** `_margin_path` detected maintenance-margin breaches and computed the required cash injection (`external_cash`) but never added it to the wallet balance. Each subsequent hourly candle at the same elevated price then re-breached, because the wallet was never replenished. This caused cascade re-breaches (ETH: 146 unique events vs. 439 recorded before fix) and the cumulative-sum metric accumulated all events as if capital had never been injected (ETH: 23,847% total before fix, 2,628.74% after). The peak outstanding external cash (RESERVE) was unaffected because the maximum single-event shortfall was still correctly tracked.  
**Detected:** Verification of Bug #19 magnitude before publication. The 23,847% cumulative figure was flagged as inconsistent with the delta-neutral structure; investigation found the wallet update missing.  
**Direction of error:** Inflated (breach count and cumulative-injection total overstated).  
**Numbers affected:** ETH breach count 439→146; ETH cumulative injections 23,847%→2,628.74%. RESERVE (354.83%), realistic capital (504.8%), net/realistic (2.70%), and gate verdicts unchanged.  
**Fix:** At each breach, `wallet += injection` added before appending to breach records. Running balance `external_outstanding` tracked; decremented as position recovers intraday; `peak_outstanding_external` replaces `peak_single_event` as the RESERVE metric. Three quantities now reported separately: (1) RESERVE = peak outstanding, (2) cumulative injections = flow labeled as such, (3) breach count = events. Permanent assertion added to `tests/test_crypto_basis.py` (`test_realistic_capital_includes_reserve`) verifying post-injection margin ratio is non-negative.

### 22 — MT5 datetime-bounded queries interpreted as server time, not UTC

**What:** `copy_ticks_range`, `copy_rates_range`, and `history_deals_get` all interpret their `from`/`to` arguments in SERVER local time. Passing raw UTC bounds silently truncated every range query by `offset_hours` (3 h), omitting the most recent 3 hours of every symbol — including the run-up to rollover, where spreads widen most. Also caused `history_deals_get` to return nothing for freshly placed probe trades ("no recent deals found"), which read as a factual statement about the account rather than a broken query.  
**Detected:** `--check-freshness` canary reported three unrelated symbols (EURUSD, XAUUSD, GER40) with identical "3.00 h stale" ages, exactly equal to the broker UTC offset. Three independent subjects producing the same value equal to a known system constant: instrument artifact, not data.  
**Direction of error:** Silent truncation. No published numbers were affected — the audit had not run when the bug was found.  
**Fix:** `_to_server_bounds()` helper shifts both bounds by `+offset_hours` before every datetime-bounded MT5 call site (`copy_ticks_range`, `copy_rates_range`, `history_deals_get`).

### 23 — Round-trip commission double-counted as per-side

**What:** `rt_pts = spread_pts + 2 * comm_pts` assumed commission was charged on both legs. Raw deal records show it is charged once per round trip, on the entry leg only. The `_survey_commission_model` filter `d.commission != 0.0` compounded this by silently dropping the zero-commission exit leg, making a per-RT charge indistinguishable from a per-side one.  
**Numbers affected:** README published EURUSD all-in cost as 1.1 pips and stated the H1 closure was "83% above break-even, stronger than originally published." Both wrong. Correct commission is 0.5 pip per RT; all-in is at least 0.5 pip plus the unmeasured session-weighted spread.  
**Fix:** Group deals by `position_id` and sum commission across all legs; `rt_pts = spread_pts + comm_pts`. Tests: `TestCommissionPerRoundTrip` (3 tests).

### 24 — Per-instrument gap threshold existed but was never read

**What:** `GAP_THRESH` in `study13b.py` defined per-instrument gap-masking thresholds (USDJPY 100h, NDX100/DJI30 40h) with correct reasoning documented in a comment. `_collect_oos` never accepted the parameter and always used `GAP_MASK_MIN_H = 200` (the FX default derived from NZDCAD's 445h gap). The configuration read as active and was inert.  
**Detected:** Pre-run review, before NDX100/DJI30 data existed.  
**Cost if undetected:** Index CFDs have ~48h weekend gaps. At a 200h threshold none would be masked, leaving 182-bar feature windows (Vol_Regime, ATR_Relative) contaminated at every Monday open. The run would have completed with no error.  
**Direction of error:** Would have inflated the index edge by an unknown amount. No published number affected — caught before the indices were run.  
**Fix:** `_collect_oos` and `_config_hash` now take `gap_min_h` (default preserves existing FX cache hashes). `study13b` passes `GAP_THRESH[tkr]` per instrument. Permanent tripwire: zero bars removed for NDX100 or DJI30 aborts the run.  
**Class:** Configuration that reads as active and is not — same shape as Bug #14 (guard on dead code), Bug #18 (sentinel as value), Bug #21 (injections recorded but not credited).

### 25 — "Demeaned Sharpe" demeaned the strategy's own return series (zero by construction)

**What:** `exp91_carry` computed `_sharpe(valid - valid.mean())`, and `carry_crash_filter.py` did the same for the base carry and each filter. Subtracting a series' own mean gives mean 0, so the Sharpe is 0 for any strategy, however good or bad. GATE_E91_DEMEAN (0.2) could never pass, and the published "demeaned Sharpe –0.000" carried no information. The test was meant to demean the *instruments* before running the strategy (as `bond_trend_test.py` does). `vol_forecast.py` also printed a "Demeaned long (fixed)" row that is zero by construction (a constant long on demeaned returns).  
**Detected:** While building Study 14, whose G6 demeans per-instrument returns, and noticing the Study 9 figure was exactly zero.  
**Fix (definition committed before any corrected number: `981de6b`):** primary = per-currency total return (spot + carry income) minus its own full-sample mean, unchanged positions and costs re-run; secondary (report-only) = spot-only demeaning keeping income. Threshold unchanged at 0.2. Applied to Exp 9.1 and informationally to the three 10.1 crash filters. The fixed-long row in `vol_forecast.py` is relabelled "zero by construction (reference)". `tests/test_demeaned_sharpe.py` fails if a strategy with non-zero mean returns exactly 0.000.  
**Result:** Exp 9.1 demeaned Sharpe is <!--gen:dm_carry-->+0.075<!--/gen--> (gate 0.2): **verdict unchanged, still FAILS**, now for a measured reason. Filters (informational): <!--gen:dm_filters-->vol -0.064, momentum +0.043, risk-off +0.020<!--/gen-->; no verdict change. No study-level pass count changes.  
**Retracts:** (1) "demeaned Sharpe –0.000" for carry and for all three crash filters; (2) "the demeaned test eliminates the premium entirely"; (3) "the carry premium is passive tail-risk compensation ... not a timing signal that can be filtered or improved" as a conclusion of that test; (4) "Demeaned Sharpe ≈ 0 for all three [filters] — no timing skill, only passive carry income"; (5) the claim that the crypto funding study runs a demeaned test (it does not). Not affected: net/gross Sharpe, drawdown, skew, sub-periods, break-even, bond trend demeaned test (valid), Study 14 G6 (valid).  
**Class:** Test that cannot fail — same family as Bug #14 (guard on dead code) and Bug #24 (inert configuration).

### 26 — Study 18 "H4" inputs were the D1 file (still-forming day leaked into the CNN inputs)

**What:** `study17_candlestick.load_bars(ticker, kind, ...)` only distinguishes `"H1"`; any other `kind` silently returns the D1 file. Study 18's `main()` called `load_bars(t, "H4", ...)`, so the CNN's H4 branch received daily bars while the completion rule assumed 4-hour bars (complete at open + 4h). The current, still-forming day was therefore treated as complete and its high, low and close, including prices after the entry time, entered the inputs.  
**Detected:** Implausible result before anything was reported: CNN out-of-sample accuracy 0.71 and fleet net Sharpe +26.7 (null p95 +0.72), while the XGBoost baseline on the same windows sat at 50%. A bar-alignment check on the real data showed the "H4" frame had a daily index.  
**Direction of error:** Inflated (all four gates passed spuriously).  
**Numbers affected:** None published. The run was discarded and its outputs deleted; the committed Study 18 results come from the corrected rerun (S1-S4 fail, idea KILLED). Recorded as a dated amendment in `results/study18/FINDINGS.md`.  
**Fix:** `load_h4()` reads the real `*_H4.csv`; `build_samples` raises if median bar spacing is not 1h / 4h / 24h for H1 / H4 / D1; a real-data test checks that each completed H4 bar used reproduces the H1 close of its last hour; a checksum of the H4 inputs is part of the cache key, so stale predictions cannot be reused. No constant or gate changed.  
**Class:** Silent fallback on an unrecognised argument, with unit tests that bypass the loader (same family as Bug #22: a data-access layer returning something other than what was asked for).

### 28 — Timed-out MT5 orders (retcode 10012) filled later and left untracked positions

**What:** Study 23's commission probe got `10012 Request timeout` from `order_send` and treated the order as not placed. The terminal filled several of them late. A "no open positions" check run right after the timeout was too early, so it reported a clean account while 7 probe positions (6 USDJPY, 1 USDCAD, 0.01 lot, demo) were still to open. They were found after a later successful run and closed by hand. The probe also picked "the first open position with my magic number" to close, which could be an older leftover rather than the one just opened.  
**Detected:** Position listing after the successful probe showed more open positions than the 9 round trips explained.  
**Direction of error:** None on the published numbers: commission is read from deals grouped by position id (Bug #23), 2 deals per trip, $4.00 per lot on every trip. The risk was untracked demo exposure.  
**Fix:** `src/order_state.py`: after any non-DONE result, poll positions and deal history by magic number for a window (60 s in the probe) before declaring anything, and treat an unobserved order as *possibly filled*, never as failed. The probe closes whatever appeared, then stops without retry, and picks the position to close from the order's own deal / position id. Tests: `TestBug28LateFill` (a fake broker that fills a timed-out order late; 5 tests).  
**Live traders:** `src/live_audusd_xgb.py` (`open_position`, `close_position`) and `src/execution_live_study.py` (`send_market`, `send_limit`) now use the same handling: after any non-DONE result they poll positions / deal history by magic number (30 s) before declaring the order failed; a late fill is recorded as a fill; an indeterminate result (None or 10012) that was never observed is `UNKNOWN_POSSIBLY_FILLED` and blocks new entries (`ORDER_STATE_UNKNOWN` / `InstState.unknown_order`) until restart. Only definite refusals (10004, 10006, 10013, 10014, 10015, 10016, 10019) skip the wait; `None`, 10012, 10031 and any unrecognised retcode are treated as ambiguous and polled. Retcode 10010 (partial fill) is handled explicitly in both traders: the filled part is a real position sized from deal history (summed over the position's deals, never the requested volume), the shortfall is logged, and the remainder is not resubmitted; a partial exit leaves the rest open (`PARTIAL_EXIT`, `remaining_volume`), and unreadable deals are an unknown state. Tests: `tests/test_bug28_live_late_fill.py` (fake broker that fills late, plus the ambiguity classification, for each trader).  
**Class:** An unknown state treated as a negative result (same family as Bug #18, sentinel as value).

### 29 — A clock rule validated on one dataset was reused on another

**What:** Study 22 found, from the MetaQuotes-Demo **tick** history, that the server clock followed US daylight saving until 2022-06-30 and EU daylight saving after. Study 23 reused that rule (`SERVER_SWITCH`, `server_offset_hours`) for the MetaQuotes-Demo **H1 bars** of `data/study17_demo` (the Study 18 trade times). Study 27 re-validated the clock on those bars before committing its gates: tick-volume steps by London hour in the weeks when US and EU daylight saving differ, and the ECB EUR/USD reference rate (14:15 Berlin) against the EURUSD H1 bar. The bars follow EU daylight saving in every year 2018-2026. Under the Study 22 rule the London hours are one hour out in those weeks before 2022 (ECB rate inside the bar's range on 63.75% of those 80 days, against 100% under the EU rule).  
**Provenance:** both datasets are labelled MetaQuotes-Demo (Study 22: `DATA_SERVER = "MetaQuotes-Demo"`; Study 17: "MetaQuotes-Demo server on a second device"). A shared label does not prove one physical server or one history build, and the cause of the difference between tick and bar history was not investigated. The lesson does not depend on it: a clock rule validated on one dataset must be validated again before it is used on another.  
**Detected:** Study 27's pre-gate clock validation (before any trade was built).  
**Direction of error:** Study 23's hour weights were recomputed under the EU rule: the largest change in any hour's weight is 0.0003, so its verdict is unchanged. Studies 17, 18, 21 and the hurdle table use the bar timestamps as they are and apply no clock rule. Study 22's own tick results rest on a rule validated on its own ticks (correlation check in both periods) and are not affected.  
**Fix:** Study 27 uses the always-EU rule for the bar files and checks it against the ECB reference rate (`src/study27_asian_sweep.py`, `validate_clock`; a test fails if the check stops passing). Study 23's code is not changed (its constants are frozen); this entry is the correction.  
**Class:** An assumption carried across datasets without re-checking.


### 31 — Pre-2014-11-24 H1/M15 bar labels were one hour earlier than the 2015+ convention

**What:** In `data/*_H1.csv` and `*_M15.csv` for 13 FX pairs, bars before 2014-11-24 carry labels one hour earlier than the same bars after it: the ECB 14:15 Berlin reference rate falls in the bar labelled one hour earlier in 2010-2014 (hit rate 0.86-0.99 at shift -1, 0.52-0.65 at shift 0) and in the same-label bar from 2015 (0.97-1.00). The H4 and D1 files are exact aggregations of those H1 labels (open/high/low/close equal to 1e-6 on every post-switch bar) and share the offset; XAUUSD shows no offset; US500 could not be validated. The pre-switch files also contain near-zero-volume stub bars after the Friday close, and no 00:00 bar on Monday (the week opens at 01:00 after correction); neither is reconstructed.  
**Detected:** Reviewing weekly open/close hours after the history rewrite; confirmed with the ECB check used in Studies 22 and 27, on every pair, H1 and M15, with the switch pinned to the week of 2014-11-24.  
**Fix:** `src/bug31_clock.py: correct_clock` (+1 hour before the switch for the 13 validated pairs, Saturday stubs dropped, XAUUSD unchanged, US500 excluded before 2016); H4/D1 rebuilt from the corrected H1; SUPER rebuilt with `02_multiframe_feature_engineering.py` unchanged (reproduces the old files to 1e-9 except two yfinance macro columns no experiment uses). Originals are not modified (`data/bug31_corrected/`). The dated amendment is `results/bug31/BUG31_AMENDMENT.md`; validation is `tests/test_bug31_clock.py`.  
**Direction of error and result (no verdict changes; `results/bug31/BEFORE_AFTER.md`):** the execution study's Exp 1, 3, 4, 5 FAIL and Exp 4b PASS on the original data, on test windows from 2015-12 and on windows whose training data is wholly post-switch (commit 1f91d5a); on corrected data Exp 2 (0.6 pip, FAIL), Exp 2b (only DJI30 clears) and Exp 4b (PASS) keep their verdicts, and the `vol_forecast` gate still passes on 12 of 14 instruments. The Exp 4b sub-period 1 margin changes from +0.157 (a 0.007 marginal pass) to +0.314. XAUUSD, which was not corrected, reproduces to every digit.  
**Consequence:** the AUDUSD live model (`src/live_audusd_xgb.py`) was trained on mixed-clock data and is RETIRED: the script always exits at start-up (no override); a future AUDUSD model needs retraining on the corrected data and a new pre-registered test. The DRL study stays NOT REPRODUCIBLE.  
**Class:** A clock or label convention that changes inside one data file; same family as Bug #22 and Bug #29.
---

## Research Findings

| Study | Method | Pre-committed gate | Result |
|---|---|---|---|
| **Volatility forecasting — H1 XGBoost** | HAR-RV features + XGBoost on Andersen-Bollerslev daily RV | OOS Spearman ≥ 0.30 vs HAR-RV and persistence | **PASSES.** Spearman 0.44–0.60 on EURUSD, GBPUSD, XAUUSD (run with --tickers EURUSD,GBPUSD,XAUUSD; DEFAULT_TICKERS uses AUDUSD — see note); beats HAR-RV on all three instruments. Full-universe validation (14 instruments): 12/14 pass the formal gate (XGB wins >50% of walk-forward windows on HAR-RV R²; AUDNZD 37%, NZDUSD 48% fail). Of the 12, 10 also clear Spearman ≥ 0.30; AUDCAD (0.281) and NZDCAD (0.280; computed without gap masking — see contamination note above) pass the window-count gate but fall below the Spearman floor. Trend-artifact validation (always-long, demeaned, 500 random-entry permutations) confirms timing skill, not directional bias. Note: original README cited 0.46–0.60; XAUUSD Spearman is 0.444 on re-run (corrected 2026-08-13). |
| **XGBoost directional — execution study** | Walk-forward 12m/1m/24-bar purge; 30 seeds; 15 pairs; 5 experiments (see FINDINGS.md) | Per-experiment gates pre-committed | Exp 1: 2/15 pairs show multi-bar gross edge; median cross-pair edge +0.44 pip at h=8. Exp 2: break-even 0.6 pip RT (gate: 0.8 pip; FAILS). Exp 3: conviction filtering fails. Exp 4: vol-forecast sizing fails DD gate (leverage normalisation artifact; see Exp 4b). Exp 4b: exposure-matched sizing PASSES (near-miss) — Sharpe delta +0.298, sub-period wins 2/3; SP1 delta +0.157 clears gate 0.150 by 0.007 (4.8% margin; on clock-corrected data (Bug #31) it is +0.314; diagnostic experiment, non-tradeable). Exp 5: vol regime conditioning fails (best tercile fleet Sharpe –0.220). |
| **Cross-asset trend following — 27 ETFs** | Ensemble MA 50/200 + 252-day momentum, vol-targeted sizing, 2004–2026 | Net Sharpe > 0.4 at 0.10%/flip (0.20% effective RT), ≥ 3 asset classes positive | Full-sample gate passes (Sharpe +0.46). Cost note: COST_LOW=0.0010 is charged per position flip; a complete entry+exit fires two flips, so effective RT = 0.20%. Sub-period decomposition: 2004–2010 drove the result (Sharpe +0.76); 2011–2017 and 2018–2024 both +0.27. Commodity and real-asset classes contribute only in the early sub-period. |
| **Bond trend — skill vs duration exposure** | B&H comparison, demeaned test, rate-regime split (2004–2021 vs 2022–2024), short-side P&L decomposition | Beat B&H on Sharpe; demeaned Sharpe > 0.3; positive in both rate regimes | 1 of 9 bond ETFs passes all three gates (BNDX). The bond "trend edge" in the full-sample run is duration exposure to a 40-year bull market: demeaned Sharpe collapses to ≈0 on 8 of 9 instruments; short side loses money on 6 of 9. |
| **Crypto funding capture — BTC/ETH/SOL/BNB/XRP/AVAX** | Delta-neutral long spot / short perp, Binance 8h funding, 2020–2026 | Net yield on 150%-capital > 8%/yr, no negative calendar year | ETH is the only instrument passing both gates (9.1% net on capital, no negative year). BTC misses the yield gate by 38 bps. SOL: −38% funding yield in 2022. BNB: 0% positive periods in 2022. Edge is heavily concentrated in 2021 bull market; 2025 gross compressed to 4–5%/yr on BTC and ETH. **ETH 9.1% retracted by Study 12 Arm A (Bug #19) — see below.** |
| **Crypto basis — stress test and calendar basis (Study 12)** | **Arm A:** Stress test existing perp carry against real price paths (Binance spot + perp hourly OHLCV). Margin path modelled with correct Binance formula (TOTAL\_CAP × P0 / Pt − 1). Funding withdrawn as earned (base case); retained as sensitivity. Single continuous entry with daily spot-gain transfers (base); monthly re-margin as sensitivity. Event studies on March 2020, LUNA, 3AC/Celsius, FTX, plus any single day with > 20% adverse move. **Arm B:** Quarterly calendar basis on UM linear futures (BTCUSDT/ETHUSDT), 100% spot + 50% futures margin = 150% capital, matched to Arm A. RT\_COST (0.44%) charged once per roll. Both arms on matched 150% capital base. | **6/24 gates pass.** A1: FAIL all instruments — realistic capital 234–944% of notional vs published 150%; BTC net/realistic 4.89%, ETH 2.70% (gate ≥ 8%). A2: FAIL all — BTC 90 external cash injections, ETH 439, SOL 559 (gate = 0). A3: PASS BTC (+0.29% worst year) and ETH (+0.02%); FAIL SOL/BNB/XRP/AVAX. B1: PASS BTC (8.38% [marginal]) and ETH (9.21%). B2: PASS BTC (77% rolls positive [marginal]); FAIL ETH (68%). B3: PASS BTC (worst year +1.16% [marginal]); FAIL ETH (worst year −5.61%). **ETH 9.1% retracted (Bug #19):** the published yield was earned on capital that would require 439 external injections totalling 23,847% of notional over 2020–2026; yield on realistic capital is 2.70%, not 9.1%. See [results/crypto_basis/FINDINGS.md](results/crypto_basis/FINDINGS.md). |
| **FX / ETF pairs cointegration** | Engle-Granger, rolling OLS hedge, z-score entry; 91 FX pairs + 66 ETF pairs | ≥ 30 OOS trades; net return > 0 | 0 pairs advance. Cointegration holds in < 15% of OOS windows for any pair tested. Signal is real in-sample; it is not persistent enough to trade systematically. **Gap-masking verification (2026-08-19):** The 13 pairs containing NZDCAD each had 3,000 bars (3.02%) of ROLL_HEDGE=1000 rolling-window contamination from three >100h data gaps. Re-run with masking applied (--gap_mask): all 13 still fail, by large margins (best: GBPUSD/NZDCAD gross −203%). "Zero pairs pass" is confirmed and strengthened on gap-masked data. |
| **DRL directional — H1 FX** | RecurrentPPO (sb3_contrib), multi-timeframe features, custom reward shaping | Net Sharpe > 0.4 OOS | Does not pass. Value function fails to learn a stable policy at H1 resolution; noise in the reward signal overwhelms the critic update. **NOT REPRODUCIBLE:** RL training is non-deterministic; backtester expects model paths without run timestamps (`pro_lstm_AUDUSD_final.zip`) but saved models include them (`pro_lstm_AUDUSD_20260308_2132_final.zip`). Reported results cannot be regenerated. |
| **FX carry and momentum — G10 monthly** | Carry: long top-yield third, short bottom-yield third, total return = spot + carry income (rate diff / 12); momentum: 12-1 month spot cross-sectional; vol-targeted 10% annual; OECD 3M interbank rates from FRED (see proxy notes in `results/lowfreq/FINDINGS.md`) | Carry: net Sharpe > 0.3, >=2/3 sub-periods positive, demeaned Sharpe > 0.2. Momentum: net Sharpe > 0.3, >=2/3 sub-periods positive, both legs positive | Both FAIL. Carry: gross Sharpe +0.415; net Sharpe +0.406 (passes gate); 3/3 sub-periods positive (passes gate); demeaned Sharpe <!--gen:dm_carry-->+0.075<!--/gen--> (FAILS gate; corrected under Bug #25 — the published –0.000 was zero by construction). Break-even 25.0 bps/leg. Skew –1.08, worst month –17.4% (crash-risk distribution with positive expected return). Momentum: gross Sharpe –0.111; net –0.143; long leg negative, short leg positive; sub-period wins 1/3. Note: carry income was initially omitted (Bug #12), causing carry gross Sharpe to read –0.066; fixed before final results. |
| **FX value factor — BIS Narrow REER (Study 11)** | BIS Narrow REER (27 advanced economies, basket M.R.N), 60-month rolling mean deviation, 2-month publication lag, vol-targeted 10% p.a., universe restricted to carry-available currencies each month. **Scope:** tests trade-weighted REER deviation ranked and traded vs USD — not FX value generally. | Carry repro OK ±0.02; Exp 11.1 net Sharpe ≥ 0.30; Exp 11.2a net Sharpe ≥ 0.45, max DD ≥ –25%, longest UW ≤ 96 months; Exp 11.3 return correlation point estimate < 0.0; Exp 11.5 \|Spearman ρ\| < 0.30 | **Carry reproduction: OK (0.406 exact). Exp 11.1 (value standalone): net Sharpe –0.140, max DD –48.4%, sub-period wins 1/3 — FAIL. Exp 11.2a (equal-weight blend): Sharpe +0.406 → +0.215 (Δ –0.191); max DD –32.7% → –20.4% (+12.3 pp); UW 222 → 157 months (–65 months) — diversification hypothesis correct, blend fails Sharpe gate. Exp 11.2b: Sharpe +0.142, Δ –0.073 vs 11.2a — FAIL. Exp 11.3 (return correlation): Pearson ρ –0.102, 95% CI [–0.209, 0.008]; CI straddles zero (weak evidence); point estimate passes gate. Exp 11.4 (cost break-even): N/A — strategy fails at zero cost; no figure to assess. Exp 11.5 (signal rank correlation): \|Spearman ρ\| 0.198 — PASS. Lag sensitivity: lags 1/2/3 all agree (FAIL); robust. Gate tally: **2 pass, 9 fail** of 11 (Exp 11.3, Exp 11.5; Exp 11.4 is N/A). ** |
| **G10 carry crash filters (Study 10.1)** | Three overlays tested independently on base carry: (a) trailing 3M vol vs expanding 80th/50th pct hysteresis; (b) trailing 6M return momentum; (c) VIX expanding 80th pct OR SPY below 200-day MA | Net Sharpe > 0.5, max DD > –25%, longest UW < 36 months, positive in ≥ 2/3 sub-periods | **All three FAIL all gates.** Vol filter: Sh +0.202, DD –44.6%, UW 230 mo. Momentum filter: Sh +0.381, DD –28.1%, UW 225 mo. Risk-off filter: Sh +0.294, DD –30.8%, UW 156 mo. Demeaned Sharpe (informational, corrected under Bug #25): <!--gen:dm_filters-->vol -0.064, momentum +0.043, risk-off +0.020<!--/gen--> — none shows selection skill beyond per-currency average returns. |
| **CME 6E execution pricing (Study 10.2)** | Cost arithmetic: 6E contract (EUR 125,000), 1-tick spread (0.5 pip), retail commissions $1.50–$3.40 RT | Total RT cost ≤ 0.6 pip break-even | **PATH CLOSED.** Best case (AMP Futures, $1.50 RT): 0.12 pip commission + 0.50 pip spread = 0.62 pips — 3.3% above the 0.6 pip threshold. Platform fixed costs add ~12 additional pips per trade at 8 trades/year. The break-even figure is not adjusted. |

---

## Methodology Notes

**Pre-committed gates.** Every script states its acceptance criteria at the top before any results are shown. The gate is not adjusted after seeing the numbers. Where results are borderline (within 10% of a gate), they are labelled near-misses or marginal passes rather than quietly accepted. Exception disclosed: Exp 4b's gap-masking step (`GAP_MASK_MIN_H = 200h`) was specified during the Stage 1 audit after the initial sub-period 1 result was known to miss the gate; it is documented as post-hoc in `results/AUDIT.md` Stage 1 Correction 3.

**Gross and net side-by-side.** All tables show both. A gross edge with negative net is a research finding — the signal exists, execution is the bottleneck — not a failure to be buried.

**Benchmark validation before use.** Benchmarks are verified against trivial baselines before being declared valid comparisons. The GARCH benchmark was caught producing degenerate forecasts (Bug #6). `vol_forecast.py` also runs always-long, always-short, and 500 random-entry permutations alongside the main result so timing skill can be separated from directional drift.

**Demeaned tests.** The carry (Study 9 and 10.1), Study 14 and bond trend studies subtract each *instrument's* full-sample mean return and re-run the strategy on those series. If Sharpe collapses, the result was passive drift, not timing skill. Demeaning the strategy's own return series is not a test (its Sharpe is zero by construction; Bug #25). This is diagnostic — it uses future information. The crypto funding study runs no demeaned test (an earlier version of this paragraph said it did; that claim was unsupported by code).

**Sub-period stability.** Results are reported for three equal-length sub-periods. A strategy that passes the full-sample gate but fails in two of three sub-periods is a regime trade, not a persistent edge.

**Short-side P&L decomposition.** For directional strategies, P&L is split by position direction. A genuine trend system earns on both sides; a buy-and-hold proxy earns only on the long side.

**Limitations:**
- Survivorship: the 27-ETF and 15-pair universes were selected from instruments trading today. Instruments that delisted or lost liquidity over the sample period are not included.
- DRL study is not reproducible and is labelled as such. Its results cannot be regenerated from the committed code.
- Five studies (trend_futures, bond_trend, xgb_walkforward, crypto_funding, pairs_walkforward_d1) publish through README only and have no auto-generating FINDINGS.md. Their numbers were checked against source code and Stage 0 re-runs, but there is no automated README↔generator cross-check for these five.
- **Study 13a cost basis (corrected 2026-12-16).** Every cost figure (spread, $5/lot commission, swaps) was measured on a prop-firm evaluation account's server, not a retail broker's demo; the account has expired and a new one on that server cannot be opened, so Study 20 (execution audit) is NOT RUNNABLE and its gate G1 is N/A. The figures are likely simulated execution, so they may not match a retail broker's real fills (direction unknown). Verdicts that depend on them: <!--gen:dep13a-->H1 closure on EURUSD, USDJPY, NDX100 holds unless the true round-trip cost is below this share of the 13a figure (EURUSD 49%, USDJPY 34%, NDX100 30%); the DJI30 failure (Sharpe 0.297 after the 13a server's swaps vs the 0.4 gate) is only as good as that swap table and was not re-run; Study 17 (gross Sharpe -0.566) and Study 18 (S4: strategy at the 37.6th percentile of the null) were closed on gross, cost-free gates and do not depend on the 13a cost. Detail: `results/study20/FINDINGS.md`<!--/gen-->. Future work: a valid execution study needs a retail broker demo account, re-running the Study 13a cost audit on that broker first and then the Study 20 execution audit against that baseline.
- Slippage beyond the bid-ask spread is not modelled in any study. All cost figures assume market orders fill at the quoted spread.
- The multiple-testing exposure is real: <!--gen:gates-->238<!--/gen--> formal gate comparisons; by the 1-in-20 heuristic roughly <!--gen:fp-->11.9<!--/gen--> of any passing results may be chance.

---

## Engineering Highlights

### Walk-forward validation with purge gaps

All backtests use a strict train / test / purge structure. A gap of 5–24 bars separates the training cutoff from the first OOS bar, sized to the longest rolling lookback in the feature set. This prevents realised-volatility features, moving averages, and cointegration residuals from leaking across the boundary.

### Live / backtest feature reconciliation (1×10⁻⁶ tolerance)

`reconcile_features.py` recomputes every feature offline from the same bar data the live system used, then diffs the values. Any divergence above 1×10⁻⁶ relative error is flagged FAIL. This surfaced a floating-point mismatch between the pandas_ta Wilder EMA and the manual rolling implementation used in training.

### MT5 live deployment harness

**Startup guard (`src/live_guard.py`).** Every script in `src/` that places orders (`10_live_trader*.py` x6, `live_audusd_xgb.py`, `execution_live_study.py`, and the order-placing paths of `broker_cost_audit.py --probe-commission`, `study20_exec_audit.py` and `study23_retail_cost.py probe`) refuses to start unless it is launched with the explicit flag `--i-understand-this-trades` (checked before any MT5 connection; `--dry_run` does not exempt it). After connecting, each prints the account type (DEMO / CONTEST / REAL) and the server first, never the login number, and on any non-demo account refuses to run unless the script has passed the **stacking audit**: it defines `MAX_POSITIONS_PER_SYMBOL` and its order path calls `live_guard.position_slot_free()`, so it cannot open a second position on a symbol where it already holds one. There is no bypass flag or environment variable. Only `live_audusd_xgb.py` and `execution_live_study.py` pass the audit; **the six older live traders (`10_live_trader.py`, `_asian_scalper`, `_drl_gold`, `_gold`, `_old`, `_us500`) predate the position-limit rules**, do not enforce a per-symbol limit of their own (some cap total open trades, which is not the same), and therefore run on demo accounts only. `tests/test_live_guard.py` checks all of this, including that any `src/` script calling `order_send` references the guard.

`src/10_live_trader.py` / `src/live_audusd_xgb.py` implement production-grade handling that backtests cannot test:

- **Position read** — `live_audusd_xgb.py` calls `positions_get` each cycle rather than trusting an in-memory register; `src/execution_live_study.py` additionally resyncs orders, deals and open positions from broker state on restart.
- **Not implemented in these two scripts (corrected 2026-12-13):** stale-bar detection (no `last_processed_bar_time` or equivalent exists) and broker-timezone offset handling (Bug #4/#5 are handled in the offline pipeline and in `src/broker_cost_audit.py` / `src/execution_live_study.py`, not in `live_audusd_xgb.py`). An earlier version of this section claimed otherwise; it was wrong. Position resync is also per-cycle `positions_get`, not a reconnect-time reconciliation. The remaining bullets below were not re-verified in this correction.
- **Dynamic filling-mode resolution** — reads `symbol_info().filling_mode` bitmask at startup; selects IOC, FOK, or RETURN based on broker capability rather than hardcoding one mode.
- **ATR-based stops** — stop distance computed from current ATR, not a fixed pip value, so risk scales with realised volatility.
- **Prop-firm risk limits** — daily drawdown floor, trailing high-water-mark, configurable daily reset at the broker-confirmed reset hour (not assumed UTC).

---

## Repository Layout

```
src/
  vol_forecast.py              H1 volatility forecasting — XGBoost vs HAR-RV
  execution_study.py           H1 FX directional edge — 5-experiment walk-forward study (+ Exp 2b refined break-even)
  execution_live_study.py      Study 13c: live demo execution-cost study, arms M/L (never runs live accounts)
  execution_live_report.py     Study 13c: auto-generates results/execution_live/FINDINGS.md from the CSVs
  bug31_clock.py               Bug #31: correct_clock (+1h pre-2014-11-24 H1/M15), H4/D1 rebuild; bug31_rebuild.py / bug31_rerun.py / bug31_bound.py / bug31_before_after.py
  study15_cot.py               Study 15 one-day screen: COT small-trader positioning as a contrarian FX signal (gates committed first); writes results/study15/
  study17_candlestick.py       Study 17 one-day screen: classic H1 candlestick patterns + D1 trend filter (gates committed first); writes results/study17/
  study18_cnn_raw.py           Study 18 one-screen test: small 1D CNN on raw OHLC (H1/H4/D1), walk-forward vs XGBoost baseline (gates committed first); writes results/study18/
  dji30_robustness.py          POST-HOC DJI30 robustness study (gates committed first); writes results/dji30_robustness/
  readme_counts.py             Regenerates the test count, gate tally and DJI30 status line quoted in README / AUDIT_SUMMARY
  trend_futures.py             Cross-asset ETF trend following (27 instruments)
  trend_robustness.py          Sub-period / vol-filter / liquid-core checks
  bond_trend_test.py           Bond trend: skill vs duration exposure
  crypto_funding_research.py   Delta-neutral funding capture (Binance archive)
  xgb_walkforward.py           XGBoost directional walk-forward harness
  pairs_walkforward*.py        FX / ETF cointegration scans
  lowfreq_carry_momentum.py    G10 FX carry and cross-sectional momentum (Study 9)
  carry_crash_filter.py        Carry crash filters — vol, momentum, risk-off (Study 10.1)
  fx_value.py                  FX value factor via BIS Narrow REER (Study 11)
  bis_source_diagnostics.py    BIS REER data availability diagnostic
  crypto_basis.py              Delta-neutral perp carry + liquidation risk (Study 12)
  broker_cost_audit.py         MT5 broker cost audit — spread, ATR ratio, swap markup (Study 13a)
  study10_report.py            CME 6E execution pricing + projection (Studies 10.2, 10.3)
  drl_training_pro.py          DRL training (PPO / A2C) — not reproducible
  10_live_trader.py            MT5 live trader — DRL
  live_audusd_xgb.py           MT5 live trader — XGBoost
  live_guard.py                startup guard shared by every order-placing script (flag, account type + server, stacking audit)
  reconcile_features.py        Live / backtest feature diff (1×10⁻⁶ tolerance)

tests/
  test_data_integrity.py       23 tests: gaps, flat bars, NZDCAD/US500 masking, staleness
  test_cost_accounting.py      12 tests: Bug #10/#14 cost assertions in every P&L path
  test_reporting_integrity.py  9 tests: FINDINGS.md auto-generation, README/FINDINGS cross-check
  test_reproducibility.py      14 tests: Study 9 byte-identical re-run, environment capture
  test_value_study.py          14 tests: Study 11 temporal truncation, lag, carry income, universe restriction, cost, BIS area, staleness
  test_crypto_basis.py         14 tests: Study 12 margin path, liquidation, funding, capital reserve
  test_exp2b.py                Exp 2b crossing finder, cost model, cache key (cost grid + features)
  test_live_guard.py           startup guard: flag, account type + server first, stacking audit, position limit, every order-placing script guarded
  test_execution_live.py       Study 13c demo guard, commission grouping, slippage sign, unfilled limits, gates, resync
  test_dji30_robustness.py     DJI30 post-hoc robustness: pre-committed constants unchanged, swap/rollover, permutation null, DSR, verdict rule
  test_study15_cot.py          Study 15: pre-committed constants unchanged, release-timestamp vs price-fixing lookahead, signal, engine
  test_study17_candlestick.py  Study 17: pre-committed constants unchanged, pattern rules, D1 lookahead, entry/exit timing, costs, engine
  test_study18_cnn_raw.py      Study 18: pre-committed constants unchanged, raw-input lookahead, windows/purge, trading rule, model, engine
  test_bug31_clock.py          Bug #31: correct_clock units, ECB validation, dated regression snapshots (Friday close, NFP hour, hour profile), H4/D1 rebuild exactness, AUDUSD model retired with no bypass
  test_readme_counts.py        README / AUDIT_SUMMARY test and gate counts equal the values generated from code
  test_demeaned_sharpe.py      7 tests: Bug #25 demeaned Sharpe is instrument-level, never exactly 0.000 for a non-zero-mean strategy
  test_broker_costs.py         Study 13a session bucketing, spread assertions, coverage, rollover exclusion, swap conversion, ATR ratio, tick merge

results/
  AUDIT.md                     Full five-stage pipeline audit detail
  AUDIT_SUMMARY.md             One-page executive summary (start here if reading cold)
  FINDINGS.md                  Execution study findings (auto-generated)
  lowfreq/FINDINGS.md          Study 9 carry/momentum findings (auto-generated)
  carry_filter/FINDINGS.md     Study 10.1 crash filter findings (auto-generated)
  carry_filter/FINDINGS_102.md Study 10.2 CME 6E pricing (auto-generated)
  carry_filter/FINDINGS_103.md Study 10.3 return projection (auto-generated)
  snapshot.json                Committed numeric snapshot for regression detection
  value/FINDINGS.md            Study 11 BIS REER value factor findings (auto-generated)
  broker_costs/FINDINGS.md     Study 13a broker cost audit (auto-generated on run)
  execution_live/FINDINGS.md   Study 13c live execution study (auto-generated by execution_live_report.py)

data/futures/                  yfinance ETF daily OHLCV cache
data/crypto/                   Binance USDT-perp funding rate archive
data/lowfreq/                  FX monthly and rate caches (Study 9/10)
```

---

*All results use historical data or MT5 demo/evaluation accounts (the Study 13a cost figures come from a prop-firm evaluation account, see Limitations). No live capital was risked.*
