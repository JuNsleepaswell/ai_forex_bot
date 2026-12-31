#!/usr/bin/env python3
"""Scheduled jobs for forward test F1:  daily (exits) | entry (S1/S3 entries, Amendment 1) | s2 | diag | start | verify | report.   Orders are sent ONLY if the signal log holds a START record AND the job is given --orders; otherwise every order is an order_check (dry run).

Requires the live_guard confirm flag; refuses anything but the FusionMarkets-Demo DEMO account; never reads or prints the login number.  Idempotent (a signal key already in the log is skipped)."""
import datetime as dt
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import f1_exec as EX  # noqa: E402
import f1_log as LOG  # noqa: E402
import f1_pin  # noqa: E402
import f1_report as RP  # noqa: E402
import f1_rules as R  # noqa: E402
import f1_signals as SG  # noqa: E402
import live_guard as LG  # noqa: E402

DIR = os.path.join(R.REPO, "forward_f1")
SIG_PATH = os.path.join(DIR, "signals.jsonl")
PRIV_PATH = os.path.join(DIR, "private", "fills.jsonl")
DRY_SIG_PATH = os.path.join(DIR, "dryrun", "signals.jsonl")
DRY_PRIV_PATH = os.path.join(DIR, "private", "dryrun_fills.jsonl")
FAULTS_PATH = os.path.join(DIR, "faults.jsonl")             # LOG_FAULT records (plain JSON lines, locked, no account data)
D1_BARS = 400


class Frozen(RuntimeError):
    pass


def check_frozen():
    if R.rules_sha() != f1_pin.PINNED_RULES_SHA:
        raise Frozen("the frozen constants block does not match the pinned hash: REFUSING TO RUN")
    if R.amendment1_sha() != f1_pin.PINNED_AMENDMENT_1_SHA:
        raise Frozen("Amendment 1 does not match its pinned hash: REFUSING TO RUN")
    if R.amendment2_sha() != f1_pin.PINNED_AMENDMENT_2_SHA:
        raise Frozen("Amendment 2 does not match its pinned hash: REFUSING TO RUN")


# ------------------------------------------------------------------------------------------------------------------------------ data access
def load_d1(mt5, symbol: str, n: int = D1_BARS) -> pd.DataFrame:
    arr = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_D1, 0, n)
    if arr is None or len(arr) == 0:
        raise RuntimeError(f"no D1 bars for {symbol}")
    df = pd.DataFrame(arr)
    df.index = pd.to_datetime(df["time"], unit="s")          # server wall clock (naive)
    return df[["open", "high", "low", "close"]].astype(float)


def _last_sunday(year: int, month: int):
    d = pd.Timestamp(year=year, month=month, day=1) + pd.offsets.MonthEnd(0)
    return d - pd.Timedelta(days=(d.weekday() + 1) % 7)


def uk_bst(utc) -> bool:
    """UK summer time: from the last Sunday of March 01:00 UTC to the last Sunday of October 01:00 UTC."""
    u = pd.Timestamp(utc)
    a = _last_sunday(u.year, 3) + pd.Timedelta(hours=1)
    b = _last_sunday(u.year, 10) + pd.Timedelta(hours=1)
    return a <= u < b


def server_from_utc(utc) -> pd.Timestamp:
    """Server wall clock = London + 2 hours, always (Study 27 'always_eu') = UTC + 2 (winter) / + 3 (BST)."""
    u = pd.Timestamp(utc)
    return u + pd.Timedelta(hours=2 + (1 if uk_bst(u) else 0))


def server_now(mt5=None, symbol: str = "EURUSD", utc_fn=None) -> pd.Timestamp:
    """Server time from the PC clock (UTC) and the frozen clock rule.  Ticks are NOT used: they are stale while the market is closed (weekend open).  utc_fn is injectable."""
    u = utc_fn() if utc_fn else pd.Timestamp.now(tz="UTC").tz_localize(None)
    return server_from_utc(u)


def clock_check(mt5, symbol: str = "EURUSD", max_age_s: int = 120) -> dict:
    """Diagnostic for the dry run: compare the rule-based server time with a FRESH tick (only if the tick is fresh)."""
    tick = mt5.symbol_info_tick(symbol)
    rule = server_now()
    if tick is None or not getattr(tick, "time", None):
        return {"ok": None, "why": "no tick"}
    diff = (pd.Timestamp(int(tick.time), unit="s") - rule).total_seconds()
    return {"ok": abs(diff) <= max_age_s, "diff_s": diff}


def tiingo_fetch(symbol: str, start: str, end: str, key: str | None = None, opener=None) -> pd.Series:
    """Adjusted closes from the Tiingo API.  The key comes from the TIINGO_API_KEY environment variable ONLY and is sent in a header (never in a URL, log or file)."""
    import urllib.request
    key = key or os.environ.get("TIINGO_API_KEY")
    if not key:
        raise RuntimeError("TIINGO_API_KEY is not set in the environment")
    req = urllib.request.Request(f"https://api.tiingo.com/tiingo/daily/{symbol}/prices?startDate={start}&endDate={end}&resampleFreq=daily",
                                 headers={"Authorization": "Token " + key, "Content-Type": "application/json"})
    data = json.loads((opener or urllib.request.urlopen)(req, timeout=30).read().decode("utf-8"))
    s = pd.Series({pd.Timestamp(d["date"]).tz_localize(None).normalize(): float(d["adjClose"]) for d in data}).sort_index()
    return s


# ------------------------------------------------------------------------------------------------------------------------------ state
def active(strategy: str, sig: LOG.ChainLog, priv: LOG.ChainLog, now) -> bool:
    """Evaluate the exit rules; the first stop is recorded ONCE as a STOP line in the signal log."""
    if any(r["kind"] == "STOP" and r["payload"].get("strategy") == strategy for r in sig.records()):
        return False
    start = next((r["payload"]["start_utc"] for r in sig.records() if r["kind"] == "START"), None)
    vals = [t["value"] for t in RP.closed_trades(priv.records()) if t["strategy"] == strategy and t["value"] is not None]
    st = RP.exit_status(strategy, vals, start, pd.Timestamp(now) if now is not None else None)
    if not st["active"]:
        sig.append("STOP", {"key": f"STOP-{strategy}", "strategy": strategy, "reason": st["reason"]})
        return False
    return True


def open_positions(mt5, strategy: str) -> list:
    return [p for p in (mt5.positions_get() or []) if getattr(p, "magic", None) == R.MAGIC[strategy]]


def fill_for(priv: LOG.ChainLog, ticket) -> dict:
    for r in priv.records():
        if r["kind"] == "FILL" and r["payload"].get("position_id") == ticket:
            return r["payload"]
    return {}


def signal_for(sig: LOG.ChainLog, key: str) -> dict:
    for r in sig.records():
        if r["kind"] == "SIGNAL" and r["payload"].get("key") == key:
            return r["payload"]
    return {}


def minutes_late(server_t, bar_open) -> float:
    return (pd.Timestamp(server_t) - pd.Timestamp(bar_open)).total_seconds() / 60.0


# ------------------------------------------------------------------------------------------------------------------------------ DAILY (exits) and ENTRY (Amendment 1: 01:00:20 server)
def wait_forming(mt5, pair, now_fn, wait_fn, max_s: int = 300):
    """Poll up to max_s seconds for THIS pair's own forming D1 bar (it appears with the pair's first tick; GBPUSD's first tick on 2026-12-21 came at 00:05:00).  Returns (done, form, now)."""
    now = now_fn()
    done, form = SG.split_forming(load_d1(mt5, pair), now)
    waited = 0
    while len(form) == 0 and waited < max_s:
        wait_fn(5)
        waited += 5
        now = now_fn()
        done, form = SG.split_forming(load_d1(mt5, pair), now)
    return done, form, now


def close_due(mt5, sig, priv, eng, res, now, in_a: bool = False, s3_late: bool = False, s3: bool = True):
    """Time exits that are due.  S1: the 20th bar in phase A (not on a Sunday run: market shut), or overdue; S3 (only if s3=True, i.e. from the entry job at 01:00:20, Amendment 2): the 5th bar after the entry bar.
    Never skipped; overdue ones are flagged LATE_EXIT."""
    for p in open_positions(mt5, "S1"):
        key = fill_for(priv, p.ticket).get("key", "")
        eb = signal_for(sig, key).get("entry_bar")
        if not eb:
            continue
        due = SG.s1_time_exit_due(load_d1(mt5, p.symbol), eb)
        if (due == 1 and in_a and now.weekday() != 6) or due == 2:
            r = eng.close_position("S1", p.symbol, p.ticket, key, "time_exit", late=(due == 2))
            res["phase_a"].append((p.symbol, r["state"]))
    for p in (open_positions(mt5, "S3") if s3 else []):
        key = fill_for(priv, p.ticket).get("key", "")
        eb = signal_for(sig, key).get("entry_bar")
        if not eb:
            continue
        due = SG.s3_exit_due(load_d1(mt5, p.symbol), eb)
        if due >= 1:
            r = eng.close_position("S3", p.symbol, p.ticket, key, "time_exit", late=(due == 2 or s3_late))
            res["phase_b"].append((p.symbol, "s3_exit", r["state"]))


SPREAD_WINDOW_S = 60                    # the spread measure of a sample: the median over the ticks of the 60 seconds ending at the sample time


def tick_window_stats(mt5, pair: str, now, pt) -> dict:
    """LOGGING ONLY.  The ticks of the SPREAD_WINDOW_S seconds ending at `now` (server clock; copy_ticks_range reads a datetime as server time, which is how MT5 stamps ticks).
    CORRECTION 2026-12-31: on a raw-spread account ask == bid (spread 0) is a REAL zero spread (the cost is the commission), so it is VALID.  Only ask < bid (or bid <= 0) ticks are bad and are left out (win_n_bad).
    Over the good ticks: win_n (count), win_mean_all (the expected cost of a market order), win_median_all, win_p90_all, win_share_pos (share of ticks with spread > 0) and, REPORT-ONLY for comparison,
    win_median_pos (median over the ticks with spread > 0).  No ticks (or no data) leaves the fields None: the sample has no window measure."""
    out = {"win_s": SPREAD_WINDOW_S, "win_n": None, "win_n_bad": None, "win_n_pos": None, "win_mean_all": None, "win_median_all": None, "win_p90_all": None, "win_share_pos": None, "win_median_pos": None}
    try:
        end = pd.Timestamp(now).to_pydatetime().replace(tzinfo=dt.timezone.utc)
        ticks = mt5.copy_ticks_range(pair, end - dt.timedelta(seconds=SPREAD_WINDOW_S), end, mt5.COPY_TICKS_ALL)
    except Exception:
        return out
    if ticks is None or not pt:
        return out
    bid, ask = np.asarray(ticks["bid"], dtype=float), np.asarray(ticks["ask"], dtype=float)
    good = (ask >= bid) & (bid > 0)
    sp = ((ask - bid) / pt)[good]
    out["win_n"], out["win_n_bad"], out["win_n_pos"] = int(len(sp)), int((~good).sum()), int((sp > 0).sum())
    if len(sp):
        out["win_mean_all"], out["win_median_all"] = round(float(np.mean(sp)), 3), round(float(np.median(sp)), 3)
        out["win_p90_all"], out["win_share_pos"] = round(float(np.percentile(sp, 90)), 3), round(float((sp > 0).mean()), 4)
    if (sp > 0).any():
        out["win_median_pos"] = round(float(np.median(sp[sp > 0])), 3)
    return out


def spread_sample(mt5, priv, now, label: str) -> list:
    """LOGGING ONLY (dry run): the spread of every F1 pair at this moment, with or without a position, to see whether the 23:55 exit check is clean.  Market data, no account data.
    Each sample carries tick_age_s (server clock minus the last tick's time) and market_closed (no tick, or the last tick is older than EX.TICK_FRESH_S = 10 minutes): such samples are EXCLUDED from the medians.
    Spread sources recorded side by side (2026-12-31): spread_points (last tick, as before), bid, ask, tick_flags, tick_time_msc, symbol_spread_points (the broker-reported symbol spread), tick_valid (ask >= bid: a zero spread is VALID),
    and the 60-second window of ticks (tick_window_stats).  Returns the payloads."""
    out = []
    for pair in R.S1_PAIRS:
        tick, info = mt5.symbol_info_tick(pair), mt5.symbol_info(pair)
        pt = getattr(info, "point", None)
        ok = tick is not None and pt
        age = EX.tick_age_s(tick, now)
        closed = age is not None and age > EX.TICK_FRESH_S
        bid, ask = (float(tick.bid), float(tick.ask)) if tick is not None else (None, None)
        pl = {"key": f"SPREAD-{label}-{pair}-{pd.Timestamp(now).strftime('%Y%m%dT%H%M')}", "label": label, "symbol": pair, "server_time": str(now),
              "spread_points": round(float(tick.ask - tick.bid) / pt, 1) if ok else None, "tick_time": getattr(tick, "time", None) if tick is not None else None,
              "tick_age_s": (None if age is None or age == float("inf") else round(age, 1)), "market_closed": bool(closed),
              "bid": bid, "ask": ask, "tick_flags": getattr(tick, "flags", None) if tick is not None else None, "tick_time_msc": getattr(tick, "time_msc", None) if tick is not None else None,
              "symbol_spread_points": getattr(info, "spread", None), "tick_valid": (ask >= bid and bid > 0) if ok else None}
        pl.update(tick_window_stats(mt5, pair, now, pt))
        priv.append("SPREAD_SAMPLE", pl)
        out.append(pl)
    return out


def swap_info(mt5, pair: str) -> dict:
    """The broker's swap settings of a pair as the terminal reports them (symbol_info): swap_long, swap_short (in the units of swap_mode), swap_mode and the triple-swap day.  Market data, no account data."""
    info = mt5.symbol_info(pair)
    return {"swap_long": getattr(info, "swap_long", None), "swap_short": getattr(info, "swap_short", None), "swap_mode": getattr(info, "swap_mode", None),
            "swap_rollover3days": getattr(info, "swap_rollover3days", None)}


def swap_sample(mt5, priv, now, day: str) -> list:
    """LOGGING ONLY: the broker's actual swap long / short of ALL five pairs at each S1 entry check (once per server date and pair), whether or not a signal is due.  SWAP_SAMPLE goes to the private log."""
    out = []
    for pair in R.S1_PAIRS:
        key = f"SWAP-{pair}-{day}"
        if priv.has_key(key):
            continue
        pl = {"key": key, "symbol": pair, "server_time": str(now), **swap_info(mt5, pair)}
        priv.append("SWAP_SAMPLE", pl)
        out.append(pl)
    return out


def shadow_s1c(mt5, sig, pair: str, s: dict, base: dict, key: str) -> str | None:
    """SHADOW VARIANT S1C (report-only, never traded, not a gated strategy): every S1 signal whose direction has a POSITIVE swap at the entry check (swap_long for a long, swap_short for a short, the broker's own value).
    Written as a SHADOW_SIGNAL with strategy S1C and tag SHADOW_S1C (the kind that is never traded); idempotent by its own key.  Returns the state, or None if the direction's swap is not positive / unknown."""
    sw = swap_info(mt5, pair)
    v = sw["swap_long"] if s["direction"] > 0 else sw["swap_short"]
    if v is None or not v > 0:
        return None
    k = "S1C-" + key[3:]
    if sig.has_key(k):
        return "ALREADY_DONE"
    sig.append("SHADOW_SIGNAL", {**base, "key": k, "strategy": "S1C", "tag": "SHADOW_S1C", "s1_key": key, **sw, "swap_direction": float(v)})
    return "SHADOW_S1C"


SPREAD_HOURS = (0, 1, 2, 3, 4)          # server hours sampled by the F1_SpreadSample task, at hh:00:20 (logging only, dry run only)
SPREAD_DELAY_S = 20
SPREAD_WAIT_MAX_S = 600                  # a trigger may wait at most 10 minutes for its target time
SPREAD_CHAIN_MAX_S = 1500             # after a sample, the same run may wait this long for the next target (00:00:20 -> 00:10:20 -> 00:30:20 in one process)
SPREAD_EXTRA = ((0, 10), (0, 30))        # candidate entry times 00:10:20 and 00:30:20 server (logging only, 2026-12-31); NOT a rule
SPREAD_LATE_S = 60                       # a target passed by more than a minute is skipped (a late sample would not be a sample of that time)


def spreads(mt5, sig, priv, orders: bool = False, now_fn=None, wait_fn=None, out=print) -> dict:
    """LOGGING ONLY, DRY RUN ONLY, READ-ONLY TICKS: SPREAD_SAMPLE (label SPREAD_Hhh) for all 5 pairs at server hh:00:20 for hh in SPREAD_HOURS, on weekdays (server date).  No orders, no signals; the orders argument is ignored.
    A trigger looks at today's and tomorrow's targets, waits (at most 10 minutes) for the next one, and is idempotent (a second trigger for the same target writes nothing)."""
    now_fn = now_fn or (lambda: server_now(mt5))
    wait_fn = wait_fn or time.sleep
    now = now_fn()
    res = {"state": "NOT_YET", "sampled": []}
    day0 = now.normalize()
    hm = sorted([(h, 0) for h in SPREAD_HOURS] + list(SPREAD_EXTRA))
    targets = sorted(d + pd.Timedelta(hours=h, minutes=mi, seconds=SPREAD_DELAY_S) for d in (day0, day0 + pd.Timedelta(days=1)) for (h, mi) in hm if d.weekday() < 5)
    for t in targets:
        ahead = (t - now).total_seconds()
        if -SPREAD_LATE_S <= ahead <= (SPREAD_CHAIN_MAX_S if res["sampled"] else SPREAD_WAIT_MAX_S):
            if ahead > 0:
                wait_fn(ahead)
                now = now_fn()
            label = f"SPREAD_H{t.hour:02d}" + (f"M{t.minute:02d}" if t.minute else "")
            if priv.has_key(f"SPREAD-{label}-{R.S1_PAIRS[0]}-{pd.Timestamp(now).strftime('%Y%m%dT%H%M')}"):
                if not res["sampled"]:
                    res["state"] = "ALREADY_DONE"
                    return res
                continue
            spread_sample(mt5, priv, now, label)
            res["state"] = "SAMPLED"
            res["sampled"].append(label)
    return res


def daily(mt5, sig, priv, orders: bool = False, now_fn=None, wait_fn=None, out=print) -> dict:
    """EXITS OF S1 ONLY.  Phase A (server 23:50-23:59): S1 positions on their 20th D1 bar are closed (and, in the dry run, the spreads of all pairs are sampled).  Then it waits for the new D1 bar (00:00:20) and
    closes any overdue S1 position.  S3 exits (Amendment 2) and all entries (Amendment 1) are the job of entry() at 01:00:20.  Anything else returns NOT_YET."""
    now_fn = now_fn or (lambda: server_now(mt5))
    wait_fn = wait_fn or time.sleep
    eng = EX.Engine(mt5, sig, priv, orders=orders, out=out, sleep=wait_fn, now_fn=now_fn)
    res = {"phase_a": [], "phase_b": [], "state": "ok"}
    now = now_fn()
    in_a = now.hour == 23 and now.minute >= 50
    if in_a and not eng.orders:
        spread_sample(mt5, priv, now, "S1_EXIT_CHECK")
    close_due(mt5, sig, priv, eng, res, now, in_a=in_a, s3=False)
    for p in open_positions(mt5, "S2"):
        if SG.server_to_london(now) >= SG.server_to_london(now).normalize() + pd.Timedelta(hours=16, minutes=R.MISSED_MIN_S2):
            key = fill_for(priv, p.ticket).get("key", "")
            r = eng.close_position("S2", p.symbol, p.ticket, key, "stale_exit", late=True)
            res["phase_a"].append((p.symbol, r["state"]))
    if now.hour >= 22 and not in_a:               # an hour-early trigger (server 22:00-23:49) does nothing; the 23:50+ trigger waits and acts
        res["state"] = "NOT_YET"
        return res
    if in_a:
        wait_fn(max(0.0, (now.normalize() + pd.Timedelta(days=1, seconds=20) - now).total_seconds()))
        now = now_fn()
    held = {p.symbol for p in open_positions(mt5, "S1")}
    for sym in sorted(held) or ["EURUSD"]:
        _, form, now = wait_forming(mt5, sym, now_fn, wait_fn)       # each held symbol's own new bar (or EURUSD as the marker when nothing is held)
        if len(form) == 0:
            res["state"] = "NOT_YET"
    if res["state"] == "NOT_YET":
        return res
    late = minutes_late(now, now.normalize()) > R.MISSED_MIN_DAILY
    close_due(mt5, sig, priv, eng, res, now, s3_late=late, s3=False)
    return res


def nosignal(sig, strategy: str, pair: str, day: str, reason: str, extra=None):
    key = f"NOSIG-{strategy}-{pair}-{day}-{reason}"
    if not sig.has_key(key):
        sig.append("NO_SIGNAL", {"key": key, "strategy": strategy, "pair": pair, "date": day, "reason": reason, **(extra or {})})


def entry(mt5, sig, priv, orders: bool = False, now_fn=None, wait_fn=None, out=print) -> dict:
    """S3 EXITS (Amendment 2) and S1 and S3 ENTRIES at server A1_ENTRY_SERVER_HOUR:00:A1_ENTRY_DELAY_S (Amendment 1: the first H1 bar after the daily rollover).  Every pair evaluated writes SIGNAL or NO_SIGNAL (reason), except
    a non-week-start day for S1, where S1 is simply not evaluated.  The signal uses only COMPLETED D1 bars, so it does not depend on the pair's new D1 bar existing."""
    now_fn = now_fn or (lambda: server_now(mt5))
    wait_fn = wait_fn or time.sleep
    eng = EX.Engine(mt5, sig, priv, orders=orders, out=out, sleep=wait_fn, now_fn=now_fn)
    res = {"phase_a": [], "phase_b": [], "state": "ok"}
    now = now_fn()
    if now.hour >= 22:                             # the entry for the NEXT server date is more than an hour away: an early trigger does nothing
        res["state"] = "NOT_YET"
        return res
    today = now.normalize()
    t_entry = today + pd.Timedelta(hours=R.A1_ENTRY_SERVER_HOUR, seconds=R.A1_ENTRY_DELAY_S)
    if now < t_entry:
        wait_fn(max(0.0, (t_entry - now).total_seconds()))
        now = now_fn()
    late = (now - (today + pd.Timedelta(hours=R.A1_ENTRY_SERVER_HOUR))).total_seconds() / 60.0 > R.A1_ENTRY_MISSED_MIN
    day = str(today.date())
    if not orders:                                 # LOGGING ONLY (dry run): spreads of all pairs at 01:00:20, even if no entry is due
        spread_sample(mt5, priv, now, "ENTRY_01_00")
    swap_sample(mt5, priv, now, day)               # LOGGING ONLY (dry run and live): the broker's actual swap long / short of all pairs at every S1 entry check
    close_due(mt5, sig, priv, eng, res, now, s3_late=late)           # S3 exits at 01:00:20 (Amendment 2) and any S1 exit still due (never skipped)
    for pair in R.S1_PAIRS:
        done, _ = SG.split_forming(load_d1(mt5, pair), now)
        s, why = SG.s1_signal(done, today)
        if s is None:
            if why != "not_week_end":
                nosignal(sig, "S1", pair, day, why)
                res["phase_b"].append((pair, "S1", "NO_SIGNAL:" + why))
            continue
        key = f"S1-{pair}-{s['bar'][:10]}"
        if sig.has_key(key):
            res["phase_b"].append((pair, "S1", "ALREADY_DONE"))
            continue
        base = {"key": key, "strategy": "S1", "pair": pair, "direction": s["direction"], "signal_bar": s["bar"], "entry_bar": str(today), "atr": s["atr"], "sd": s["sd"],
                "ret12w": s["ret"], "block": day[:7], "entry_target_server": str(t_entry)}
        shadow = shadow_s1c(mt5, sig, pair, s, base, key)      # report-only shadow variant S1C, independent of what S1 does below (late, open slot, cost, stop)
        if shadow == "SHADOW_S1C":
            res["phase_b"].append((pair, "S1C", "SHADOW_S1C"))
        if late:
            sig.append("MISSED", {**base, "late_min": (now - t_entry).total_seconds() / 60.0})
            res["phase_b"].append((pair, "S1", "MISSED"))
            continue
        if not LG.position_slot_free(mt5, pair, R.MAGIC["S1"]):
            sig.append("IGNORED_OPEN", base)
            res["phase_b"].append((pair, "S1", "IGNORED_OPEN"))
            continue
        tick = mt5.symbol_info_tick(pair)
        if tick is None:
            sig.append("REJECTED_NO_TICK", base)
            res["phase_b"].append((pair, "S1", "REJECTED_NO_TICK"))
            continue
        if not SG.s1_cost_ok(pair, s["sd"], tick.ask):
            sig.append("REJECTED_COST", base)
            res["phase_b"].append((pair, "S1", "REJECTED_COST"))
            continue
        if not active("S1", sig, priv, now):
            sig.append("SHADOW_SIGNAL", base)
            res["phase_b"].append((pair, "S1", "SHADOW"))
            continue
        sig.append("SIGNAL", base)
        r = eng.open_position("S1", pair, s["direction"], key, sl_fn=lambda q, dr=s["direction"], sd=s["sd"]: SG.sl_tp(dr, q, sd),
                              extra={"sd": s["sd"], "strategy": "S1", "block": base["block"]})
        res["phase_b"].append((pair, "S1", r["state"]))
    # S3 entries (first D1 bar strictly after an FOMC decision date; the order is placed at the entry time of that bar)
    d1 = load_d1(mt5, "EURUSD")
    done, _ = SG.split_forming(d1, now)
    if len(done):
        for D in SG.s3_due_decisions(done.index[-1], today):
            for pair, dr in R.S3_PAIR_DIRECTION.items():
                key = f"S3-{D}-{pair}"
                if sig.has_key(key):
                    continue
                base = {"key": key, "strategy": "S3", "pair": pair, "direction": dr, "decision_date": D, "entry_bar": str(today), "block": D, "entry_target_server": str(t_entry)}
                if late:
                    sig.append("MISSED", {**base, "late_min": (now - t_entry).total_seconds() / 60.0})
                    continue
                if not LG.position_slot_free(mt5, pair, R.MAGIC["S3"]):
                    sig.append("IGNORED_OPEN", base)
                    continue
                if not active("S3", sig, priv, now):
                    sig.append("SHADOW_SIGNAL", base)
                    continue
                sig.append("SIGNAL", base)
                r = eng.open_position("S3", pair, dr, key, extra={"strategy": "S3", "block": D})
                res["phase_b"].append((pair, "S3", r["state"]))
    return res


# ------------------------------------------------------------------------------------------------------------------------------ S2
def s2(mt5, sig, priv, orders: bool = False, now_fn=None, wait_fn=None, tiingo=None, out=print) -> dict:
    """Month-end job.  Starts at 14:45 London on an event day, logs ALL signals, waits for 15:00:00 London, enters, waits for 16:00:00 London, exits."""
    now_fn = now_fn or (lambda: server_now(mt5))
    wait_fn = wait_fn or time.sleep
    tiingo = tiingo or tiingo_fetch
    eng = EX.Engine(mt5, sig, priv, orders=orders, out=out, sleep=wait_fn, now_fn=now_fn)
    now = now_fn()
    ln = SG.server_to_london(now)
    t = ln.normalize()
    if not SG.is_s2_event_day(t):
        return {"state": "NOT_EVENT"}
    t_entry, t_exit = t + pd.Timedelta(hours=15), t + pd.Timedelta(hours=16)
    if ln < t + pd.Timedelta(hours=14, minutes=30):
        return {"state": "NOT_YET"}
    res = {"state": "ok", "pairs": {}}
    start = (t - pd.Timedelta(days=45)).strftime("%Y-%m-%d")
    spy = tiingo(R.S2_US_PROXY, start, (t - pd.Timedelta(days=1)).strftime("%Y-%m-%d"))
    plan = {}
    for pair in R.S2_PAIRS:
        key = f"S2-{t.date()}-{pair}"
        if sig.has_key(key):
            res["pairs"][pair] = "ALREADY_DONE"
            continue
        etf = tiingo(R.S2_FOREIGN_PROXY[pair], start, (t - pd.Timedelta(days=1)).strftime("%Y-%m-%d"))
        d1 = load_d1(mt5, pair)
        done, _ = SG.split_forming(d1, now)
        fx = pd.Series(done["close"].to_numpy(), index=done.index.normalize())
        s, why = SG.s2_signal(pair, t, spy, etf, fx)
        base = {"key": key, "strategy": "S2", "pair": pair, "event_day": str(t.date()), "block": str(t.date())[:7]}
        if s is None:
            sig.append("NO_SIGNAL", {**base, "reason": why})
            res["pairs"][pair] = "NO_SIGNAL:" + why
            continue
        plan[pair] = (key, base, s)
    # signals are written and flushed BEFORE the wait for 15:00 and before any order
    for pair, (key, base, s) in plan.items():
        if active("S2", sig, priv, now):
            sig.append("SIGNAL", {**base, "x": s["x"], "side": s["side"], "direction": s["direction"], "p": s["p"], "tm1": s["tm1"], "r_local": s["r_local"], "r_us": s["r_us"], "r_fx": s["r_fx"]})
        else:
            sig.append("SHADOW_SIGNAL", {**base, "x": s["x"], "direction": s["direction"]})
    wait_fn(max(0.0, (SG.london_to_server(t_entry) - now_fn()).total_seconds()))
    now = now_fn()
    late_min = (SG.server_to_london(now) - t_entry).total_seconds() / 60.0
    opened = []
    for pair, (key, base, s) in plan.items():
        if not any(r["kind"] == "SIGNAL" for r in sig.find(key)):
            res["pairs"][pair] = "SHADOW"
            continue
        if late_min > R.MISSED_MIN_S2:
            sig.append("MISSED", {**base, "late_min": late_min})
            res["pairs"][pair] = "MISSED"
            continue
        r = eng.open_position("S2", pair, s["direction"], key, extra={"strategy": "S2", "block": base["block"]})
        res["pairs"][pair] = r["state"]
        if r["state"] == "filled":
            opened.append((pair, r["ticket"], key))
    wait_fn(max(0.0, (SG.london_to_server(t_exit) - now_fn()).total_seconds()))
    for pair, ticket, key in opened:
        late = (SG.server_to_london(now_fn()) - t_exit).total_seconds() / 60.0 > R.MISSED_MIN_S2
        r = eng.close_position("S2", pair, ticket, key, "time_exit", late=late)
        res["pairs"][pair] += ">" + r["state"]
    return res



def diag(mt5, out=print) -> dict:
    """Read-only dry-run diagnostics: account kind and server (never the login), the server-clock rule against a fresh tick, D1 bar open times (midnight server? no Sunday bars?),
    symbol contract data and filling modes, and the order_check of a minimum-lot buy for each pair (nothing is sent)."""
    res = {"clock": clock_check(mt5), "server_time_by_rule": str(server_now()), "pc_utc": str(pd.Timestamp.now(tz="UTC").tz_localize(None)), "pairs": {}}
    for pair in R.S1_PAIRS:
        bars = load_d1(mt5, pair, 60)
        info = mt5.symbol_info(pair)
        tick = mt5.symbol_info_tick(pair)
        chk = mt5.order_check({"action": mt5.TRADE_ACTION_DEAL, "symbol": pair, "volume": R.LOTS, "type": mt5.ORDER_TYPE_BUY, "price": float(tick.ask), "deviation": R.DEVIATION_POINTS,
                               "magic": R.MAGIC["S1"], "comment": "F1diag", "type_time": mt5.ORDER_TIME_GTC, "type_filling": EX.filling_type(mt5, pair)}) if tick else None
        res["pairs"][pair] = {"last_bar": str(bars.index[-1]), "bars": len(bars), "all_midnight": bool((bars.index.hour == 0).all() and (bars.index.minute == 0).all()),
                              "sunday_bars": int((bars.index.dayofweek == 6).sum()), "contract": getattr(info, "trade_contract_size", None), "digits": getattr(info, "digits", None),
                              "min_lot": getattr(info, "volume_min", None), "filling_mode": getattr(info, "filling_mode", None), "spread_points": getattr(info, "spread", None),
                              "tick_spread_points": (round((float(tick.ask) - float(tick.bid)) / float(info.point), 1) if tick is not None and info is not None else None),
                              "tick_time": str(pd.Timestamp(int(tick.time), unit="s")) if tick is not None and getattr(tick, "time", None) else None,
                              "check_retcode": getattr(chk, "retcode", None)}
    out(json.dumps(res, default=str, indent=1))
    return res

# ------------------------------------------------------------------------------------------------------------------------------ CLI
ACT_KINDS = {"CLOSE_DEFERRED", "SIGNAL", "SHADOW_SIGNAL", "NO_SIGNAL", "IGNORED_OPEN", "REJECTED_COST", "REJECTED_NO_TICK", "DRYRUN_CHECK", "FILL", "CLOSED", "REJECTED", "CLOSE_REJECTED", "AMBIGUOUS", "STOP"}


def run_result(new_kinds) -> str:
    k = set(new_kinds)
    return "MISSED" if "MISSED" in k else ("ACTED" if k & ACT_KINDS else "NOT_YET")


def write_run(sig, job: str, trigger_utc, trigger_server, result: str, detail=None):
    """One RUN record per scheduled job run: job, trigger time, result NOT_YET / ACTED / MISSED / STALLED / STOPPED.  No account data."""
    sig.append("RUN", {"key": f"RUN-{job}-{pd.Timestamp(trigger_utc).strftime('%Y%m%dT%H%M%S')}", "job": job, "trigger_utc": pd.Timestamp(trigger_utc).isoformat(),
                       "trigger_server": str(trigger_server), "result": result, "detail": detail})


CONNECT_TIMEOUT_S = 60.0          # operational, not a strategy rule: mt5.initialize() can hang inside the terminal call


class ConnectStalled(RuntimeError):
    pass


def connect(mt5_mod=None, timeout_s: float = CONNECT_TIMEOUT_S):
    """mt5.initialize() in a daemon thread with a hard timeout.  No login or password: it attaches to the running, logged-in terminal."""
    import threading
    mt5 = mt5_mod
    if mt5 is None:
        import MetaTrader5 as mt5  # noqa: N813
    box = {}

    def run():
        try:
            box["ok"] = mt5.initialize()
        except Exception as e:  # noqa: BLE001
            box["err"] = repr(e)
    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(timeout_s)
    if th.is_alive():
        raise ConnectStalled(f"mt5.initialize() did not return within {timeout_s:.0f} s")
    if not box.get("ok"):
        raise RuntimeError("mt5.initialize() failed")
    return mt5


MEDIANS_13A = {"EURUSD": 1.00, "GBPUSD": 1.87, "USDJPY": 1.33, "AUDUSD": 1.72, "USDCAD": 3.72}      # results/broker_costs/FINDINGS.md (session-weighted, points; expired prop-firm account)


def one_r_points(mt5, bars: int = 250) -> dict:
    """Typical 1R = 1.5 x ATR14 in points: the median of the last `bars` rolling ATR14 values of COMPLETED D1 bars (read-only)."""
    out = {}
    for pair in R.S1_PAIRS:
        done, _ = SG.split_forming(load_d1(mt5, pair, bars + 60), server_now(mt5))
        h, l, c = (done[k].to_numpy(float) for k in ("high", "low", "close"))
        tr = np.maximum.reduce([h[1:] - l[1:], np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])])
        atr = pd.Series(tr).rolling(R.ATR_BARS).mean().dropna().iloc[-bars:]
        out[pair] = R.SL_ATR_MULT * float(atr.median()) / mt5.symbol_info(pair).point
    return out


def log_label(lg) -> str:
    """Name of a log for the faults file: parent folder + file name, never an absolute path."""
    return os.path.basename(os.path.dirname(lg.path)) + "/" + os.path.basename(lg.path)


def check_logs(job: str, logs: list, faults_path: str = None) -> list:
    """Verify the hash chain of every log this job uses.  For each bad log a LOG_FAULT record (job, time, which log, first bad line) goes to the faults file.  Returns the list of faults (empty = all clean)."""
    faults_path = faults_path or FAULTS_PATH
    out = []
    now = pd.Timestamp.utcnow().tz_localize(None)
    for lg in logs:
        d = lg.verify_detail()
        if not d["ok"]:
            rec = {"kind": "LOG_FAULT", "key": f"FAULT-{job}-{now.strftime('%Y%m%dT%H%M%S')}-{log_label(lg)}", "job": job, "time_utc": now.isoformat(), "log": log_label(lg),
                   "first_bad_line": d["line"], "problem": d["problem"]}
            LOG.append_fault(faults_path, rec)
            out.append(rec)
    return out


def main(argv=None, mt5_mod=None, timeout_s=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    LG.require_flag("f1_jobs.py", argv)
    cmd = argv[0] if argv else ""
    orders = "--orders" in argv
    check_frozen()
    sig, priv = LOG.ChainLog(SIG_PATH), LOG.ChainLog(PRIV_PATH)
    live_ok = LOG.ChainLog(SIG_PATH).verify_detail()["ok"]
    if not live_ok and (cmd == "start" or orders):          # a broken live log: record the fault, send nothing, exit 0
        for f in check_logs(cmd, [sig, priv]):
            print("LOG_FAULT:", f, file=sys.stderr)
        return 0
    if cmd in ("spreads", "spreadtable") or (cmd in ("daily", "entry", "s2") and not (orders and any(r["kind"] == "START" for r in sig.records()))):
        sig, priv = LOG.ChainLog(DRY_SIG_PATH), LOG.ChainLog(DRY_PRIV_PATH)       # dry run: separate logs, order_check only
        orders = False                                # spreads is ALWAYS dry-run: it never trades, whatever flags are given
    if cmd == "report" and "--dry" in argv:
        sig, priv = LOG.ChainLog(DRY_SIG_PATH), LOG.ChainLog(DRY_PRIV_PATH)
    if cmd == "verify":
        print(sig.verify(), priv.verify())
        return 0
    if cmd in ("daily", "entry", "s2", "spreads", "spreadtable", "start", "report"):       # EVERY job verifies the chain of each log it uses BEFORE connecting to MT5; a bad log means no orders and a clean exit
        faults = check_logs(cmd, [sig, priv])
        if faults:
            for f in faults:
                print("LOG_FAULT:", f, file=sys.stderr)
            if cmd != "report":
                return 0
    if cmd == "report":
        month = argv[1] if len(argv) > 1 and not argv[1].startswith("--") else pd.Timestamp.utcnow().strftime("%Y-%m")
        txt = RP.monthly_report(priv.records() if not faults else [], sig.records() if not faults else [], month, faults=LOG.read_faults(FAULTS_PATH))
        os.makedirs(os.path.join(DIR, "reports"), exist_ok=True)
        open(os.path.join(DIR, "reports", f"{month}.md"), "w", encoding="utf-8").write(txt)
        print(txt)
        return 0
    trig_utc = pd.Timestamp.now(tz="UTC").tz_localize(None)
    trig_server = server_from_utc(trig_utc)
    scheduled = cmd in ("daily", "entry", "s2", "spreads")
    try:
        mt5 = connect(mt5_mod, CONNECT_TIMEOUT_S if timeout_s is None else timeout_s)
    except ConnectStalled as e:                   # logged in the log this job would have used (diag uses the dry-run log), then a CLEAN exit; the report counts it as a missed run
        stall_log = LOG.ChainLog(DRY_SIG_PATH) if cmd == "diag" else sig
        stall_log.append("STALLED", {"key": f"STALLED-{cmd}-{pd.Timestamp.utcnow().strftime('%Y%m%dT%H%M%S')}", "job": cmd, "time_utc": pd.Timestamp.utcnow().tz_localize(None).isoformat(), "detail": str(e)})
        print(f"STALLED: {cmd}: {e}", file=sys.stderr)
        if scheduled:
            write_run(stall_log, cmd, trig_utc, trig_server, "STALLED", str(e))
        return 0
    try:
        EX.require_demo(mt5, "f1_jobs.py")
        if cmd == "start":                          # run ONLY after the user approves the final frozen block
            if any(r["kind"] == "START" for r in sig.records()):
                print("already started")
                return 0
            sig.append("START", {"key": "START", "start_utc": pd.Timestamp.utcnow().tz_localize(None).isoformat(), "rules_sha": R.rules_sha()})
            return 0
        if cmd == "spreadtable":                     # read-only: median spread per hour and pair (holidays and market-closed samples excluded) vs Study 13a and as % of 1R
            txt = RP.render_spread_table(RP.spread_medians(priv.records(), one_r_points(mt5)), MEDIANS_13A, sources=RP.spread_sources(priv.records()))
            os.makedirs(os.path.join(DIR, "reports"), exist_ok=True)
            open(os.path.join(DIR, "reports", "spread_table.md"), "w", encoding="utf-8").write(txt + "\n")
            print(txt)
        elif cmd == "diag":
            diag(mt5)
        elif scheduled:
            n_sig, n_priv = len(sig.records()), len(priv.records())
            fn = {"daily": daily, "entry": entry, "s2": s2, "spreads": spreads}[cmd]
            try:
                res = fn(mt5, sig, priv, orders)
            except EX.StopAndReport as e:
                write_run(sig, cmd, trig_utc, trig_server, "STOPPED", str(e))
                raise
            new_priv = priv.records()[n_priv:]
            new = [r["kind"] for r in sig.records()[n_sig:]] + [r["kind"] for r in new_priv]
            smp = [r["payload"] for r in new_priv if r["kind"] == "SPREAD_SAMPLE"]
            n_closed = sum(1 for x in smp if x.get("market_closed"))
            result = ("ACTED" if res.get("sampled") else "NOT_YET") if cmd == "spreads" else run_result(new)
            detail = res.get("state") if isinstance(res, dict) else None
            if smp and n_closed == len(smp):                                  # every pair's last tick is stale: the market is closed
                detail = "MARKET_CLOSED"
                if cmd == "spreads":
                    result = "NOT_YET"
            elif n_closed:
                detail = f"{detail}; MARKET_CLOSED {n_closed}/{len(smp)} pairs"
            write_run(sig, cmd, trig_utc, trig_server, result, detail)
            print(res)
        else:
            print("usage: f1_jobs.py daily|entry|s2|spreads|spreadtable|diag|start|verify|report [--orders] --i-understand-this-trades")
            return 2
    except EX.StopAndReport as e:
        print("STOP AND REPORT:", e, file=sys.stderr)
        return 3
    finally:
        mt5.shutdown()
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)          # a stalled MT5 thread must not keep the process alive
