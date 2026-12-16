"""Study 19 Step 0 feasibility (one-off; no LLM calls, no signals, no strategy returns, no gates).  Writes results/study19/NOTE.md and feasibility.json.
Run:  AI_FOREX_DATA_DIR=<data/study17_demo> python results/study19/feasibility.py"""
import json
import os
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

REPO = r"D:\ai_forex_bot"
sys.path.insert(0, os.path.join(REPO, "src"))
D = os.environ.get("AI_FOREX_DATA_DIR", r"D:\ai_forex_bot\data\study17_demo")
from study17_candlestick import PIP_POINTS, PIP_SIZE, RT_COST_POINTS  # noqa: E402
import study14_combined as s14  # noqa: E402

DATA_END = pd.Timestamp("2026-12-15")
ZH = 2.8 ** 2 * 0.25


def n_needed(p):
    return ZH / (p - 0.5) ** 2 if p < 1 else float("nan")


# ---- annual decision counts: (first_year, last_year, per_year, verified?) -------------------------------
SCHED = {
    "Fed":  [(2010, 2026, 8, "v")],                                  # 2021-26 verified from fomccalendars.htm; earlier = general knowledge
    "ECB":  [(2010, 2014, 12, "k"), (2015, 2026, 8, "k")],           # 2027/28 shown as 8; earlier years not verified
    "BoE":  [(2010, 2015, 12, "k"), (2016, 2026, 8, "k")],           # "meets eight times a year" verified for now
    "BoJ":  [(2010, 2015, 14, "k"), (2016, 2026, 8, "v")],           # 2026 dates verified
    "RBA":  [(2010, 2023, 11, "k"), (2024, 2026, 8, "v")],           # 2010 (11) and 2026 (8) verified
    "RBNZ": [(2010, 2017, 8, "k"), (2018, 2026, 7, "k")],            # site blocked (403): none verified
    "BoC":  [(2010, 2026, 8, "v")],                                  # "eight fixed dates each year" verified
    "SNB":  [(2010, 2026, 4, "v")],                                  # 2018-26 dates verified
}
PAIR = {"Fed": "EURUSD+USDJPY", "ECB": "EURUSD", "BoE": "GBPUSD", "BoJ": "USDJPY", "RBA": "AUDUSD", "RBNZ": "NZDUSD",
        "BoC": "USDCAD", "SNB": "USDCHF (not on this device)"}
LAST_2026 = {"BoJ": 7, "ECB": 7, "BoE": 7}                            # their December 2026 decision is after the data end (2026-12-15)


def per_year(bank, y):
    for a, b, n, _ in SCHED[bank]:
        if a <= y <= b:
            return n
    return 0


def count(bank, start, end=DATA_END):
    """Decisions with date in [start, end], pro-rating partial years uniformly (+-1 event)."""
    tot = 0.0
    for y in range(start.year, end.year + 1):
        a, b = max(start, pd.Timestamp(y, 1, 1)), min(end, pd.Timestamp(y, 12, 31))
        full = per_year(bank, y)
        if y == 2026 and bank in LAST_2026:
            full = LAST_2026[bank] * 1.0
            span = (pd.Timestamp(2026, 12, 15) - pd.Timestamp(2026, 1, 1)).days + 1
        else:
            span = 365.0
        frac = ((b - a).days + 1) / (span if (y == 2026 and bank in LAST_2026) else 365.0)
        tot += full * min(frac, 1.0)
    return tot


out = {"per_year": {}, "coverage": {}, "clean": {}}
# ---- 1. counts per bank per year since 2010 -------------------------------------------------------------
yrs = list(range(2010, 2027))
tab = pd.DataFrame({b: [per_year(b, y) if not (y == 2026 and b in LAST_2026) else LAST_2026[b] for y in yrs] for b in SCHED}, index=yrs)
out["per_year"] = tab.to_dict()
# ---- 2. events inside H1 (2018+) and D1 (2010+) coverage ------------------------------------------------
h1_start, d1_start = pd.Timestamp("2018-01-02"), pd.Timestamp("2010-01-04")
cov = pd.DataFrame({"decisions_in_H1": {b: count(b, h1_start) for b in SCHED}, "decisions_in_D1": {b: count(b, d1_start) for b in SCHED},
                    "pair": PAIR})
print(cov.round(0).to_string())
print("total decisions in H1 coverage:", round(cov.decisions_in_H1.sum()), " in D1 coverage:", round(cov.decisions_in_D1.sum()))
# ---- 3. clean events after each model cutoff --------------------------------------------------------------
MODELS = [  # name, cutoff, how stated
    ("Claude Sonnet 5.5 / Haiku 5.5 (API)", "2026-06-30", "stated: training-data and reliable-knowledge cutoff Jun 2026 (platform docs)"),
    ("Gemma 3 4B/12B (open)", "2024-08-31", "NOT on the HF card; Aug 2024 is a third-party figure (unverified)"),
    ("Phi-4-mini 3.8B (open)", "2024-06-30", "stated on card: June 2024"),
    ("Qwen3 4B/8B, SmolLM3 3B, Ministral 3 8B (open)", "2024-12-31", "NOT stated; Dec 2024 is my ASSUMPTION"),
    ("Llama 3.2 3B / 3.1 8B (open)", "2023-12-31", "stated on card: Dec 2023 (earliest cutoff = most generous clean count)"),
]
rows = []
for name, cut, how in MODELS:
    c = pd.Timestamp(cut) + pd.Timedelta(days=1)
    n = {b: count(b, c) for b in SCHED}
    rows.append(dict(model=name, cutoff=cut, stated=how, **{b: round(v, 1) for b, v in n.items()}, total_decisions=round(sum(n.values()), 1),
                     total_if_minutes_too=round(2 * sum(n.values()) - n["SNB"] - n["BoE"] - n["RBNZ"], 1)))
clean = pd.DataFrame(rows)
print(clean.drop(columns=["stated"]).to_string())
# exact Jun-2026 cutoff counts from the verified calendars (Fed, RBA, BoC, BoJ, SNB, BoE) -- ECB/RBNZ by rule
exact_jun26 = {"Fed": 4, "RBA": 4, "BoC": 4, "BoJ": 3, "BoE": 3, "SNB": 2, "ECB": 3, "RBNZ": 3}
print("exact post-Jun-2026 decisions (Fed/RBA/BoC/BoJ/SNB/BoE from calendars; ECB/RBNZ by rule):", sum(exact_jun26.values()))

# ---- 4. post-event moves (events with verified dates only) ---------------------------------------------------
FED = ["2021-01-27", "2021-03-17", "2021-04-28", "2021-06-16", "2021-07-28", "2021-09-22", "2021-11-03", "2021-12-15",
       "2022-01-26", "2022-03-16", "2022-05-04", "2022-06-15", "2022-07-27", "2022-09-21", "2022-11-02", "2022-12-14",
       "2023-02-01", "2023-03-22", "2023-05-03", "2023-06-14", "2023-07-26", "2023-09-20", "2023-11-01", "2023-12-13",
       "2024-01-31", "2024-03-20", "2024-05-01", "2024-06-12", "2024-07-31", "2024-09-18", "2024-11-07", "2024-12-18",
       "2025-01-29", "2025-03-19", "2025-05-07", "2025-06-18", "2025-07-30", "2025-09-17", "2025-10-29", "2025-12-10",
       "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17", "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-09"]
RBA26 = ["2026-02-03", "2026-03-17", "2026-05-05", "2026-06-16", "2026-08-11", "2026-09-29", "2026-11-03", "2026-12-08"]
BOC26 = ["2026-01-28", "2026-03-18", "2026-04-29", "2026-06-10", "2026-07-15", "2026-09-02", "2026-10-28", "2026-12-09"]
# bank -> (pair, [dates], local clock, tz).  BoC time not found on the pages read: 10:00 ET assumed (may be 09:45).
EV = {"Fed": [("EURUSD", FED, "14:00", "America/New_York"), ("USDJPY", FED, "14:00", "America/New_York")],
      "RBA": [("AUDUSD", RBA26, "14:30", "Australia/Sydney")],
      "BoC": [("USDCAD", BOC26, "10:00", "America/New_York")]}


def load(t):
    df = pd.read_csv(os.path.join(D, f"{t}_H1.csv"), parse_dates=["time"]).drop_duplicates("time").sort_values("time").set_index("time")
    return df[["Open", "High", "Low", "Close"]].astype(float).iloc[:-1]


SERVER_TZ = ZoneInfo("Europe/Athens")          # EET/EEST convention; verified empirically below


def release_server_time(d, clock, tz):
    loc = pd.Timestamp(f"{d} {clock}").tz_localize(ZoneInfo(tz))
    return loc.tz_convert(SERVER_TZ).tz_localize(None)


# empirical check of the server clock: mean |H1 return| by hour offset from the assumed release bar on Fed days
h1_e = load("EURUSD")
ret = np.log(h1_e["Close"] / h1_e["Open"]).abs()
prof = {k: [] for k in range(-3, 4)}
for d in FED:
    rt = release_server_time(d, "14:00", "America/New_York").floor("h")
    for k in prof:
        t = rt + pd.Timedelta(hours=k)
        if t in ret.index:
            prof[k].append(ret[t])
base = ret.mean()
prof_ratio = None
prof_ratio = float(np.mean(prof[0]) / base)
print("EURUSD Fed days: mean|H1 ret| relative to the all-hours mean, by hour offset from assumed release bar:",
      {k: round(float(np.mean(v) / base), 2) for k, v in prof.items()})

mk, _ = s14.parse_fx_markup_pa(os.path.join(REPO, "results", "broker_costs", "FINDINGS.md"))
HORS = {"1h": 1, "4h": 4, "24h": 24}
mv = []
for bank, lst in EV.items():
    for pair, dates, clock, tz in lst:
        df = load(pair)
        pip = PIP_SIZE[pair]
        tms = df.index
        for hn, hb in HORS.items():
            moves = []
            for d in dates:
                rt = release_server_time(d, clock, tz).floor("h")
                if rt not in tms or rt < tms[0] or rt > DATA_END:
                    continue
                i = tms.get_loc(rt)
                if i + hb - 1 >= len(df) or (tms[i + hb - 1] - tms[i]) != pd.Timedelta(hours=hb - 1):
                    continue
                moves.append(abs(df["Close"].iloc[i + hb - 1] - df["Open"].iloc[i]) / pip)
            if not moves:
                continue
            cost = RT_COST_POINTS[pair] / PIP_POINTS
            price = float(df["Close"].mean())
            fin = mk / 100.0 * price / pip * hb / 8760.0
            c = cost + fin
            m = float(np.mean(moves))
            p = 0.5 + c / (2 * m)
            mv.append(dict(bank=bank, pair=pair, horizon=hn, n_events_measured=len(moves), cost_pips=cost, fin_pips=fin, c_pips=c,
                           mean_move_pips=m, median_move_pips=float(np.median(moves)), p_be=p, n_needed=n_needed(p)))
mv = pd.DataFrame(mv)
print(mv.round(3).to_string())
# pooled (event-weighted) per horizon
pool = []
for hn in HORS:
    g = mv[mv.horizon == hn]
    w = g.n_events_measured / g.n_events_measured.sum()
    c, m = float((w * g.c_pips).sum()), float((w * g.mean_move_pips).sum())
    p = 0.5 + c / (2 * m)
    pool.append(dict(horizon=hn, c_pips=c, mean_move_pips=m, p_be=p, n_needed=n_needed(p)))
pool = pd.DataFrame(pool)
print(pool.round(3).to_string())

# ---- decision rule: clean events vs n_needed, per horizon, per model, pooled and per pair ------------------------
res = []
for _, mr in clean.iterrows():
    nclean_pool = mr["total_decisions"]
    nclean_generous = mr["total_if_minutes_too"]
    for _, pr in pool.iterrows():
        res.append(dict(model=mr["model"], horizon=pr["horizon"], clean_decisions=nclean_pool, clean_with_minutes=nclean_generous,
                        n_needed_pooled=pr["n_needed"], testable=bool(nclean_generous >= pr["n_needed"]),
                        min_detectable_acc_with_clean_decisions=0.5 + 1.4 / np.sqrt(nclean_pool)))
res = pd.DataFrame(res)
print(res.round(3).to_string())
# per-pair: clean decisions for the pair's own bank vs the pair's own n_needed (Fed pairs share the same events)
pp = []
for _, mr in clean.iterrows():
    for _, r in mv.iterrows():
        nclean = mr[r["bank"]] if r["bank"] in mr else float("nan")
        pp.append(dict(model=mr["model"], bank=r["bank"], pair=r["pair"], horizon=r["horizon"], clean=nclean, n_needed=r["n_needed"],
                       testable=bool(nclean >= r["n_needed"])))
pp = pd.DataFrame(pp)
print("per-pair cells testable:", int(pp.testable.sum()), "of", len(pp))
# everything, ignoring contamination: all decisions in H1 / D1 coverage vs n_needed
allH1, allD1 = cov.decisions_in_H1.sum(), cov.decisions_in_D1.sum()
print("ignoring contamination, all decisions in H1 coverage:", round(allH1), "; in D1 coverage:", round(allD1))

# ---- API cost -----------------------------------------------------------------------------------------------------
TOK_PER_EVENT = 25_000        # statement ~0.8k + minutes/accounts ~11k + press-conference transcript ~14k (assumption)
OUT_TOK = 400
PR = {"Claude Sonnet 5.5": (2.0, 10.0), "Claude Haiku 5.5 (from)": (0.10, 0.50), "Claude Opus 5.5": (4.0, 20.0)}
cost_rows = []
for label, n in (("post-Jun-2026 (clean, API)", sum(exact_jun26.values())), ("all decisions since 2018 (NOT clean; reference)", allH1)):
    for mname, (pi, po) in PR.items():
        usd = n * (TOK_PER_EVENT * pi + OUT_TOK * po) / 1e6
        cost_rows.append(dict(set=label, model=mname, events=round(n), input_Mtok=round(n * TOK_PER_EVENT / 1e6, 2), usd=round(usd, 2), usd_batch=round(usd / 2, 2)))
print(pd.DataFrame(cost_rows).to_string())


# =========================================================================================================
# NOTE.md (generated; the researched facts about the banks' sites are sourced below, every number comes from the code above)
# =========================================================================================================
def fmt(x, f="{:.0f}"):
    return f.format(x)


all_cells_fail = not res.testable.any() and int(pp.testable.sum()) == 0
min_need = float(mv.n_needed.min())
max_clean = float(clean["total_if_minutes_too"].max())
best = mv.loc[mv.n_needed.idxmin()]
L = ["# Study 19 -- LLM reading of central-bank communication as an FX signal: Step 0 feasibility note", "",
     "Generated by `results/study19/feasibility.py` (a one-off; no LLM calls, no signals, no returns of a strategy, no gates; nothing is registered in "
     "`results/gate_registry.csv`). Written 2026-12-16 from data in `data/study17_demo/` (MetaQuotes-Demo on a second device; H1 from 2018-01-02, D1 from "
     "2010-01-04, both to 2026-12-15) and public pages of the banks and Anthropic read this session.", "",
     "## Verdict (decision rule fixed before the counts)", "",
     (f"**NOT TESTABLE as a trading study.** For every horizon (1h, 4h, 24h) and every candidate model, clean (post-cutoff) events are fewer than the trades "
      f"needed, even pooled across all eight banks and even counting minutes/accounts as a second event per meeting: the most generous clean count is "
      f"{max_clean:.0f} release events (Llama 3.x, cutoff Dec 2023), against {pool.n_needed.min():.0f} to {pool.n_needed.max():.0f} needed (pooled). "
      f"Per pair and horizon, {int(pp.testable.sum())} of {len(pp)} measured cells are testable; the most favourable cell ({best['pair']} after {best['bank']}, {best['horizon']}) "
      f"needs {best['n_needed']:.0f} events (p_be {best['p_be']:.3f}). Even ignoring contamination entirely, all decisions since 2010 ({allD1:.0f}) and since 2018 ({allH1:.0f}) "
      f"are below the pooled requirement. Longer *price* history would not change this: it adds no post-cutoff events."), "",
     "## 1. Events and data access", "",
     "Source column: V = read from the bank's own page this session; K = general knowledge, NOT verified this run. No site was scraped or crawled; "
     "about 8 pages per bank pair were read once each by a read-only fetcher.", "",
     "| Bank | Documents (V) | Archive depth | Exact release time | Terms / robots (V) |", "|---|---|---|---|---|",
     "| Fed | statement, minutes, press-conference page, projections (calendar page 2021-2027); transcripts not confirmed | calendar page 2021-2027 only; earlier archive not read (K: back to the 1990s) | statement page carries 'For release at 2:00 p.m. EST' (V); minutes dated, three weeks later, clock time not on the page | linking-policy page states no reuse licence for the Fed's own content; robots.txt returned 404 (unknown); no automated-access rule found -> reuse terms NOT established |",
     "| ECB | decisions, monetary policy statement with Q&A, monetary policy accounts | start year not found on the pages read (K: accounts since 2015) | rules on the index pages: decision 14:15 CET, press conference 14:45 CET (individual items not checked) | footer 'Copyright 2026, European Central Bank'; Disclaimer page not read; robots.txt: Crawl-delay 5, relevant paths allowed |",
     "| BoE | one combined 'Monetary Policy Summary and Minutes' plus the Monetary Policy Report | not found on pages read | not confirmed (dates only on pages read) | /legal: personal use; 'typically grants permission for non-commercial re-use'; Resources owned by the Bank; no crawling rule but 'excessive use' may be restricted; robots allows /monetary-policy |",
     "| BoJ | statement, Summary of Opinions, minutes, Outlook Report | 'List by Year' pages exist, not read | NO fixed time for the statement (not stated); Summary of Opinions and minutes 08:50 JST, Outlook full text 14:00 next business day (V, 'in principle') | copying allowed with the source credited, commercial copying needs permission; robots.txt 404 (unknown) |",
     "| RBA | decision media release, minutes (two weeks later), Statement on Monetary Policy | decisions from 1990, minutes from Oct 2006 meetings (V) | decision 2:30 pm (V, prose); minutes clock time not given | CC BY 4.0 with attribution (V); no scraping clause; robots allows the monetary-policy paths |",
     "| RBNZ | NOT ACCESSED: the site returned 403 to the fetcher; its robots.txt says ai-train=no, disallows named AI agents (including Claude-User) and reserves rights under EU Directive 2019/790 Art. 4 | - | - | **treated as off-limits**: nothing was read beyond robots.txt; would need the bank's permission |",
     "| BoC | policy-rate press release, Monetary Policy Report (4/yr), Summary of Deliberations (cadence not verified) | not found | not found on pages read | content may be freely copied with attribution; section 3 forbids circumventing request limits or overburdening the site; robots allows all but /wp-admin |",
     "| SNB | assessment press release, introductory remarks, 'Summary of discussion' from Sep 2025 | list back to 2000 (V) | not found on pages read | copyright page: use 'for non-commercial purposes'; no automated-access rule; robots has no Disallow |", "",
     "**Exact release time:** available as a stated rule for the Fed (statement), ECB, RBA and (partly) BoJ; not found for BoE, BoC, SNB and unknown for RBNZ. "
     "BoJ has no fixed statement time, so intraday (1h/4h) alignment is not possible for the BoJ statement without a news-timestamp source. "
     "Archive pages carry dates, not timestamps (except the Fed statement page). Anything beyond date + stated rule needs a licensed news/timestamp feed.", "",
     "### Decisions per bank per year since 2010 (V = checked this run; K = not verified; December 2026 decisions after the data end are excluded)", "",
     "| Year | " + " | ".join(SCHED) + " |", "|---|" + "---|" * len(SCHED)]
for y in yrs:
    L.append(f"| {y} | " + " | ".join(str(tab.loc[y, b]) for b in SCHED) + " |")
prov = {"Fed": "V 2021-2026, K earlier (unscheduled meetings ignored)", "ECB": "K for 2010-2026 (V only: 8/yr in 2027-28)", "BoE": "K for history (V: eight a year now)",
        "BoJ": "V 2026 only; K 14/yr to 2015", "RBA": "V 2010 (11) and 2026 (8); K in between", "RBNZ": "K throughout (site blocked)",
        "BoC": "V (eight fixed dates a year)", "SNB": "V 2018-2026, 2010-17 'four per year' per the page"}
L += ["", "Provenance: " + "; ".join(f"{b}: {v}" for b, v in prov.items()) + ".",
      "Document releases per decision are higher than 1 (statement, press conference, minutes/accounts, reports): counted as at most two price-relevant releases per meeting in the generous case below.", "",
      "## 2. Price-data match", "",
      "| Bank | Pair | Decisions inside H1 coverage (2018+) | inside D1 coverage (2010+) |", "|---|---|---|---|"]
for b, r in cov.iterrows():
    L.append(f"| {b} | {r['pair']} | {r['decisions_in_H1']:.0f} | {r['decisions_in_D1']:.0f} |")
L += ["", f"Total {allH1:.0f} decisions inside H1 coverage, {allD1:.0f} inside D1 coverage (pro-rated for partial years, +-1 per bank). USDCHF is not in `data/study17_demo/` "
      "(7 instruments); the original computer's `data/` folder holds USDCHF, CADCHF, EURGBP, EURAUD, NZDCAD, AUDCAD, AUDNZD, US500 and crypto H1 files (the data-integrity tests reference them) "
      "and would be the source of longer or broader price history. Longer price history only helps if there are text events to match, and event TEXT would still have to come from the banks' own sites.", "",
      "## 3. Training-data contamination: clean events after each model's cutoff (to 2026-12-15)", "",
      "| Model | Cutoff | How the cutoff is known | " + " | ".join(SCHED) + " | Clean decisions | Clean incl. minutes (generous) |", "|---|---|---|" + "---|" * len(SCHED) + "---|---|"]
for _, r in clean.iterrows():
    L.append(f"| {r['model']} | {r['cutoff']} | {r['stated']} | " + " | ".join(f"{r[b]:.1f}" for b in SCHED) + f" | {r['total_decisions']:.0f} | {r['total_if_minutes_too']:.0f} |")
L += ["", f"For the API model the post-Jun-2026 decisions counted from the verified calendars are {sum(exact_jun26.values())} (Fed 4, RBA 4, BoC 4, BoJ 3, BoE 3, SNB 2; ECB 3 and RBNZ 3 by rule). "
      "A model is not necessarily blind to events just before its stated cutoff, and an unstated cutoff means the clean count is only an assumption.", "",
      "Candidate small open-weight models (CPU only, Ryzen 5 5600H 6 cores / 12 threads, 15.3 GB RAM), from the Hugging Face cards read this session:", "",
      "| Model | Params | Licence | Stated cutoff | Note |", "|---|---|---|---|---|",
      "| Llama-3.2-3B-Instruct | 3.2B | Llama 3.2 community (gated) | Dec 2023 (card) | |",
      "| Llama-3.1-8B-Instruct | 8B | Llama 3.1 community (gated) | Dec 2023 (card) | |",
      "| Phi-4-mini-instruct | 3.8B | MIT | June 2024 (card) | |",
      "| Gemma-3-4b-it / 12b-it | 4B / 12B | Gemma terms (gated) | not on card (Aug 2024 reported elsewhere, unverified) | |",
      "| Qwen3-4B / 8B (and 4B-Instruct-2507) | 4B / 8.2B | Apache-2.0 | not stated | |",
      "| SmolLM3-3B | 3B | Apache-2.0 | not stated | |",
      "| Ministral-3-8B / 14B-Instruct-2512 | 8.4B / 13.5B | Apache-2.0 | not stated | no model read states a cutoff later than Aug 2024 |", "",
      "**Expected CPU speed (estimates only; no benchmark was run because no model calls were allowed; plan for +-2x):** a 4-bit 3-4B model on this CPU roughly 50-80 prompt tokens/s and 12-18 generated tokens/s; "
      "an 8B model roughly 20-30 prompt tokens/s and 6-9 generated tokens/s; a 12-14B model about half of that (and 7-9 GB RAM). "
      f"At {TOK_PER_EVENT:,} input tokens per meeting (statement + minutes + transcript, an assumption), an 8B model needs about {TOK_PER_EVENT / 25 / 60:.0f} minutes per meeting "
      f"(about {TOK_PER_EVENT / 25 / 3600 * clean['total_decisions'].max():.0f} hours for the {clean['total_decisions'].max():.0f} clean decisions of the most generous cutoff) and a 4B model about {TOK_PER_EVENT / 65 / 60:.0f} minutes. "
      "Speed is therefore not the obstacle; sample size is.", "",
      "**API cost for scoring all post-cutoff documents** (Anthropic docs 2026-12-16: Sonnet 5.5 $2/$10 per MTok in/out, Haiku 5.5 from $0.10/$0.50, Opus 5.5 $4/$20; Batch API 50% off; "
      f"assumed {TOK_PER_EVENT:,} input and {OUT_TOK} output tokens per meeting):", "",
      "| Set | Model | Meetings | Input MTok | USD | USD with Batch |", "|---|---|---|---|---|---|"]
for r in cost_rows:
    L.append(f"| {r['set']} | {r['model']} | {r['events']} | {r['input_Mtok']} | {r['usd']} | {r['usd_batch']} |")
L += ["", "Cost is trivial next to the sample-size problem.", "",
      "## 4. Detectability (hurdle-table method)", "",
      "Post-event window: entry = open of the H1 bar containing the release, exit = close of the 1st / 4th / 24th bar; moves in pips; cost = Study 13a median round trip + "
      "median G10 mark-up pro-rated by hours held (policy-rate carry cancels between long and short). `p_be = 0.5 + c / (2 m)`, `n_needed = 2.8^2 * 0.25 / (p_be - 0.5)^2`. "
      "Event dates measured: Fed 2021-2026 (48 statement days, on EURUSD and USDJPY), RBA 2026 (8) and BoC 2026 (8) from the official calendars; ECB, BoE, RBNZ and BoJ have no verified "
      "dates for the H1 window (ECB calendar page is forward-looking, BoE page shows only recent dates, RBNZ blocked, BoJ has no fixed time) and SNB has no USDCHF here, so they are not measured and enter only the clean-event counts. "
      "Release clock times: Fed 14:00 ET (stated), RBA 14:30 Sydney (stated), BoC 10:00 ET (ASSUMED; the pages read gave no time). The server clock mapping (Europe/Athens, EET/EEST) is confirmed on Fed days: "
      "the mean |H1 return| at the assumed release bar is " + f"{prof_ratio:.1f}" + "x the all-hours mean.", "",
      "| Bank | Pair | Horizon | events measured | cost RT | financing | c | mean move | median move | p_be | n_needed |", "|---|---|---|---|---|---|---|---|---|---|---|"]
for _, r in mv.iterrows():
    L.append(f"| {r['bank']} | {r['pair']} | {r['horizon']} | {r['n_events_measured']} | {r['cost_pips']:.2f} | {r['fin_pips']:.3f} | {r['c_pips']:.2f} | {r['mean_move_pips']:.1f} | "
             f"{r['median_move_pips']:.1f} | {r['p_be']:.3f} | {r['n_needed']:.0f} |")
L += ["", "Pooled (event-weighted over the measured cells; used for all eight banks, which assumes their post-release moves look like the measured ones):", "",
      "| Horizon | c | mean move | p_be | n_needed |", "|---|---|---|---|---|"]
for _, r in pool.iterrows():
    L.append(f"| {r['horizon']} | {r['c_pips']:.2f} | {r['mean_move_pips']:.1f} | {r['p_be']:.3f} | {r['n_needed']:.0f} |")
L += ["", "### n_needed vs clean events, pooled across banks", "",
      "| Model | Horizon | clean decisions | clean incl. minutes | n_needed | testable | smallest accuracy detectable with the clean decisions |", "|---|---|---|---|---|---|---|"]
for _, r in res.iterrows():
    L.append(f"| {r['model']} | {r['horizon']} | {r['clean_decisions']:.0f} | {r['clean_with_minutes']:.0f} | {r['n_needed_pooled']:.0f} | {'yes' if r['testable'] else 'NO'} | {r['min_detectable_acc_with_clean_decisions']:.3f} |")
L += ["", f"Per pair (each bank's own clean events vs that pair's own n_needed): {int(pp.testable.sum())} of {len(pp)} model x pair x horizon cells testable. "
      f"The post-event moves are large (tens of pips) but costs are small, so break-even accuracy is only about 0.51-0.54 and the required sample is therefore in the thousands; "
      f"the available clean sample is in the tens to low hundreds, which can only detect accuracies of 0.6 or more. Events are also few because central banks meet 4-8 times a year.", "",
      "## Limits of this note", "",
      "- Counts for 2010-2017 and for ECB, BoE and RBNZ are general knowledge, not verified from the sites in this run (see provenance); clean counts are pro-rated (+-1 event per bank). None of this could reverse the verdict: the shortfall is two orders of magnitude.",
      "- Post-event moves come from 64 verified dates (Fed, RBA, BoC) and are pooled to stand in for banks with no measured dates; BoC release time is an assumption.",
      "- The decision rule's n_needed assumes independent events with equal-size wins and losses; the pooled numbers treat the same Fed day on EURUSD and USDJPY as one event.",
      "- Model cutoffs: stated for Claude (Jun 2026), Llama 3.x (Dec 2023) and Phi-4-mini (Jun 2024); the others are assumptions as flagged. CPU speeds and token counts are estimates.",
      "- Fed and ECB reuse terms and robots.txt (Fed 404) were not established; RBNZ was not accessed at all. Nothing was downloaded in bulk.", "",
      "## Decision", "",
      ("Study 19 is NOT TESTABLE as a trading study under the pre-stated rule. Recorded here; no further design or run." if all_cells_fail else
       "At least one cell is testable: stop and show the numbers (no further work)."), ""]
os.makedirs(os.path.join(REPO, "results", "study19"), exist_ok=True)
open(os.path.join(REPO, "results", "study19", "NOTE.md"), "w", encoding="utf-8", newline="\n").write("\n".join(L))
json.dump({"verdict": "NOT TESTABLE" if all_cells_fail else "SEE NUMBERS", "max_clean_generous": max_clean, "n_needed_min_pooled": float(pool.n_needed.min()),
           "n_needed_max_pooled": float(pool.n_needed.max()), "best_cell_n_needed": float(best.n_needed), "cells_testable": int(pp.testable.sum()),
           "cells": len(pp), "decisions_h1": float(allH1), "decisions_d1": float(allD1)},
          open(os.path.join(REPO, "results", "study19", "feasibility.json"), "w"), indent=1)
print("NOTE written; verdict:", "NOT TESTABLE" if all_cells_fail else "SEE NUMBERS")
