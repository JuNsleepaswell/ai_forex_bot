#!/usr/bin/env python3
"""
bug31_rebuild.py -- build the clock-corrected data tree  data/bug31_corrected/data/  (originals in data/ are NEVER modified).

For each ticker: corrected H1 and M15 (bug31_clock.correct_clock), H4 and D1 rebuilt from the corrected H1 (FX validated pairs),
original H4/D1 for XAUUSD, date-filtered H4/D1 for US500; then SUPER_dataset rebuilt with src/02_multiframe_feature_engineering.py
run unchanged inside data/bug31_corrected/ (it reads and writes 'data/...' relative to the working directory).
Usage: python src/bug31_rebuild.py [--tickers A,B] [--control]   (--control rebuilds from UNCORRECTED raw into data/bug31_control/ to
prove the rebuild pipeline reproduces the existing SUPER files)
"""
import argparse
import importlib.util
import json
import os
import shutil
import sys

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import bug31_clock as bc  # noqa: E402

ALL = ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDCAD", "USDJPY", "XAUUSD", "AUDCAD", "AUDNZD", "EURAUD", "NZDCAD", "EURGBP", "CADCHF",
       "USDCHF", "US500"]


def load(t, tf):
    d = pd.read_csv(os.path.join(REPO, "data", f"{t}_{tf}.csv"), parse_dates=["time"]).set_index("time").sort_index()
    return d[~d.index.duplicated()]


def save(d, root, t, tf):
    d.to_csv(os.path.join(root, "data", f"{t}_{tf}.csv"))


def run_02(root, ticker):
    spec = importlib.util.spec_from_file_location("fe02", os.path.join(REPO, "src", "02_multiframe_feature_engineering.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    cwd = os.getcwd()
    os.chdir(root)
    try:
        m.main(ticker)
    finally:
        os.chdir(cwd)


def build(root, tickers, control):
    os.makedirs(os.path.join(root, "data"), exist_ok=True)
    report = {}
    for t in tickers:
        rep = {}
        h1 = load(t, "H1")
        m15 = load(t, "M15")
        if control:
            h1c, m15c, h4c, d1c = h1, m15, load(t, "H4"), load(t, "D1")
        else:
            h1c, rep["h1"] = bc.correct_clock(h1, t, "H1", return_report=True)
            m15c, rep["m15"] = bc.correct_clock(m15, t, "M15", return_report=True)
            if t in bc.VALIDATED_FX:
                h4c, d1c = bc.rebuild_h4(h1c), bc.rebuild_d1(h1c)
            else:
                h4c, d1c = load(t, "H4"), load(t, "D1")
                if t == "US500":
                    h4c, d1c = h4c[h4c.index >= bc.US500_FIRST_VALID], d1c[d1c.index >= bc.US500_FIRST_VALID]
        for d, tf in ((h1c, "H1"), (m15c, "M15"), (h4c, "H4"), (d1c, "D1")):
            save(d, root, t, tf)
        if t == "US500" and not control:
            # exclusion before 2016: keep the existing SUPER (features were computed on the full history) restricted by date
            s = pd.read_csv(os.path.join(REPO, "data", "US500_SUPER_dataset.csv"), index_col=0, parse_dates=True)
            s = s[s.index >= bc.US500_FIRST_VALID]
            s.to_csv(os.path.join(root, "data", "US500_SUPER_dataset.csv"))
            rep["super"] = {"rows": int(len(s)), "note": "existing SUPER restricted to >= 2016-01-01 (unvalidated clock before)"}
        else:
            run_02(root, t)
            s = pd.read_csv(os.path.join(root, "data", f"{t}_SUPER_dataset.csv"), index_col=0, parse_dates=True)
            rep["super"] = {"rows": int(len(s)), "first": str(s.index[0]), "last": str(s.index[-1])}
        report[t] = rep
        print(t, rep, flush=True)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", default=",".join(ALL))
    ap.add_argument("--control", action="store_true")
    a = ap.parse_args()
    root = os.path.join(REPO, "data", "bug31_control" if a.control else "bug31_corrected")
    rep = build(root, [x.strip() for x in a.tickers.split(",")], a.control)
    json.dump(rep, open(os.path.join(root, "build_report.json"), "w"), indent=1, default=str)
