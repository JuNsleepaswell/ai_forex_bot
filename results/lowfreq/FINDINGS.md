# Study 9 -- Lower-frequency FX Carry and Cross-sectional Momentum

G10 FX (EUR, GBP, AUD, NZD, JPY, CHF, CAD, NOK, SEK) vs USD. Monthly rebalancing. FX prices from yfinance (daily resampled to month-end). Interest rates from FRED policy/3M rate series (see proxy notes in source).

Pre-committed gates stated in `src/lowfreq_carry_momentum.py` before any results were computed.  All numbers below are written from the results dict -- no hand-written numeric claims.

---

## Research Findings

| Experiment | Method | Pre-committed gate | Result |
|---|---|---|---|
| **Exp 9.1 -- FX carry** | Long top-yield third, short bottom-yield third; equal weight; vol-targeted at 10% annual; monthly rebalance; carry = policy/3M rate differential (local minus USD); proxy notes in RATE_SOURCES | Net Sharpe > 0.3 after 2.0 bps/leg; >= 2/3 sub-periods positive; demeaned Sharpe > 0.2 | **FAILS**. Gross Sharpe +0.415; net Sharpe +0.406; demeaned -0.000; sub-period wins 3/3; max DD -32.7%; skew -1.077; worst month -17.4%. |
| **Exp 9.2 -- Cross-sectional momentum** | 12-1 month signal (log return t-13 to t-1); long top third, short bottom third; equal weight; vol-targeted at 10% annual; monthly rebalance | Net Sharpe > 0.3 after 2.0 bps/leg; >= 2/3 sub-periods positive; both long and short legs positive P&L | **FAILS**. Gross Sharpe -0.111; net Sharpe -0.143; sub-period wins 1/3; max DD -54.2%; long Sharpe -0.180, short Sharpe +0.093. |
| **Exp 9.3 -- Cost sensitivity** | Sweep 0-20.0 bps/leg for carry and momentum; break-even = highest cost where net Sharpe >= gate | Break-even != sweep endpoint | Carry break-even: 25.0 bps. Momentum break-even: < 0.5 bps (none in sweep). |

---

## What This Rules Out

- **Demeaned carry edge is weak.** Demeaned Sharpe -0.000 < 0.2 gate -- FAILS. The carry premium is a persistent interest rate differential income, not an active timing signal. Subtracting the full-sample mean return approximately eliminates the series, confirming the strategy earns from a stable carry yield rather than time-varying market timing. This is consistent with carry being a passive risk premium, not a conditional forecasting edge. This rules out carry as a robust timing skill distinct from passive long-G10 exposure.
- **FX momentum does not survive 2 bps/leg costs.** Net Sharpe -0.143 < 0.3 gate.
- **Momentum is not sub-period stable.** 1/3 sub-periods positive. Sub-period 1 (2000-01 - 2008-10): Sharpe +0.229; Sub-period 2 (2008-11 - 2017-09): Sharpe -0.313; Sub-period 3 (2017-10 - 2026-08): Sharpe -0.309.
- **Both legs do not contribute positive P&L.** ONLY SHORT LEG IS POSITIVE: long Sharpe -0.180, short Sharpe +0.093. Unusual result; long side loses against short side. This rules out momentum as a genuine cross-sectional strategy.

---

## Cost Sensitivity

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
- Demeaned test (Exp 9.1): subtract full-sample mean monthly return before recomputing Sharpe. Uses future information -- diagnostic only.

### Data Gap Disclosure

OECD 3-month interbank rate series on FRED stopped updating for several currencies. After the forward-fill cap of 3 months, affected currencies have no carry signal for these periods and are excluded from the portfolio:

- **SEK** (`IRSTCI01SEM156N`): last available observation October 2020. Absent from portfolio November 2020 onwards (~68 months). This is material: Sweden transitioned from negative rates (0.1%) to 4%+ in 2022-2023 and SEK was a high-yielder in the recent period.
- **CHF** (`IRSTCI01CHM156N`): last observation March 2024. Absent from April 2024 onwards (~17 months).
- **NZD** (`IRSTCI01NZM156N`): last observation December 2024. Absent from January 2025 onwards (~8 months).

For months with < 9 valid signals, the portfolio is formed from whatever currencies have rate data. The reported results reflect this reduced universe in the affected months. No alternative rate series was substituted; the limitation is reported as-is.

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
