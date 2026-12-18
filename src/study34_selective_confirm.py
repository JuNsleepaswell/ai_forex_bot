#!/usr/bin/env python3
"""
study34_selective_confirm.py -- Study 34: ONE pre-registered confirmation test of a selection-half finding in Study 18's XGBoost GBPUSD H1 predictions.

Origin.  A descriptive selective-prediction check (not committed, no gates) took the Study 18 out-of-sample predictions for all 27 walk-forward test windows, split them
chronologically (SELECTION = windows 0-13, test periods 2020-01-01..2023-07-01; CONFIRMATION = windows 14-26, 2023-07-01..2026-10-01) and looked at accuracy and pips among the
most confident predictions, SELECTION HALF ONLY.  Of about 60 FX (model x pair x coverage) slices, one cleared break-even by more than 2 SE: XGBoost, GBPUSD, top 1% confidence
(211 trades, accuracy 0.597 +- 0.034 vs break-even 0.510, z = +2.6; net +10.97 pips/trade).  That slice is a post-hoc pick from many; the same table showed XGBoost USDJPY at the
same coverage 3.6 SE BELOW break-even.  This study tests that single slice on the untouched confirmation half.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  What was looked at before this commit: the SELECTION half in full (accuracy, pips, break-even, trade counts for all
instruments and coverages), and for the CONFIRMATION half ONLY the number of trades per coverage slice (no outcome of any confirmation trade).  The implementation is added in a LATER
commit; tests/test_study34_selective_confirm.py fails if the constants block changes after the gates commit.  The confirmation half is opened ONCE for this slice only (a second run
is refused) and the producing commit is recorded.  Decisions made after any result are recorded ONLY as dated AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-18; committed BEFORE any confirmation outcome was opened)
# =============================================================================================
STUDY = "Study 34"
MODEL = "xgb"                        # Study 18 XGBoost (frozen code and recipe, unchanged)
TICKER = "GBPUSD"                    # H1 samples, 4-bar holds, as in Study 18
N_SEEDS = 5

# PREDICTIONS.  The out-of-sample probabilities were regenerated with Study 18's frozen code (src/study18_cnn_raw.py, run_models, 5 seeds, all windows) by
# src/study34_gen_predictions.py and stored OUTSIDE the repo (a local pickle).  Its SHA-256 is pinned here; the runner refuses a file with a different hash.
PRED_SHA256 = "47c2236cec3e6bde3952cbaca0c60e8a459956a6ca8a8024436b2b427b91e934"

# WINDOWS.  Walk-forward windows k = 0..26 of Study 18 (3-month test windows from 2020-01-01).  Split chronologically in half.
SELECTION_WINDOWS = tuple(range(0, 14))      # 2020-01-01 .. 2023-07-01   (used ONLY to fix the threshold below)
CONFIRMATION_WINDOWS = tuple(range(14, 27))  # 2023-07-01 .. 2026-10-01   (opened ONCE)

# ENSEMBLE AND THRESHOLD.  The 5-seed ensemble probability of a sample is the MEDIAN over the five seeds of that sample's predicted P(up).  Direction = sign(p - 0.5); confidence =
# |p - 0.5|.  The trade rule is: take every confirmation-window sample with confidence >= CONF_THRESHOLD.  CONF_THRESHOLD is the 99th percentile (numpy linear interpolation) of the
# ensemble confidence over the SELECTION windows of GBPUSD XGBoost, computed from selection data only; it is a fixed number and is NOT recomputed on confirmation data.
# (The selection analysis took per-seed 99th percentiles and the median of per-seed statistics; the ensemble-median definition used here gives a single trade set and a single
# p-value, and on the selection half selects the same number of trades, 211 of 21,055.  Per-seed 99th percentiles, for reference: 0.1964 0.2038 0.1895 0.1895 0.1920.)
SELECTION_QUANTILE = 0.99
CONF_THRESHOLD = 0.18896979093551636
N_SELECTION_SAMPLES = 21055                  # GBPUSD samples in windows 0-13 (sanity check on the data loaded)
N_SELECTION_TRADES_AT_THRESHOLD = 211        # selection samples at or above CONF_THRESHOLD (sanity check)

# COSTS.  Exactly Study 18's pricing (src/study18_cnn_raw.py price_trades): Study 13a median round-trip cost 6.87 broker points for GBPUSD (spread plus the $5/lot commission that the
# 13a round-trip figure already contains), plus financing at the Study 14 lagged policy-rate differential and median G10 mark-up pro-rated by hours held.  The Fusion $4/lot
# commission is slightly lower than 13a's $5, so this is slightly conservative.  Fusion spread was never measured; spreads are 13a's, from a prop-firm evaluation account.
COST_SOURCE = "Study 18 price_trades (13a RT 6.87 points for GBPUSD + financing pro rata)"

# BREAK-EVEN ACCURACY of the traded slice: per trade, gross pips = (+1 if correct else -1) * |exit - entry| in pips; with m = mean |move| (pips) and c = mean cost
# (13a round trip + financing paid, pips) over the traded slice, break-even accuracy = 0.5 + c / (2 m).  Computed on the confirmation trades themselves (costs are known
# ex ante; m is the unsigned move, independent of the prediction's direction).
# GATE A: accuracy > break-even, ONE-SIDED p < ALPHA.  T = mean(correct) - break-even.  Block bootstrap: blocks are ISO calendar weeks (year, week) of the entry time that
# contain at least one trade (handles overlapping 4-bar holds and the clustering of high-confidence signals); weeks resampled with replacement, BOOT_DRAWS draws, BOOT_SEED;
# T* = mean(correct*) - break-even (break-even held fixed); recentred one-sided p = fraction of draws with (T* - T) >= T.  PASS if T > 0 and p < ALPHA.
# GATE B: mean NET pips per trade > 0 (point estimate; spread + commission + financing as above).
# BOTH must pass.  MIN_TRADES: fewer than MIN_TRADES confirmation trades -> NOT EVALUABLE (both gates FAIL, p = 1).
ALPHA = 0.05
BOOT_DRAWS = 10_000
BOOT_SEED = 34
BLOCK = "ISO calendar week of entry_time"
MIN_TRADES = 50
GATES = ("A", "B")
GATES_COUNTED_IN_TALLY = 2
# VERDICT: CONFIRMED if A and B both pass; NOT EVALUABLE if trades < MIN_TRADES; KILLED if A fails; NOT CONFIRMED if A passes and B fails.
# REPORT-ONLY (no gate): trades, weeks (blocks), accuracy with naive and bootstrap SE, break-even, mean gross and net pips, net-pips bootstrap SE, the same statistics on the
# selection half with the same fixed threshold, accuracy among all confirmation trades (100% coverage) for context.
# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study34_selective_confirm.py)
# =============================================================================================
AMENDMENTS = [   # dated; outside the constants block; none changes a constant or a gate
    ("2026-12-18", "Implementation, before any confirmation outcome was opened: the frozen CONF_THRESHOLD was computed on the predictions in their stored float32 dtype; load_frame keeps that dtype (an up-cast to float64 moved the 99th percentile by about 1e-6).  tests/test_study34_selective_confirm.py reproduces the frozen number from the pinned file and the runner asserts the 211 of 21,055 selection trades before opening anything."),
]

import hashlib
import pickle
import subprocess

import numpy as np
import pandas as pd

OUT_DIR = os.path.join("results", "study34")


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def load_frame(path: str, check_hash: bool = True) -> pd.DataFrame:
    """All GBPUSD XGBoost test samples (windows 0-26): window k, entry/exit data, outcome y, the five seeds' P(up), their median and the confidence |median - 0.5|."""
    if check_hash and file_sha256(path) != PRED_SHA256:
        raise SystemExit("prediction file does not match the pinned SHA-256")
    D = pickle.load(open(path, "rb"))
    r, M = D["res"][MODEL][TICKER], D["meta"][TICKER]
    kk = np.repeat([w["k"] for w in r["win"]], [w["n_test"] for w in r["win"]])
    idx = np.asarray(r["idx"])
    assert len(kk) == len(idx) and r["p"].shape[0] == N_SEEDS
    p = np.asarray(r["p"])                    # native dtype (float32): the frozen threshold was computed on these values, NOT on an up-cast copy
    pm = np.median(p, axis=0)
    return pd.DataFrame({"k": kk, "entry_time": pd.to_datetime(np.asarray(M["entry_time"])[idx]), "exit_ts": pd.to_datetime(np.asarray(M["exit_ts"])[idx]),
                         "entry_open": np.asarray(M["entry_open"])[idx], "exit_close": np.asarray(M["exit_close"])[idx], "size": np.asarray(M["size"])[idx],
                         "y": np.asarray(M["y"])[idx], "p_med": pm, "conf": np.abs(pm - 0.5), "direction": np.sign(pm - 0.5)})


def selection_threshold(fr: pd.DataFrame) -> float:
    """99th percentile of ensemble confidence over the SELECTION windows only (the confirmation windows are never read)."""
    return float(np.quantile(fr.loc[fr.k.isin(SELECTION_WINDOWS), "conf"].to_numpy(), SELECTION_QUANTILE))


def break_even(cost_mean: float, move_mean: float) -> float:
    """Accuracy at which (2a - 1) * move - cost = 0."""
    return 0.5 + cost_mean / (2.0 * move_mean)


def price(sl: pd.DataFrame, carry_sig, mk) -> pd.DataFrame:
    """Study 18's own pricing of the traded samples -> gross, cost (13a RT + paid financing), net, |move|, all in pips."""
    import study18_cnn_raw as s18
    tr = sl[["direction", "entry_time", "exit_ts", "entry_open", "exit_close", "size"]].copy()
    tr.insert(0, "ticker", TICKER)
    pt = s18.price_trades(tr.reset_index(drop=True), carry_sig, mk)
    pip = s18.POINT_SIZE[TICKER] * s18.PIP_POINTS
    fin_pips = (pt["fin"] / pt["size"] * pt["entry_open"] / pip).to_numpy()
    gross, cost = pt["gross_pips"].to_numpy(), pt["cost_pips"].to_numpy()
    return pd.DataFrame({"gross": gross, "cost_c": cost - fin_pips, "net": gross - cost + fin_pips, "move": np.abs(sl["exit_close"].to_numpy() - sl["entry_open"].to_numpy()) / pip})


def week_blocks(entry_time: pd.Series) -> np.ndarray:
    iso = pd.DatetimeIndex(entry_time).isocalendar()
    return (iso["year"].astype(int) * 100 + iso["week"].astype(int)).to_numpy()


def week_bootstrap(values: np.ndarray, blocks: np.ndarray, stat_shift: float, draws: int = BOOT_DRAWS, seed: int = BOOT_SEED) -> dict:
    """Resample calendar weeks with replacement.  stat = mean(values) - stat_shift.  Returns the observed stat, bootstrap SE and the recentred one-sided p."""
    _, inv = np.unique(blocks, return_inverse=True)
    W = inv.max() + 1
    s = np.bincount(inv, weights=values, minlength=W)
    c = np.bincount(inv, minlength=W).astype(float)
    T = values.mean() - stat_shift
    idx = np.random.default_rng(seed).integers(0, W, size=(draws, W))
    Ts = s[idx].sum(axis=1) / c[idx].sum(axis=1) - stat_shift
    return {"T": float(T), "se": float(Ts.std(ddof=1)), "p": float(np.mean((Ts - T) >= T)), "weeks": int(W)}


def evaluate(fr: pd.DataFrame, windows, carry_sig, mk, threshold: float = CONF_THRESHOLD) -> dict:
    sl = fr[fr.k.isin(windows) & (fr.conf >= threshold)].reset_index(drop=True)
    n = len(sl)
    out = {"trades": n}
    if n == 0:
        return out
    pr = price(sl, carry_sig, mk)
    correct = ((sl.direction > 0) == (sl.y == 1)).to_numpy().astype(float)
    be = break_even(float(pr.cost_c.mean()), float(pr.move.mean()))
    blocks = week_blocks(sl.entry_time)
    a = week_bootstrap(correct, blocks, be)
    nb = week_bootstrap(pr.net.to_numpy(), blocks, 0.0)
    out.update({"acc": float(correct.mean()), "acc_se_naive": float(np.sqrt(correct.mean() * (1 - correct.mean()) / n)), "acc_se_boot": a["se"], "p_be": be, "T": a["T"], "p": a["p"], "weeks": a["weeks"],
                "gross": float(pr.gross.mean()), "net": float(pr.net.mean()), "net_se_boot": nb["se"], "cost": float(pr.cost_c.mean()), "move": float(pr.move.mean()),
                "first": str(sl.entry_time.min()), "last": str(sl.entry_time.max())})
    return out


def gates(res: dict) -> dict:
    if res["trades"] < MIN_TRADES:
        why = f"NOT EVALUABLE: {res['trades']} trades"
        return {"A": (False, why, f">= {MIN_TRADES}"), "B": (False, why, f">= {MIN_TRADES}")}
    return {"A": (bool(res["T"] > 0 and res["p"] < ALPHA), f"accuracy {res['acc']:.4f} vs break-even {res['p_be']:.4f} (T {res['T']:+.4f}, bootstrap SE {res['acc_se_boot']:.4f}); recentred one-sided p = {res['p']:.4f}", f"T > 0 and p < {ALPHA}"),
            "B": (bool(res["net"] > 0), f"mean net pips per trade {res['net']:+.3f}", "> 0")}


def verdict(res: dict, g: dict) -> str:
    if res["trades"] < MIN_TRADES:
        return "NOT EVALUABLE"
    if g["A"][0] and g["B"][0]:
        return "CONFIRMED"
    return "KILLED" if not g["A"][0] else "NOT CONFIRMED"


def git_head() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip()


def load_costs():
    import study18_cnn_raw as s18
    carry_sig, mk, _ = s18.load_financing()
    return carry_sig, mk


def _row(label: str, r: dict) -> str:
    if r["trades"] == 0:
        return f"| {label} | 0 |"
    return (f"| {label} | {r['trades']} | {r['weeks']} | {r['acc']:.4f} +- {r['acc_se_boot']:.4f} (naive {r['acc_se_naive']:.4f}) | {r['p_be']:.4f} | {r['gross']:+.3f} | {r['net']:+.3f} +- {r['net_se_boot']:.3f} | "
            f"{r['cost']:.2f} | {r['move']:.2f} | {r['first'][:10]} .. {r['last'][:10]} |")


def render(conf: dict, sel: dict, allc: dict, g: dict, verd: str, commit: str) -> str:
    L = ["# Study 34 -- selective confirmation: Study 18 XGBoost, GBPUSD H1, top-1% confidence: FINDINGS", "",
         f"Auto-generated by `src/study34_selective_confirm.py --confirm` from the single run; no hand-entered numbers.  Constants frozen in the gates commit.  Producing commit: `{commit}`.",
         f"Rule: 5-seed median P(up); trade every sample with |p - 0.5| >= {CONF_THRESHOLD} (99th percentile of the SELECTION windows 0-13), applied to CONFIRMATION windows 14-26.", "",
         f"## Verdict: **{verd}**", "", "| Gate | Result | Value | Threshold |", "|---|---|---|---|"]
    for k, (ok, v, t) in g.items():
        L.append(f"| {k} | {'PASS' if ok else 'FAIL'} | {v} | {t} |")
    hdr = ["| Set | trades | weeks (blocks) | accuracy +- bootstrap SE | break-even | mean gross pips | mean net pips +- bootstrap SE | mean cost pips | mean |move| pips | entries |", "|---|---|---|---|---|---|---|---|---|---|"]
    L += ["", "## Report-only", ""] + hdr + [_row("CONFIRMATION, fixed threshold (the test)", conf), _row("SELECTION, same fixed threshold (already seen)", sel),
                                           _row("CONFIRMATION, all samples (100% coverage, context)", allc)]
    return "\n".join(L) + "\n"


def render_note(verd: str, res: dict, commit: str) -> str:
    return (f"# Study 34 NOTE\n\n**Question.** Does the one selection-half slice that cleared break-even by more than 2 SE (Study 18 XGBoost, GBPUSD H1, top 1% confidence) also clear it on the untouched "
            f"confirmation half (windows 14-26, 2023-07-01..2026-10-01)?\n\n**Verdict (opened once):** {verd} ({res['trades']} trades).\n\nProducing commit: `{commit}`.  The slice was picked "
            f"post hoc from about 60 selection-half slices; this is the only confirmation test run on the confirmation half in this analysis.\n")


def update_registry(g: dict) -> None:
    p = os.path.join(REPO, "results", "gate_registry.csv")
    lines = open(p, "rb").read().decode("utf-8").split("\r\n")
    for i, ln in enumerate(lines):
        for k in GATES:
            if ln.startswith('"Study 34') and f" Gate {k} (" in ln:
                ok, val, thr = g[k]
                lines[i] = ln[:-1] + f"; CONFIRMATION {'PASS' if ok else 'FAIL'}: {val.replace(chr(34), '')} vs {thr}" + '"'
    open(p, "wb").write("\r\n".join(lines).encode("utf-8"))


def run_confirmation(pred_path: str) -> None:
    out = os.path.join(REPO, OUT_DIR)
    if os.path.exists(os.path.join(out, "confirmation_gates.csv")):
        raise SystemExit("the CONFIRMATION half has already been opened once; it is not rerun")
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "src", "tests"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    if dirty:
        raise SystemExit("uncommitted changes in src/ or tests/; commit them first so the producing commit is recorded")
    commit = git_head()
    fr = load_frame(pred_path)
    thr = selection_threshold(fr)
    assert abs(thr - CONF_THRESHOLD) < 1e-12, (thr, CONF_THRESHOLD)
    assert int(fr.k.isin(SELECTION_WINDOWS).sum()) == N_SELECTION_SAMPLES
    assert int(((fr.k.isin(SELECTION_WINDOWS)) & (fr.conf >= CONF_THRESHOLD)).sum()) == N_SELECTION_TRADES_AT_THRESHOLD
    carry_sig, mk = load_costs()
    conf = evaluate(fr, CONFIRMATION_WINDOWS, carry_sig, mk)
    sel = evaluate(fr, SELECTION_WINDOWS, carry_sig, mk)
    allc = evaluate(fr, CONFIRMATION_WINDOWS, carry_sig, mk, threshold=0.0)
    g = gates(conf)
    verd = verdict(conf, g)
    os.makedirs(out, exist_ok=True)
    pd.DataFrame([{"gate": k, "pass": ok, "value": v, "threshold": t} for k, (ok, v, t) in g.items()]).to_csv(os.path.join(out, "confirmation_gates.csv"), index=False)
    pd.DataFrame([{"set": n, **r} for n, r in (("confirmation", conf), ("selection", sel), ("confirmation_all", allc))]).to_csv(os.path.join(out, "confirmation_tables.csv"), index=False)
    open(os.path.join(out, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render(conf, sel, allc, g, verd, commit))
    open(os.path.join(out, "NOTE.md"), "w", encoding="utf-8", newline="\n").write(render_note(verd, conf, commit))
    update_registry(g)
    print(render(conf, sel, allc, g, verd, commit))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirm", action="store_true", help="open the confirmation half ONCE")
    ap.add_argument("--pred", default=os.environ.get("S34_PRED", ""), help="path of the pinned predictions pickle")
    a = ap.parse_args()
    if not a.confirm:
        raise SystemExit("pass --confirm to open the confirmation half (once)")
    run_confirmation(a.pred)
