#!/usr/bin/env python3
"""
study36_fetch.py -- Study 36: download the two OFFICIAL San Francisco Fed files (no scraping; one request per file, 5 s apart; robots.txt allows the path):
  USMPD.xlsx                       U.S. Monetary Policy Event-Study Database (Acosta, Ajello, Bauer, Loria, Miranda-Agrippino 2025, SF Fed WP 2025-30)
  monetary-policy-surprises.zip    mps.csv (surprises STMT/PC/ME built from USMPD with the Acosta et al. method; percentage points, normalised to the 1-year Treasury yield)
Source: Federal Reserve Bank of San Francisco (frbsf.org).  Terms (frbsf.org/site-policies): reproduction without limit as to number if not for private gain and appropriately credited to the Federal Reserve Bank of San Francisco.
Files go to data/study36_raw/ (git-ignored); the SHA-256 and the download date are written to results/study36/source_index.csv.  Nothing here reads a price.
"""
import csv
import datetime
import hashlib
import os
import time
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(REPO, "data", "study36_raw")
FILES = {"USMPD.xlsx": "https://www.frbsf.org/wp-content/uploads/USMPD.xlsx",
         "monetary-policy-surprises.zip": "https://www.frbsf.org/wp-content/uploads/monetary-policy-surprises.zip"}
UA = "research-client (non-commercial academic research; polite, 5s delay)"
DELAY_S = 5


def fetch() -> list:
    os.makedirs(RAW, exist_ok=True)
    rows = []
    for k, (name, url) in enumerate(FILES.items()):
        if k:
            time.sleep(DELAY_S)
        data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60).read()
        open(os.path.join(RAW, name), "wb").write(data)
        rows.append({"file": name, "url": url, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "downloaded": datetime.date.today().isoformat()})
    os.makedirs(os.path.join(REPO, "results", "study36"), exist_ok=True)
    with open(os.path.join(REPO, "results", "study36", "source_index.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    return rows


if __name__ == "__main__":
    for r in fetch():
        print(r["file"], r["bytes"], r["sha256"][:16])
