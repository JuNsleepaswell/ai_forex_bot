#!/usr/bin/env python3
"""Study 35 rate-change baseline: hike/cut/hold read from the decision sentence of each statement (no prices).  Writes results/study35/baseline.csv (event, call, short citation)."""
import csv, os, re, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study35_text as T

NUM = r"(?:\d+(?:\.\d+)?|a quarter|half|one-quarter|one quarter)"
SENT = r"(?:[^.]|\.(?=\d))*\."          # a sentence; a full stop followed by a digit is a decimal point
PAT = {
    "Fed": r"(?=[^.]*federal funds rate)" + SENT,
    "ECB": r"(?=[^.]*(?:deposit facility|interest rate))" + SENT,
    "BoE": r"(?=[^.]*Bank Rate)" + SENT,
    "BoJ": r"(?=[^.]*call rate)" + SENT,
    "RBA": r"(?=[^.]*cash rate)" + SENT,
    "BoC": r"(?=[^.]*(?:overnight rate|policy rate|policy interest rate))" + SENT,
}
UP = re.compile(r"\b(raise[ds]?|raising|increase[ds]?|increasing|hike[ds]?|to raise)\b", re.I)
DN = re.compile(r"\b(lower(?:s|ed|ing)?|cut|cuts|reduc(?:e|es|ed|ing)|decreas(?:e|es|ed|ing))\b", re.I)
HOLD = re.compile(r"\b(maintain(?:s|ed|ing)?|unchanged|keep|keeps|kept|hold|holds|held|remain(?:s|ed)? at|leave|leaves|left|stay(?:s|ed)? at|at around|to remain)\b", re.I)


def decision_sentence(bank, txt):
    """first sentence that states the current decision (an action verb on the policy rate), else None"""
    for m in re.finditer(PAT[bank], txt):
        s = m.group(0).strip()
        if bank == "ECB" and not re.search(r"decided to (?:raise|increase|lower|reduce|keep|leave)|will (?:remain unchanged|be (?:increased|decreased))", s):
            continue                                         # skip forward-guidance sentences ("before it starts raising the key rates")
        if UP.search(s) or DN.search(s) or HOLD.search(s):
            return s
    return None


def call_of(s):
    if s is None:
        return "?"
    up, dn, hd = bool(UP.search(s)), bool(DN.search(s)), bool(HOLD.search(s))
    if up and not dn:
        return "hike"
    if dn and not up:
        return "cut"
    if hd and not up and not dn:
        return "hold"
    return "?"


def boj_level(txt):
    """BoJ policy-rate level in percent: call-rate guideline 'remain at around X' (X or 'a to b' -> midpoint), else the pre-2024-03 negative rate 'minus 0.1'"""
    m = re.search(r"call rate to remain at around (\d+(?:\.\d+)?)(?: to (\d+(?:\.\d+)?))? percent", txt)
    if m:
        a = float(m.group(1)); b = float(m.group(2)) if m.group(2) else a
        return (a + b) / 2, m.group(0)
    if re.search(r"interest rate of minus 0\.1 percent", txt):
        return -0.1, "negative interest rate of minus 0.1 percent"
    return None, ""


def run():
    ev = T.load_events()
    rows = []
    for b in ("Fed", "ECB", "BoE", "BoJ", "RBA", "BoC"):
        prev = None
        for d, r in ev[b]:
            if d < "2022-01-01":
                continue
            txt = T.statement(b, r)
            if b == "BoJ":                                       # BoJ states a level, not a verb: the call is the change versus the previous statement's level
                lv, cit = boj_level(txt)
                call = "?" if lv is None else ("hold" if prev is None or abs(lv - prev) < 1e-9 else ("hike" if lv > prev else "cut"))
                cit = "%s (level %s%%; previous %s%%)" % (cit, lv, prev)
                prev = lv if lv is not None else prev
                rows.append({"bank": b, "date": d, "call": call, "citation": cit[:230]})
                continue
            s = decision_sentence(b, txt)
            rows.append({"bank": b, "date": d, "call": call_of(s), "citation": (s or "")[:230]})
    return rows


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rows = run()
    for r in rows:
        if "--show" in sys.argv:
            print(r["bank"], r["date"], r["call"], "|", r["citation"][:170])
    if "--write" in sys.argv:
        with open(os.path.join(REPO, "results", "study35", "baseline.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["bank", "date", "call", "citation"]); w.writeheader(); w.writerows(rows)
    from collections import Counter
    print(Counter((r["bank"], r["call"]) for r in rows))
