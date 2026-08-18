# Study 10.3 -- Realistic Return Projection

Numbers generated from `src/study10_report.py`. No hand-written claims.

---

## Verdict

**Study 10.3 has no subject.** Neither Study 10.1 nor Study 10.2 produced a strategy that cleared its pre-committed gates.

Neither Study 10.1 nor Study 10.2 produced a path that cleared its pre-committed gates. Study 10.3 has no surviving subject.

Study 10.1: All three carry crash filters (vol, momentum, risk-off) failed the Sharpe gate (>0.5), the drawdown gate (>-25%), and the longest-underwater gate (<36 months). No filter is recommended.

Study 10.2: CME 6E round-trip cost exceeds the 0.6 pip break-even at every realistic retail cost structure. The path is closed.

The base G10 carry strategy (Study 9, net Sharpe +0.406) is the only surviving low-frequency strategy, and it was not the subject of this study.

---

## What the base G10 carry (Study 9) actually pays

The base carry strategy (no crash filter) is the only surviving low-frequency strategy (net Sharpe +0.406).
For reference (all figures from the live return series):

- Net Sharpe: +0.406
- Expected annual log-return: +4.68%
- Max drawdown: -32.7% (peak Jun 2007 → trough Mar 2020, 153 months)
- Longest underwater streak: 222 months (Jul 2007 – Dec 2025); recovered Jan 2026
- Worst annual return: 2008 (-22.85% log, -20.4% simple)
- Series ends Aug 2026: currently below a recent peak (trivial new drawdown after Jan 2026 ATH)

**Dollar projection on $100,000:**

| Metric | Value |
|---|---|
| Expected annual net log-return | +4.68% |
| Expected annual net income | ~$4,682/year |
| Fixed costs (FRED + yfinance free; monthly rebalance needs no platform) | ~$0 |
| Net income after fixed costs | ~$4,682/year |
| Worst year (2008) | -22.85% log (~-20.4% simple, ~$-20,427) |
| Max drawdown | -32.7% (~$-32,722 on $100,000) |
| Time to recover from max drawdown | 153 months to trough; recovered Jan 2026 from Jun 2007 peak |
| Longest underwater period | 222 months (Jul 2007 – Dec 2025) |
| Annual operational hours (monthly rebalance, 9 currencies) | ~10 hours/year |

The strategy earns roughly $4,682/year on $100,000 — a 4.7% expected log return — but the worst year (2008) produced a -20.4% simple return (~$-20,427 loss on $100,000). The primary drawdown of -32.7% took 222 months to recover (Jul 2007 – Jan 2026). A carry investor who started at the Jun 2007 peak had to wait 18.5 years to recover. At 4.7% annual return on $100,000 ($4,680/year), the carry premium is real but the drawdown duration — not depth — is the primary holding risk.
