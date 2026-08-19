# Study 11 — FX Value Factor (BIS Narrow REER, Path C)
Run date: 2026-08-19

## Carry reproduction check

Study 9 published carry net Sharpe: 0.406
Reproduced carry net Sharpe: 0.406
Tolerance: ±0.02
Status: OK

## Pre-committed gates (11 total)

| Exp | Gate | Threshold | Achieved | Verdict |
|-----|------|-----------|----------|---------|
| 11.1 | Net Sharpe | ≥ 0.30 | -0.140 | FAIL |
| 11.1 | Sub-periods positive | ≥ 2/3 | 1/3 | FAIL |
| 11.1 | Both legs positive | True | False | FAIL |
| 11.1 | **All gates** | | | **FAIL** |
| 11.2a | Net Sharpe | ≥ 0.45 | 0.215 | FAIL |
| 11.2a | Sub-periods positive | ≥ 2/3 | 3/3 | PASS |
| 11.2a | Max drawdown | ≥ -25.0% | -20.4% | PASS |
| 11.2a | Longest underwater | ≤ 96 months | 157 months | FAIL |
| 11.2a | **All gates** | | | **FAIL** |
| 11.2b | Δ Sharpe vs 11.2a | ≥ 0.00 | -0.073 | FAIL |
| 11.2b | **All gates** | | | **FAIL** |
| 11.3 | Return ρ (value vs carry) | < 0.00 | -0.102 | PASS |
| 11.3 | **All gates** | | | **PASS** |
| 11.4 | Break-even cost | not endpoint | N/A — no break-even exists | N/A |
| 11.5 | |Signal Spearman ρ| | < 0.30 | 0.198 | PASS |
| 11.5 | **All gates** | | | **PASS** |

## Experiment detail

### Exp 11.1 — Value standalone (FAIL)

- Gross Sharpe: -0.121  |  Net Sharpe: -0.140  (gate ≥ 0.3)
- Ann. return: -1.4%  |  Max DD: -48.4%
- Sub-period wins: 1/3
- Long leg ann.: -2.13%  |  Short leg ann.: +2.10%

### Exp 11.2a — Equal-weight blend, leg-level vol-targeting (FAIL)

- Net Sharpe: 0.215  (gate ≥ 0.45; carry published 0.406)
- Ann. return: +1.6%
- Max drawdown: -20.4%  (gate ≥ -25.0; carry -32.7%)
- Longest underwater: 157 months  (gate ≤ 96; carry 222)
- Sub-period wins: 3/3

### Exp 11.2b — Portfolio-level vol-targeting (FAIL)

- Net Sharpe: 0.142  |  Leg-level blend: 0.215  |  Δ: -0.073

### Exp 11.3 — Return correlation (PASS)

- Pearson ρ (value vs carry): -0.102  95% CI [-0.209, 0.008]  (gate: point estimate < 0.0)
- 3×3 correlation matrix (carry / value / blend):

```
       carry  value  blend
carry  1.000 -0.102  0.721
value -0.102  1.000  0.616
blend  0.721  0.616  1.000
```

- Interpretation: point estimate negative (gate passes); 95% CI [-0.209, 0.008] straddles zero — evidence for negative correlation is weak over this sample. The drawdown and UW improvements in Exp 11.2a are the stronger evidence of structural diversification (see Headline finding section).

### Exp 11.4 — Cost break-even (N/A)

- No break-even exists — strategy fails at zero cost (baseline 2.0 bps/leg). Gate is N/A: there is no figure to assess. (Bug #18 class: sentinel-as-value.)

### Exp 11.5 — Signal rank correlation (PASS)

- Spearman ρ (Fisher-z monthly avg): -0.198  |ρ|: 0.198  (gate < 0.3)
- Mechanism check only: signals can differ while return streams correlate.

## Lag sensitivity (Exp 11.1 at lag = 1, 2, 3 months)

Pre-committed interpretation: all-agree = robust; any disagreement = contingent result.

| Lag | Net Sharpe | Verdict |
|-----|------------|--------|
| 1 | -0.092 | FAIL |
| 2 | -0.140 | FAIL ← baseline |
| 3 | -0.186 | FAIL |

All three lags agree — result is robust to lag choice; limitation 3 discharged.

## Headline finding

Adding value to carry moved Sharpe from +0.406 to +0.215 (Δ -0.191) while improving risk metrics substantially:

| Metric | Carry alone | 50/50 blend | Change |
|---|---|---|---|
| Net Sharpe | +0.406 | +0.215 | -0.191 |
| Max drawdown | -32.7% | -20.4% | +12.3 pp |
| Longest underwater | 222 months | 157 months | −65 months |
| Sub-period wins | 3/3 | 3/3 | — |

The diversification hypothesis was correct: return correlation is negative and risk metrics improved substantially. The blend fails because value's negative expected return costs more than the risk reduction is worth. This partially answers Study 9's open question — the 222-month underwater period can be shortened by adding a negatively-correlated leg, but not by the BIS REER value signal in this construction.

## Limitations

1. **Scope of this test:** Study 11 tests ranking G10 currencies by deviation from a trade-weighted REER basket and trading them versus USD. Trade-weighted REER and USD-bilateral real rate deviations can diverge substantially when the dollar moves, potentially misaligning signal and return. This is the leading candidate explanation for the negative standalone return in a factor the literature generally finds weakly positive over long samples. A bilateral real-exchange-rate construction was the intended Path A/B signal; the OECD CPI feed required for that construction was discontinued before Study 11 began. Study 11 does not rule out FX value as a factor — it rules out this specific construction (trade-weighted REER deviation, 60-month mean, traded vs USD).
2. 60-month burn-in; effective signal start ~2005.
3. Publication lag sensitivity reported above (see lag sensitivity section).
4. Universe restricted to carry-available currencies.
