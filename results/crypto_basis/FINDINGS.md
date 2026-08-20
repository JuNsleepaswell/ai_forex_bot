# Study 12 — Crypto Basis, Term Structure, and Liquidation Risk
Run date: 2026-08-20

## ETH yield reproduction check

Published ETH net yield on 150% capital: 9.1%
Reproduced: 9.1%  tolerance ±0.1%  Status: OK

## Pre-committed gates (6 total; pipeline total 42 → 48)

| Gate | Description | Threshold | Arm | Achieved | Verdict |
|------|-------------|-----------|-----|----------|---------|
| A1 | Net yield on realistic capital | ≥ 8% | BTC Arm A | 4.89% | FAIL |
| A2 | Zero MM breaches (ext. cash) | 0 | BTC Arm A | 35 breaches | FAIL |
| A3 | No negative calendar year | ≥ 0%/yr | BTC Arm A | 0.29% worst | PASS |
| B1 | Net annualised basis yield | ≥ 8% | BTC Arm B | 8.38% [marginal-pass] | PASS |
| B2 | Rolls positive | ≥ 75% | BTC Arm B | 77.27% [marginal-pass] | PASS |
| B3 | No negative calendar year | ≥ 0%/yr | BTC Arm B | 1.16% [marginal-pass] | PASS |

## Arm A — Perp carry stress test

### BTC

**Yield on three capital bases (Case A — funding withdrawn):**

| Capital base | Description | Net yield/yr |
|---|---|---|
| Notional (100%) | 1 unit of spot only | +11.43% |
| 150% capital | Published basis (100% spot + 50% perp margin) | +7.62% |
| Realistic (233.9%) | 150% + peak margin-shortfall reserve (83.87%) | +4.89% |

**Gate A1:** 4.89% on realistic capital vs gate ≥ 8% → **FAIL**

**Gate A2:** 35 maintenance-margin breaches requiring external cash (pre-committed single-entry lifecycle) → **FAIL**

  Three separate quantities (never conflated):
  1. **RESERVE** (peak outstanding external cash): 83.87% of notional — this defines the additional capital required.
  2. **Cumulative injections** (flow, not capital): 274.15% of notional — the running sum of all injection events (inflated when injections are not credited; see Bug #21).
  3. **Breach events**: 35 separate intraday margin calls.

**Gate A3:** worst calendar year 0.29% (net/realistic-capital) vs gate ≥ 0% → **PASS**
*(A3 evaluates net/realistic-capital, not net/notional; see annual table below for net/notional breakdown.)*

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 2  |  Cumulative injections (flow): 28.98%  (vs Case A: 35 breaches, 274.15%)

**Monthly re-margin lifecycle (co-equal result — post-hoc disclosure):**

> This lifecycle was elevated to prominence after the single-entry result was known.
> The pre-committed gate basis is single-entry. Gate A2 verdict above stands.
> Monthly re-margin is reported here as a co-equal sensitivity with identical disclosure
> language to Experiment 4b in the execution study.

  Emergency breaches (single entry): **35**  |  Emergency breaches (monthly re-margin): **0**
  Peak outstanding RESERVE (monthly): 0.00%  |  Cumulative injections (monthly): 0.00%
  Planned monthly top-up cost: 0.00% over 0 months

**Holding-period sweep (cost drag sensitivity):**

| Hold | Ann. cost drag | Net/notional | Net/150% | Net/realistic | A1 gate |
|---|---|---|---|---|---|
| 3-month | +1.76% | +10.11% | +6.74% | +4.32% | FAIL |
| 6-month | +0.88% | +10.99% | +7.32% | +4.70% | FAIL |
| 1-year | +0.44% | +11.43% | +7.62% | +4.89% | FAIL |
| 2-year | +0.22% | +11.65% | +7.76% | +4.98% | FAIL |

Pre-committed interpretation: gate fails at all hold periods.

**Event studies:**

| Window | Funding earned | Worst adverse move | Margin ratio at worst | Ext. cash needed (naive) |
|---|---|---|---|---|
| March 2020 crash | -0.53% | 7.79% | 0.392 | none |
| LUNA collapse | +0.47% | 6.36% | 0.410 | none |
| 3AC / Celsius | +0.27% | 0.57% | 0.491 | none |
| FTX contagion | -0.17% | 4.83% | 0.431 | none |
| Large move 2021-02-08 (+20.6%) | +0.37% | 20.62% | 0.244 | none |

Note: 'naive' = no prior transfers applied; real position with daily top-ups from spot gains may fare better. See margin-path model for full account.

**Annual gross yield and net yield (Case A):**

> **Table shows net/notional** (per unit of spot).  Gate A3 evaluates
> net/realistic-capital (÷ 233.9%), not net/notional.
> Worst year on realistic-capital basis: 0.29%.

| Year | Gross yield | Cost drag | Net/notional | Net/realistic-cap | Negative (real-cap)? |
|---|---|---|---|---|---|
| 2020 | +17.24% | -0.44% | +16.80% | +7.18% | no |
| 2021 | +30.61% | -0.44% | +30.17% | +12.90% | no |
| 2022 | +4.16% | -0.44% | +3.72% | +1.59% | no |
| 2023 | +7.87% | -0.44% | +7.43% | +3.18% | no |
| 2024 | +11.96% | -0.44% | +11.52% | +4.92% | no |
| 2025 | +5.13% | -0.44% | +4.69% | +2.00% | no |
| 2026 | +1.12% | -0.44% | +0.68% | +0.29% | no |

### ETH

**Yield on three capital bases (Case A — funding withdrawn):**

| Capital base | Description | Net yield/yr |
|---|---|---|
| Notional (100%) | 1 unit of spot only | +13.63% |
| 150% capital | Published basis (100% spot + 50% perp margin) | +9.08% |
| Realistic (504.8%) | 150% + peak margin-shortfall reserve (354.83%) | +2.70% |

**Gate A1:** 2.70% on realistic capital vs gate ≥ 8% → **FAIL**

**Gate A2:** 146 maintenance-margin breaches requiring external cash (pre-committed single-entry lifecycle) → **FAIL**

  Three separate quantities (never conflated):
  1. **RESERVE** (peak outstanding external cash): 354.83% of notional — this defines the additional capital required.
  2. **Cumulative injections** (flow, not capital): 2628.74% of notional — the running sum of all injection events (inflated when injections are not credited; see Bug #21).
  3. **Breach events**: 146 separate intraday margin calls.

**Gate A3:** worst calendar year 0.02% (net/realistic-capital) vs gate ≥ 0% → **PASS**
*(A3 evaluates net/realistic-capital, not net/notional; see annual table below for net/notional breakdown.)*

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 71  |  Cumulative injections (flow): 1387.25%  (vs Case A: 146 breaches, 2628.74%)

**Monthly re-margin lifecycle (co-equal result — post-hoc disclosure):**

> This lifecycle was elevated to prominence after the single-entry result was known.
> The pre-committed gate basis is single-entry. Gate A2 verdict above stands.
> Monthly re-margin is reported here as a co-equal sensitivity with identical disclosure
> language to Experiment 4b in the execution study.

  Emergency breaches (single entry): **146**  |  Emergency breaches (monthly re-margin): **0**
  Peak outstanding RESERVE (monthly): 0.00%  |  Cumulative injections (monthly): 0.00%
  Planned monthly top-up cost: 0.00% over 0 months

**Holding-period sweep (cost drag sensitivity):**

| Hold | Ann. cost drag | Net/notional | Net/150% | Net/realistic | A1 gate |
|---|---|---|---|---|---|
| 3-month | +1.76% | +12.31% | +8.20% | +2.44% | FAIL |
| 6-month | +0.88% | +13.19% | +8.79% | +2.61% | FAIL |
| 1-year | +0.44% | +13.63% | +9.08% | +2.70% | FAIL |
| 2-year | +0.22% | +13.85% | +9.23% | +2.74% | FAIL |

Pre-committed interpretation: gate fails at all hold periods.

**Event studies:**

| Window | Funding earned | Worst adverse move | Margin ratio at worst | Ext. cash needed (naive) |
|---|---|---|---|---|
| March 2020 crash | +1.00% | 15.94% | 0.294 | none |
| LUNA collapse | +0.25% | 8.77% | 0.379 | none |
| 3AC / Celsius | -0.04% | 1.58% | 0.477 | none |
| FTX contagion | -0.23% | 6.82% | 0.404 | none |
| Large move 2020-04-06 (+20.5%) | +0.02% | 20.54% | 0.244 | none |
| Large move 2021-01-03 (+30.6%) | +0.31% | 30.55% | 0.149 | none |
| Large move 2021-05-20 (+22.6%) | +0.03% | 22.60% | 0.224 | none |
| Large move 2021-05-24 (+27.6%) | +0.03% | 27.59% | 0.176 | none |
| Large move 2024-05-20 (+20.3%) | +0.02% | 20.28% | 0.247 | none |

Note: 'naive' = no prior transfers applied; real position with daily top-ups from spot gains may fare better. See margin-path model for full account.

**Annual gross yield and net yield (Case A):**

> **Table shows net/notional** (per unit of spot).  Gate A3 evaluates
> net/realistic-capital (÷ 504.8%), not net/notional.
> Worst year on realistic-capital basis: 0.02%.

| Year | Gross yield | Cost drag | Net/notional | Net/realistic-cap | Negative (real-cap)? |
|---|---|---|---|---|---|
| 2020 | +27.49% | -0.44% | +27.05% | +5.36% | no |
| 2021 | +37.54% | -0.44% | +37.10% | +7.35% | no |
| 2022 | +0.79% | -0.44% | +0.35% | +0.07% | no |
| 2023 | +8.26% | -0.44% | +7.82% | +1.55% | no |
| 2024 | +13.00% | -0.44% | +12.56% | +2.49% | no |
| 2025 | +4.93% | -0.44% | +4.49% | +0.89% | no |
| 2026 | +0.56% | -0.44% | +0.12% | +0.02% | no |

### SOL

**Yield on three capital bases (Case A — funding withdrawn):**

| Capital base | Description | Net yield/yr |
|---|---|---|
| Notional (100%) | 1 unit of spot only | -0.33% |
| 150% capital | Published basis (100% spot + 50% perp margin) | -0.22% |
| Realistic (774.7%) | 150% + peak margin-shortfall reserve (624.68%) | -0.04% |

**Gate A1:** -0.04% on realistic capital vs gate ≥ 8% → **FAIL**

**Gate A2:** 160 maintenance-margin breaches requiring external cash (pre-committed single-entry lifecycle) → **FAIL**

  Three separate quantities (never conflated):
  1. **RESERVE** (peak outstanding external cash): 624.68% of notional — this defines the additional capital required.
  2. **Cumulative injections** (flow, not capital): 6027.74% of notional — the running sum of all injection events (inflated when injections are not credited; see Bug #21).
  3. **Breach events**: 160 separate intraday margin calls.

**Gate A3:** worst calendar year -4.96% (net/realistic-capital) vs gate ≥ 0% → **FAIL**
*(A3 evaluates net/realistic-capital, not net/notional; see annual table below for net/notional breakdown.)*

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 142  |  Cumulative injections (flow): 5600.77%  (vs Case A: 160 breaches, 6027.74%)

**Monthly re-margin lifecycle (co-equal result — post-hoc disclosure):**

> This lifecycle was elevated to prominence after the single-entry result was known.
> The pre-committed gate basis is single-entry. Gate A2 verdict above stands.
> Monthly re-margin is reported here as a co-equal sensitivity with identical disclosure
> language to Experiment 4b in the execution study.

  Emergency breaches (single entry): **160**  |  Emergency breaches (monthly re-margin): **0**
  Peak outstanding RESERVE (monthly): 0.00%  |  Cumulative injections (monthly): 0.00%
  Planned monthly top-up cost: 0.00% over 0 months

**Holding-period sweep (cost drag sensitivity):**

| Hold | Ann. cost drag | Net/notional | Net/150% | Net/realistic | A1 gate |
|---|---|---|---|---|---|
| 3-month | +1.76% | -1.65% | -1.10% | -0.21% | FAIL |
| 6-month | +0.88% | -0.77% | -0.51% | -0.10% | FAIL |
| 1-year | +0.44% | -0.33% | -0.22% | -0.04% | FAIL |
| 2-year | +0.22% | -0.11% | -0.07% | -0.01% | FAIL |

Pre-committed interpretation: gate fails at all hold periods.

**Annual gross yield and net yield (Case A):**

> **Table shows net/notional** (per unit of spot).  Gate A3 evaluates
> net/realistic-capital (÷ 774.7%), not net/notional.
> Worst year on realistic-capital basis: -4.96%.

| Year | Gross yield | Cost drag | Net/notional | Net/realistic-cap | Negative (real-cap)? |
|---|---|---|---|---|---|
| 2020 | -3.75% | -0.44% | -4.19% | -0.54% ! | YES |
| 2021 | +28.59% | -0.44% | +28.15% | +3.63% | no |
| 2022 | -38.00% | -0.44% | -38.44% | -4.96% ! | YES |
| 2023 | +1.30% | -0.44% | +0.86% | +0.11% | no |
| 2024 | +13.66% | -0.44% | +13.22% | +1.71% | no |
| 2025 | +0.35% | -0.44% | -0.09% | -0.01% ! | YES |
| 2026 | -1.51% | -0.44% | -1.95% | -0.25% ! | YES |

### BNB

**Yield on three capital bases (Case A — funding withdrawn):**

| Capital base | Description | Net yield/yr |
|---|---|---|
| Notional (100%) | 1 unit of spot only | -0.60% |
| 150% capital | Published basis (100% spot + 50% perp margin) | -0.40% |
| Realistic (943.6%) | 150% + peak margin-shortfall reserve (793.61%) | -0.06% |

**Gate A1:** -0.06% on realistic capital vs gate ≥ 8% → **FAIL**

**Gate A2:** 100 maintenance-margin breaches requiring external cash (pre-committed single-entry lifecycle) → **FAIL**

  Three separate quantities (never conflated):
  1. **RESERVE** (peak outstanding external cash): 793.61% of notional — this defines the additional capital required.
  2. **Cumulative injections** (flow, not capital): 3514.41% of notional — the running sum of all injection events (inflated when injections are not credited; see Bug #21).
  3. **Breach events**: 100 separate intraday margin calls.

**Gate A3:** worst calendar year -1.38% (net/realistic-capital) vs gate ≥ 0% → **FAIL**
*(A3 evaluates net/realistic-capital, not net/notional; see annual table below for net/notional breakdown.)*

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 86  |  Cumulative injections (flow): 3252.13%  (vs Case A: 100 breaches, 3514.41%)

**Monthly re-margin lifecycle (co-equal result — post-hoc disclosure):**

> This lifecycle was elevated to prominence after the single-entry result was known.
> The pre-committed gate basis is single-entry. Gate A2 verdict above stands.
> Monthly re-margin is reported here as a co-equal sensitivity with identical disclosure
> language to Experiment 4b in the execution study.

  Emergency breaches (single entry): **100**  |  Emergency breaches (monthly re-margin): **3**
  Peak outstanding RESERVE (monthly): 495.54%  |  Cumulative injections (monthly): 495.54%
  Planned monthly top-up cost: 0.00% over 0 months

**Holding-period sweep (cost drag sensitivity):**

| Hold | Ann. cost drag | Net/notional | Net/150% | Net/realistic | A1 gate |
|---|---|---|---|---|---|
| 3-month | +1.76% | -1.92% | -1.28% | -0.20% | FAIL |
| 6-month | +0.88% | -1.04% | -0.69% | -0.11% | FAIL |
| 1-year | +0.44% | -0.60% | -0.40% | -0.06% | FAIL |
| 2-year | +0.22% | -0.38% | -0.25% | -0.04% | FAIL |

Pre-committed interpretation: gate fails at all hold periods.

**Annual gross yield and net yield (Case A):**

> **Table shows net/notional** (per unit of spot).  Gate A3 evaluates
> net/realistic-capital (÷ 943.6%), not net/notional.
> Worst year on realistic-capital basis: -1.38%.

| Year | Gross yield | Cost drag | Net/notional | Net/realistic-cap | Negative (real-cap)? |
|---|---|---|---|---|---|
| 2020 | +2.26% | -0.44% | +1.82% | +0.19% | no |
| 2021 | +21.72% | -0.44% | +21.28% | +2.25% | no |
| 2022 | -12.62% | -0.44% | -13.06% | -1.38% ! | YES |
| 2023 | -8.35% | -0.44% | -8.79% | -0.93% ! | YES |
| 2024 | -3.33% | -0.44% | -3.77% | -0.40% ! | YES |
| 2025 | -2.08% | -0.44% | -2.52% | -0.27% ! | YES |
| 2026 | +1.40% | -0.44% | +0.96% | +0.10% | no |

### XRP

**Yield on three capital bases (Case A — funding withdrawn):**

| Capital base | Description | Net yield/yr |
|---|---|---|
| Notional (100%) | 1 unit of spot only | +14.40% |
| 150% capital | Published basis (100% spot + 50% perp margin) | +9.60% |
| Realistic (408.1%) | 150% + peak margin-shortfall reserve (258.06%) | +3.53% |

**Gate A1:** 3.53% on realistic capital vs gate ≥ 8% → **FAIL**

**Gate A2:** 35 maintenance-margin breaches requiring external cash (pre-committed single-entry lifecycle) → **FAIL**

  Three separate quantities (never conflated):
  1. **RESERVE** (peak outstanding external cash): 258.06% of notional — this defines the additional capital required.
  2. **Cumulative injections** (flow, not capital): 718.86% of notional — the running sum of all injection events (inflated when injections are not credited; see Bug #21).
  3. **Breach events**: 35 separate intraday margin calls.

**Gate A3:** worst calendar year -0.34% (net/realistic-capital) vs gate ≥ 0% → **FAIL**
*(A3 evaluates net/realistic-capital, not net/notional; see annual table below for net/notional breakdown.)*

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 19  |  Cumulative injections (flow): 415.38%  (vs Case A: 35 breaches, 718.86%)

**Monthly re-margin lifecycle (co-equal result — post-hoc disclosure):**

> This lifecycle was elevated to prominence after the single-entry result was known.
> The pre-committed gate basis is single-entry. Gate A2 verdict above stands.
> Monthly re-margin is reported here as a co-equal sensitivity with identical disclosure
> language to Experiment 4b in the execution study.

  Emergency breaches (single entry): **35**  |  Emergency breaches (monthly re-margin): **0**
  Peak outstanding RESERVE (monthly): 0.00%  |  Cumulative injections (monthly): 0.00%
  Planned monthly top-up cost: 0.00% over 0 months

**Holding-period sweep (cost drag sensitivity):**

| Hold | Ann. cost drag | Net/notional | Net/150% | Net/realistic | A1 gate |
|---|---|---|---|---|---|
| 3-month | +1.76% | +13.08% | +8.72% | +3.21% | FAIL |
| 6-month | +0.88% | +13.96% | +9.31% | +3.42% | FAIL |
| 1-year | +0.44% | +14.40% | +9.60% | +3.53% | FAIL |
| 2-year | +0.22% | +14.62% | +9.75% | +3.58% | FAIL |

Pre-committed interpretation: gate fails at all hold periods.

**Annual gross yield and net yield (Case A):**

> **Table shows net/notional** (per unit of spot).  Gate A3 evaluates
> net/realistic-capital (÷ 408.1%), not net/notional.
> Worst year on realistic-capital basis: -0.34%.

| Year | Gross yield | Cost drag | Net/notional | Net/realistic-cap | Negative (real-cap)? |
|---|---|---|---|---|---|
| 2020 | +24.30% | -0.44% | +23.86% | +5.85% | no |
| 2021 | +48.14% | -0.44% | +47.70% | +11.69% | no |
| 2022 | +0.01% | -0.44% | -0.43% | -0.10% ! | YES |
| 2023 | +8.20% | -0.44% | +7.76% | +1.90% | no |
| 2024 | +14.23% | -0.44% | +13.79% | +3.38% | no |
| 2025 | +3.53% | -0.44% | +3.09% | +0.76% | no |
| 2026 | -0.93% | -0.44% | -1.37% | -0.34% ! | YES |

### AVAX

**Yield on three capital bases (Case A — funding withdrawn):**

| Capital base | Description | Net yield/yr |
|---|---|---|
| Notional (100%) | 1 unit of spot only | +6.47% |
| 150% capital | Published basis (100% spot + 50% perp margin) | +4.31% |
| Realistic (687.7%) | 150% + peak margin-shortfall reserve (537.69%) | +0.94% |

**Gate A1:** 0.94% on realistic capital vs gate ≥ 8% → **FAIL**

**Gate A2:** 105 maintenance-margin breaches requiring external cash (pre-committed single-entry lifecycle) → **FAIL**

  Three separate quantities (never conflated):
  1. **RESERVE** (peak outstanding external cash): 537.69% of notional — this defines the additional capital required.
  2. **Cumulative injections** (flow, not capital): 2769.32% of notional — the running sum of all injection events (inflated when injections are not credited; see Bug #21).
  3. **Breach events**: 105 separate intraday margin calls.

**Gate A3:** worst calendar year -0.82% (net/realistic-capital) vs gate ≥ 0% → **FAIL**
*(A3 evaluates net/realistic-capital, not net/notional; see annual table below for net/notional breakdown.)*

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 92  |  Cumulative injections (flow): 2442.79%  (vs Case A: 105 breaches, 2769.32%)

**Monthly re-margin lifecycle (co-equal result — post-hoc disclosure):**

> This lifecycle was elevated to prominence after the single-entry result was known.
> The pre-committed gate basis is single-entry. Gate A2 verdict above stands.
> Monthly re-margin is reported here as a co-equal sensitivity with identical disclosure
> language to Experiment 4b in the execution study.

  Emergency breaches (single entry): **105**  |  Emergency breaches (monthly re-margin): **6**
  Peak outstanding RESERVE (monthly): 309.66%  |  Cumulative injections (monthly): 312.55%
  Planned monthly top-up cost: 0.00% over 0 months

**Holding-period sweep (cost drag sensitivity):**

| Hold | Ann. cost drag | Net/notional | Net/150% | Net/realistic | A1 gate |
|---|---|---|---|---|---|
| 3-month | +1.76% | +5.15% | +3.43% | +0.75% | FAIL |
| 6-month | +0.88% | +6.03% | +4.02% | +0.88% | FAIL |
| 1-year | +0.44% | +6.47% | +4.31% | +0.94% | FAIL |
| 2-year | +0.22% | +6.69% | +4.46% | +0.97% | FAIL |

Pre-committed interpretation: gate fails at all hold periods.

**Annual gross yield and net yield (Case A):**

> **Table shows net/notional** (per unit of spot).  Gate A3 evaluates
> net/realistic-capital (÷ 687.7%), not net/notional.
> Worst year on realistic-capital basis: -0.82%.

| Year | Gross yield | Cost drag | Net/notional | Net/realistic-cap | Negative (real-cap)? |
|---|---|---|---|---|---|
| 2020 | -3.48% | -0.44% | -3.92% | -0.57% ! | YES |
| 2021 | +31.05% | -0.44% | +30.61% | +4.45% | no |
| 2022 | -5.18% | -0.44% | -5.62% | -0.82% ! | YES |
| 2023 | +7.45% | -0.44% | +7.01% | +1.02% | no |
| 2024 | +10.56% | -0.44% | +10.12% | +1.47% | no |
| 2025 | +0.11% | -0.44% | -0.33% | -0.05% ! | YES |
| 2026 | -0.09% | -0.44% | -0.53% | -0.08% ! | YES |

## Structural finding: vanishing intraday buffer

Initial margin is fixed in **entry-price terms** while notional grows with spot price.
The unprotected intraday buffer (margin headroom before liquidation) is approximately:

```
Intraday buffer ≈ PERP_MARGIN × P0 / Pt_current
```

At entry (Pt = P0): buffer = PERP_MARGIN (50% of initial notional).  
After a 20× price move (Pt = 20 × P0): buffer ≈ 50% / 20 = 2.5% of *current* notional.  
Any intraday adverse move beyond 2.5% from the prior close triggers a margin call before
the daily spot-gain transfer can land.

**Why this matters:** The delta-neutral position is economically hedged at all times — long spot
exactly offsets short perp.  But the hedge lives in the *spot wallet*, while the margin call
lands in the *futures wallet*.  Spot gains are only transferred daily (at close), so the futures
wallet is unprotected against intraday moves larger than the residual buffer.  The strategy is
delta-neutral in P&L terms yet margin-fragile in settlement terms.

**Operational implication:** Portfolio-margin arrangements (where spot and perp share a common
equity pool) or periodic position re-entry (e.g. monthly re-margin) mitigate this structural
property.  Neither is available in the pre-committed single-entry lifecycle.

## Arm B — Quarterly calendar basis

Capital structure: 100% spot + 50% quarterly-futures margin = 150% of notional.
Cost: RT_COST (0.44%) charged once per quarterly roll (not amortised).
Comparison with Arm A is on matched 150% capital base.

### BTC

- Contracts analysed: 22
- Average annualised net yield on 150% capital: +8.38%
- Fraction of rolls settling positive (net of cost): 77.27%
- Worst calendar year: 1.16%
- Margin liquidation events (naive — no prior transfers): 6

**Gate B1:** 8.38% [marginal-pass] vs gate ≥ 8% → **PASS**

**Gate B2:** 77.27% [marginal-pass] positive rolls vs gate ≥ 75% → **PASS**

**Gate B3:** worst year 1.16% [marginal-pass] vs gate ≥ 0% → **PASS**


> **Sample limitation:** 22 rolls, sample starts Q3 2020; no March 2020 data
> (first two contracts returned no data and were skipped). **This is the most
> marginal pass in the pipeline and should not be treated as deployable on this sample.**

**Roll-by-roll detail:**

| Quarter | Days | Locked basis (ann.) | Realised (ann.) | Net (ann.) | Positive? |
|---|---|---|---|---|---|
| 2021Q1 | 51 | -17.10% | +32.48% | +29.33% | yes |
| 2021Q2 | 101 | +1.23% | -12.30% | -13.89% | no |
| 2021Q3 | 98 | +32.93% | +16.87% | +15.23% | yes |
| 2021Q4 | 100 | +27.82% | +33.53% | +31.93% | yes |
| 2022Q1 | 91 | +18.34% | +21.75% | +19.99% | yes |
| 2022Q2 | 94 | +6.49% | +11.83% | +10.12% | yes |
| 2022Q3 | 102 | -15.08% | -18.59% | -20.16% | no |
| 2022Q4 | 98 | +7.68% | +8.33% | +6.70% | yes |
| 2023Q1 | 98 | -1.57% | +12.70% | +11.06% | yes |
| 2023Q2 | 95 | +8.36% | +7.30% | +5.61% | yes |
| 2023Q3 | 97 | +5.51% | +16.50% | +14.85% | yes |
| 2023Q4 | 120 | +6.58% | +5.52% | +4.18% | yes |
| 2024Q1 | 119 | -4.66% | -6.50% | -7.85% | no |
| 2024Q2 | 120 | +12.37% | +18.91% | +17.57% | yes |
| 2024Q3 | 118 | +13.39% | +15.36% | +14.00% | yes |
| 2024Q4 | 117 | +6.30% | +7.33% | +5.96% | yes |
| 2025Q1 | 117 | +17.98% | +45.25% | +43.87% | yes |
| 2025Q2 | 118 | -24.00% | -68.54% | -69.90% | no |
| 2025Q3 | 117 | +45.18% | -6.24% | -7.62% | no |
| 2025Q4 | 117 | +57.21% | +73.40% | +72.02% | yes |
| 2026Q1 | 117 | -6.01% | +75.05% | +73.68% | yes |
| 2026Q2 | 117 | -86.60% | +26.40% | +25.02% | yes |

**Annual net yield on 150% capital:**

| Year | Rolls | Net yield | Negative? |
|---|---|---|---|
| 2021 | 5 | +12.05% | no |
| 2022 | 4 | +1.16% | no |
| 2023 | 4 | +2.81% | no |
| 2024 | 4 | +17.52% | no |
| 2025 | 4 | +14.44% | no |
| 2026 | 1 | +5.35% | no |

### ETH

- Contracts analysed: 22
- Average annualised net yield on 150% capital: +9.21%
- Fraction of rolls settling positive (net of cost): 68.18%
- Worst calendar year: -5.61%
- Margin liquidation events (naive — no prior transfers): 8

**Gate B1:** 9.21% vs gate ≥ 8% → **PASS**

**Gate B2:** 68.18% positive rolls vs gate ≥ 75% → **FAIL**

**Gate B3:** worst year -5.61% vs gate ≥ 0% → **FAIL**

**Roll-by-roll detail:**

| Quarter | Days | Locked basis (ann.) | Realised (ann.) | Net (ann.) | Positive? |
|---|---|---|---|---|---|
| 2021Q1 | 50 | -16.76% | +19.05% | +15.84% | yes |
| 2021Q2 | 101 | +26.32% | +3.10% | +1.51% | yes |
| 2021Q3 | 98 | +40.19% | +5.25% | +3.61% | yes |
| 2021Q4 | 100 | -40.81% | -32.65% | -34.25% | no |
| 2022Q1 | 91 | -9.29% | -8.63% | -10.39% | no |
| 2022Q2 | 94 | +20.98% | +32.69% | +30.98% | yes |
| 2022Q3 | 102 | -16.16% | -25.23% | -26.81% | no |
| 2022Q4 | 98 | +2.09% | +2.98% | +1.34% | yes |
| 2023Q1 | 98 | -2.26% | +7.03% | +5.40% | yes |
| 2023Q2 | 95 | -1.12% | +8.34% | +6.65% | yes |
| 2023Q3 | 97 | +5.24% | +18.35% | +16.69% | yes |
| 2023Q4 | 120 | +6.11% | -6.67% | -8.00% | no |
| 2024Q1 | 119 | -8.87% | -14.93% | -16.28% | no |
| 2024Q2 | 120 | +9.98% | +9.37% | +8.03% | yes |
| 2024Q3 | 118 | +13.29% | +14.66% | +13.30% | yes |
| 2024Q4 | 117 | +3.85% | +11.71% | +10.34% | yes |
| 2025Q1 | 117 | +22.44% | +144.58% | +143.20% | yes |
| 2025Q2 | 118 | -97.07% | -14.05% | -15.41% | no |
| 2025Q3 | 117 | -70.50% | -124.64% | -126.01% | no |
| 2025Q4 | 117 | +106.66% | +141.41% | +140.04% | yes |
| 2026Q1 | 117 | -28.86% | +89.82% | +88.45% | yes |
| 2026Q2 | 117 | -127.05% | +37.91% | +36.54% | yes |

**Annual net yield on 150% capital:**

| Year | Rolls | Net yield | Negative? |
|---|---|---|---|
| 2021 | 5 | -5.61% | YES |
| 2022 | 4 | +1.53% | no |
| 2023 | 4 | -1.18% | YES |
| 2024 | 4 | +37.44% | no |
| 2025 | 4 | +18.58% | no |
| 2026 | 1 | +7.81% | no |

## Gate summary

| Gate | Threshold | Result | Verdict |
|---|---|---|---|
| A1 (BTC) | ≥ 8% realistic capital | 4.89% | FAIL |
| A2 (BTC) | 0 breaches | 35 | FAIL |
| A3 (BTC) | ≥ 0%/yr | 0.29% | PASS |
| A1 (ETH) | ≥ 8% realistic capital | 2.70% | FAIL |
| A2 (ETH) | 0 breaches | 146 | FAIL |
| A3 (ETH) | ≥ 0%/yr | 0.02% | PASS |
| A1 (SOL) | ≥ 8% realistic capital | -0.04% | FAIL |
| A2 (SOL) | 0 breaches | 160 | FAIL |
| A3 (SOL) | ≥ 0%/yr | -4.96% | FAIL |
| A1 (BNB) | ≥ 8% realistic capital | -0.06% | FAIL |
| A2 (BNB) | 0 breaches | 100 | FAIL |
| A3 (BNB) | ≥ 0%/yr | -1.38% | FAIL |
| A1 (XRP) | ≥ 8% realistic capital | 3.53% | FAIL |
| A2 (XRP) | 0 breaches | 35 | FAIL |
| A3 (XRP) | ≥ 0%/yr | -0.34% | FAIL |
| A1 (AVAX) | ≥ 8% realistic capital | 0.94% | FAIL |
| A2 (AVAX) | 0 breaches | 105 | FAIL |
| A3 (AVAX) | ≥ 0%/yr | -0.82% | FAIL |
| B1 (BTC) | ≥ 8% | 8.38% | PASS |
| B2 (BTC) | ≥ 75% | 77.27% | PASS |
| B3 (BTC) | ≥ 0%/yr | 1.16% | PASS |
| B1 (ETH) | ≥ 8% | 9.21% | PASS |
| B2 (ETH) | ≥ 75% | 68.18% | FAIL |
| B3 (ETH) | ≥ 0%/yr | -5.61% | FAIL |

## Limitations

1. **Exchange and counterparty risk cannot be backtested.** Binance solvency, withdrawal freezes, and forced deleveraging are the reason this yield exists, and no historical simulation captures them. FTX (November 2022) is the relevant reference case for what the unmodelled tail looks like. This is the primary limitation, not a footnote.
2. **Survivorship in the instrument set.** `INSTRUMENTS` are tokens that still trade today. Tokens that delisted or collapsed are absent, and their funding rates were often highest right before delisting.
3. **Execution assumed at taker rates with fixed slippage (0.22% entry, same exit). No order-book depth modelling. Fill-size assumed small relative to venue depth.
4. **Margin top-ups assumed available and timely.** Real margin calls arrive during the market conditions when moving capital is hardest. The daily-close transfer model understates execution difficulty relative to real-time liquidation.
5. **Intraday resolution limit.** Hourly OHLCV highs are used for the breach check. Sub-hourly spikes that resolve within a candle are not captured.
6. **Arm B data starts ~2020-09 for UM quarterly contracts.** The March 2020 stress event is absent from the Arm B sample — it was not available, not avoided.
7. **Realistic-capital RESERVE is backward-looking.** It equals the historical peak outstanding external-cash balance (peak running balance of injected-but-not-yet-recovered external capital), not a forward-looking risk budget. The yield on realistic capital is therefore optimistic; the 2× RESERVE figure is less so.

