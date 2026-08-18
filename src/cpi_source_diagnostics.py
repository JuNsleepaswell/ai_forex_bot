"""
CPI source diagnostics for Study 11 (FX value factor).

Purpose
-------
Verify that every candidate CPI series is:
  (a) a level index (not a growth rate), and
  (b) current -- last observation within 4 months of today.

Also validates that FRED's published YoY growth series is consistent with
FRED's published level series over their overlap window (using correct bootstrap
from the *published* level, not from a level reconstructed from the same growth
series -- that would be circular).

Run this script and inspect the output before selecting final CPI sources for
fx_value.py.  The proxy-notes section of results/value/FINDINGS.md must cite
the series IDs confirmed here.

Usage:  python src/cpi_source_diagnostics.py
"""

import sys
from datetime import date, timedelta
from io import StringIO

import numpy as np
import pandas as pd
import requests

STALENESS_CUTOFF_MONTHS = 4   # series is "discontinued" if last obs > 4 months old
TODAY = date.today()


def fetch_fred(series_id: str) -> pd.Series:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    df = pd.read_csv(StringIO(resp.text), index_col=0, parse_dates=True)
    df.columns = [series_id]
    df.replace(".", np.nan, inplace=True)
    df[series_id] = pd.to_numeric(df[series_id], errors="coerce")
    return df.squeeze().dropna()


def is_live(last_date: pd.Timestamp) -> bool:
    cutoff = TODAY - timedelta(days=STALENESS_CUTOFF_MONTHS * 31)
    return last_date.date() >= cutoff


def describe_series(series_id: str) -> dict:
    try:
        s = fetch_fred(series_id)
        from_2000 = s.loc["2000":].dropna()
        last3 = s.tail(3)
        last_date = s.index[-1]
        last_val = float(s.iloc[-1])
        kind = "LEVEL" if last_val > 30 else "GROWTH_RATE"
        live = is_live(last_date)
        return {
            "id": series_id,
            "ok": True,
            "first": from_2000.index[0].strftime("%Y-%m") if len(from_2000) else "n/a",
            "last": last_date.strftime("%Y-%m"),
            "n": len(from_2000),
            "last_val": last_val,
            "kind": kind,
            "live": live,
            "last3": [(d.strftime("%Y-%m"), float(v)) for d, v in zip(last3.index, last3.values)],
            "series": s,
        }
    except Exception as e:
        return {"id": series_id, "ok": False, "error": str(e)[:80]}


def print_series_table(results: list[dict]) -> None:
    print(f"\n{'Series ID':<32} {'First':<8} {'Last':<8} {'N':>5} {'Last val':>10}  {'Kind':<12} {'Live?'}")
    print("-" * 90)
    for r in results:
        if not r["ok"]:
            print(f"  {r['id']:<30} ERROR: {r['error']}")
            continue
        live_str = "LIVE" if r["live"] else "DISCONTINUED"
        print(f"  {r['id']:<30} {r['first']:<8} {r['last']:<8} {r['n']:>5} {r['last_val']:>10.3f}  {r['kind']:<12} {live_str}")
        for d, v in r["last3"]:
            print(f"    {d}  {v:.4f}")


# ── 1. Level-index candidates (OECD MINMEI) ───────────────────────────────────

MINMEI_CANDIDATES = [
    ("GBRCPIALLMINMEI", "GBP"),
    ("JPNCPIALLMINMEI", "JPY"),
    ("CHECPIALLMINMEI", "CHF"),
    ("CANCPIALLMINMEI", "CAD"),
    ("NORCPIALLMINMEI", "NOK"),
    ("SWECPIALLMINMEI", "SEK"),
    ("AUSCPIALLMINMEI", "AUD"),
    ("NZLCPIALLMINMEI", "NZD"),
    ("USACPIALLMINMEI", "USD (cross-check)"),
    ("EAOCPIALLMINMEI", "EUR (EA)"),
]

print("=" * 90)
print("SECTION 1: OECD MINMEI level-index series")
print(f"Staleness cutoff: last observation must be >= {TODAY - timedelta(days=STALENESS_CUTOFF_MONTHS*31)}")
print("=" * 90)
minmei_results = [describe_series(sid) for sid, _ in MINMEI_CANDIDATES]
print_series_table(minmei_results)


# ── 2. YoY growth-rate candidates (M659N / Q659N) ─────────────────────────────

GROWTH_CANDIDATES = [
    ("CPALTT01GBM659N", "GBP"),
    ("CPALTT01JPM659N", "JPY"),
    ("CPALTT01CHM659N", "CHF"),
    ("CPALTT01CAM659N", "CAD"),
    ("CPALTT01NOM659N", "NOK"),
    ("CPALTT01SEM659N", "SEK"),
    ("CPALTT01AUQ659N", "AUD (quarterly)"),
    ("CPALTT01NZQ659N", "NZD (quarterly)"),
]

print("\n" + "=" * 90)
print("SECTION 2: OECD M659N / Q659N YoY growth-rate series")
print("=" * 90)
growth_results = [describe_series(sid) for sid, _ in GROWTH_CANDIDATES]
print_series_table(growth_results)


# ── 3. Primary USD and EUR candidates ─────────────────────────────────────────

PRIMARY_CANDIDATES = [
    ("CPIAUCNS",           "USD NSA level (BLS)"),
    ("CP0000EZ19M086NEST", "EUR HICP EA-19 level (2015=100)"),
    ("CP0000EZ20M086NEST", "EUR HICP EA-20 level (2015=100)"),
]

print("\n" + "=" * 90)
print("SECTION 3: Primary USD and EUR level series")
print("=" * 90)
primary_results = [describe_series(sid) for sid, _ in PRIMARY_CANDIDATES]
print_series_table(primary_results)


# ── 4. Japan-specific fallbacks ────────────────────────────────────────────────

JAPAN_CANDIDATES = [
    ("JPNCPIALLMINMEI",   "JPY OECD MINMEI (already checked)"),
    ("CPALTT01JPM659N",   "JPY OECD M659N growth (already checked)"),
    ("JPNCPIALLQNBQ",     "JPY OECD quarterly level?"),
    ("JCPI",              "Japan CPI FRED alias?"),
    ("JPNCPI",            "JPY CPI alternative?"),
    ("CP0000JPM086NEST",  "Japan HICP?"),
    ("CPALTT01JPM086NEST","Japan OECD M086NEST?"),
    ("JPNCPICORMINMEI",   "Japan core CPI MINMEI?"),
]

print("\n" + "=" * 90)
print("SECTION 4: Japan-specific CPI fallback search")
print("=" * 90)
japan_results = [describe_series(sid) for sid, _ in JAPAN_CANDIDATES]
print_series_table(japan_results)


# ── 5. Overlap-window chain-link validation (non-circular) ────────────────────
#
# For each currency that has BOTH a MINMEI level series AND an M659N growth
# series: bootstrap from the published LEVEL for the first 12 months, then
# chain-link forward using ONLY the published growth series.  Compare the
# chain-linked level to the published level over the overlap window.
#
# This is the non-circular test: it compares two *independently published*
# FRED series and reveals any inconsistency between them.

print("\n" + "=" * 90)
print("SECTION 5: Non-circular overlap-window chain-link validation")
print("  Bootstrap: first 12 months from PUBLISHED level series")
print("  Forward pass: ONLY published growth series")
print("  Compare: chain-linked result vs published level over overlap")
print("=" * 90)

OVERLAP_PAIRS = [
    ("GBRCPIALLMINMEI", "CPALTT01GBM659N", "GBP"),
    ("JPNCPIALLMINMEI", "CPALTT01JPM659N", "JPY"),
    ("CHECPIALLMINMEI", "CPALTT01CHM659N", "CHF"),
    ("CANCPIALLMINMEI", "CPALTT01CAM659N", "CAD"),
    ("NORCPIALLMINMEI", "CPALTT01NOM659N", "NOK"),
    ("SWECPIALLMINMEI", "CPALTT01SEM659N", "SEK"),
]

for level_id, growth_id, ccy in OVERLAP_PAIRS:
    print(f"\n  {ccy}: level={level_id}, growth={growth_id}")
    try:
        lev_s = fetch_fred(level_id).loc["2000":"2027"]
        gro_s = fetch_fred(growth_id).loc["2000":"2027"]

        # align to monthly index -- growth is already monthly
        overlap = lev_s.index.intersection(gro_s.index)
        if len(overlap) < 24:
            print(f"    SKIP: overlap only {len(overlap)} months")
            continue

        lev_ov = lev_s.loc[overlap]
        gro_ov = gro_s.loc[overlap]

        # Bootstrap: use the first 12 published level values (normalized to 100)
        base = float(lev_ov.iloc[0])
        synth = pd.Series(np.nan, index=overlap)
        for i in range(min(12, len(lev_ov))):
            synth.iloc[i] = float(lev_ov.iloc[i]) / base * 100.0

        # Chain forward from month 12 using ONLY the published growth series
        for i in range(12, len(synth)):
            g = float(gro_ov.iloc[i])
            if np.isfinite(g) and np.isfinite(synth.iloc[i - 12]):
                synth.iloc[i] = synth.iloc[i - 12] * (1.0 + g / 100.0)

        synth = synth.dropna()
        lev_norm = lev_ov / base * 100.0

        # Compare over the forward-chained region only (month 12+)
        fwd_idx = overlap[12:]
        shared_fwd = fwd_idx.intersection(synth.index)

        log_lev = np.log(lev_norm.loc[shared_fwd])
        log_syn = np.log(synth.loc[shared_fwd])
        diff = (log_lev - log_syn).abs()

        # Also check signal (deviation from rolling mean)
        rm_lev = log_lev.rolling(60, min_periods=36).mean()
        rm_syn = log_syn.rolling(60, min_periods=36).mean()
        dev_lev = (log_lev - rm_lev).dropna()
        dev_syn = (log_syn - rm_syn).dropna()
        shared_sig = dev_lev.index.intersection(dev_syn.index)
        sig_diff = (dev_lev.loc[shared_sig] - dev_syn.loc[shared_sig]).abs()

        print(f"    Overlap months: {len(shared_fwd)}")
        print(f"    Max |log(published_level) - log(chain_linked)|: {diff.max():.6f}")
        print(f"    Mean |log error|:                               {diff.mean():.6f}")
        print(f"    Max signal error (rolling-mean deviation):      {sig_diff.max():.6f}")
        threshold = 0.002
        ok = diff.max() < threshold
        print(f"    -> {'CONSISTENT (< 0.002)' if ok else f'INCONSISTENT (>= 0.002) -- chain-link NOT safe'}")

    except Exception as e:
        print(f"    FAILED: {e}")

print("\n" + "=" * 90)
print("Done.")
print("=" * 90)
