#!/usr/bin/env python3
"""study35_label.py -- Study 35 labeller: runs the frozen model (llama.cpp server on 127.0.0.1) on every masked prompt, greedy, grammar-constrained, ONE run per event.
PRIMARY = forced binary {Hawkish, Dovish}; REPORT-ONLY = three-way {Hawkish, Neutral, Dovish}.  Writes results/study35/labels.csv (labels, first-token log-probabilities, prompt SHA-256 and
token counts; NO statement text); the masked prompts are written to the gitignored data/study35_raw/prompts/.  Joins NO market data.  Usage:
    python src/study35_label.py --server http://127.0.0.1:8035 [--groups scored,buffer,contaminated] [--limit N]"""
import argparse
import csv
import hashlib
import json
import math
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import study35_text as T

GRAMMAR = {"binary": 'root ::= "Hawkish" | "Dovish"', "three": 'root ::= "Hawkish" | "Neutral" | "Dovish"'}
LABELS = {"binary": ("Hawkish", "Dovish"), "three": ("Hawkish", "Neutral", "Dovish")}
FIRST_TOKEN = {"Hawkish": "H", "Neutral": "N", "Dovish": "D"}
OUT = os.path.join(T.REPO, "results", "study35", "labels.csv")
PROMPTS = os.path.join(T.RAW, "prompts")
SCORE_FROM, SCORE_TO, BUFFER_FROM, CONT_FROM, CONT_TO = "2024-04-01", "2026-11-30", "2024-01-01", "2022-01-01", "2023-12-31"


def group_of(date: str):
    if SCORE_FROM <= date <= SCORE_TO:
        return "scored"
    if BUFFER_FROM <= date < SCORE_FROM:
        return "buffer"
    if CONT_FROM <= date <= CONT_TO:
        return "contaminated"
    return None


def tasks(ev: dict) -> list:
    """[(bank, date, group, prev_date, prev_row, cur_row)] for every event that has a preceding statement of the same bank."""
    out = []
    for b, L in ev.items():
        for i in range(1, len(L)):
            g = group_of(L[i][0])
            if g:
                out.append((b, L[i][0], g, L[i - 1][0], L[i - 1][1], L[i][1]))
    return sorted(out, key=lambda x: (x[2], x[0], x[1]))


def ask(server: str, prompt: str, mode: str) -> dict:
    req = {"prompt": prompt, "n_predict": 4, "temperature": 0, "n_probs": 10, "grammar": GRAMMAR[mode], "cache_prompt": False, "seed": 35}
    r = json.load(urllib.request.urlopen(urllib.request.Request(server + "/completion", data=json.dumps(req).encode(), headers={"Content-Type": "application/json"}), timeout=600))
    label = r["content"].strip()
    top = {x["token"]: x["logprob"] for x in r["completion_probabilities"][0]["top_logprobs"]}
    lp = {k: top.get(FIRST_TOKEN[k], float("-inf")) for k in LABELS[mode]}
    z = sum(math.exp(v) for v in lp.values()) or 1.0
    return {"label": label, "p_first": {k: math.exp(v) / z for k, v in lp.items()}, "tokens": r["tokens_evaluated"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="http://127.0.0.1:8035")
    ap.add_argument("--groups", default="scored,buffer,contaminated")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    ev = T.load_events()
    ts = [t for t in tasks(ev) if t[2] in a.groups.split(",")]
    if a.limit:
        ts = ts[:a.limit]
    os.makedirs(PROMPTS, exist_ok=True)
    rows = []
    for k, (b, d, g, pd_, prow, crow) in enumerate(ts, 1):
        prev, cur = T.mask(T.statement(b, prow)), T.mask(T.statement(b, crow))
        rec = {"bank": b, "date": d, "group": g, "prev_date": pd_}
        for mode in ("binary", "three"):
            p = T.build_prompt(prev, cur, tuple(x.lower() for x in LABELS[mode]))
            open(os.path.join(PROMPTS, f"{b}_{d}_{mode}.txt"), "w", encoding="utf-8").write(p)
            r = ask(a.server, p, mode)
            rec[mode] = r["label"].lower()
            rec[mode + "_p_hawkish"] = f"{r['p_first']['Hawkish']:.4f}"
            rec[mode + "_tokens"] = r["tokens"]
            rec[mode + "_prompt_sha256"] = hashlib.sha256(p.encode()).hexdigest()
        rows.append(rec)
        if k % 10 == 0:
            print(k, "/", len(ts), flush=True)
    cols = ["bank", "date", "group", "prev_date", "binary", "binary_p_hawkish", "binary_tokens", "binary_prompt_sha256", "three", "three_p_hawkish", "three_tokens", "three_prompt_sha256"]
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(rows)
    print("labelled", len(rows), "events ->", OUT)


if __name__ == "__main__":
    main()
