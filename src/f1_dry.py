"""Dry-run and shadow positions of forward test F1: the ledger of open ones, their MODELLED exits (DRYRUN_EXIT) and the modelled P&L.  LOGGING ONLY: nothing here sends an order or touches an account; it reads quotes, ticks and
bars.  A dry-run position is an order_check that was logged as DRYRUN_CHECK (S1, S2, S3); a shadow position is a SHADOW_ENTRY (S1C, X2, X3 and the shadow signals of a stopped strategy).  Both live in the PRIVATE log.
Each is closed at its rule's exit time by a DRYRUN_EXIT record: the exit quote, the 60 s window of ticks at the exit, and the modelled P&L in points, R, bp and pips, including $4 per lot round-turn commission and the
broker swap if the position is held over a rollover.  MODEL, stated: entry at the logged quote (ask for a buy, bid for a sell), exit at the bid/ask of the exit moment, so the spread is paid; a stop or target is checked
on H1 bars (S1, S1C) or M1 bars (X) highs and lows from the entry bar (bar prices are bids; the entry bar's first seconds are included; a stop and a target in one bar = the stop), filled at the worse of the level and the bar
open for a stop; for a SHORT the stop is an ask-side order, so it triggers when bar high + spread_est >= stop and fills at max(stop, bar open + spread_est), i.e. in ask terms at the stop itself when there is no gap and at the open ask on a gap (spread_est = the median 60 s window spread of that server hour from the SPREAD_SAMPLE records, else the Study 13a median; targets of shorts and both sides of longs use the bid bars unchanged); no slippage; swap in points when the swap mode is 1 (points), otherwise not modelled."""
import datetime as dt

import numpy as np
import pandas as pd

import f1_exec as EX
import f1_report as RP
import f1_rules as R
import f1_signals as SG

SHADOW_ENTRY, DRYRUN_EXIT = "SHADOW_ENTRY", "DRYRUN_EXIT"
FAMILY = {"S1C": "S1", "X2": "X", "X3": "X"}        # the exit rule a strategy label follows
MEDIANS_13A = {"EURUSD": 1.00, "GBPUSD": 1.87, "USDJPY": 1.33, "AUDUSD": 1.72, "USDCAD": 3.72}      # results/broker_costs/FINDINGS.md (session-weighted, points); the fallback spread estimate
POINTS_PER_PIP = 10.0
X_LATE_S = 60.0                                      # an X exit more than a minute after its time is flagged LATE_EXIT
X_VOID_MIN = 30.0                                    # more than 30 minutes late: the window is gone, the position is VOID (no P&L)


def family(strategy: str) -> str:
    return FAMILY.get(strategy, strategy)


def aware(t) -> dt.datetime:
    """copy_rates_range wants tz-aware UTC datetimes that HOLD the server-naive time (Bug #22)."""
    return pd.Timestamp(t).to_pydatetime().replace(tzinfo=dt.timezone.utc)


# ------------------------------------------------------------------------------------------------------------------------------ ledger
def open_entries(priv_records: list) -> list:
    """Dry-run checks and shadow entries that have no DRYRUN_EXIT yet and carry the entry snapshot (entry_server, point).  Older checks without it are not modelled."""
    done = {r["payload"].get("key") for r in priv_records if r["kind"] == DRYRUN_EXIT}
    out = []
    for r in priv_records:
        p = r["payload"]
        if r["kind"] not in ("DRYRUN_CHECK", SHADOW_ENTRY) or p.get("close") or p.get("key") in done or not p.get("entry_server") or not p.get("point"):
            continue
        if p.get("quote") is None or p.get("side") not in (1, -1):
            continue
        done.add(p["key"])
        out.append({**p, "_kind": r["kind"]})
    return out


def shadow_entry(mt5, priv, now, *, key: str, strategy: str, symbol: str, side: int, group: str | None = None, sl=None, tp=None, r_price=None, **extra):
    """SHADOW_ENTRY (private log): the entry quote of a shadow position and its snapshot (60 s window, swaps).  Idempotent by key.  Returns the payload or None (no tick, or already logged)."""
    if priv.has_key(key):
        return None
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        return None
    pt = getattr(mt5.symbol_info(symbol), "point", None)
    quote = float(tick.ask if side > 0 else tick.bid)
    pl = {"key": key, "strategy": strategy, "group": group or strategy, "symbol": symbol, "side": int(side), "volume": R.LOTS, "quote": quote, "bid": float(tick.bid), "ask": float(tick.ask),
          "spread_points": (round(float(tick.ask - tick.bid) / pt, 1) if pt else None), "tick_time": getattr(tick, "time", None), "sl": sl, "tp": tp, "r_price": r_price,
          **EX.entry_snapshot(mt5, symbol, now), **extra}
    priv.append(SHADOW_ENTRY, pl)
    return pl


# ------------------------------------------------------------------------------------------------------------------------------ model
def swap_nights(entry_server, exit_server, rollover3days) -> int:
    """Swap days charged between entry and exit: one per server midnight crossed, counted for the day that ends there: Monday-Thursday 1, the triple-swap day (MT5 numbering 0 = Sunday, so 3 = Wednesday) 3,
    Friday, Saturday and Sunday 0 (the weekend is paid on the triple day)."""
    a, b = pd.Timestamp(entry_server), pd.Timestamp(exit_server)
    n, m = 0, a.normalize() + pd.Timedelta(days=1)
    while m <= b:
        wd = (m - pd.Timedelta(days=1)).weekday()                     # Monday 0
        if wd <= 3:
            n += 3 if rollover3days is not None and (wd + 1) % 7 == int(rollover3days) else 1
        m += pd.Timedelta(days=1)
    return n


def model_pnl(e: dict, exit_px: float, exit_server) -> dict:
    """Modelled P&L of one position in points, R, bp and pips.  gross = side x (exit - entry); commission = $4/lot round trip as a price (x entry price when the quote currency is not USD); swap = nights x the broker swap of
    the side (points mode only).  net_r = net price / r_price (S1, S1C: sd; S2: 10 bp of the entry price; S3: 1.5 x ATR14; X: the stop distance); net_bp = 1e4 x net price / entry price."""
    side, pt, ep, sym = int(e["side"]), float(e["point"]), float(e["quote"]), e["symbol"]
    gross = side * (float(exit_px) - ep) / pt
    comm_price = R.COMMISSION_USD_PER_LOT_RT / R.LOT_UNITS * (ep if sym in R.QUOTE_NOT_USD else 1.0)
    comm = comm_price / pt
    nights = swap_nights(e["entry_server"], exit_server, e.get("swap_rollover3days"))
    val = e.get("swap_long") if side > 0 else e.get("swap_short")
    swap = float(val) * nights if (e.get("swap_mode") == 1 and val is not None) else (0.0 if nights == 0 else None)
    net = gross - comm + (swap or 0.0)
    net_price = net * pt
    r_price = e.get("r_price")
    if r_price is None and family(e["strategy"]) == "S2":
        r_price = R.S2_R_BP * 1e-4 * ep
    return {"gross_points": round(gross, 3), "commission_points": round(comm, 3), "swap_nights": nights, "swap_points": (None if swap is None else round(swap, 3)), "net_points": round(net, 3),
            "r_price": r_price, "net_r": (net_price / r_price if r_price else None), "net_bp": 1e4 * net_price / ep, "net_pips": net / POINTS_PER_PIP, "positive": net > 0}


def hour_spreads(priv_records: list, symbol: str) -> dict:
    """{server hour: (median of the 60 s window medians in points, n samples)} of the symbol's SPREAD_SAMPLE records (market closed, holiday and no-tick samples left out; legacy one-tick samples count as a window of one)."""
    by = {}
    for r in priv_records:
        p = r["payload"]
        if r["kind"] != "SPREAD_SAMPLE" or p.get("symbol") != symbol or p.get("market_closed") or str(p.get("server_time", ""))[:10] in RP.HOLIDAY_DATES:
            continue
        st = RP.sample_stats(p)[0]
        if st is not None:
            by.setdefault(pd.Timestamp(p["server_time"]).hour, []).append(st["median"])
    return {h: (float(np.median(v)), len(v)) for h, v in by.items()}


def spread_est(table: dict, symbol: str, hour: int) -> tuple:
    """(spread in points, source): the hour's median 60 s window spread from the samples, else the Study 13a median."""
    if hour in table:
        return table[hour][0], f"sample_hour_median n={table[hour][1]}"
    return MEDIANS_13A.get(symbol, 0.0), "13a_median"


def sltp_touch(mt5, e: dict, now, spreads: dict | None = None) -> dict | None:
    """The first bar (H1 for S1 and S1C, M1 for X) from the entry bar on whose range touches the stop or target.  None if neither level exists, no bars are available, or nothing was touched."""
    sl, tp = e.get("sl"), e.get("tp")
    if sl is None and tp is None:
        return None
    fam = family(e["strategy"])
    fn, tf = getattr(mt5, "copy_rates_range", None), getattr(mt5, "TIMEFRAME_M1" if fam == "X" else "TIMEFRAME_H1", None)
    if fn is None or tf is None:
        return None
    t0 = pd.Timestamp(e["entry_server"]).floor("min" if fam == "X" else "h")
    try:
        arr = fn(e["symbol"], tf, aware(t0), aware(pd.Timestamp(now) + pd.Timedelta(minutes=1)))
    except Exception:
        return None
    if arr is None or len(arr) == 0:
        return None
    side, pt = int(e["side"]), float(e["point"])
    for row in arr:
        o, h, l = float(row["open"]), float(row["high"]), float(row["low"])
        t = pd.Timestamp(int(row["time"]), unit="s")
        sp, src = (spread_est(spreads or {}, e["symbol"], t.hour) if side < 0 else (0.0, None))
        sp *= pt                                                       # a SHORT's stop is an ask-side order: bar highs are bids, so the ask is high + spread_est
        sl_hit = sl is not None and ((l <= sl) if side > 0 else (h + sp >= sl))
        tp_hit = tp is not None and ((h >= tp) if side > 0 else (l <= tp))
        if sl_hit:
            return {"reason": "sl", "price": (min(o, sl) if side > 0 else max(sl, o + sp)), "bar": t, "both": bool(tp_hit), "basis": "M1" if fam == "X" else "H1",
                    "spread_est_points": (sp / pt if side < 0 else None), "spread_est_source": src}
        if tp_hit:
            return {"reason": "tp", "price": float(tp), "bar": t, "both": False, "basis": "M1" if fam == "X" else "H1", "spread_est_points": None, "spread_est_source": None}
    return None


def _win(p: dict, prefix: str) -> dict:
    return {prefix + k: p.get(k) for k in ("win_n", "win_mean_all", "win_median_all", "win_p90_all", "win_share_pos")}


def rule_fire(e: dict, now, d1_fn, mt5, in_a: bool, force: bool = False):
    """(fire, late, due_server) for an open entry at `now` (server clock) under its strategy's exit rule.  S1/S1C: the 20th D1 bar at the 23:55 check (not on a Sunday run), or overdue; S2: 16:00 London of the entry
    day; S3: the 5th D1 bar after the entry bar, from 01:00:20 (Amendment 2); X: the entry's own exit time."""
    fam, now = family(e["strategy"]), pd.Timestamp(now)
    if fam == "S1":
        if not e.get("entry_bar") or d1_fn is None:
            return False, False, None
        due = SG.s1_time_exit_due(d1_fn(mt5, e["symbol"]), e["entry_bar"])
        due_t = now.normalize() + pd.Timedelta(hours=23, minutes=55)
        return ((due == 1 and in_a and now.weekday() != 6) or due == 2), due == 2, (None if due == 2 else due_t)
    if fam == "S3":
        if not e.get("entry_bar") or d1_fn is None:
            return False, False, None
        due = SG.s3_exit_due(d1_fn(mt5, e["symbol"]), e["entry_bar"])
        return due >= 1, due == 2, now.normalize() + pd.Timedelta(hours=R.A2_S3_EXIT_SERVER_HOUR, seconds=R.A2_S3_EXIT_DELAY_S)
    due_t = pd.Timestamp(e["exit_server"]) if e.get("exit_server") else (pd.Timestamp(e["entry_server"]).normalize() + pd.Timedelta(hours=18))      # S2 default: 16:00 London = 18:00 server
    if now < due_t - pd.Timedelta(seconds=1):                       # a sleep may return a few ms early
        return False, False, due_t
    lag_s = (now - due_t).total_seconds()
    return True, lag_s > (X_LATE_S if fam == "X" else R.MISSED_MIN_S2 * 60.0), due_t


def process_exits(mt5, sig, priv, now, strategies, d1_fn=None, in_a: bool = False, include_traded: bool = True) -> list:
    """Write DRYRUN_EXIT for every open dry-run/shadow entry of `strategies` whose exit is due at `now`, or whose stop/target was touched.  include_traded=False skips the DRYRUN_CHECK entries (a live job:
    the real positions are closed by the order path; only shadows are modelled).  A stale tick (market closed) leaves the position open until a run with a fresh tick.  Returns the exit payloads."""
    now, out = pd.Timestamp(now), []
    recs = priv.records()
    spr = {}
    for e in open_entries(recs):
        if e["strategy"] not in strategies or (e["_kind"] == "DRYRUN_CHECK" and not include_traded):
            continue
        fam = family(e["strategy"])
        if e["side"] < 0 and e["symbol"] not in spr:
            spr[e["symbol"]] = hour_spreads(recs, e["symbol"])
        hit = sltp_touch(mt5, e, now, spr.get(e["symbol"]))
        if hit:
            px, why, when, late, due_t, win_x, basis = hit["price"], hit["reason"], hit["bar"], False, None, {}, hit["basis"]
            bid = ask = None
        else:
            fire, late, due_t = rule_fire(e, now, d1_fn, mt5, in_a)
            if not fire:
                continue
            tick = mt5.symbol_info_tick(e["symbol"])
            age = EX.tick_age_s(tick, now)
            if tick is None or (age is not None and age > EX.TICK_FRESH_S):
                continue
            bid, ask = float(tick.bid), float(tick.ask)
            px, why, when, basis = (bid if e["side"] > 0 else ask), "time_exit", now, None
            win_x = EX.tick_window_stats(mt5, e["symbol"], now, e["point"])
            if fam == "X" and due_t is not None and (now - due_t).total_seconds() > X_VOID_MIN * 60.0:
                pl = {"key": e["key"], "strategy": e["strategy"], "group": e.get("group", e["strategy"]), "symbol": e["symbol"], "side": e["side"], "reason": "missed_exit", "void": True,
                      "entry_server": e["entry_server"], "due_server": str(due_t), "exit_server": str(now), "late_min": (now - due_t).total_seconds() / 60.0}
                priv.append(DRYRUN_EXIT, pl)
                out.append(pl)
                continue
        m = model_pnl(e, px, when)
        late_min = ((now - due_t).total_seconds() / 60.0) if (due_t is not None and late) else None
        pl = {"key": e["key"], "strategy": e["strategy"], "group": e.get("group", e["strategy"]), "symbol": e["symbol"], "side": e["side"], "volume": e.get("volume", R.LOTS), "reason": why, "void": False,
              "late": bool(late), "flag": "LATE_EXIT" if late else "", "late_min": late_min, "entry_server": e["entry_server"], "due_server": (str(due_t) if due_t is not None else None),
              "exit_server": str(when), "recorded_server": str(now), "entry_quote": e["quote"], "exit_quote": px, "exit_bid": bid, "exit_ask": ask, "stop_target_basis": basis,
              "stop_and_target_in_one_bar": (hit or {}).get("both"), "stop_spread_est_points": (hit or {}).get("spread_est_points"), "stop_spread_est_source": (hit or {}).get("spread_est_source"), **_win(e, "entry_"), **_win(win_x, "exit_"), **m}
        priv.append(DRYRUN_EXIT, pl)
        out.append(pl)
    return out
