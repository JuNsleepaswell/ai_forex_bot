#!/usr/bin/env python3
"""
Report differences between current study outputs and the committed snapshot.

Usage:
    python scripts/diff_snapshot.py

Reads results/snapshot.json (committed values from last verified run) and
re-extracts the same metrics from current output files. Prints any changed
values.

Exit code 1 if ANY key in the snapshot is MISSING from current output.
Exit code 0 if all keys resolve (some may have changed values — those are
printed for review, not treated as failures).
"""

import json
import os
import re
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAPSHOT_PATH = os.path.join(REPO, "results", "snapshot.json")

# Keys that are in the snapshot but cannot be extracted from available output
# files without a full re-run.  Missing these keys does NOT trigger exit 1;
# a warning is printed instead.  To restore live checking, re-run the study
# and recommit the output CSV.
KNOWN_UNRESOLVABLE = {
    "exp5_best_tercile_fleet_sharpe": (
        "Exp 5 vol-regime CSV (exp5_vol_regime.csv) is not committed and requires "
        "a full re-run of execution_study Exp 5. Snapshot value −0.220 was corrected "
        "by Bug #17 fix (2026-08-18). Known-skipped since 2026-08-19."
    ),
}


def _load_snapshot():
    with open(SNAPSHOT_PATH, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Extractors — read current output files and return the same keys as snapshot
# ---------------------------------------------------------------------------

def _extract_execution_study():
    base = os.path.join(REPO, "results", "execution_study")
    out = {}

    exp1_path = os.path.join(base, "exp1_decay.csv")
    if os.path.exists(exp1_path):
        df = pd.read_csv(exp1_path)
        h4 = df[df["horizon_h"] == 4]
        h8 = df[df["horizon_h"] == 8]
        out["exp1_median_pip_h4"] = round(h4["pip_med"].median(), 4)
        out["exp1_median_pip_h8"] = round(h8["pip_med"].median(), 4)
        out["exp1_pairs_at_h4_over_gate"] = int((h4["pip_med"] > 2.5).sum())

    exp2_path = os.path.join(base, "exp2_cost_sweep.csv")
    if os.path.exists(exp2_path):
        df = pd.read_csv(exp2_path)
        above = df[df["med_sharpe"] >= 0.4]
        below = df[df["med_sharpe"] < 0.4]
        if not above.empty and not below.empty:
            a, b = above.iloc[-1], below.iloc[0]
            be = a["cost_pips"] + (b["cost_pips"] - a["cost_pips"]) * (
                0.4 - a["med_sharpe"]) / (b["med_sharpe"] - a["med_sharpe"])
            out["exp2_break_even_pips"] = round(be, 4)
        at_06 = df[df["cost_pips"] == 0.6]["med_sharpe"].values
        at_18 = df[df["cost_pips"] == 1.8]["med_sharpe"].values
        if len(at_06):
            out["exp2_sharpe_at_060pips"] = round(float(at_06[0]), 4)
        if len(at_18):
            out["exp2_sharpe_at_180pips"] = round(float(at_18[0]), 3)

    exp3_path = os.path.join(base, "exp3_selectivity.csv")
    if os.path.exists(exp3_path):
        df = pd.read_csv(exp3_path)
        out["exp3_best_decile_sharpe"] = round(df["med_sharpe"].iloc[0], 4)

    exp5_path = os.path.join(base, "exp5_vol_regime.csv")
    if os.path.exists(exp5_path):
        df = pd.read_csv(exp5_path)
        sharpe_cols = [c for c in df.columns if c.startswith("sh_")]
        fleet_sharpes = df[sharpe_cols].mean()
        out["exp5_best_tercile_fleet_sharpe"] = round(fleet_sharpes.max(), 3)

    # Gate counts — extracted from FINDINGS.md table
    findings_path = os.path.join(REPO, "FINDINGS.md")
    if os.path.exists(findings_path):
        with open(findings_path, encoding="utf-8") as f:
            text = f.read()
        # Count PASSES and FAILS in the markdown table rows (| ... | **PASSES** | or **FAILS**)
        table_rows = [ln for ln in text.splitlines()
                      if ln.startswith("|") and "**Exp" in ln]
        n_pass = sum(1 for ln in table_rows if "**PASSES" in ln)
        n_fail = sum(1 for ln in table_rows if "**FAILS" in ln)
        if table_rows:
            out["experiments_passing_gate"] = n_pass
            out["experiments_failing_gate"] = n_fail

    return out


def _extract_vol_forecast():
    out_path = os.path.join(REPO, "results",
                            "vol_v3_output_EURUSD_GBPUSD_XAUUSD.txt")
    if not os.path.exists(out_path):
        return {}
    with open(out_path, encoding="utf-8") as f:
        lines = f.readlines()

    out = {}
    current_ticker = None
    for line in lines:
        # Detect ticker section header e.g. "[EURUSD]  99376 bars"
        m = re.match(r"\[([A-Z0-9]+)\]\s+\d+", line)
        if m:
            current_ticker = m.group(1)
        # Detect "XGB log target  [*]  +R²  +Spearman  RMSE"
        m2 = re.match(
            r"\s+XGB log target\s+\[\*\]\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)",
            line)
        if m2 and current_ticker:
            sp = float(m2.group(2))
            out[f"{current_ticker.lower()}_spearman"] = sp

    joined = "".join(lines)
    if "OVERALL GATE: PASSES" in joined:
        out["gate"] = "PASSES"
    elif "OVERALL GATE: FAILS" in joined:
        out["gate"] = "FAILS"

    # Near-miss flag: is XAUUSD Spearman within 0.01 of the 0.30 gate?
    # (XAUUSD scored 0.444 in the committed run → False)
    if "xauusd_spearman" in out:
        out["xauusd_spearman_near_miss"] = bool(out["xauusd_spearman"] < 0.31)

    return out


def _extract_study9():
    findings_path = os.path.join(REPO, "results", "lowfreq", "FINDINGS.md")
    if not os.path.exists(findings_path):
        return {}
    with open(findings_path, encoding="utf-8") as f:
        text = f.read()
    out = {}
    m = re.search(r"Gross Sharpe ([+-]?[\d.]+); net Sharpe ([+-]?[\d.]+)", text)
    if m:
        out["carry_gross_sharpe"] = float(m.group(1))
        out["carry_net_sharpe"] = float(m.group(2))
    m = re.search(r"Carry break-even: ([\d.]+) bps", text)
    if m:
        out["carry_break_even_bps"] = float(m.group(1))
    m = re.search(
        r"Gross Sharpe ([+-]?[\d.]+); net Sharpe ([+-]?[\d.]+); sub-period wins 1/3",
        text)
    if m:
        out["momentum_gross_sharpe"] = float(m.group(1))
        out["momentum_net_sharpe"] = float(m.group(2))
    return out


# ---------------------------------------------------------------------------
# Diff and report
# ---------------------------------------------------------------------------

def _diff(label, snap_vals, current_vals, tol=0.001):
    missing = []
    skipped = []
    changed = []
    for key, snap_v in snap_vals.items():
        if key.startswith("_") or key == "tickers":
            continue
        if not isinstance(snap_v, (int, float)):
            continue
        cur_v = current_vals.get(key)
        if cur_v is None:
            if key in KNOWN_UNRESOLVABLE:
                skipped.append(
                    f"  [KNOWN-SKIP] {key}: snapshot={snap_v!r}"
                    f"  ({KNOWN_UNRESOLVABLE[key][:60]}…)"
                )
            else:
                missing.append(f"  {key}: snapshot={snap_v!r}  current=MISSING")
        elif abs(float(cur_v) - float(snap_v)) > tol:
            changed.append(
                f"  {key}: snapshot={snap_v!r}  current={cur_v!r}"
                f"  delta={float(cur_v) - float(snap_v):+.4f}"
            )
    if missing or changed or skipped:
        status = "MISSING" if missing else ("CHANGED" if changed else "SKIP")
        print(f"\n[{status}]  {label}")
        for line in skipped + changed + missing:
            print(line)
    else:
        print(f"[OK]      {label}")
    return missing  # skipped keys do NOT propagate to exit-1


# ---------------------------------------------------------------------------
# --compare mode: machine-generated before/after table from two snapshots
# ---------------------------------------------------------------------------

def _compare_snapshots(before_path: str, after_path: str, tol: float = 0.001) -> str:
    """
    Diff two snapshot JSON files and return a markdown before/after table.

    Motivation: AUDIT.md Correction 3 (Bug logged 2026-08-18) found that a
    hand-entered before/after table produced a wrong delta (−0.141 instead of
    −0.003) and a fabricated causal explanation for the non-existent effect.
    Any before/after claim in an audit document must be produced by this
    function, not hand-entered.

    Usage:
        python scripts/diff_snapshot.py --compare before.json after.json
        python scripts/diff_snapshot.py --compare before.json after.json > table.md
    """
    with open(before_path, encoding="utf-8") as f:
        before = json.load(f)
    with open(after_path, encoding="utf-8") as f:
        after = json.load(f)

    rows: list[tuple[str, str, str, str, str]] = []  # (section, key, before, after, delta)

    def _flatten(d: dict, prefix: str = "") -> dict:
        out = {}
        for k, v in d.items():
            if k.startswith("_") or k == "tickers":
                continue
            full = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict):
                out.update(_flatten(v, full))
            elif isinstance(v, (int, float)):
                out[full] = float(v)
            elif isinstance(v, str):
                out[full] = v
        return out

    flat_before = _flatten(before)
    flat_after  = _flatten(after)

    all_keys = sorted(set(flat_before) | set(flat_after))
    for key in all_keys:
        bv = flat_before.get(key)
        av = flat_after.get(key)
        if bv is None and av is None:
            continue
        if isinstance(bv, str) or isinstance(av, str):
            if bv != av:
                rows.append((key, str(bv), str(av), "changed"))
            continue
        bv_f = float(bv) if bv is not None else None
        av_f = float(av) if av is not None else None
        if bv_f is None:
            rows.append((key, "MISSING", f"{av_f:.4f}", "added"))
        elif av_f is None:
            rows.append((key, f"{bv_f:.4f}", "MISSING", "removed"))
        elif abs(av_f - bv_f) > tol:
            rows.append((key, f"{bv_f:.4f}", f"{av_f:.4f}",
                         f"{av_f - bv_f:+.4f}"))

    before_label = before.get("_last_verified", os.path.basename(before_path))
    after_label  = after.get("_last_verified", os.path.basename(after_path))

    lines = [
        f"<!-- Machine-generated by scripts/diff_snapshot.py --compare -->",
        f"<!-- Before: {before_path} ({before_label}) -->",
        f"<!-- After:  {after_path} ({after_label}) -->",
        f"",
        f"| Metric | Before ({before_label}) | After ({after_label}) | Delta |",
        f"|--------|------------------------|----------------------|-------|",
    ]
    if rows:
        for key, bv, av, delta in rows:
            lines.append(f"| `{key}` | {bv} | {av} | {delta} |")
    else:
        lines.append(f"| *(no changes above tolerance {tol})* | | | |")

    return "\n".join(lines)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"),
                        help="Diff two snapshot JSON files and print a markdown table")
    parser.add_argument("--tol", type=float, default=0.001,
                        help="Numeric tolerance for changes (default 0.001)")
    args = parser.parse_args()

    if args.compare:
        before_path, after_path = args.compare
        for p in (before_path, after_path):
            if not os.path.exists(p):
                print(f"ERROR: {p} not found.", file=sys.stderr)
                sys.exit(1)
        print(_compare_snapshots(before_path, after_path, tol=args.tol))
        return

    if not os.path.exists(SNAPSHOT_PATH):
        print(f"ERROR: {SNAPSHOT_PATH} not found.", file=sys.stderr)
        sys.exit(1)

    snap = _load_snapshot()
    print(f"Snapshot dated {snap.get('_last_verified', 'unknown')}."
          f" Comparing against current output files.\n")

    all_missing = []
    all_missing += _diff("execution_study",
                         snap.get("execution_study", {}),
                         _extract_execution_study())
    all_missing += _diff("vol_forecast",
                         snap.get("vol_forecast", {}),
                         _extract_vol_forecast())
    all_missing += _diff("study9_lowfreq",
                         snap.get("study9_lowfreq", {}),
                         _extract_study9())

    print("\nDone.")
    if all_missing:
        print("\nERROR: the following snapshot keys could not be resolved from"
              " current outputs.\nA missing extractor makes a genuinely"
              " vanished metric indistinguishable from one never implemented.")
        for line in all_missing:
            print(line)
        sys.exit(1)
    else:
        print("All snapshot keys resolved. Changed values above require review"
              " — they are not automatic failures.")


if __name__ == "__main__":
    main()
