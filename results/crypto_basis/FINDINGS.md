# Study 12 — Crypto Basis, Term Structure, and Liquidation Risk
Run date: 2026-08-20

## ETH yield reproduction check

Published ETH net yield on 150% capital: 9.1%
Reproduced: 9.1%  tolerance ±0.1%  Status: OK

## Pre-committed gates (6 total; pipeline total 42 → 48)

| Gate | Description | Threshold | Arm | Achieved | Verdict |
|------|-------------|-----------|-----|----------|---------|
| A1 | Net yield on realistic capital | ≥ 8% | BTC Arm A | 4.89% | FAIL |
| A2 | Zero MM breaches (ext. cash) | 0 | BTC Arm A | 90 breaches | FAIL |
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

**Gate A2:** 90 maintenance-margin breaches requiring external cash → **FAIL**
  Total external cash required: 1210.83% of notional.  Peak single event: 83.87%.

**Gate A3:** worst calendar year 0.29% vs gate ≥ 0% → **PASS**

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 2  |  External cash required: 28.98% of notional  (vs Case A: 90 breaches, 1210.83%)

**Sensitivity — monthly re-margin:**

  Top-up events: 35  |  Total additional capital: 1421.96% of notional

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

**Annual gross yield and net on notional (Case A):**

| Year | Gross yield | Cost drag | Net/notional | Negative? |
|---|---|---|---|---|
| 2020 | +17.24% | -0.44% | +16.80% | no |
| 2021 | +30.61% | -0.44% | +30.17% | no |
| 2022 | +4.16% | -0.44% | +3.72% | no |
| 2023 | +7.87% | -0.44% | +7.43% | no |
| 2024 | +11.96% | -0.44% | +11.52% | no |
| 2025 | +5.13% | -0.44% | +4.69% | no |
| 2026 | +1.12% | -0.44% | +0.68% | no |

### ETH

**Yield on three capital bases (Case A — funding withdrawn):**

| Capital base | Description | Net yield/yr |
|---|---|---|
| Notional (100%) | 1 unit of spot only | +13.63% |
| 150% capital | Published basis (100% spot + 50% perp margin) | +9.08% |
| Realistic (504.8%) | 150% + peak margin-shortfall reserve (354.83%) | +2.70% |

**Gate A1:** 2.70% on realistic capital vs gate ≥ 8% → **FAIL**

**Gate A2:** 439 maintenance-margin breaches requiring external cash → **FAIL**
  Total external cash required: 23847.10% of notional.  Peak single event: 354.83%.

**Gate A3:** worst calendar year 0.02% vs gate ≥ 0% → **PASS**

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 176  |  External cash required: 9310.14% of notional  (vs Case A: 439 breaches, 23847.10%)

**Sensitivity — monthly re-margin:**

  Top-up events: 37  |  Total additional capital: 4576.13% of notional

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

**Annual gross yield and net on notional (Case A):**

| Year | Gross yield | Cost drag | Net/notional | Negative? |
|---|---|---|---|---|
| 2020 | +27.49% | -0.44% | +27.05% | no |
| 2021 | +37.54% | -0.44% | +37.10% | no |
| 2022 | +0.79% | -0.44% | +0.35% | no |
| 2023 | +8.26% | -0.44% | +7.82% | no |
| 2024 | +13.00% | -0.44% | +12.56% | no |
| 2025 | +4.93% | -0.44% | +4.49% | no |
| 2026 | +0.56% | -0.44% | +0.12% | no |

### SOL

**Yield on three capital bases (Case A — funding withdrawn):**

| Capital base | Description | Net yield/yr |
|---|---|---|
| Notional (100%) | 1 unit of spot only | -0.33% |
| 150% capital | Published basis (100% spot + 50% perp margin) | -0.22% |
| Realistic (774.7%) | 150% + peak margin-shortfall reserve (624.68%) | -0.04% |

**Gate A1:** -0.04% on realistic capital vs gate ≥ 8% → **FAIL**

**Gate A2:** 559 maintenance-margin breaches requiring external cash → **FAIL**
  Total external cash required: 78665.89% of notional.  Peak single event: 624.68%.

**Gate A3:** worst calendar year -4.96% vs gate ≥ 0% → **FAIL**

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 493  |  External cash required: 69618.09% of notional  (vs Case A: 559 breaches, 78665.89%)

**Sensitivity — monthly re-margin:**

  Top-up events: 29  |  Total additional capital: 6542.17% of notional

**Holding-period sweep (cost drag sensitivity):**

| Hold | Ann. cost drag | Net/notional | Net/150% | Net/realistic | A1 gate |
|---|---|---|---|---|---|
| 3-month | +1.76% | -1.65% | -1.10% | -0.21% | FAIL |
| 6-month | +0.88% | -0.77% | -0.51% | -0.10% | FAIL |
| 1-year | +0.44% | -0.33% | -0.22% | -0.04% | FAIL |
| 2-year | +0.22% | -0.11% | -0.07% | -0.01% | FAIL |

Pre-committed interpretation: gate fails at all hold periods.

**Annual gross yield and net on notional (Case A):**

| Year | Gross yield | Cost drag | Net/notional | Negative? |
|---|---|---|---|---|
| 2020 | -3.75% | -0.44% | -4.19% ! | YES |
| 2021 | +28.59% | -0.44% | +28.15% | no |
| 2022 | -38.00% | -0.44% | -38.44% ! | YES |
| 2023 | +1.30% | -0.44% | +0.86% | no |
| 2024 | +13.66% | -0.44% | +13.22% | no |
| 2025 | +0.35% | -0.44% | -0.09% ! | YES |
| 2026 | -1.51% | -0.44% | -1.95% ! | YES |

### BNB

**Yield on three capital bases (Case A — funding withdrawn):**

| Capital base | Description | Net yield/yr |
|---|---|---|
| Notional (100%) | 1 unit of spot only | -0.60% |
| 150% capital | Published basis (100% spot + 50% perp margin) | -0.40% |
| Realistic (943.6%) | 150% + peak margin-shortfall reserve (793.61%) | -0.06% |

**Gate A1:** -0.06% on realistic capital vs gate ≥ 8% → **FAIL**

**Gate A2:** 399 maintenance-margin breaches requiring external cash → **FAIL**
  Total external cash required: 46169.56% of notional.  Peak single event: 793.61%.

**Gate A3:** worst calendar year -1.38% vs gate ≥ 0% → **FAIL**

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 356  |  External cash required: 40821.86% of notional  (vs Case A: 399 breaches, 46169.56%)

**Sensitivity — monthly re-margin:**

  Top-up events: 35  |  Total additional capital: 5078.39% of notional

**Holding-period sweep (cost drag sensitivity):**

| Hold | Ann. cost drag | Net/notional | Net/150% | Net/realistic | A1 gate |
|---|---|---|---|---|---|
| 3-month | +1.76% | -1.92% | -1.28% | -0.20% | FAIL |
| 6-month | +0.88% | -1.04% | -0.69% | -0.11% | FAIL |
| 1-year | +0.44% | -0.60% | -0.40% | -0.06% | FAIL |
| 2-year | +0.22% | -0.38% | -0.25% | -0.04% | FAIL |

Pre-committed interpretation: gate fails at all hold periods.

**Annual gross yield and net on notional (Case A):**

| Year | Gross yield | Cost drag | Net/notional | Negative? |
|---|---|---|---|---|
| 2020 | +2.26% | -0.44% | +1.82% | no |
| 2021 | +21.72% | -0.44% | +21.28% | no |
| 2022 | -12.62% | -0.44% | -13.06% ! | YES |
| 2023 | -8.35% | -0.44% | -8.79% ! | YES |
| 2024 | -3.33% | -0.44% | -3.77% ! | YES |
| 2025 | -2.08% | -0.44% | -2.52% ! | YES |
| 2026 | +1.40% | -0.44% | +0.96% | no |

### XRP

**Yield on three capital bases (Case A — funding withdrawn):**

| Capital base | Description | Net yield/yr |
|---|---|---|
| Notional (100%) | 1 unit of spot only | +14.40% |
| 150% capital | Published basis (100% spot + 50% perp margin) | +9.60% |
| Realistic (408.1%) | 150% + peak margin-shortfall reserve (258.06%) | +3.53% |

**Gate A1:** 3.53% on realistic capital vs gate ≥ 8% → **FAIL**

**Gate A2:** 111 maintenance-margin breaches requiring external cash → **FAIL**
  Total external cash required: 6973.23% of notional.  Peak single event: 258.06%.

**Gate A3:** worst calendar year -0.34% vs gate ≥ 0% → **FAIL**

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 41  |  External cash required: 2450.14% of notional  (vs Case A: 111 breaches, 6973.23%)

**Sensitivity — monthly re-margin:**

  Top-up events: 30  |  Total additional capital: 1460.20% of notional

**Holding-period sweep (cost drag sensitivity):**

| Hold | Ann. cost drag | Net/notional | Net/150% | Net/realistic | A1 gate |
|---|---|---|---|---|---|
| 3-month | +1.76% | +13.08% | +8.72% | +3.21% | FAIL |
| 6-month | +0.88% | +13.96% | +9.31% | +3.42% | FAIL |
| 1-year | +0.44% | +14.40% | +9.60% | +3.53% | FAIL |
| 2-year | +0.22% | +14.62% | +9.75% | +3.58% | FAIL |

Pre-committed interpretation: gate fails at all hold periods.

**Annual gross yield and net on notional (Case A):**

| Year | Gross yield | Cost drag | Net/notional | Negative? |
|---|---|---|---|---|
| 2020 | +24.30% | -0.44% | +23.86% | no |
| 2021 | +48.14% | -0.44% | +47.70% | no |
| 2022 | +0.01% | -0.44% | -0.43% ! | YES |
| 2023 | +8.20% | -0.44% | +7.76% | no |
| 2024 | +14.23% | -0.44% | +13.79% | no |
| 2025 | +3.53% | -0.44% | +3.09% | no |
| 2026 | -0.93% | -0.44% | -1.37% ! | YES |

### AVAX

**Yield on three capital bases (Case A — funding withdrawn):**

| Capital base | Description | Net yield/yr |
|---|---|---|
| Notional (100%) | 1 unit of spot only | +6.47% |
| 150% capital | Published basis (100% spot + 50% perp margin) | +4.31% |
| Realistic (687.7%) | 150% + peak margin-shortfall reserve (537.69%) | +0.94% |

**Gate A1:** 0.94% on realistic capital vs gate ≥ 8% → **FAIL**

**Gate A2:** 334 maintenance-margin breaches requiring external cash → **FAIL**
  Total external cash required: 33811.91% of notional.  Peak single event: 537.69%.

**Gate A3:** worst calendar year -0.82% vs gate ≥ 0% → **FAIL**

**Sensitivity — Case B (funding retained in margin):**

  Margin breaches: 282  |  External cash required: 28624.65% of notional  (vs Case A: 334 breaches, 33811.91%)

**Sensitivity — monthly re-margin:**

  Top-up events: 23  |  Total additional capital: 2707.50% of notional

**Holding-period sweep (cost drag sensitivity):**

| Hold | Ann. cost drag | Net/notional | Net/150% | Net/realistic | A1 gate |
|---|---|---|---|---|---|
| 3-month | +1.76% | +5.15% | +3.43% | +0.75% | FAIL |
| 6-month | +0.88% | +6.03% | +4.02% | +0.88% | FAIL |
| 1-year | +0.44% | +6.47% | +4.31% | +0.94% | FAIL |
| 2-year | +0.22% | +6.69% | +4.46% | +0.97% | FAIL |

Pre-committed interpretation: gate fails at all hold periods.

**Annual gross yield and net on notional (Case A):**

| Year | Gross yield | Cost drag | Net/notional | Negative? |
|---|---|---|---|---|
| 2020 | -3.48% | -0.44% | -3.92% ! | YES |
| 2021 | +31.05% | -0.44% | +30.61% | no |
| 2022 | -5.18% | -0.44% | -5.62% ! | YES |
| 2023 | +7.45% | -0.44% | +7.01% | no |
| 2024 | +10.56% | -0.44% | +10.12% | no |
| 2025 | +0.11% | -0.44% | -0.33% ! | YES |
| 2026 | -0.09% | -0.44% | -0.53% ! | YES |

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

**Gate B1:** 8.38% vs gate ≥ 8% → **PASS**

**Gate B2:** 77.27% positive rolls vs gate ≥ 75% → **PASS**

**Gate B3:** worst year 1.16% vs gate ≥ 0% → **PASS**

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
| A2 (BTC) | 0 breaches | 90 | FAIL |
| A3 (BTC) | ≥ 0%/yr | 0.29% | PASS |
| A1 (ETH) | ≥ 8% realistic capital | 2.70% | FAIL |
| A2 (ETH) | 0 breaches | 439 | FAIL |
| A3 (ETH) | ≥ 0%/yr | 0.02% | PASS |
| A1 (SOL) | ≥ 8% realistic capital | -0.04% | FAIL |
| A2 (SOL) | 0 breaches | 559 | FAIL |
| A3 (SOL) | ≥ 0%/yr | -4.96% | FAIL |
| A1 (BNB) | ≥ 8% realistic capital | -0.06% | FAIL |
| A2 (BNB) | 0 breaches | 399 | FAIL |
| A3 (BNB) | ≥ 0%/yr | -1.38% | FAIL |
| A1 (XRP) | ≥ 8% realistic capital | 3.53% | FAIL |
| A2 (XRP) | 0 breaches | 111 | FAIL |
| A3 (XRP) | ≥ 0%/yr | -0.34% | FAIL |
| A1 (AVAX) | ≥ 8% realistic capital | 0.94% | FAIL |
| A2 (AVAX) | 0 breaches | 334 | FAIL |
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
7. **Realistic-capital RESERVE is backward-looking.** It equals the historical peak single-event margin shortfall, not a forward-looking risk budget. The yield on realistic capital is therefore optimistic; the 2× RESERVE figure is less so.

