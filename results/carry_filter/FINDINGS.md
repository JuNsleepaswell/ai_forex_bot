# Study 10.1 -- FX Carry with Crash Filters

Pre-committed gates: Sharpe > 0.5, Max DD > -25%, Longest UW < 36 months, Sub-periods >= 2/3.
All numbers written from results dict -- no hand-written claims.

---

## Summary Table

| Filter | Net Sharpe | Max DD | Longest UW (mo) | Sub-wins | Worst month | Demeaned Sh | Extra cost (bps/yr) | Gate |
|---|---|---|---|---|---|---|---|---|
| Base carry (no filter) | +0.406 | -32.7% | 222 | 3/3 | -17.4% | +0.075 | 0 | **FAILS** |
| Vol filter (a) | +0.202 | -44.6% | 230 | 2/3 | -17.4% | -0.064 | 11.0 | **FAILS** |
| Mom filter (b) | +0.381 | -28.1% | 225 | 3/3 | -9.9% | +0.043 | 10.5 | **FAILS** |
| Risk-off filter (c) | +0.294 | -30.8% | 156 | 3/3 | -11.9% | +0.020 | 9.4 | **FAILS** |

---

## Sub-period breakdown

**Base carry (no filter)**
- SP1 (2000-01–2008-10): Sharpe +0.757 (pos)
- SP2 (2008-11–2017-09): Sharpe +0.110 (pos)
- SP3 (2017-10–2026-08): Sharpe +0.350 (pos)

**Vol filter (a)**
- SP1 (2000-01–2008-10): Sharpe +0.546 (pos)
- SP2 (2008-11–2017-09): Sharpe -0.107 (neg)
- SP3 (2017-10–2026-08): Sharpe +0.167 (pos)

**Mom filter (b)**
- SP1 (2000-01–2008-10): Sharpe +0.809 (pos)
- SP2 (2008-11–2017-09): Sharpe +0.022 (pos)
- SP3 (2017-10–2026-08): Sharpe +0.250 (pos)

**Risk-off filter (c)**
- SP1 (2000-01–2008-10): Sharpe +0.614 (pos)
- SP2 (2008-11–2017-09): Sharpe +0.068 (pos)
- SP3 (2017-10–2026-08): Sharpe +0.217 (pos)

