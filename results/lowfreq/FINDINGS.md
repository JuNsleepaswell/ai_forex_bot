# Study 9 -- Lower-frequency FX Carry and Cross-sectional Momentum

G10 FX (EUR, GBP, AUD, NZD, JPY, CHF, CAD, NOK, SEK) vs USD. Monthly rebalancing. FX prices from yfinance (daily resampled to month-end). Interest rates from FRED policy/3M rate series (see proxy notes in source).

Pre-committed gates stated in `src/lowfreq_carry_momentum.py` before any results were computed.  All numbers below are written from the results dict -- no hand-written numeric claims.

---

## Research Findings

| Experiment | Method | Pre-committed gate | Result |
|---|---|---|---|
| **Exp 9.1 -- FX carry** | Long top-yield third, short bottom-yield third; equal weight; vol-targeted at 10% annual; monthly rebalance; carry = policy/3M rate differential (local minus USD); proxy notes in RATE_SOURCES | Net Sharpe > 0.3 after 2.0 bps/leg; >= 2/3 sub-periods positive; demeaned Sharpe > 0.2 | **FAILS**. Gross Sharpe +0.415; net Sharpe +0.406; demeaned +0.075; sub-period wins 3/3; max DD -32.7%; skew -1.077; worst month -17.4%. |
| **Exp 9.2 -- Cross-sectional momentum** | 12-1 month signal (log return t-13 to t-1); long top third, short bottom third; equal weight; vol-targeted at 10% annual; monthly rebalance | Net Sharpe > 0.3 after 2.0 bps/leg; >= 2/3 sub-periods positive; both long and short legs positive P&L | **FAILS**. Gross Sharpe -0.111; net Sharpe -0.143; sub-period wins 1/3; max DD -54.2%; long Sharpe -0.180, short Sharpe +0.093. |
| **Exp 9.3 -- Cost sensitivity** | Sweep 0-20.0 bps/leg for carry and momentum; break-even = highest cost where net Sharpe >= gate | Break-even != sweep endpoint | Carry break-even: 25.0 bps. Momentum break-even: < 0.5 bps (none in sweep). |

---

## What This Rules Out

- **Carry has little selection skill beyond its average per-currency return.** Demeaned Sharpe +0.075 < 0.2 gate -- FAILS. Each currency's total return (spot + carry income) is demeaned by its own full-sample mean and the unchanged positions re-run, so what is tested is time-varying selection skill, not average carry. (Report-only: demeaning spot alone and keeping the income gives +0.457, which is near-automatic because the income is left in.)
- **FX momentum does not survive 2 bps/leg costs.** Net Sharpe -0.143 < 0.3 gate.
- **Momentum is not sub-period stable.** 1/3 sub-periods positive. Sub-period 1 (2000-01 - 2008-10): Sharpe +0.229; Sub-period 2 (2008-11 - 2017-09): Sharpe -0.313; Sub-period 3 (2017-10 - 2026-08): Sharpe -0.309.
- **Both legs do not contribute positive P&L.** ONLY SHORT LEG IS POSITIVE: long Sharpe -0.180, short Sharpe +0.093. Unusual result; long side loses against short side. This rules out momentum as a genuine cross-sectional strategy.

---

## Cost Sensitivity

**Structural note on the carry break-even.** Carry income accrues on the held position each month regardless of whether the position changed. Transaction costs in this framework are charged only on weight changes (|w[t] - w[t-1]|), while carry income is earned on the full weight at each month-end. G10 carry portfolios have low turnover: currencies hold their relative yield rankings for extended periods, so most months have minimal rebalancing. This structural mismatch between a stock (persistent income) and a flow (one-time cost) makes the cost curve unusually flat and the break-even unusually high. The 25 bps/leg break-even should not be interpreted as the strategy tolerating 25 bps of friction in the conventional sense -- it means the cumulative per-month cost drag (low turnover × cost rate) equals the carry income at that level.

| Strategy | Cost (per leg) | Net Sharpe |
|---|---|---|
| Carry | 0.0 bps/leg | +0.415 |
| Carry | 0.5 bps/leg | +0.413 |
| Carry | 1.0 bps/leg | +0.410 |
| Carry | 2.0 bps/leg | +0.406 |
| Carry | 3.0 bps/leg | +0.402 |
| Carry | 4.0 bps/leg | +0.397 |
| Carry | 5.0 bps/leg | +0.393 |
| Carry | 6.0 bps/leg | +0.389 |
| Carry | 8.0 bps/leg | +0.380 |
| Carry | 10.0 bps/leg | +0.371 |
| Carry | 15.0 bps/leg | +0.349 |
| Carry | 20.0 bps/leg | +0.327 |
| Carry | 25.0 bps/leg | +0.305 ← break-even |
| Carry | 30.0 bps/leg | +0.283 |
| Carry | 40.0 bps/leg | +0.239 |
| Carry | 50.0 bps/leg | +0.195 |
| Momentum | 0.0 bps/leg | -0.111 |
| Momentum | 0.5 bps/leg | -0.119 |
| Momentum | 1.0 bps/leg | -0.127 |
| Momentum | 2.0 bps/leg | -0.143 |
| Momentum | 3.0 bps/leg | -0.159 |
| Momentum | 4.0 bps/leg | -0.175 |
| Momentum | 5.0 bps/leg | -0.191 |
| Momentum | 6.0 bps/leg | -0.207 |
| Momentum | 8.0 bps/leg | -0.239 |
| Momentum | 10.0 bps/leg | -0.271 |
| Momentum | 15.0 bps/leg | -0.352 |
| Momentum | 20.0 bps/leg | -0.432 |

---

## Carry Crash Timing

Instrument-level demeaned Sharpe is +0.075 against a 0.2 gate, so little of the return is time-varying selection skill beyond each currency's average return. This test does not establish that the premium is tail-risk compensation; the left-tail statistics below are reported separately. The following tables document when losses occur and whether they cluster around documented carry-crash episodes.

### Five Worst Months

| Date | Net return (log) | Net return (simple) |
|---|---|---|
| 2020-03 | -19.10% | -17.39% |
| 2015-01 | -12.63% | -11.87% |
| 2008-10 | -10.55% | -10.01% |
| 2011-09 | -10.47% | -9.94% |
| 2010-05 | -9.10% | -8.70% |

All five worst months correspond to documented global risk-off / carry-unwind episodes: March 2020 (COVID liquidity crisis), January 2015 (SNB removal of EUR/CHF floor causing sudden CHF appreciation), October 2008 (peak GFC carry unwind), September 2011 (European sovereign debt crisis), May 2010 (Greek sovereign crisis / euro area contagion). The 1998 LTCM episode -- the archetypal carry crash -- is not in the sample (data starts January 2000). The clustering confirms the strategy loads on the documented carry crash-risk factor rather than something idiosyncratic to this implementation.

### Three Largest Peak-to-Trough Drawdowns

| Rank | Depth | Peak | Trough | Months to trough | Recovery |
|---|---|---|---|---|---|
| 1 | -32.7% | 2007-06 | 2020-03 | 153 | 2026-01 |
| 2 | -14.6% | 2005-11 | 2006-06 | 7 | 2006-12 |
| 3 | -11.8% | 2003-07 | 2003-12 | 5 | 2004-02 |

The dominant drawdown (>-30%) spans the 2008 GFC through COVID March 2020, a 153-month period during which the strategy never recovered to its 2007 equity high despite earning positive returns in several intervening years. This 'zombie' pattern -- slow bleed interrupted by partial recoveries -- is the hallmark of carry crash risk: losses cluster in high-correlation risk-off regimes separated by long quiet periods of steady income. The Sharpe ratio substantially understates the practical difficulty of holding through such a drawdown profile.

### Annual Net Returns

| Year | Net return (log) |
|---|---|
| 2000 | +6.31% |
| 2001 | +25.28% |
| 2002 | +17.57% |
| 2003 | -3.32% |
| 2004 | +9.48% |
| 2005 | +27.01% |
| 2006 | +7.99% |
| 2007 | +6.19% |
| 2008 | -22.85% |
| 2009 | +13.35% |
| 2010 | -3.75% |
| 2011 | -2.51% |
| 2012 | +11.23% |
| 2013 | -2.95% |
| 2014 | +3.59% |
| 2015 | -14.42% |
| 2016 | +10.72% |
| 2017 | -1.36% |
| 2018 | -2.22% |
| 2019 | +6.83% |
| 2020 | -15.29% |
| 2021 | +2.58% |
| 2022 | -3.36% |
| 2023 | +8.26% |
| 2024 | +3.88% |
| 2025 | +17.16% |
| 2026 | +19.45% |

---

## Methodology

- Universe: G10 FX (9 currencies vs USD).
- FX prices: yfinance daily, resampled to month-end close.
- Returns: total monthly return per currency = spot log return + carry income. Spot: monthly log return in USD terms (USD/X pairs inverted to give X/USD). Carry income: (local_rate - USD_rate) / 12 / 100, using prior month-end rates (no lookahead). Momentum uses spot-only returns (no carry income added).
- Carry signal: local policy/3M rate minus USD Federal Funds Rate (rates from FRED; shifted 1 month to avoid lookahead).
- Momentum signal: log(price[t-1] / price[t-13]) = 12-month return ending 1 month before signal date (skip-1 convention, shifted 1 month).
- Portfolio: long top 3, short bottom 3 currencies by signal; equal weight +/-1/3 per currency; middle third flat.
- Vol targeting: rolling 12-month unscaled portfolio vol annualised; scale = 10% / rolling_vol, capped at 3.0x; shifted 1 month (no lookahead). First 12 months: scale = 1.0.
- Cost: 2.0 bps per side per unit of weight change (same methodology as execution_study.py). Full round-trip = 2 × 2.0 = 4 bps. Live assertion verifies avg_cost_per_unit == cost_per_side (catches Bug #10).
- Break-even: highest cost where net Sharpe >= gate (not lowest -- Bug #11 pattern avoided). Sweep extended if break-even hits endpoint.
- Sub-periods: 3 equal-count thirds of the study period.
- Demeaned test (Exp 9.1, Bug #25 definition): each currency's total monthly return (spot + carry income) minus its own full-sample mean, unchanged positions re-run. Uses future information -- diagnostic only. (Before Bug #25 this subtracted the strategy's own mean, which is 0 by construction.)

### Data Gap Disclosure

OECD 3-month interbank rate series on FRED stopped updating for several currencies. `_load_rates` applies `ffill(limit=3)`, so a currency is forward-filled for up to three months after its last observation before dropping from the portfolio.

- **SEK** (`IRSTCI01SEM156N`): last observation October 2020. Forward-filled through January 2021. Absent from February 2021 onwards (~67 months). This is material: Sweden transitioned from negative rates (0.1%) to 4%+ in 2022–2023 and SEK was a high-yielder in the recent period.
- **CHF** (`IRSTCI01CHM156N`): last observation March 2024. Forward-filled through June 2024. Absent from July 2024 onwards (~26 months).
- **NZD** (`IRSTCI01NZM156N`): last observation December 2024. Forward-filled through March 2025. Absent from April 2025 onwards (~17 months).

Universe-size time series (non-NaN non-USD currencies per month): `results/lowfreq/universe_size_monthly.csv`. Complete record 2000-01 to present.

| Universe size | Period | Months |
|---|---|---|
| 9 (full) | 2000-01 – 2021-01 | 253 |
| 8 (SEK absent) | 2021-02 – 2024-06 | 41 |
| 7 (CHF absent) | 2024-07 – 2025-03 | 9 |
| **6 (NZD absent — minimum)** | 2025-04 – 2026-08 | 17 |

**Structural note — saturated portfolio.** With `N_LONG=3` and `N_SHORT=3`, the minimum viable universe is 6. From April 2025, all 6 remaining currencies carry a long or short position each month; there is no flat middle tier. The ranking continues to operate but no longer selects a subset — it partitions a fixed six into halves. The portfolio is more concentrated and more leveraged than the 9-currency design intended. The direction of the resulting bias is unknown; the attrition was not random (CHF is the archetypal funding currency; NZD is an archetypal carry target).

### Truncation Sensitivity

| Run | End date | Months | Net Sharpe | Ann. return | Max DD | Longest UW | Jun 2007 recovery |
|---|---|---|---|---|---|---|---|
| Full sample (published) | 2026-08 | 320 | **+0.406** | +4.7% | -32.7% | 222 months | **2026-01** |
| 2025-03 (last non-degenerate month) | 2025-03 | 303 | +0.318 | +3.7% | -32.7% | 213 months | **NOT RECOVERED** |
| 2024-06 (last ≥8 currencies) | 2024-06 | 294 | +0.345 | +4.0% | -32.7% | 204 months | **NOT RECOVERED** |
| Full sample, min=7 (saturated months flat) | 2026-08 | 320 | +0.298 | +3.3% | -32.7% | 230 months | **NOT RECOVERED** |

Net Sharpe passes the 0.3 gate in the three truncation runs but fails with min=7. The June 2007 peak is recovered only in the published full-sample run (min=6). The recovery falls entirely within the 17 months (April 2025 – January 2026) during which the portfolio operated at the 6-currency minimum with no flat tier. All other runs — truncated or with the min=7 threshold that zeros out the saturated months — do not recover. See `src/carry_universe_sensitivity.py` for the replication.

### Interest Rate Proxy Notes

- **USD** (`FEDFUNDS`): US Federal Funds Effective Rate (monthly %). Overnight rate; proxy for 3M T-bill. Spread vs 3M typically 5-30 bps.
- **EUR** (`ECBDFR`): ECB Deposit Facility Rate (monthly %). Overnight proxy for 3M EURIBOR. Spread vs 3M not constant; deposit rate was a floor at -0.5% when 3M EURIBOR was less negative (2014-2022).
- **GBP** (`IRSTCI01GBM156N`): OECD 3-month interbank rate, UK (monthly %). Covers interbank/call money rate. Available through 2022; later months reflect SONIA-based successor rates.
- **JPY** (`IRSTCI01JPM156N`): OECD 3-month interbank rate, Japan (monthly %). Near-zero since 1999 (ZIRP) and briefly negative since 2016 (NIRP). JPY is the perennial low-yielder; carry ranking is stable regardless of proxy.
- **AUD** (`IRSTCI01AUM156N`): OECD 3-month interbank rate, Australia (monthly %). Close proxy for 3-month BBSW; spread vs RBA cash rate typically < 30 bps.
- **NZD** (`IRSTCI01NZM156N`): OECD 3-month interbank rate, New Zealand (monthly %). Proxy for 90-day NZD bank bill rate.
- **CAD** (`IRSTCI01CAM156N`): OECD 3-month interbank rate, Canada (monthly %). Closely tracks Bank of Canada policy rate; spread typically < 30 bps.
- **CHF** (`IRSTCI01CHM156N`): OECD 3-month interbank rate, Switzerland (monthly %). Proxy for 3M CHF LIBOR (discontinued end-2021). Reflects NIRP since 2015.
- **NOK** (`IRSTCI01NOM156N`): OECD 3-month interbank rate, Norway (monthly %). Proxy for 3M NIBOR.
- **SEK** (`IRSTCI01SEM156N`): OECD 3-month interbank rate, Sweden (monthly %). Proxy for 3M STIBOR. Reflects negative rates 2015-2022.

*Results written to `results/lowfreq/`. No parameter adjustments were made after seeing results.*
