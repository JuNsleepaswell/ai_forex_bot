# Study 10.3 -- Realistic Return Projection

Numbers would come from `src/study10_report.py`. No hand-written claims.

---

## Verdict

**Study 10.3 has no subject.** Neither Study 10.1 nor Study 10.2 produced a strategy that cleared its pre-committed gates.

Neither Study 10.1 nor Study 10.2 produced a path that cleared its pre-committed gates. Study 10.3 has no surviving subject.

Study 10.1: All three carry crash filters (vol, momentum, risk-off) failed the Sharpe gate (>0.5), the drawdown gate (>-25%), and the longest-underwater gate (<36 months). No filter is recommended.

Study 10.2: CME 6E round-trip cost exceeds the 0.6 pip break-even at every realistic retail cost structure. The path is closed.

The base G10 carry strategy (Study 9, net Sharpe +0.406) is the only surviving low-frequency strategy, and it was not the subject of this study.

---

## What the base G10 carry (Study 9) actually pays

The base carry strategy (no crash filter) passed its own gates with net Sharpe +0.406.
For reference:

- Expected annual log-return: +4.68% at 10% vol target
- Worst sub-period (SP2, Nov 2008 – Sep 2017): Sharpe +0.148 (positive but weak)
- Max drawdown: -32.7%
- Longest underwater period: 222 months (Jun 2007 – Aug 2026, ongoing)
- Strategy is currently in a drawdown that began in Jun 2007 and has not recovered.

**Dollar projection on $100,000:**

| Metric | Value |
|---|---|
| Expected annual gross (pre-cost) | ~$5,000 |
| Expected annual net after 2 bps/leg cost | ~$4,680 |
| Fixed costs (free data, 0 platform cost for monthly rebalance) | ~$0 |
| Expected net income | **~$4,680/year** |
| Worst-year loss (from sub-period analysis) | Up to -10% (~$10,000) |
| Current underwater period | 222 months (no recovery in sight) |
| Annual operational hours (monthly rebalance, 10 pairs) | ~10 hours/year |

The strategy earns roughly $4,680/year on $100,000 — a 4.7% net return — but carries a -32.7% max drawdown risk ($32,700 on $100,000) and has been continuously underwater since June 2007. The expected return does not compensate for the duration of the drawdown at retail account sizes.
