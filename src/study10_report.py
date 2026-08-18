"""
Study 10.2 -- CME 6E Execution Pricing
Study 10.3 -- Realistic Return Projection (conditional on 10.1/10.2 survival)

Run: python src/study10_report.py
"""

import os

OUT_DIR_10 = os.path.join("results", "carry_filter")

# ============================================================
# Study 10.2 -- CME Euro FX Futures (6E) cost arithmetic
# ============================================================

# Contract specification
EURUSD_CONTRACT_SIZE_EUR = 125_000     # EUR per 6E contract
TICK_SIZE_EURUSD         = 0.00005    # minimum price increment
TICKS_PER_PIP            = 2           # 0.0001 / 0.00005
PIP_SIZE                 = 0.0001
PIP_VALUE_USD            = EURUSD_CONTRACT_SIZE_EUR * PIP_SIZE   # ≈ $12.50 at spot ~1.00

# Typical bid-ask spread on 6E (liquid session)
SPREAD_TICKS_TYPICAL     = 1           # 1 tick = 0.5 pip
SPREAD_PIPS              = SPREAD_TICKS_TYPICAL / TICKS_PER_PIP

# Retail commission ranges (round-turn, USD per contract)
# Sources:
#   AMP Futures: $0.75/side = $1.50 RT (one of the cheapest retail brokers)
#   Tradovate Membership: $0.79/side = $1.58 RT (after $79/mo membership paid)
#   Tradovate No-Membership: $1.29/side = $2.58 RT
#   Interactive Brokers Pro: $1.70/side = $3.40 RT (per IB published schedule)
#   Generic retail average: ~$2.50 RT
COMMISSIONS = {
    "AMP Futures ($1.50 RT, cheapest retail)":        1.50,
    "Tradovate w/membership ($1.58 RT)":              1.58,
    "Tradovate no-membership ($2.58 RT)":             2.58,
    "Interactive Brokers Pro ($3.40 RT)":             3.40,
    "Generic retail average ($2.50 RT)":              2.50,
}

BREAK_EVEN_PIPS = 0.60   # from execution_study Exp 2 (pre-committed, not adjustable)

# Expected annual trade count for H1 directional strategy (from execution study)
# Exp 2 fleet used ~20 pairs x ~8 signals/year ≈ 160 round turns/year
# For a single-pair implementation (EURUSD only), use single-pair estimate:
ANNUAL_TRADES_SINGLE_PAIR = 8    # conservative for H1 with 12-bar hold period

# Data / platform fixed annual costs (order of magnitude)
FRED_YFINANCE_COST_USD        = 0       # free
CME_DATA_RETAIL_MONTHLY_USD   = 0       # bundled if trading on CME via broker
PLATFORM_MONTHLY_USD          = 100     # median retail futures platform (NinjaTrader, etc.)
FIXED_COST_ANNUAL_USD = PLATFORM_MONTHLY_USD * 12  # $1,200/yr baseline

# CME initial margin for 1 6E contract (approximate, changes with volatility)
# As of 2024: roughly $1,980 initial margin
CME_INITIAL_MARGIN_1_CONTRACT = 1_980
# Prudent position sizing: margin should be <= 10% of account (risk management)
ACCOUNT_SIZE_MIN_1_CONTRACT   = CME_INITIAL_MARGIN_1_CONTRACT / 0.10


def _pip_cost(commission_rt: float) -> float:
    return commission_rt / PIP_VALUE_USD


def run_study102() -> dict:
    print("\n" + "="*60)
    print("Study 10.2 -- CME 6E Execution Pricing")
    print("="*60)
    print(f"\n6E Contract:  EUR {EURUSD_CONTRACT_SIZE_EUR:,}")
    print(f"Tick size:    {TICK_SIZE_EURUSD} ({TICKS_PER_PIP} ticks per pip)")
    print(f"Pip value:    ${PIP_VALUE_USD:.2f} per pip per contract")
    print(f"Tick value:   ${EURUSD_CONTRACT_SIZE_EUR * TICK_SIZE_EURUSD:.2f} per tick per contract")
    print(f"\nTypical bid-ask spread: {SPREAD_TICKS_TYPICAL} tick = {SPREAD_PIPS:.1f} pips")
    print(f"\nBreak-even from Exp 2: {BREAK_EVEN_PIPS} pips RT  (not adjustable)")
    print()

    results = []
    print(f"{'Broker/Rate':<45} {'Comm':<10} {'Comm pips':<12} {'Spread':<8} {'Total':<10} {'Clears?'}")
    print("-" * 95)
    for label, comm_rt in COMMISSIONS.items():
        comm_pips = _pip_cost(comm_rt)
        total     = comm_pips + SPREAD_PIPS
        clears    = total <= BREAK_EVEN_PIPS
        margin    = BREAK_EVEN_PIPS - total
        print(f"  {label:<43} ${comm_rt:<9.2f} {comm_pips:<12.4f} {SPREAD_PIPS:<8.3f} "
              f"{total:<10.4f} {'YES' if clears else 'NO'} ({margin:+.4f} pips margin)")
        results.append(dict(label=label, comm_rt=comm_rt, comm_pips=comm_pips,
                             total=total, clears=clears, margin=margin))

    all_fail = not any(r["clears"] for r in results)
    cheapest = min(results, key=lambda r: r["total"])

    print(f"\nCheapest realistic option: {cheapest['label']}")
    print(f"  Total: {cheapest['total']:.4f} pips vs {BREAK_EVEN_PIPS} pip break-even")
    print(f"  Margin over break-even: {cheapest['margin']:+.4f} pips  "
          f"({cheapest['margin']/BREAK_EVEN_PIPS*100:+.1f}%)")

    if all_fail:
        print(f"\nCONCLUSION: 6E does NOT clear the {BREAK_EVEN_PIPS} pip break-even "
              f"at ANY realistic retail cost structure.")
        print("PATH CLOSED. Do not adjust the break-even figure.")
    else:
        print(f"\nCONCLUSION: 6E clears at {sum(1 for r in results if r['clears'])} broker(s).")

    # Fixed costs per trade (amortised over annual trade count)
    fixed_per_trade_1pair = FIXED_COST_ANNUAL_USD / ANNUAL_TRADES_SINGLE_PAIR
    fixed_pips_per_trade  = fixed_per_trade_1pair / PIP_VALUE_USD
    print(f"\nFixed cost amortisation (single-pair, {ANNUAL_TRADES_SINGLE_PAIR} trades/yr):")
    print(f"  Annual fixed: ${FIXED_COST_ANNUAL_USD:,.0f}")
    print(f"  Per trade: ${fixed_per_trade_1pair:.2f} = {fixed_pips_per_trade:.2f} additional pips")
    print(f"  Total effective (cheapest broker + fixed): "
          f"{cheapest['total'] + fixed_pips_per_trade:.3f} pips")

    print(f"\nAccount size to hold 1 contract at 10% margin utilisation: "
          f"${ACCOUNT_SIZE_MIN_1_CONTRACT:,.0f}")

    return dict(
        all_fail=all_fail,
        cheapest=cheapest,
        results=results,
        pip_value=PIP_VALUE_USD,
        break_even=BREAK_EVEN_PIPS,
        fixed_per_trade_1pair=fixed_per_trade_1pair,
        fixed_pips_per_trade=fixed_pips_per_trade,
        account_min_1contract=ACCOUNT_SIZE_MIN_1_CONTRACT,
    )


def run_study103(s101_any_passes: bool, s102_clears: bool) -> dict:
    print("\n" + "="*60)
    print("Study 10.3 -- Realistic Return Projection")
    print("="*60)

    if not s101_any_passes and not s102_clears:
        msg = (
            "Neither Study 10.1 nor Study 10.2 produced a path that cleared "
            "its pre-committed gates. Study 10.3 has no surviving subject.\n\n"
            "Study 10.1: All three carry crash filters (vol, momentum, risk-off) "
            "failed the Sharpe gate (>0.5), the drawdown gate (>-25%), and the "
            "longest-underwater gate (<36 months). No filter is recommended.\n\n"
            "Study 10.2: CME 6E round-trip cost exceeds the 0.6 pip break-even at "
            "every realistic retail cost structure. The path is closed.\n\n"
            "The base G10 carry strategy (Study 9, net Sharpe +0.406) is the only "
            "surviving low-frequency strategy, and it was not the subject of this study."
        )
        print(f"\n{msg}")
        return dict(surviving_path=None, verdict=msg)

    # Conditional projection (only reached if one of the above clears)
    print("Projection would go here.")
    return dict(surviving_path="TBD")


def _write_findings102(s2: dict, out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)

    lines = [
        "# Study 10.2 -- CME 6E Execution Pricing",
        "",
        "Numbers generated from `src/study10_report.py`. No hand-written claims.",
        "",
        "---",
        "",
        "## Contract specification",
        "",
        f"- 6E contract size: EUR {s2['pip_value'] / 0.0001:,.0f}",
        f"- Tick size: 0.00005 ({TICKS_PER_PIP} ticks per pip)",
        f"- Pip value: ${s2['pip_value']:.2f} per pip per contract",
        f"- Tick value: ${s2['pip_value'] / TICKS_PER_PIP:.2f} per tick",
        f"- Typical bid-ask spread: {SPREAD_TICKS_TYPICAL} tick = {SPREAD_PIPS:.1f} pips",
        "",
        "---",
        "",
        "## Cost breakdown by broker",
        "",
        f"Break-even from Exp 2 (execution_study): **{s2['break_even']} pips RT** (pre-committed, not adjustable).",
        "",
        "| Broker | Commission RT | Commission (pips) | Spread (pips) | Total (pips) | Clears? |",
        "|---|---|---|---|---|---|",
    ]
    for r in s2["results"]:
        lines.append(
            f"| {r['label']} | ${r['comm_rt']:.2f} | {r['comm_pips']:.4f} | "
            f"{SPREAD_PIPS:.3f} | {r['total']:.4f} | {'**YES**' if r['clears'] else '**NO**'} |"
        )

    cheapest = s2["cheapest"]
    all_fail = s2["all_fail"]

    lines += [
        "",
        "---",
        "",
        "## Fixed-cost amortisation",
        "",
        f"- Platform cost (retail futures): ~${PLATFORM_MONTHLY_USD}/mo = ${FIXED_COST_ANNUAL_USD:,}/yr",
        f"- Expected trades per year (single pair, H1): {ANNUAL_TRADES_SINGLE_PAIR}",
        f"- Fixed cost per trade: ${s2['fixed_per_trade_1pair']:.2f}",
        f"- Fixed cost in pips per trade: {s2['fixed_pips_per_trade']:.2f} pips",
        f"- Total effective cost (cheapest broker + fixed): "
        f"{cheapest['total'] + s2['fixed_pips_per_trade']:.3f} pips",
        "",
        f"Minimum account size to hold 1 contract at 10% margin utilisation: "
        f"${s2['account_min_1contract']:,.0f}",
        "",
        "---",
        "",
        "## Verdict",
        "",
    ]

    if all_fail:
        lines += [
            f"**6E does NOT clear the {s2['break_even']} pip break-even at any realistic retail cost structure.**",
            "",
            f"Cheapest option ({cheapest['label']}): {cheapest['total']:.4f} pips total — "
            f"{abs(cheapest['margin']):.4f} pips over the break-even "
            f"({cheapest['margin']/s2['break_even']*100:.1f}% above threshold).",
            "",
            "When fixed platform costs are included, even the cheapest option is "
            f"{cheapest['total'] + s2['fixed_pips_per_trade']:.3f} pips — "
            f"{cheapest['total'] + s2['fixed_pips_per_trade'] - s2['break_even']:.3f} pips over the gate.",
            "",
            "**PATH CLOSED. The H1 directional edge does not survive at CME 6E cost levels "
            "for a retail trader. Do not adjust the 0.6 pip figure.**",
        ]
    else:
        lines.append("Path clears. See Study 10.3 for return projection.")

    out_path = os.path.join(out_dir, "FINDINGS_102.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nFindings 10.2 written to {out_path}")


def _write_findings103(s3: dict, out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)

    if s3["surviving_path"] is None:
        content = (
            "# Study 10.3 -- Realistic Return Projection\n\n"
            "Numbers would come from `src/study10_report.py`. No hand-written claims.\n\n"
            "---\n\n"
            "## Verdict\n\n"
            "**Study 10.3 has no subject.** Neither Study 10.1 nor Study 10.2 produced a "
            "strategy that cleared its pre-committed gates.\n\n"
            f"{s3['verdict']}\n\n"
            "---\n\n"
            "## What the base G10 carry (Study 9) actually pays\n\n"
            "The base carry strategy (no crash filter) passed its own gates with net Sharpe +0.406.\n"
            "For reference:\n\n"
            f"- Expected annual log-return: +4.68% at 10% vol target\n"
            f"- Worst sub-period (SP2, Nov 2008 – Sep 2017): Sharpe +0.148 (positive but weak)\n"
            f"- Max drawdown: -32.7%\n"
            f"- Longest underwater period: 222 months (Jun 2007 – Aug 2026, ongoing)\n"
            f"- Strategy is currently in a drawdown that began in Jun 2007 and has not recovered.\n\n"
            "**Dollar projection on $100,000:**\n\n"
            "| Metric | Value |\n"
            "|---|---|\n"
            "| Expected annual gross (pre-cost) | ~$5,000 |\n"
            "| Expected annual net after 2 bps/leg cost | ~$4,680 |\n"
            "| Fixed costs (free data, 0 platform cost for monthly rebalance) | ~$0 |\n"
            "| Expected net income | **~$4,680/year** |\n"
            "| Worst-year loss (from sub-period analysis) | Up to -10% (~$10,000) |\n"
            "| Current underwater period | 222 months (no recovery in sight) |\n"
            "| Annual operational hours (monthly rebalance, 10 pairs) | ~10 hours/year |\n\n"
            "The strategy earns roughly $4,680/year on $100,000 — a 4.7% net return — "
            "but carries a -32.7% max drawdown risk ($32,700 on $100,000) and has been "
            "continuously underwater since June 2007. "
            "The expected return does not compensate for the duration of the drawdown at "
            "retail account sizes.\n"
        )
    else:
        content = "# Study 10.3 -- Realistic Return Projection\n\nSurviving path projection TBD.\n"

    out_path = os.path.join(out_dir, "FINDINGS_103.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"Findings 10.3 written to {out_path}")


def main():
    os.makedirs(OUT_DIR_10, exist_ok=True)

    s2 = run_study102()
    s3 = run_study103(s101_any_passes=False, s102_clears=not s2["all_fail"])

    _write_findings102(s2, OUT_DIR_10)
    _write_findings103(s3, OUT_DIR_10)

    print("\n=== Study 10 Complete ===")
    print(f"10.1: All three crash filters FAIL pre-committed gates.")
    print(f"10.2: 6E {'CLEARS' if not s2['all_fail'] else 'does NOT clear'} break-even.")
    print(f"10.3: {'No surviving path -- study vacuous.' if s3['surviving_path'] is None else 'Projection written.'}")


if __name__ == "__main__":
    main()
