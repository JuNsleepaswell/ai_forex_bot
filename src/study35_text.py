#!/usr/bin/env python3
"""study35_text.py -- Study 35 text pipeline: statement body extraction from the locally cached pages, MASKING of institution names and dates (nothing else), prompt construction.
Pure functions plus a loader of the cached statements (data/study35_raw/, gitignored).  No network access.  No market data."""
import csv
import hashlib
import html
import io
import os
import re

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(REPO, "data", "study35_raw")
MAN = os.path.join(RAW, "manual")
MAX_CHARS = 12000                      # = study35_cb_llm.MAX_CHARS_PER_STATEMENT

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
MON3 = "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec"


def clean(t: str) -> str:
    t = re.sub(r"<(script|style|nav|header|footer|noscript)[^>]*>.*?</\1>", " ", t, flags=re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip().replace("﻿", "")


def _cut(s: str, start: str, end: str, after_start: bool = True) -> str:
    m = re.search(start, s)
    if m:
        s = s[m.end() if after_start else m.start():]
    m = re.search(end, s) if end else None
    return s[:m.start()] if m else s


def body(bank: str, text: str) -> str:
    """The statement proper: start/end markers per bank remove navigation, headers, contacts and (BoE) the minutes."""
    s = text
    if bank == "Fed":
        s = _cut(s, r"For (?:immediate )?release(?: at)? [^A-Za-z]*(?:[ap]\.m\.\s*(?:EDT|EST)?)?\s*(?:Share\s*)?(?:-->\s*)*", r"For media inquiries|Implementation Note issued")
        s = re.sub(r"(?:-->\s*)+", " ", s)
    elif bank == "ECB":
        s = _cut(s, r"PRESS RELEASE\s*(?:\d+ \w+ \d{4}\s*)?Monetary policy decisions\s*\d{1,2} \w+ \d{4}\s*", r"Related topics|For media queries|Media contacts|Reproduction is permitted|European Central Bank Directorate General")
    elif bank == "BoJ":
        s = re.sub(r"^.*?(?=At the Monetary Policy Meeting|The Bank of Japan will|Statement on Monetary Policy\s+[A-Z][a-z]+\.? \d)", "", s, count=1, flags=re.S) if re.search(r"At the Monetary Policy Meeting", s) else s
        s = _cut(s, r"^(?:Statement on Monetary Policy\s+)?(?:" + MONTHS + r")\.? \d{1,2}, \d{4}\s*(?:Bank of Japan\s*)?(?:PDF Version \[PDF [^\]]*\]\s*)?", r"\(Reference\) Meeting hours|Meeting hours:|Release dates and times")
    elif bank == "BoE":
        s = _cut(s, r"Published on \d{1,2} \w+ \d{4}\s*", r"Minutes of the Monetary Policy Committee meeting|Monetary Policy Committee meeting, |\bMinutes\b\s+\d")
    elif bank == "RBA":
        s = _cut(s, r"Number \d{4}-\d+ Date \d{1,2} \w+ \d{4}\s*", r"More on the [A-Za-z0-9 ]{0,30}monetary policy decision|Enquiries Communications Department|Share Share on")
    elif bank == "BoC":
        s = _cut(s, r"Ottawa, Ontario [A-Za-z]+ \d{1,2}, \d{4}\s*", r"Information note|Related links|Media Relations Email")
        s = re.sub(r"Share this page (?:on \w+|by email)\s*", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# --- MASKING: institution names and dates only (currency, country and economic terms are kept) ---------------------------------------------------------------------------------
NAMES = [
    r"Federal Open Market Committee", r"FOMC", r"Federal Reserve(?: Board| System| Banks?)?", r"the Fed\b", r"Board of Governors", r"European Central Bank", r"ECB", r"Eurosystem",
    r"Governing Council", r"Bank of Japan", r"BOJ", r"BoJ", r"Policy Board", r"Monetary Policy Meeting(?: \(MPM\))?", r"\bMPM\b", r"Bank of England", r"BoE",
    r"Monetary Policy Committee(?: \(MPC\))?", r"\bMPC\b", r"Reserve Bank of Australia", r"\bRBA\b", r"Reserve Bank Board", r"Monetary Policy Board", r"Bank of Canada", r"\bBoC\b",
]
NAME_RE = re.compile("|".join(NAMES))
DATE_RES = [
    re.compile(r"\b\d{1,2}(?:st|nd|rd|th)?[ \-/](?:" + MONTHS + r"|" + MON3 + r")\.?,?[ \-/]\d{4}\b"),            # 27 March 2024
    re.compile(r"\b(?:" + MONTHS + r"|" + MON3 + r")\.? \d{1,2}(?:st|nd|rd|th)?,? \d{4}\b"),                      # March 27, 2024
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b"),
    re.compile(r"\b(?:" + MONTHS + r")(?:\.|,)? (?:\d{1,2}(?:st|nd|rd|th)?\b|\d{4}\b)"),                        # March 2024, March 27
    re.compile(r"\b\d{1,2}(?:st|nd|rd|th)? (?:" + MONTHS + r")\b"),                                              # 27 March
    re.compile(r"\b(?:" + MONTHS + r")\b(?!\s*(?:\d))"),                                                         # a bare month name (May is a date only when capitalised mid-sentence; accepted noise)
    re.compile(r"\b(?:Q[1-4]|[1-4]Q|first|second|third|fourth) quarter of (?:19|20)\d{2}\b", re.I), re.compile(r"\bQ[1-4] ?(?:19|20)\d{2}\b"),
    re.compile(r"\b(?:fiscal |financial |calendar )?(?:year |years )?(?:19|20)\d{2}(?:/\d{2,4}| ?[-–] ?(?:19|20)?\d{2})?\b"),   # a bare year or 2024/25
]


def mask(s: str) -> str:
    s = NAME_RE.sub("[BANK]", s)
    for r in DATE_RES:
        s = r.sub("[DATE]", s)
    s = re.sub(r"(\[DATE\][ ,]*){2,}", "[DATE] ", s)
    return re.sub(r"\s+", " ", s).strip()


INSTR = ("Below are two monetary policy statements from the same central bank: the PREVIOUS statement and the CURRENT statement. Compare the CURRENT statement with the PREVIOUS one. "
         "Is the CURRENT statement more hawkish (tighter, less accommodative, more concerned about inflation) or more dovish (easier, more accommodative, more concerned about growth) than the PREVIOUS one? "
         "Answer with one word: {opts}.")


def build_prompt(prev_masked: str, cur_masked: str, labels: tuple) -> str:
    opts = ", ".join(labels[:-1]) + " or " + labels[-1] if len(labels) > 1 else labels[0]
    user = INSTR.format(opts=opts) + "\n\nPREVIOUS STATEMENT:\n" + prev_masked[:MAX_CHARS] + "\n\nCURRENT STATEMENT:\n" + cur_masked[:MAX_CHARS] + "\n\nAnswer:"
    return "<|start_header_id|>user<|end_header_id|>\n\n" + user + "<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n\n"


# --- loader ------------------------------------------------------------------------------------------------------------------------------------------------------------------
def _read_event(bank: str, row: dict) -> str:
    if row.get("file"):                                               # manual page
        return clean(open(os.path.join(MAN, row["file"]), encoding="utf-8", errors="replace").read())
    u = row["url"]
    if u.endswith(".pdf"):
        from pypdf import PdfReader
        b = open(os.path.join(RAW, hashlib.sha1(u.encode()).hexdigest() + ".bin"), "rb").read()
        return re.sub(r"\s+", " ", " ".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(b)).pages)).strip()
    return clean(open(os.path.join(RAW, hashlib.sha1(u.encode()).hexdigest() + ".html"), encoding="utf-8", errors="replace").read())


def load_events() -> dict:
    """{bank: [(date, row)] sorted}; manual rows only status 'ok' and in-list."""
    ev = {}
    for r in csv.DictReader(open(os.path.join(REPO, "results", "study35", "events_index.csv"), encoding="utf-8")):
        ev.setdefault(r["bank"], []).append((r["date"], r))
    for r in csv.DictReader(open(os.path.join(REPO, "results", "study35", "manual_index.csv"), encoding="utf-8")):
        if r["status"] == "ok":
            ev.setdefault(r["bank"], []).append((r["date"], r))
    return {b: sorted(v, key=lambda x: x[0]) for b, v in ev.items()}


def statement(bank: str, row: dict) -> str:
    return body(bank, _read_event(bank, row))
