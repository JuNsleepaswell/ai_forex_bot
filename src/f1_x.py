"""SHADOW strategies X2 and X3 of forward test F1: LOGGING ONLY, DRY-RUN LOGS ONLY, NEVER an order (the job has no order path).  Rules exactly as the Study 38 frozen block (branch study38, gates commit cce1836); no X4.
  X2 (gotobi, USDJPY): A1 LONG 23:00 UTC on the calendar day before D until 00:55 UTC on D, 25-pip stop; A2 SHORT 00:55:30 until 01:30 UTC on D, 12-pip stop.  D = a Tokyo business day: an effective gotobi day (gotobi
     trades) or any other Tokyo business day (PLACEBO trades, same windows, directions, stops).
  X3 (Breedon-Ranaldo, EURUSD): every London business day outside 24 Dec .. 2 Jan, SHORT 07:00 -> 13:00 London and LONG 13:00 -> 20:45 London, each with a 60-pip stop.
Differences from the backtest, stated: the backtest took the open of the nearest bar on its data grid (A1 exit 01:00 instead of 00:55, A2 entry 01:00 instead of 00:55:30, B-long exit 21:00 London instead of 20:45); the shadow
trades at the published times (+ X_DELAY_S seconds of job latency).  Every trade is a SHADOW_SIGNAL (signal log, tag SHADOW_X2 / SHADOW_X3) before its SHADOW_ENTRY (private log: quote, 60 s window spread, swaps) and is
closed by a DRYRUN_EXIT (exit quote, 60 s window, modelled net pips incl. $4/lot commission and the spread paid).  Plus 60 s SPREAD_SAMPLE records at 23:00, 00:55 and 01:30 UTC (USDJPY) and 07:00, 13:00, 20:45 London (EURUSD)
on the business days of those rules.  Tokyo and London holidays: a NO_SIGNAL (reason) and no sample."""
import pandas as pd

import f1_cal as CAL
import f1_dry as DRY
import f1_exec as EX
import f1_signals as SG

STOP_PIPS = {"A1": 25.0, "A2": 12.0, "B_short": 60.0, "B_long": 60.0}
PIP = {"USDJPY": 0.01, "EURUSD": 0.0001}
X_DELAY_S = 2.0                  # job latency after the rule's time (the quote is taken this long after it)
X_LATE_S = 60.0                  # a target reached more than a minute late is MISSED, not traded
X_WAIT_MAX_S = 600.0             # a trigger waits at most 10 minutes for its target
X_CHAIN_MAX_S = 1500.0           # after acting, the same run may wait this long for the next target
X_MISSED_LOOKBACK_S = 1800.0     # entries missed by up to 30 minutes are recorded as MISSED
STRATEGIES = ("X2", "X3")
RULES = {  # rule: (strategy, pair, direction, entry (day offset from D, hh:mm:ss, clock, sample label), exit (hh:mm:ss, clock, sample label))
    "A1": ("X2", "USDJPY", +1, (-1, "23:00:00", "utc", "UTC2300"), ("00:55:00", "utc", "UTC0055")),
    "A2": ("X2", "USDJPY", -1, (0, "00:55:30", "utc", None), ("01:30:00", "utc", "UTC0130")),
    "B_short": ("X3", "EURUSD", -1, (0, "07:00:00", "london", "LON0700"), ("13:00:00", "london", "LON1300")),
    "B_long": ("X3", "EURUSD", +1, (0, "13:00:00", "london", "LON1300"), ("20:45:00", "london", "LON2045")),
}


def _at(d, hms: str, clock: str) -> pd.Timestamp:
    t = pd.Timestamp(str(d)) + pd.Timedelta(hms)
    return SG.london_to_utc(t) if clock == "london" else t


def day_type(rule: str, d) -> str | None:
    """'gotobi' / 'placebo' for X2 on a Tokyo business day D; 'london' for X3 on a London business day outside the year-end skip; None = no trade today (holiday)."""
    d = pd.Timestamp(d).date()
    if RULES[rule][0] == "X2":
        return None if not CAL.is_tokyo_business_day(d) else ("gotobi" if CAL.is_gotobi(d) else "placebo")
    return "london" if (CAL.is_london_business_day(d) and not CAL.in_year_end_skip(d)) else None


def timeline(first_day, last_day) -> dict:
    """{UTC target time: {"entries": [(rule, D)], "samples": [(label, pair, rule, D)]}} for the event days D in [first_day, last_day].  Every entry and exit time is a target; a sample is listed only on a business day of its rule
    (a holiday contributes the target but no sample; its NO_SIGNAL is written when the entry target is reached)."""
    tl = {}
    for D in pd.date_range(first_day, last_day, freq="D"):
        for rule, (strategy, pair, dr, (off, ehms, eclk, elab), (xhms, xclk, xlab)) in RULES.items():
            t_e, t_x = _at(D + pd.Timedelta(days=off), ehms, eclk), _at(D, xhms, xclk)
            tl.setdefault(t_e, {"entries": [], "samples": []})["entries"].append((rule, D))
            tl.setdefault(t_x, {"entries": [], "samples": []})
            if day_type(rule, D):
                for t, lab in ((t_e, elab), (t_x, xlab)):
                    if lab and not any(x[0] == lab and x[3] == D for x in tl[t]["samples"]):
                        tl[t]["samples"].append((lab, pair, rule, D))
    return tl


def _keys(rule: str, D):
    strategy, D = RULES[rule][0], pd.Timestamp(D)
    typ = day_type(rule, D)
    return strategy, typ, (f"{strategy}-{rule}-{typ}-{D.date()}" if typ else None)


def _nosignal(sig, rule, strategy, D, reason):
    key = f"NOSIG-{strategy}-{rule}-{D.date()}-{reason}"
    if not sig.has_key(key):
        sig.append("NO_SIGNAL", {"key": key, "strategy": strategy, "rule": rule, "pair": RULES[rule][1], "date": str(D.date()), "reason": reason})


def recorded(sig, rule: str, D) -> bool:
    """Has this rule's entry on D already been decided (signal, MISSED or a NO_SIGNAL)?"""
    strategy, typ, key = _keys(rule, D)
    D = pd.Timestamp(D)
    return bool(typ) and (sig.has_key(key) or sig.has_key(f"MISSED-{key}") or sig.has_key(f"NOSIG-{strategy}-{rule}-{D.date()}-no_fresh_tick"))


def x_entry(mt5, sig, priv, rule: str, D, now, t_utc) -> str:
    strategy, pair, dr, (off, ehms, eclk, _), (xhms, xclk, _x) = RULES[rule]
    D = pd.Timestamp(D)
    _, typ, key = _keys(rule, D)
    if typ is None:
        _nosignal(sig, rule, strategy, D, "tokyo_holiday" if strategy == "X2" else "london_holiday")
        return "NO_SIGNAL:holiday"
    group = f"{strategy}-{rule}-{'G' if typ == 'gotobi' else 'P' if typ == 'placebo' else 'L'}"
    if recorded(sig, rule, D):
        return "ALREADY_DONE"
    late_s = (pd.Timestamp(now) - SG.server_from_utc(t_utc)).total_seconds()
    if late_s > X_LATE_S + X_DELAY_S:
        sig.append("MISSED", {"key": f"MISSED-{key}", "strategy": strategy, "rule": rule, "pair": pair, "late_s": late_s, "block": str(D.date())[:7]})
        return "MISSED"
    tick = mt5.symbol_info_tick(pair)
    age = EX.tick_age_s(tick, now)
    if tick is None or (age is not None and age > EX.TICK_FRESH_S):
        _nosignal(sig, rule, strategy, D, "no_fresh_tick")
        return "NO_SIGNAL:no_fresh_tick"
    t_exit = _at(D, xhms, xclk)
    exit_server = SG.server_from_utc(t_exit)
    stop_d = STOP_PIPS[rule] * PIP[pair]
    q = float(tick.ask if dr > 0 else tick.bid)
    sig.append("SHADOW_SIGNAL", {"key": key, "strategy": strategy, "tag": f"SHADOW_{strategy}", "group": group, "rule": rule, "day_type": typ, "pair": pair, "direction": dr, "block": str(D.date())[:7],
                                 "entry_target_utc": str(t_utc), "exit_target_utc": str(t_exit), "entry_target_server": str(SG.server_from_utc(t_utc)), "exit_target_server": str(exit_server),
                                 "stop_pips": STOP_PIPS[rule]})
    DRY.shadow_entry(mt5, priv, now, key=key, strategy=strategy, symbol=pair, side=dr, group=group, sl=q - dr * stop_d, tp=None, r_price=stop_d, exit_server=str(exit_server), rule=rule, day_type=typ)
    return "SHADOW"


def x_job(mt5, sig, priv, now_fn, wait_fn, out=print) -> dict:
    """One trigger of the X task: recover overdue exits, then act on every target within reach (waiting at most X_WAIT_MAX_S for the first, X_CHAIN_MAX_S for the next ones): exits first, then entries, then the
    60 s spread samples.  Entries missed by up to 30 minutes are recorded as MISSED.  Idempotent."""
    now = pd.Timestamp(now_fn())
    res = {"state": "NOT_YET", "acted": []}
    DRY.process_exits(mt5, sig, priv, now, set(STRATEGIES))
    u = SG.utc_from_server(now)
    tl = timeline((u - pd.Timedelta(days=1)).normalize(), (u + pd.Timedelta(days=2)).normalize())
    for t in sorted(tl):
        ev = tl[t]
        ahead = (SG.server_from_utc(t) - now).total_seconds()
        if -X_LATE_S <= ahead <= (X_CHAIN_MAX_S if res["state"] == "ok" else X_WAIT_MAX_S):
            if ahead + X_DELAY_S > 0:
                wait_fn(ahead + X_DELAY_S)
                now = pd.Timestamp(now_fn())
            DRY.process_exits(mt5, sig, priv, now, set(STRATEGIES))
            for rule, D in ev["entries"]:
                r = x_entry(mt5, sig, priv, rule, D, now, t)
                res["acted"].append((str(t), rule, r))
            for lab, pair, rule, D in ev["samples"]:
                if not priv.has_key(f"SPREAD-SPREAD_X_{lab}-{pair}-{pd.Timestamp(now).strftime('%Y%m%dT%H%M')}"):          # idempotent: one sample per label, pair and minute
                    EX.spread_sample_pair(mt5, priv, now, f"SPREAD_X_{lab}", pair)
                    res["acted"].append((str(t), lab, "SAMPLE"))
            res["state"] = "ok"
        elif -X_MISSED_LOOKBACK_S <= ahead < -X_LATE_S:
            for rule, D in ev["entries"]:
                if day_type(rule, D) and not recorded(sig, rule, D):
                    x_entry(mt5, sig, priv, rule, D, now, t)                 # over the lateness limit: writes MISSED
                    res["acted"].append((str(t), rule, "MISSED"))
                    res["state"] = "ok"
    return res
