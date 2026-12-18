#!/usr/bin/env python3
"""bug30_fix13a.py -- rewrites the metals rows of results/broker_costs/FINDINGS.md (Cost-to-ATR table and the p99 ranking) with the Bug #30 corrected cost, and adds a correction notice.
Study 13a cannot be re-run (the prop-firm account expired), so the figures are derived arithmetically from the recorded spreads, ATRs and the corrected commission (src/bug30_cost_fix.py).
Idempotent.  Formulas were first verified to reproduce the ORIGINAL rows exactly (see tests/test_bug30_cost_fix.py)."""
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
P = os.path.join(REPO, "results", "broker_costs", "FINDINGS.md")
MARK = "Bug #30 correction (2026-12-18)"
EUR_ACTIVE, EUR_P99 = 6.0 / 115.5, 12.0 / 115.5          # EURUSD RT / ATR_active and (p99 + commission) / ATR_active, unrounded


def row_values(c: list, rt: float, comm_pts: float) -> dict:
    """c = the 17 cells of a Cost-to-ATR row; returns the recomputed cells given the round trip and the commission points."""
    atr24, atr_act, p99, bars = float(c[6]), float(c[7]), float(c[3]), float(c[13])
    ra, r24, rp = rt / atr_act, rt / atr24, (p99 + comm_pts) / atr_act
    return {"rt": rt, "r24": r24, "ra": ra, "rel_m": ra / EUR_ACTIVE, "rp": rp, "rel_p": rp / EUR_P99, "opp": ra * 22.5 / bars, "rt99": p99 + comm_pts}


def fmt_row(c: list, v: dict, label: str) -> str:
    c = list(c)
    c[2], c[8], c[9], c[10], c[11], c[12], c[14], c[16] = f"{v['rt']:.2f}", f"{v['r24']:.3f}", f"{v['ra']:.3f}", f"{v['rel_m']:.2f}×", f"{v['rp']:.3f}", f"{v['rel_p']:.2f}×", f"{v['opp']:.3f}", label
    return "| " + " | ".join(c) + " |"


def cells(l: str) -> list:
    return [x.strip() for x in l.strip().strip("|").split("|")]


def main() -> None:
    t = open(P, encoding="utf-8", newline="").read()
    nl = "\r\n" if "\r\n" in t else "\n"
    L = t.replace("\r\n", "\n").split("\n")
    if any(MARK in l for l in L):
        return
    import bug30_cost_fix as b
    tb = b.corrected_table(os.environ.get("AI_FOREX_DATA_DIR"))
    chg = tb[tb.rt_old != tb.rt_new]
    # table 1: the rows of the Cost-to-ATR table (17 cells), sorted by ratio@active descending
    i0 = next(k for k, l in enumerate(L) if l.startswith("## Cost-to-ATR Ratios"))
    idx1 = [k for k in range(i0, len(L)) if len(cells(L[k])) == 17 and cells(L[k])[0] in tb.index and re.match(r"^[0-9.]+$", cells(L[k])[2])]
    start1, end1 = idx1[0], idx1[-1]
    rows1 = [cells(L[k]) for k in range(start1, end1 + 1)]
    new1, p99rows = [], {}
    for c in rows1:
        s = c[0]
        if s in chg.index:
            r = chg.loc[s]
            v = row_values(c, float(r.rt_new), float(r.comm_pts_new))
            lab = c[16] if "provisional" in c[16] else ("viable@median" if v["ra"] <= 0.10 else "unviable")
            p99rows[s] = (v, lab)
            c = cells(fmt_row(c, v, lab))
        new1.append(c)
    new1.sort(key=lambda c: -float(c[9]))
    for k, c in zip(range(start1, end1 + 1), new1):
        L[k] = "| " + " | ".join(c) + " |"
    # table 2: ranked by ratio@p99 ascending: | Symbol | type | RT pts@p99 | Ratio@p99 | EURUSD-rel@p99 | Label |
    idx2 = [k for k in range(end1, len(L)) if len(cells(L[k])) == 6 and cells(L[k])[0] in tb.index and cells(L[k])[2].replace(".", "").isdigit() and cells(L[k])[3].replace(".", "").isdigit()]
    start2, end2 = idx2[0], idx2[-1]
    rows2 = [cells(L[k]) for k in range(start2, end2 + 1)]
    for c in rows2:
        if c[0] in p99rows:
            v, lab = p99rows[c[0]]
            c[2], c[3], c[4], c[5] = f"{v['rt99']:.2f}", f"{v['rp']:.3f}", f"{v['rel_p']:.2f}×", lab
    rows2.sort(key=lambda c: float(c[3]))
    for k, c in zip(range(start2, end2 + 1), rows2):
        L[k] = "| " + " | ".join(c) + " |"
    note = (f"**{MARK}:** the XAUUSD, XAUUSDmicro and XAGUSD round-trip costs below were corrected (commission converted through the contract size instead of the server-reported tick value, which is wrong for these three symbols): "
            "XAUUSD 519.28 -> 24.28 points, XAUUSDmicro 513.96 -> 63.96, XAGUSD 110 -> 101; XAUUSD cost/ATR 0.458 -> 0.021 (label viable@median).  Only the Cost-to-ATR table and the p99 ranking were re-derived (arithmetically from the recorded spreads and ATRs; the account has expired and 13a cannot be re-run); "
            "the rank-shift table and any other derived text for these three symbols are SUPERSEDED by `results/bug30/cost_table_corrected.csv`.  FX figures already include the $5/lot commission and are unchanged.  Originals: `results/bug30/BEFORE_AFTER.md`.")
    j = next(k for k, l in enumerate(L) if l.startswith("**Correction (2026-12-16)"))
    L[j + 1:j + 1] = ["", note]
    open(P, "w", encoding="utf-8", newline="").write(nl.join(L))


if __name__ == "__main__":
    main()
