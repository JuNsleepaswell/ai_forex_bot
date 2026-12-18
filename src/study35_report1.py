#!/usr/bin/env python3
"""Study 35 report-only table (no prices): LLM binary label vs the actual policy decision (from baseline.csv), per bank."""
import csv, os, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(REPO, "results", "study35")


def load():
    base = {(r["bank"], r["date"]): r["call"] for r in csv.DictReader(open(os.path.join(R, "baseline.csv"), encoding="utf-8"))}
    lab = list(csv.DictReader(open(os.path.join(R, "labels.csv"), encoding="utf-8")))
    return base, lab


def table(group="scored"):
    base, lab = load()
    out = ["| Bank | hike H/D | cut H/D | hold H/D | directional events | agree (hike=H, cut=D) |", "|---|---|---|---|---|---|"]
    tot = {"hike": [0, 0], "cut": [0, 0], "hold": [0, 0]}
    for b in ("Fed", "ECB", "BoE", "BoJ", "RBA", "BoC"):
        c = {k: [0, 0] for k in tot}
        for r in lab:
            if r["bank"] != b or r["group"] != group:
                continue
            k = base[(b, r["date"])]
            c[k][0 if r["binary"] == "hawkish" else 1] += 1
        for k in tot:
            tot[k][0] += c[k][0]; tot[k][1] += c[k][1]
        n = c["hike"][0] + c["hike"][1] + c["cut"][0] + c["cut"][1]
        a = c["hike"][0] + c["cut"][1]
        out.append("| %s | %d/%d | %d/%d | %d/%d | %d | %d/%d |" % (b, *c["hike"], *c["cut"], *c["hold"], n, a, n))
    n = sum(tot["hike"]) + sum(tot["cut"]); a = tot["hike"][0] + tot["cut"][1]
    out.append("| **All** | %d/%d | %d/%d | %d/%d | %d | %d/%d |" % (*tot["hike"], *tot["cut"], *tot["hold"], n, a, n))
    return "\n".join(out), (a, n)


if __name__ == "__main__":
    for g in ("scored", "contaminated", "buffer"):
        t, _ = table(g)
        print("###", g); print(t)
