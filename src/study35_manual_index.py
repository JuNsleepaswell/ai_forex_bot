#!/usr/bin/env python3
"""study35_manual_index.py -- identify, rename and index the RBA / BoC statement pages the user saved by hand (data/study35_raw/manual/).
Bank and decision date are read from the page content (canonical link, title, date line), never from the file name; files are renamed to RBA_YYYY-MM-DD.html / BoC_YYYY-MM-DD.html.
Writes results/study35/manual_index.csv (bank, date, file, expected?, canonical url, chars, text sha256, file sha256, date-on-page, status) and reports what is still missing.  No network access."""
import csv
import glob
import hashlib
import html
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAN = os.path.join(REPO, "data", "study35_raw", "manual")
LIST = os.path.join(REPO, "results", "study35", "manual_download_list.csv")
OUT = os.path.join(REPO, "results", "study35", "manual_index.csv")
MON = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], 1)}
DATE = r"(\d{1,2}) ([A-Z][a-z]+) (20\d\d)"
DATE_US = r"([A-Z][a-z]+) (\d{1,2}), (20\d\d)"


def clean(t: str) -> str:
    t = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", t, flags=re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def identify(raw: str) -> tuple:
    """-> (bank, iso date or None, canonical url or '')"""
    can = (re.findall(r'rel="canonical"\s+href="([^"]+)"', raw) or re.findall(r'href="([^"]+)"\s+rel="canonical"', raw) or [""])[0]
    s = clean(raw)
    if "/int-rate-decisions/" in can:                               # the RBA decision-list pages are indexes, not statements
        return "RBA-INDEX", None, can
    if "rba.gov.au" in can or "Reserve Bank of Australia" in s[:600]:
        m = re.search(r"(?:Date|Released)[: ]+" + DATE, s) or re.search(r"Media Release Number[^D]{0,40}Date " + DATE, s) or re.search(DATE, s[s.find("Media Release"):] if "Media Release" in s else s)
        d = f"{m.group(3)}-{MON[m.group(2).lower()]:02d}-{int(m.group(1)):02d}" if m and m.group(2).lower() in MON else None
        return "RBA", d, can
    if "bankofcanada.ca" in can or "Bank of Canada" in s[:600]:
        mu = re.search(r"/(20\d\d)/(\d\d)/fad-press-release-(20\d\d)-(\d\d)-(\d\d)/", can)
        d = f"{mu.group(3)}-{mu.group(4)}-{mu.group(5)}" if mu else None       # decision date = the date in the page's canonical URL (the page chrome carries unrelated "latest news" dates)
        mp = re.search(DATE_US + r" (?:PRESS )?RELEASE", s)                   # date line of the release itself, used as the check
        page = f"{mp.group(3)}-{MON[mp.group(1).lower()]:02d}-{int(mp.group(2)):02d}" if mp and mp.group(1).lower() in MON else None
        if d and page and d != page:
            return "BoC", d, can + " |PAGEDATE:" + page
        return "BoC", d, can
    return "?", None, can


def main() -> None:
    exp = {(r["bank"], r["date"]): r for r in csv.DictReader(open(LIST, encoding="utf-8"))}
    rows, seen = [], {}
    for f in sorted(glob.glob(os.path.join(MAN, "*.html"))):
        raw = open(f, encoding="utf-8", errors="replace").read()
        bank, d, can = identify(raw)
        status = []
        m = re.search(r"/(mr-\d\d-\d\d)\.html", can)
        if "|PAGEDATE:" in can:
            status.append("DATE MISMATCH: canonical " + d + ", page " + can.split("|PAGEDATE:")[1]); can = can.split("|PAGEDATE:")[0]
        key = (bank, d)
        if bank == "RBA" and m:                                    # cross-check page date against the expected list through the canonical URL
            hit = [k for k, r in exp.items() if r["url"] == can]
            if hit and d != hit[0][1]:
                status.append(f"DATE MISMATCH: page says {d}, list says {hit[0][1]}")
            if hit and not d:
                d, key = hit[0][1], hit[0]
        if bank == "RBA-INDEX":
            pass
        elif bank == "?" or not d:
            status.append("UNIDENTIFIED")
        elif key not in exp:
            status.append("NOT IN LIST" + (" (outside the 2026-11-30 window; unused)" if d > "2026-11-30" else ""))
        if key in seen and bank != "RBA-INDEX":
            status.append("DUPLICATE of " + seen[key])
        t = clean(raw)
        if bank == "RBA-INDEX":
            status.append("INDEX PAGE (not a statement; ignored)")
            new = "RBA-INDEX_" + re.sub(r"\W+", "_", can.split("rba.gov.au")[1].strip("/")) + ".html"
        else:
            new = f"{bank}_{d}.html" if d and bank != "?" else os.path.basename(f)
        if os.path.basename(f) != new and "DUPLICATE" not in " ".join(status) and not os.path.exists(os.path.join(MAN, new)):
            os.rename(f, os.path.join(MAN, new))
            side = f[:-5] + "_files"
            if os.path.isdir(side):
                os.rename(side, os.path.join(MAN, new[:-5] + "_files"))
        seen.setdefault(key, new)
        rows.append((bank, d or "", new, "yes" if key in exp else "no", can, len(t), hashlib.sha256(t.encode()).hexdigest(), hashlib.sha256(open(os.path.join(MAN, new), "rb").read() if os.path.exists(os.path.join(MAN, new)) else raw.encode()).hexdigest(), "; ".join(status) or "ok"))
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["bank", "date", "file", "in_list", "canonical_url", "chars", "text_sha256", "file_sha256", "status"]); w.writerows(rows)
    have = {(r[0], r[1]) for r in rows if r[8] == "ok"}
    miss = [k for k in exp if k not in have]
    print(len(rows), "files;", sum(1 for r in rows if r[8] == "ok"), "ok;", len(miss), "of", len(exp), "expected still missing")
    for r in rows:
        if r[8] != "ok":
            print("  PROBLEM", r[2], r[8])
    for b, d in miss:
        print("  MISSING", b, d, exp[(b, d)]["url"])


if __name__ == "__main__":
    main()
