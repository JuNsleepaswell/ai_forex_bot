# Study 10.2 -- CME 6E Execution Pricing

Numbers generated from `src/study10_report.py`. No hand-written claims.

---

## Contract specification

- 6E contract size: EUR 125,000
- Tick size: 0.00005 (2 ticks per pip)
- Pip value: $12.50 per pip per contract
- Tick value: $6.25 per tick
- Typical bid-ask spread: 1 tick = 0.5 pips

---

## Cost breakdown by broker

Break-even from Exp 2 (execution_study): **0.6 pips RT** (pre-committed, not adjustable).

| Broker | Commission RT | Commission (pips) | Spread (pips) | Total (pips) | Clears? |
|---|---|---|---|---|---|
| AMP Futures ($1.50 RT, cheapest retail) | $1.50 | 0.1200 | 0.500 | 0.6200 | **NO** |
| Tradovate w/membership ($1.58 RT) | $1.58 | 0.1264 | 0.500 | 0.6264 | **NO** |
| Tradovate no-membership ($2.58 RT) | $2.58 | 0.2064 | 0.500 | 0.7064 | **NO** |
| Interactive Brokers Pro ($3.40 RT) | $3.40 | 0.2720 | 0.500 | 0.7720 | **NO** |
| Generic retail average ($2.50 RT) | $2.50 | 0.2000 | 0.500 | 0.7000 | **NO** |

---

## Fixed-cost amortisation

- Platform cost (retail futures): ~$100/mo = $1,200/yr
- Expected trades per year (single pair, H1): 8
- Fixed cost per trade: $150.00
- Fixed cost in pips per trade: 12.00 pips
- Total effective cost (cheapest broker + fixed): 12.620 pips

Minimum account size to hold 1 contract at 10% margin utilisation: $19,800

---

## Verdict

**6E does NOT clear the 0.6 pip break-even at any realistic retail cost structure.**

Cheapest option (AMP Futures ($1.50 RT, cheapest retail)): 0.6200 pips total — 0.0200 pips over the break-even (-3.3% above threshold).

When fixed platform costs are included, even the cheapest option is 12.620 pips — 12.020 pips over the gate.

**PATH CLOSED. The H1 directional edge does not survive at CME 6E cost levels for a retail trader. Do not adjust the 0.6 pip figure.**
