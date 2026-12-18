#!/usr/bin/env python3
"""
study36_events.py -- Study 36: build results/study36/events.csv (date, ME, STMT, PC, unscheduled, SEP) from the official SF Fed files (mps.csv for the surprises, USMPD 'Monetary Events' for the flags).
Surprises are in PERCENTAGE POINTS (SF Fed README: normalised to a one-for-one effect on the 1-year Treasury yield).  Source: Federal Reserve Bank of San Francisco, USMPD (Acosta, Ajello, Bauer, Loria and
Miranda-Agrippino 2025, SF Fed WP 2025-30).  No price is read here.  `fx_reaction()` reads the USMPD 30-minute/100-minute window returns in EURUSD and USDJPY (percent) for the REPORT-ONLY same-day table.
"""
import csv
import datetime as dt
import io
import os
import sys
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study36_xlsx as X  # noqa: E402

RAW = os.path.join(REPO, "data", "study36_raw")
OUT = os.path.join(REPO, "results", "study36", "events.csv")


def iso(serial) -> str:
    return (dt.date(1899, 12, 30) + dt.timedelta(days=int(float(serial)))).isoformat()


def _sheet(name):
    rows = X.read(os.path.join(RAW, "USMPD.xlsx"))[name]
    hdr = {k: v for k, v in rows[0].items()}
    return [{hdr[k]: r.get(k) for k in hdr} for r in rows[1:] if 0 in r and r.get(0) not in (None, "", "NA")]


def build() -> list:
    z = zipfile.ZipFile(os.path.join(RAW, "monetary-policy-surprises.zip"))
    mps = {r["Date"]: r for r in csv.DictReader(io.TextIOWrapper(z.open("mps.csv"), encoding="utf-8"))}
    flags = {iso(r["Date"]): r for r in _sheet("Monetary Events")}
    rows = []
    for d in sorted(mps):
        f = flags.get(d)
        rows.append({"date": d, "ME": mps[d]["ME"], "STMT": mps[d]["STMT"], "PC": mps[d]["PC"], "unscheduled": f["Unscheduled"] if f else "", "sep": f["SEP"] if f else "", "in_usmpd": int(f is not None)})
    return rows


def fx_reaction() -> dict:
    """{date: (EURUSD %, USDJPY %)} over the Monetary Events window (report-only; gitignored raw file)"""
    return {iso(r["Date"]): (float(r["EURUSD"]), float(r["USDJPY"])) for r in _sheet("Monetary Events") if r.get("EURUSD") not in (None, "NA") and r.get("USDJPY") not in (None, "NA")}


if __name__ == "__main__":
    rows = build()
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(len(rows), rows[0]["date"], rows[-1]["date"], "missing in USMPD:", sum(1 for r in rows if not r["in_usmpd"]))
