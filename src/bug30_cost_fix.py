#!/usr/bin/env python3
"""
bug30_cost_fix.py -- Bug #30: the Study 13a round-trip cost for XAUUSD (519.28 points) contains a 500-point commission term.

Root cause.  13a converted the $5/lot round-trip commission to points with the tick value the (prop-firm evaluation) server REPORTED:
    comm_pts = commission * tick_size / (tick_value * point)
For FX that is right.  For gold the server reports tick_value 0.01 where a 100-oz lot with a 0.01 tick is worth 100 * 0.01 = $1 per tick (silver reports 0.5 where 5000 oz * 0.001 = $5), so the
commission came out about 100x (gold) and 10x (silver) too large.  The fix converts the commission through the CONTRACT SIZE, which is what a currency amount per lot has to be divided by:
    comm_pts = commission / (contract_size * point * profit_currency_to_USD)
A symbol is only changed if its reported tick value fails the consistency check  tick_value == contract_size * tick_size * profit_currency_to_USD  (within 2%).

Second problem (FX double count).  The 13a FX round-trip figures ALREADY contain the $5/lot commission (EURUSD 6.00 = 1.00 spread + 5.00 commission).  Studies 27 and 33 described them as "median round-trip
spread" and added their own $4/lot commission on top.  The spread-only figures below (13a session-weighted median spread) are what those two studies should have used with the $4 commission.

Nothing in the frozen study files is edited: the originals stay reproducible, and the corrected figures are produced by monkey-patching the cost inputs at run time (src/bug30_recompute.py).
"""
import os
import re
import sys

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINDINGS_13A = os.path.join(REPO, "results", "bug30", "13a_FINDINGS_original.md")      # the ORIGINAL 13a file (results/broker_costs/FINDINGS.md itself now carries the corrected metals rows)
COMMISSION_USD = 5.0            # 13a round trip, $/lot (the per-symbol commission table lists 5.00 for every non-index symbol)
TOL = 0.02
STUDY_INSTRUMENTS = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "NZDUSD", "XAUUSD")
# profit currency -> pair on disk that gives its USD value (1 for USD).  CHF has no D1 file here, so CHF-profit symbols cannot be checked.
RATE_FROM = {"USD": None, "JPY": ("USDJPY", True), "CAD": ("USDCAD", True), "GBP": ("GBPUSD", False), "EUR": ("EURUSD", False), "AUD": ("AUDUSD", False), "NZD": ("NZDUSD", False)}
RATE_DATE = "2026-08-26"        # the 13a audit date


def _text() -> str:
    return open(FINDINGS_13A, encoding="utf-8").read()


def commission_points(commission_usd: float, contract: float, point: float, profit_to_usd: float = 1.0) -> float:
    """Round-trip commission in broker points through the CONTRACT SIZE (not the server tick value)."""
    return commission_usd / (contract * point * profit_to_usd)


def parse_inventory(t: str) -> pd.DataFrame:
    rows = []
    for ln in t.split("\n"):
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        if len(c) == 13 and c[0] and c[0] not in ("Symbol", "---") and re.match(r"^[0-9.eE+-]+$", c[8]) and re.match(r"^[0-9.eE+-]+$", c[9]):
            m = re.search(r"1 [Ll]ot = ([\d,\.]+)", c[1])
            rows.append({"symbol": c[0], "profit": c[3], "contract": float(m.group(1).replace(",", "")) if m else (100_000.0 if re.match(r"^[A-Z]{6}$", c[0]) and c[0] not in ("XAUUSD", "XAGUSD") else None), "tick_value": float(c[8]), "tick_size": float(c[9])})
    return pd.DataFrame(rows).drop_duplicates("symbol").set_index("symbol")


def parse_spreads(t: str) -> dict:
    """Session-weighted median spread (points) per symbol, from the per-symbol tick-history sections."""
    out, cur = {}, None
    for ln in t.split("\n"):
        m = re.match(r"^\*\*([A-Za-z0-9]+)\*\*\s*$", ln.strip())
        if m:
            cur = m.group(1)
        m2 = re.match(r"^Session-weighted median: \*\*([\d.]+) pts\*\*", ln.strip())
        if m2 and cur and cur not in out:
            out[cur] = float(m2.group(1))
    return out


def parse_rt_table(t: str) -> pd.DataFrame:
    """The Cost-to-ATR table (13a): RT points, spread p99, ATR active median, commission source."""
    rows = []
    i = t.index("## Cost-to-ATR Ratios")
    for ln in t[i:].split("\n"):
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        if len(c) == 17 and re.match(r"^[A-Za-z0-9]+$", c[0]) and c[0] != "Symbol" and re.match(r"^[0-9.]+$", c[2]):
            rows.append({"symbol": c[0], "rt_old": float(c[2]), "p99": float(c[3]), "atr_active": float(c[7]), "comm_src": c[15], "label_old": c[16]})
    return pd.DataFrame(rows).drop_duplicates("symbol").set_index("symbol")


def profit_to_usd(profit: str, rates: dict) -> float | None:
    if profit == "USD":
        return 1.0
    if profit in rates:
        return rates[profit]
    return None


def day_rates(directory: str | None = None) -> dict:
    import study33_data as sd
    out = {}
    for ccy, spec in RATE_FROM.items():
        if spec is None:
            continue
        pair, inverse = spec
        px = float(sd.load_d1(pair, directory).loc[:RATE_DATE, "Close"].iloc[-1])
        out[ccy] = 1.0 / px if inverse else px
    return out


def corrected_table(directory: str | None = None) -> pd.DataFrame:
    t = _text()
    inv, spr, rt = parse_inventory(t), parse_spreads(t), parse_rt_table(t)
    rates = day_rates(directory)
    rows = []
    for s, r in rt.iterrows():
        sp = spr.get(s)
        comm_old = None if sp is None else round(r.rt_old - sp, 2)
        zero_comm = "zero" in str(r.comm_src)
        info = inv.loc[s] if s in inv.index else None
        contract = None if info is None or pd.isna(info.contract) else float(info.contract)
        status, comm_new = "unchanged", comm_old
        if zero_comm:
            status = "no commission (indices/oil): unaffected"
        elif s.startswith("BTC") or s.startswith("ETH"):
            status = "crypto: contract 1, tick value consistent (0.01 = 1 x 0.01): unchanged"
        elif contract is None:
            status = "contract size not on disk: NOT recomputable"
        else:
            rate = profit_to_usd(info.profit, rates)
            if rate is None:
                status = "profit currency not checkable (no D1 file): left as published"
            else:
                expected = contract * info.tick_size * rate
                ratio = info.tick_value / expected
                if abs(ratio - 1.0) <= TOL:
                    status = f"tick value consistent with contract size (ratio {ratio:.3f}): unchanged"
                else:
                    point = info.tick_size
                    comm_new = round(commission_points(COMMISSION_USD, contract, point, rate), 4)
                    status = f"tick value INCONSISTENT (reported {info.tick_value} vs contract-based {expected:g}, ratio {ratio:.4f}): commission recomputed from contract size"
        rt_new = None if sp is None or comm_new is None else round(sp + comm_new, 2)
        row = {"symbol": s, "spread_med_pts": sp, "comm_pts_old": comm_old, "comm_pts_new": comm_new, "rt_old": r.rt_old, "rt_new": rt_new, "spread_p99": r.p99, "atr_active": r.atr_active, "status": status}
        if rt_new is not None:
            row["ratio_active_old"] = round(r.rt_old / r.atr_active, 4)
            row["ratio_active_new"] = round(rt_new / r.atr_active, 4)
            row["ratio_p99_old"] = round((r.p99 + (comm_old or 0)) / r.atr_active, 4)
            row["ratio_p99_new"] = round((r.p99 + (comm_new or 0)) / r.atr_active, 4)
        rows.append(row)
    return pd.DataFrame(rows).set_index("symbol")


def study_cost_dicts(directory: str | None = None) -> dict:
    """The corrected inputs the study re-computations use, for the seven study instruments:
       rt_incl_commission : 13a RT points INCLUDING commission (Studies 17 and 18, hurdle table; also Study 27's stop-buffer rule, which is defined on the 13a round-trip cost);
       spread_only        : spread points WITHOUT commission (Studies 27 and 33, which add their own $4/lot commission)."""
    tb = corrected_table(directory)
    return {"rt_incl_commission": {s: float(tb.loc[s, "rt_new"]) for s in STUDY_INSTRUMENTS}, "spread_only": {s: float(tb.loc[s, "spread_med_pts"]) for s in STUDY_INSTRUMENTS},
            "rt_incl_commission_old": {s: float(tb.loc[s, "rt_old"]) for s in STUDY_INSTRUMENTS}}


if __name__ == "__main__":
    os.environ.setdefault("AI_FOREX_DATA_DIR", os.path.join(REPO, "data", "study17_demo"))
    sys.path.insert(0, os.path.join(REPO, "src"))
    pd.set_option("display.width", 250, "display.max_columns", 30, "display.max_rows", 200)
    tb = corrected_table(os.environ.get("AI_FOREX_DATA_DIR"))
    print(tb[tb.rt_old != tb.rt_new][["spread_med_pts", "comm_pts_old", "comm_pts_new", "rt_old", "rt_new", "ratio_active_old", "ratio_active_new", "status"]].to_string())
    print(study_cost_dicts(os.environ.get("AI_FOREX_DATA_DIR")))

BUG30_NOTE = "Bug #30 corrected (2026-12-18): cost inputs corrected (gold round trip 24.28 points, FX commission counted once); originals in results/bug30/BEFORE_AFTER.md"
