#!/usr/bin/env python3
"""study35_harvest.py -- Step 1 harvest of official monetary-policy statements (Fed, ECB, BoJ, BoE) into the gitignored cache
(data/study35_raw/) and a derived index (results/study35/events_index.csv: bank, date, url, text length, sha256 of the cleaned text; NO statement text).
Polite: >= 5 s per request (study35_fetch), robots honoured, non-commercial research use only (BoE, BoJ terms).  RBA and BoC are NOT harvested here (they answer 403 to scripted clients; see the Step 1 report)."""
import csv
import hashlib
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import study35_fetch as F

OUT = os.path.join(F.REPO, "results", "study35")
SCR = os.environ.get("S35_SCRATCH", "")
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], 1)}


def clean(t: str) -> str:
    t = re.sub(r"<(script|style|nav|header|footer)[^>]*>.*?</\1>", " ", t, flags=re.S | re.I)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", t).strip()


def fed_events() -> list:
    t = F.fetch("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")
    ds = sorted({a + b for a, b in re.findall(r"monetary(20(?:2[2-6]))(\d{4})a\.htm", t)})
    ds = [d for d in ds if d != "20250822" and d <= "20261130"]         # 2025-08-22 is the longer-run-goals statement, not a decision
    return [("Fed", f"{d[:4]}-{d[4:6]}-{d[6:]}", f"https://www.federalreserve.gov/newsevents/pressreleases/monetary{d}a.htm") for d in ds]


def ecb_events(links: dict) -> list:
    out = []
    for y, rows in links.items():
        for url, d6 in rows:
            d = f"20{d6[:2]}-{d6[2:4]}-{d6[4:]}"
            if d <= "2026-11-30":
                out.append(("ECB", d, "https://www.ecb.europa.eu" + url))
    return out


BOJ_PDF_2026 = ["260428", "260616", "260731", "260918", "261030"]      # statements published only as PDF (mpr_2026/k<date>a.pdf)


def pdf_text(b: bytes) -> str:
    import io
    from pypdf import PdfReader
    return " ".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(b)).pages)


def boj_events(links: dict) -> list:
    out = [("BoJ", f"20{d[:2]}-{d[2:4]}-{d[4:]}", f"https://www.boj.or.jp/en/mopo/mpmdeci/mpr_2026/k{d}a.pdf") for d in BOJ_PDF_2026]
    for y, rows in links.items():
        for url, d6 in rows:
            d = f"20{d6[:2]}-{d6[2:4]}-{d6[4:]}"
            if d <= "2026-11-30":
                out.append(("BoJ", d, "https://www.boj.or.jp" + url))
    return out


def boe_events() -> list:
    out = []
    plan = {2022: "february march may june august september november december", 2023: "february march may june august september november december",
            2024: "february march may june august september november december", 2025: "february march may june august september november december",
            2026: "february march april june july september november"}
    for y, ms in plan.items():
        for m in ms.split():
            u = f"https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/{y}/{m}-{y}"
            try:
                t = F.fetch(u)
            except Exception as e:
                print("BoE skip", u, str(e)[:50]); continue
            mm = re.search(r"Published on (\d{1,2}) ([A-Z][a-z]+) (\d{4})", clean(t))
            if not mm:
                print("BoE no date", u); continue
            d = f"{mm.group(3)}-{MONTHS[mm.group(2).lower()]:02d}-{int(mm.group(1)):02d}"
            out.append(("BoE", d, u))
    return out


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    ecb = json.load(open(os.path.join(SCR, "ecb_links.json")))
    boj = json.load(open(os.path.join(SCR, "boj_links.json")))
    ev = fed_events() + ecb_events(ecb) + boj_events(boj) + boe_events()
    rows = []
    for bank, d, u in sorted(ev, key=lambda x: (x[0], x[1])):
        try:
            if u.endswith(".pdf"):
                b = F.fetch_bytes(u); t = re.sub(r"\s+", " ", pdf_text(b)).strip(); src, meth = hashlib.sha256(b).hexdigest(), "pdf-pypdf"
            else:
                raw = F.fetch(u); t = clean(raw); src, meth = hashlib.sha256(raw.encode()).hexdigest(), "html-strip"
            rows.append((bank, d, u, len(t), hashlib.sha256(t.encode()).hexdigest(), meth, src))
        except Exception as e:
            rows.append((bank, d, u, -1, "ERR " + str(e)[:60], "", ""))
    with open(os.path.join(OUT, "events_index.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["bank", "date", "url", "chars", "text_sha256", "extraction", "source_sha256"]); w.writerows(rows)
    print(len(rows), "events indexed;", sum(1 for r in rows if r[3] < 0), "errors")


if __name__ == "__main__":
    main()
