#!/usr/bin/env python3
"""
study20_exec_audit.py -- Study 20: execution audit on a DEMO account (measurement only; one registered gate, G1).

Question: our backtests assume a market order filled at the H1 bar open, charged the Study 13a median
round-trip cost.  What does trading at that moment actually cost?  Random-direction minimum-lot market orders are
opened at H1 bar opens (random subset of bars, fixed probability) and closed by a market order after 4 H1 bars.
The direction is random, so P&L is irrelevant; only costs are measured.  Not a profit test.

MUST RUN ON THE ORIGINAL COMPUTER, logged into the Study 13a broker's DEMO account (not MetaQuotes-Demo, not the
FundingPips account).  The guard aborts unless trade_mode == DEMO, the server equals EXPECTED_SERVER and the account is a
hedging account.  There is no flag, argument or environment variable that bypasses it.

Usage (run it yourself on the original computer; tests never touch a broker):
  python src/study20_exec_audit.py --check_only     # connect, guards, symbol info; no orders
  python src/study20_exec_audit.py                  # the study (append-only CSVs, resumable after a restart)
  python src/study20_exec_audit.py --report         # regenerate results/study20/FINDINGS.md from the CSVs (any computer)
"""
# ======================================================================================================
# PRE-COMMITTED CONSTANTS AND GATES
# Written 2026-12-16 before any data existed.  Never adjusted afterwards.  The ONLY line that may change after the
# gates commit is EXPECTED_SERVER, filled in on the original computer in its own commit before any data is collected
# (the freeze test ignores that one value; a separate test fails while it is still the placeholder).
# ======================================================================================================

STUDY_ID = "Study 20"
INSTRUMENTS = ("EURUSD", "USDJPY", "GBPUSD", "AUDUSD")
N_INSTRUMENTS = 4

# ---- guard ---------------------------------------------------------------------------------------------
# The Study 13a broker's demo server, exactly as account_info().server reports it.  Compared for EQUALITY.  While it is
# the placeholder the guard refuses to run.  The account login is deliberately NOT pinned or logged (public repo).
SERVER_PLACEHOLDER = "SET-ME-ON-ORIGINAL-COMPUTER"
EXPECTED_SERVER = "SET-ME-ON-ORIGINAL-COMPUTER"
REQUIRE_HEDGING_ACCOUNT = True      # a netting account would merge our overlapping random positions
MAGIC = 20261216                    # identifies this study's orders and positions

# ---- order schedule ------------------------------------------------------------------------------------
# At each H1 bar open, for each instrument, an order is sent with probability ORDER_PROB; the direction is a fair coin.
# Both draws come from random.Random(f"{RNG_SEED}|{symbol}|{bar_open_utc_iso}"), so a restart never re-draws or
# duplicates a decision.  The instruments' send order within one bar is a seeded shuffle (no instrument is
# systematically last).  Rationale for 0.5: about 22 eligible bars per day => 300 round trips per instrument in
# roughly six weeks, with at most ~2 positions open per instrument on average.
ORDER_PROB = 0.5
RNG_SEED = 20
HOLD_BARS = 4                       # exit = market order at the open of the bar 4 H1 bars after the entry bar
BAR_SECONDS = 3600
VOLUME_RULE = "symbol_info.volume_min"   # minimum lot only
MAX_OPEN_PER_INSTRUMENT = 4
# Sessions are the Study 13a server-time buckets (broker_cost_audit.SESSIONS / _assign_session): Rollover 23:30-00:29,
# Asian 00:30-07:59, London 08:00-12:59, Overlap 13:00-16:59, NY 17:00-19:59, Thin 20:00-23:29.  Our backtests trade
# every H1 bar; the Study 13a costs they use exclude the rollover.  Entries are therefore allowed in every session except
# Rollover (the bar opening at 00:00 server time is a Rollover bar).  Exits are always sent at the due bar open, even in
# Rollover (the backtests would exit there too); the report states the number of round trips whose exit fell in Rollover.
ENTRY_SESSIONS = ("Asian", "London", "Overlap", "NY", "Thin")
# No entry on a Friday bar opening at or after this server hour: its exit bar would fall after the weekend close.
NO_ENTRY_FRIDAY_FROM_SERVER_HOUR = 20

# ---- execution parameters -------------------------------------------------------------------------------
BAR_OPEN_WAIT_S = 3.0               # max wait for the new H1 bar to exist in MT5 after its open time
MAX_ENTRY_DELAY_S = 5.0             # an entry later than this after the bar open is NOT sent (logged as 'late')
MAX_EXIT_DELAY_S = 10.0             # a round trip whose exit is sent later than this after its due time is not valid_for_gate
MAX_TICK_AGE_S = 5.0                # stale tick at send => no order (logged)
MIN_DEVIATION_POINTS = 10
DEVIATION_SPREAD_MULT = 3           # deviation = max(MIN, mult * spread in points): wide on purpose, we MEASURE slippage
EXIT_RETRY_S = 5.0                  # a failed exit is retried at this interval until it fills (unbounded exposure otherwise)

# ---- sample size -----------------------------------------------------------------------------------------
# Stop at 300 valid round trips per instrument.  New entries for an instrument stop when (valid completed + open) >= 300;
# an instrument whose valid count is still below 300 after its open positions close resumes entering.  No verdict of any
# kind (pass or fail) for an instrument below this many valid round trips: the report prints INSUFFICIENT SAMPLE.
MIN_ROUND_TRIPS = 300

# ---- the measured cost (definition) ----------------------------------------------------------------------
# bar_open = Open of the H1 bar being entered or exited, read from MT5 (copy_rates_from_pos, forming bar; MT5 bars are
# Bid-based), i.e. the price our backtests assume.  For a buy side=+1, for a sell side=-1.
#   slip_vs_bar_open_pips = side * (fill_price - bar_open) / pip_size   (positive = worse for us)
#   slip_vs_quote_pips    = side * (fill_price - quoted price at send) / pip_size, quoted price = ask for a buy, bid for a sell
#   commission_pips       = commission summed over EVERY deal of the position_id (Bug #23), account currency -> pips with the
#                           symbol tick_value / tick_size at the entry fill
#   all_in_cost_pips (per round trip) = entry slip_vs_bar_open + exit slip_vs_bar_open + commission_pips
# Swap is logged per round trip and REPORTED SEPARATELY (the Study 13a figures exclude financing, which the backtests model
# separately); all_in_plus_swap is shown for information only.  A pip is PIP_POINTS broker points (1 pip = 10 points).
PIP_POINTS = 10
# The Study 13a median round-trip costs used in every backtest, in broker points (results/broker_costs/FINDINGS.md; the same
# values as study17_candlestick.RT_COST_POINTS, asserted in tests).
ASSUMED_RT_POINTS = {"EURUSD": 6.00, "USDJPY": 9.29, "GBPUSD": 6.87, "AUDUSD": 6.72}
REPORT_PERCENTILE = 90

# ---- G1 (the one registered gate) -----------------------------------------------------------------------------
# For each instrument: realized = median of all_in_cost_pips over its valid round trips; assumed = ASSUMED_RT_POINTS / PIP_POINTS.
# The instrument passes iff |realized / assumed - 1| <= GATE_G1_REL_TOL (inclusive; two-sided: cheaper than assumed by more than
# 20% fails the "within 20%" statement as well).  G1 passes iff ALL FOUR instruments pass.  If any instrument has fewer than
# MIN_ROUND_TRIPS valid round trips: INSUFFICIENT SAMPLE (no verdict).  p90, the by-session split and the components are
# descriptive only.  There is no closing rule: this is an audit, not a screen.
GATE_G1_REL_TOL = 0.20
GATES = ("G1",)
GATES_COUNTED_IN_TALLY = len(GATES)
INSUFFICIENT_SAMPLE = "INSUFFICIENT SAMPLE"

# ---- what the report must say -----------------------------------------------------------------------------------
DEMO_LOWER_BOUND_STATEMENT = ("Demo fills are a LOWER BOUND on live trading costs: a demo account is filled by the broker's own "
                              "simulation (no real market impact, no rejections or requotes under load, typically no last-look "
                              "or news-time liquidity withdrawal), so live slippage, spreads in stress and partial fills can only "
                              "be equal or worse.")
# Published verdicts that rest on the Study 13a costs (sources: README, results/*/FINDINGS.md).  If the realized median cost
# of an instrument EXCEEDS the assumed one, these verdicts are STRENGTHENED (their cost was understated); if it is lower they
# are weakened but not overturned by this audit.  Listed per instrument in the auto-generated FINDINGS.
VERDICT_DEPENDENCIES = {
    "H1 directional path (Study 2 / Exp 2b / Study 13b): CLOSED; break-even below the measured cost": ("EURUSD", "USDJPY"),
    "Study 17 candlestick patterns: KILLED (S1, S2, S3, S4 fail)": ("EURUSD", "USDJPY", "GBPUSD", "AUDUSD"),
    "Study 18 raw-price 1D CNN: KILLED (S1, S2, S3, S4 fail)": ("EURUSD", "USDJPY", "GBPUSD", "AUDUSD"),
}
OUT_DIR = "results/study20"
# ======================================================================================================


# IMPLEMENTATION (added after the constants were committed in 9ce3c77; the constants block above is frozen)
# ======================================================================================================
import argparse  # noqa: E402
import csv  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import os  # noqa: E402
import random  # noqa: E402
import sys  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_guard  # noqa: E402
import time  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SRC = os.path.dirname(os.path.abspath(__file__))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

# The Study 13c building blocks (single source of truth for the demo guard, slippage sign, Bug #23 commission grouping).
from execution_live_study import (LiveAccountRefused, _filling_for, assert_demo_account, broker_to_utc,  # noqa: E402
                                  commission_money_to_pips, group_deals_by_position, round_trip_commission_cost, slippage)
import broker_cost_audit as bca  # noqa: E402

ORDER_FIELDS = ["order_uid", "role", "attempt", "instrument", "side", "volume", "status", "bar_open_utc", "bar_open_server",
                "bar_open_price", "session", "send_utc", "delay_after_bar_open_s", "bid_at_send", "ask_at_send", "quote_price",
                "spread_pips", "tick_age_s", "deviation_points", "retcode", "retcode_comment", "send_to_result_s", "order_ticket",
                "deal_ticket", "position_id", "fill_time_utc", "fill_price", "fill_volume", "send_to_fill_s_clock",
                "slip_vs_bar_open_pips", "slip_vs_quote_pips", "pip_size", "tick_value", "tick_size", "offset_hours", "recovered"]
EVENT_FIELDS = ["utc", "instrument", "bar_open_utc", "event", "detail"]
RT_FIELDS = ["rt_uid", "instrument", "side", "volume", "position_id", "entry_bar_utc", "exit_bar_utc", "entry_session", "exit_session",
             "exit_in_rollover", "entry_delay_s", "exit_delay_s", "entry_bar_open", "entry_fill", "exit_bar_open", "exit_fill",
             "entry_spread_pips", "exit_spread_pips", "entry_slip_pips", "exit_slip_pips", "entry_slip_quote_pips", "exit_slip_quote_pips",
             "entry_latency_s", "exit_latency_s", "commission_money", "commission_pips", "swap_money", "swap_cost_pips",
             "all_in_cost_pips", "all_in_plus_swap_pips", "pip_size", "valid_for_gate", "note"]
FILES = {"orders": ("orders.csv", ORDER_FIELDS), "events": ("events.csv", EVENT_FIELDS), "roundtrips": ("roundtrips.csv", RT_FIELDS)}


# --------------------------------------------------------------------------- guard ----------------------
def assert_study20_account(mt5) -> object:
    """Demo guard (the Study 13c one) + server equality + hedging account.  No flag, argument or variable bypasses it."""
    info = assert_demo_account(mt5)
    if EXPECTED_SERVER == SERVER_PLACEHOLDER:
        raise LiveAccountRefused("REFUSING TO RUN: EXPECTED_SERVER is still the placeholder; set it to the Study 13a broker's "
                                 "account_info().server on the original computer (its own commit, before any data).")
    if getattr(info, "server", None) != EXPECTED_SERVER:
        raise LiveAccountRefused(f"REFUSING TO RUN: connected server {getattr(info, 'server', None)!r} is not the Study 13a broker "
                                 f"server {EXPECTED_SERVER!r}.")
    if REQUIRE_HEDGING_ACCOUNT and getattr(info, "margin_mode", None) != mt5.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING:
        raise LiveAccountRefused(f"REFUSING TO RUN: margin_mode {getattr(info, 'margin_mode', None)} is not a hedging account; "
                                 "a netting account would merge the random positions.")
    return info


def _order_send(mt5, request: dict):
    """The ONLY place an order leaves this program: re-asserts the guard first."""
    assert_study20_account(mt5)
    return mt5.order_send(request)


# --------------------------------------------------------------------------- pure helpers --------------
def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def parse_iso(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def bar_draw(symbol: str, bar_utc: datetime) -> tuple[bool, int]:
    """(send?, side).  Deterministic in (RNG_SEED, symbol, bar): a restart never re-draws."""
    rng = random.Random(f"{RNG_SEED}|{symbol}|{iso(bar_utc)}")
    send = rng.random() < ORDER_PROB
    side = 1 if rng.random() < 0.5 else -1
    return send, side


def instrument_order(bar_utc: datetime) -> list:
    lst = list(INSTRUMENTS)
    random.Random(f"{RNG_SEED}|order|{iso(bar_utc)}").shuffle(lst)
    return lst


def session_of(bar_server: datetime) -> str:
    return bca._assign_session(bar_server.hour, bar_server.minute)


def entry_allowed(bar_server: datetime) -> tuple[bool, str]:
    """Server-time eligibility of an entry at this bar open."""
    s = session_of(bar_server)
    if s not in ENTRY_SESSIONS:
        return False, f"session_{s.lower()}"
    if bar_server.weekday() == 4 and bar_server.hour >= NO_ENTRY_FRIDAY_FROM_SERVER_HOUR:
        return False, "friday_late"
    if bar_server.weekday() >= 5:
        return False, "weekend"
    return True, ""


def entry_uid(symbol: str, bar_utc: datetime) -> str:
    return f"{symbol}|{iso(bar_utc)}"


def due_time(entry_bar_utc: datetime) -> datetime:
    return entry_bar_utc + timedelta(seconds=HOLD_BARS * BAR_SECONDS)


def floor_hour(dt: datetime) -> datetime:
    return dt.replace(minute=0, second=0, microsecond=0)


def slip_pips(side: int, fill: float, ref: float, pip: float) -> float:
    """Positive = worse for us (13c convention)."""
    return slippage(side, fill, ref) / pip


def swap_cost_pips(deals, volume: float, tick_value: float, tick_size: float, pip: float) -> tuple[float, float]:
    """(swap money credited (+) / charged (-), cost in pips (positive = cost)) summed over every deal of the position."""
    sw = float(sum(getattr(d, "swap", 0.0) for d in deals))
    return sw, commission_money_to_pips(-sw, volume, tick_value, tick_size, pip)


def deviation_points(spread_points: float) -> int:
    return int(max(MIN_DEVIATION_POINTS, math.ceil(DEVIATION_SPREAD_MULT * spread_points)))


def rt_row(entry: dict, exit_: dict, deals, tick_value: float, tick_size: float, pip: float, note: str = "") -> dict:
    """One completed round trip from its two filled order rows and ALL the position's deals (Bug #23)."""
    vol = float(entry["fill_volume"])
    comm_money = round_trip_commission_cost(group_deals_by_position(deals).get(int(entry["position_id"]), []))
    comm_pips = commission_money_to_pips(comm_money, vol, tick_value, tick_size, pip)
    sw_money, sw_pips = swap_cost_pips(deals, vol, tick_value, tick_size, pip)
    e_sl, x_sl = float(entry["slip_vs_bar_open_pips"]), float(exit_["slip_vs_bar_open_pips"])
    all_in = e_sl + x_sl + comm_pips
    on_time = (float(entry["delay_after_bar_open_s"]) <= MAX_ENTRY_DELAY_S and float(exit_["delay_after_bar_open_s"]) <= MAX_EXIT_DELAY_S
               and abs(float(exit_["fill_volume"]) - vol) < 1e-9 and not entry.get("recovered") and not exit_.get("recovered"))
    finite = all(np.isfinite(v) for v in (e_sl, x_sl, comm_pips))
    exit_srv = parse_iso(exit_["bar_open_server"])
    return {"rt_uid": entry["order_uid"], "instrument": entry["instrument"], "side": entry["side"], "volume": vol,
            "position_id": entry["position_id"], "entry_bar_utc": entry.get("bar_open_utc", ""), "exit_bar_utc": exit_.get("bar_open_utc", ""),
            "entry_session": entry.get("session", ""), "exit_session": exit_.get("session", ""), "exit_in_rollover": int(session_of(exit_srv) == "Rollover"),
            "entry_delay_s": entry.get("delay_after_bar_open_s", ""), "exit_delay_s": exit_.get("delay_after_bar_open_s", ""),
            "entry_bar_open": entry.get("bar_open_price", ""), "entry_fill": entry.get("fill_price", ""), "exit_bar_open": exit_.get("bar_open_price", ""),
            "exit_fill": exit_.get("fill_price", ""), "entry_spread_pips": entry.get("spread_pips", ""), "exit_spread_pips": exit_.get("spread_pips", ""),
            "entry_slip_pips": e_sl, "exit_slip_pips": x_sl, "entry_slip_quote_pips": entry.get("slip_vs_quote_pips", ""),
            "exit_slip_quote_pips": exit_.get("slip_vs_quote_pips", ""), "entry_latency_s": entry.get("send_to_result_s", ""),
            "exit_latency_s": exit_.get("send_to_result_s", ""), "commission_money": comm_money, "commission_pips": comm_pips,
            "swap_money": sw_money, "swap_cost_pips": sw_pips, "all_in_cost_pips": all_in, "all_in_plus_swap_pips": all_in + sw_pips,
            "pip_size": pip, "valid_for_gate": int(bool(on_time and finite)), "note": note}


# --------------------------------------------------------------------------- store ---------------------
class Store:
    """Append-only CSV tables under out_dir.  Every write is flushed + fsynced; nothing is ever rewritten."""

    def __init__(self, out_dir: str):
        self.dir = out_dir
        os.makedirs(out_dir, exist_ok=True)
        for name, (fn, fields) in FILES.items():
            p = os.path.join(out_dir, fn)
            if not os.path.exists(p):
                with open(p, "w", newline="", encoding="utf-8") as f:
                    csv.DictWriter(f, fieldnames=fields).writeheader()

    def path(self, name: str) -> str:
        return os.path.join(self.dir, FILES[name][0])

    def append(self, name: str, row: dict) -> None:
        fields = FILES[name][1]
        with open(self.path(name), "a", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=fields, extrasaction="ignore").writerow({k: row.get(k, "") for k in fields})
            f.flush()
            os.fsync(f.fileno())

    def read(self, name: str) -> pd.DataFrame:
        try:
            return pd.read_csv(self.path(name))
        except (FileNotFoundError, pd.errors.EmptyDataError):
            return pd.DataFrame(columns=FILES[name][1])


# --------------------------------------------------------------------------- run state -----------------
@dataclass
class Ctx:
    mt5: object
    store: Store
    offset_hours: int
    sleep: object = time.sleep
    clock: object = now_utc
    open_pos: dict = field(default_factory=dict)       # symbol -> [entry order row dict]
    handled: set = field(default_factory=set)          # entry uids already decided (sent or skipped)
    n_valid: dict = field(default_factory=dict)        # symbol -> valid completed round trips
    sym_info: dict = field(default_factory=dict)       # symbol -> (pip, tick_value, tick_size, volume_min, point)


def server_of(ctx: Ctx, utc: datetime) -> datetime:
    return (utc + timedelta(hours=ctx.offset_hours)).replace(tzinfo=None)


def log_event(ctx: Ctx, symbol: str, bar_utc: datetime, event: str, detail: str = "") -> None:
    ctx.store.append("events", {"utc": iso(ctx.clock()), "instrument": symbol, "bar_open_utc": iso(bar_utc), "event": event, "detail": detail})


def load_symbol_info(ctx: Ctx, symbol: str) -> tuple:
    si = ctx.mt5.symbol_info(symbol)
    if si is None:
        raise RuntimeError(f"symbol_info({symbol}) is None")
    if not si.visible:
        ctx.mt5.symbol_select(symbol, True)
    t = (float(si.point) * PIP_POINTS, float(si.trade_tick_value), float(si.trade_tick_size), float(si.volume_min), float(si.point))
    ctx.sym_info[symbol] = t
    return t


def forming_bar(ctx: Ctx, symbol: str, bar_utc: datetime, k_back: int = 0):
    """Open price of the H1 bar that opened at bar_utc, read k_back bars behind the forming bar; None if absent/mismatched.
    Position-based (no datetime bounds => no Bug #22 exposure)."""
    rates = ctx.mt5.copy_rates_from_pos(symbol, ctx.mt5.TIMEFRAME_H1, k_back, 1)
    if rates is None or len(rates) == 0:
        return None
    want = int((bar_utc + timedelta(hours=ctx.offset_hours)).timestamp())
    return float(rates[0]["open"]) if int(rates[0]["time"]) == want else None


def snapshot(ctx: Ctx, symbol: str) -> dict | None:
    tick = ctx.mt5.symbol_info_tick(symbol)
    if tick is None or tick.bid <= 0 or tick.ask <= 0:
        return None
    t_utc = broker_to_utc(getattr(tick, "time_msc", tick.time * 1000) / 1000.0, ctx.offset_hours)
    return {"bid": float(tick.bid), "ask": float(tick.ask), "age": (ctx.clock() - t_utc).total_seconds()}


def _wait_deal(ctx: Ctx, deal_ticket: int, tries: int = 15, pause: float = 0.2):
    for _ in range(tries):
        d = ctx.mt5.history_deals_get(ticket=deal_ticket)
        if d:
            return d[0]
        ctx.sleep(pause)
    return None


def send_market(ctx: Ctx, symbol: str, role: str, uid: str, side: int, volume: float, bar_utc: datetime, bar_open: float | None,
                position_id: int | None, attempt: int = 1) -> dict:
    """Send ONE market order and log it.  Returns the order row (status 'filled' or 'rejected')."""
    mt5 = ctx.mt5
    pip, tick_value, tick_size, _vmin, point = ctx.sym_info[symbol]
    q = snapshot(ctx, symbol)
    row = {"order_uid": uid, "role": role, "attempt": attempt, "instrument": symbol, "side": side, "volume": volume,
           "bar_open_utc": iso(bar_utc), "bar_open_server": iso(bar_utc + timedelta(hours=ctx.offset_hours)),
           "bar_open_price": "" if bar_open is None else bar_open, "session": session_of(server_of(ctx, bar_utc)),
           "pip_size": pip, "tick_value": tick_value, "tick_size": tick_size, "offset_hours": ctx.offset_hours}
    if q is None:
        row.update(status="no_quote")
        ctx.store.append("orders", row)
        return row
    quote = q["ask"] if side > 0 else q["bid"]
    dev = deviation_points((q["ask"] - q["bid"]) / point)
    req = {"action": mt5.TRADE_ACTION_DEAL, "symbol": symbol, "volume": volume,
           "type": mt5.ORDER_TYPE_BUY if side > 0 else mt5.ORDER_TYPE_SELL, "price": quote, "deviation": dev, "magic": MAGIC,
           "comment": f"s20{'E' if role == 'entry' else 'X'}{bar_utc:%y%m%d%H}", "type_time": mt5.ORDER_TIME_GTC, "type_filling": _filling_for(mt5, symbol, False)}
    if position_id is not None:
        req["position"] = int(position_id)
    t_send, p0 = ctx.clock(), time.perf_counter()
    res = _order_send(mt5, req)
    lat = time.perf_counter() - p0
    row.update(send_utc=iso(t_send), delay_after_bar_open_s=(t_send - bar_utc).total_seconds(), bid_at_send=q["bid"], ask_at_send=q["ask"],
               quote_price=quote, spread_pips=(q["ask"] - q["bid"]) / pip, tick_age_s=q["age"], deviation_points=dev, send_to_result_s=lat)
    if res is None:
        row.update(status="rejected", retcode="", retcode_comment=f"order_send None: {mt5.last_error()}")
        ctx.store.append("orders", row)
        return row
    row.update(retcode=res.retcode, retcode_comment=getattr(res, "comment", ""), order_ticket=getattr(res, "order", ""),
               deal_ticket=getattr(res, "deal", ""))
    if res.retcode != mt5.TRADE_RETCODE_DONE:
        row.update(status="rejected")
        ctx.store.append("orders", row)
        return row
    d = _wait_deal(ctx, int(res.deal))
    if d is None:
        row.update(status="filled_no_deal", fill_price=getattr(res, "price", ""), fill_volume=getattr(res, "volume", ""))
        ctx.store.append("orders", row)
        return row
    fill_t = broker_to_utc(getattr(d, "time_msc", d.time * 1000) / 1000.0, ctx.offset_hours)
    row.update(status="filled", position_id=int(d.position_id), fill_time_utc=iso(fill_t), fill_price=float(d.price), fill_volume=float(d.volume),
               send_to_fill_s_clock=(fill_t - t_send).total_seconds(), slip_vs_quote_pips=slip_pips(side, float(d.price), quote, pip),
               slip_vs_bar_open_pips=("" if bar_open is None else slip_pips(side, float(d.price), bar_open, pip)))
    ctx.store.append("orders", row)
    return row


# --------------------------------------------------------------------------- entries and exits --------
def try_entry(ctx: Ctx, symbol: str, bar_utc: datetime) -> str:
    """Decide and (maybe) send the entry for (symbol, bar).  Idempotent: a handled bar is never decided twice."""
    uid = entry_uid(symbol, bar_utc)
    if uid in ctx.handled:
        return "handled"
    ctx.handled.add(uid)
    ok, why = entry_allowed(server_of(ctx, bar_utc))
    if not ok:
        if why != "weekend":                                  # weekend bars are not logged (market closed)
            log_event(ctx, symbol, bar_utc, "not_eligible", why)
        return why
    send, side = bar_draw(symbol, bar_utc)
    if not send:
        log_event(ctx, symbol, bar_utc, "not_selected")
        return "not_selected"
    n_open = len(ctx.open_pos.get(symbol, []))
    if ctx.n_valid.get(symbol, 0) + n_open >= MIN_ROUND_TRIPS:
        log_event(ctx, symbol, bar_utc, "sample_complete")
        return "sample_complete"
    if n_open >= MAX_OPEN_PER_INSTRUMENT:
        log_event(ctx, symbol, bar_utc, "cap_reached")
        return "cap_reached"
    delay = (ctx.clock() - bar_utc).total_seconds()
    if delay > MAX_ENTRY_DELAY_S:
        log_event(ctx, symbol, bar_utc, "late", f"{delay:.1f}s after bar open")
        return "late"
    bar_open, deadline = None, time.monotonic() + BAR_OPEN_WAIT_S
    while True:
        bar_open = forming_bar(ctx, symbol, bar_utc, 0)
        if bar_open is not None or time.monotonic() >= deadline:
            break
        ctx.sleep(0.1)
    if bar_open is None:
        log_event(ctx, symbol, bar_utc, "no_bar")
        return "no_bar"
    q = snapshot(ctx, symbol)
    if q is None or q["age"] > MAX_TICK_AGE_S:
        log_event(ctx, symbol, bar_utc, "stale_tick", "" if q is None else f"{q['age']:.1f}s")
        return "stale_tick"
    if (ctx.clock() - bar_utc).total_seconds() > MAX_ENTRY_DELAY_S:
        log_event(ctx, symbol, bar_utc, "late", "after bar/quote lookup")
        return "late"
    row = send_market(ctx, symbol, "entry", uid, side, ctx.sym_info[symbol][3], bar_utc, bar_open, None)
    log_event(ctx, symbol, bar_utc, "sent", f"{row['status']} side={side}")
    if row["status"] == "filled":
        ctx.open_pos.setdefault(symbol, []).append(row)
    return row["status"]


def do_exit(ctx: Ctx, symbol: str, pos: dict) -> bool:
    """Close one position with a market order at (or after) its due bar open; retry until filled.  Returns True when closed."""
    entry_bar = parse_iso(pos["bar_open_utc"])
    due = due_time(entry_bar)
    side = -int(pos["side"])
    uid = f"{pos['order_uid']}|exit"
    attempt = 0
    while True:
        attempt += 1
        live = ctx.mt5.positions_get(ticket=int(pos["position_id"]))
        if not live:
            ctx.store.append("events", {"utc": iso(ctx.clock()), "instrument": symbol, "bar_open_utc": iso(due), "event": "position_missing",
                                        "detail": str(pos["position_id"])})
            if not _recover_exit(ctx, symbol, pos, uid):
                _close_out_missing(ctx, symbol, pos)
            return True
        cur_bar = floor_hour(ctx.clock())
        k = int(round((cur_bar - due).total_seconds() / BAR_SECONDS))
        bar_open = forming_bar(ctx, symbol, due, max(k, 0))
        row = send_market(ctx, symbol, "exit", uid, side, float(pos["fill_volume"]), due, bar_open, int(pos["position_id"]), attempt)
        if row["status"] == "filled":
            deals = list(ctx.mt5.history_deals_get(position=int(pos["position_id"])) or [])
            pip, tv, ts, _v, _p = ctx.sym_info[symbol]
            note = "" if bar_open is not None else "exit_bar_open_unavailable"
            if bar_open is None:
                row["slip_vs_bar_open_pips"] = float("nan")
            rt = rt_row(pos, row, deals, tv, ts, pip, note)
            ctx.store.append("roundtrips", rt)
            ctx.open_pos[symbol] = [p for p in ctx.open_pos.get(symbol, []) if p["order_uid"] != pos["order_uid"]]
            if rt["valid_for_gate"]:
                ctx.n_valid[symbol] = ctx.n_valid.get(symbol, 0) + 1
            return True
        ctx.sleep(EXIT_RETRY_S)


def _recover_exit(ctx: Ctx, symbol: str, pos: dict, exit_uid: str) -> bool:
    """The exit order was filled and logged but the process died before the round-trip row was written: rebuild it from the logged rows."""
    orders = ctx.store.read("orders")
    ex = orders[(orders.order_uid == exit_uid) & (orders.status == "filled")] if len(orders) else orders
    if not len(ex):
        return False
    row = _clean(ex.iloc[-1].to_dict())
    if row.get("slip_vs_bar_open_pips") is None:
        row["slip_vs_bar_open_pips"] = float("nan")
    deals = list(ctx.mt5.history_deals_get(position=int(pos["position_id"])) or [])
    pip, tv, ts, _v, _p = ctx.sym_info[symbol]
    rt = rt_row(pos, row, deals, tv, ts, pip, "recovered_after_restart")
    ctx.store.append("roundtrips", rt)
    ctx.open_pos[symbol] = [p for p in ctx.open_pos.get(symbol, []) if p["order_uid"] != pos["order_uid"]]
    if rt["valid_for_gate"]:
        ctx.n_valid[symbol] = ctx.n_valid.get(symbol, 0) + 1
    return True


def _close_out_missing(ctx: Ctx, symbol: str, pos: dict) -> None:
    """Position vanished (closed by someone else / broker): record an INVALID round trip so the state is consistent."""
    ctx.store.append("roundtrips", {"rt_uid": pos["order_uid"], "instrument": symbol, "side": pos["side"], "volume": pos["fill_volume"],
                                    "position_id": pos["position_id"], "entry_bar_utc": pos["bar_open_utc"], "valid_for_gate": 0,
                                    "note": "position_missing_at_exit"})
    ctx.open_pos[symbol] = [p for p in ctx.open_pos.get(symbol, []) if p["order_uid"] != pos["order_uid"]]


def process_hour(ctx: Ctx, bar_utc: datetime) -> None:
    """All orders for one H1 bar open: due exits first, then the entry decision, instruments in seeded random order."""
    for symbol in instrument_order(bar_utc):
        for pos in list(ctx.open_pos.get(symbol, [])):
            if due_time(parse_iso(pos["bar_open_utc"])) <= bar_utc:
                do_exit(ctx, symbol, pos)
        try_entry(ctx, symbol, bar_utc)


def all_done(ctx: Ctx) -> bool:
    return all(ctx.n_valid.get(s, 0) >= MIN_ROUND_TRIPS and not ctx.open_pos.get(s) for s in INSTRUMENTS)


# --------------------------------------------------------------------------- resume ----------------------
def resume_state(ctx: Ctx) -> None:
    """Rebuild handled bars, valid counts and open positions from the CSVs, then reconcile with the broker."""
    orders, rts = ctx.store.read("orders"), ctx.store.read("roundtrips")
    ev = ctx.store.read("events")
    ctx.handled = set(f"{r.instrument}|{r.bar_open_utc}" for r in ev.itertuples() if r.event != "position_missing")
    ctx.handled |= set(orders.loc[orders.role == "entry", "order_uid"].astype(str)) if len(orders) else set()
    done = set(rts["rt_uid"].astype(str)) if len(rts) else set()
    ctx.n_valid = {s: int(((rts.instrument == s) & (rts.valid_for_gate == 1)).sum()) if len(rts) else 0 for s in INSTRUMENTS}
    ctx.open_pos = {s: [] for s in INSTRUMENTS}
    if len(orders):
        ent = orders[(orders.role == "entry") & (orders.status == "filled")]
        for r in ent.to_dict("records"):
            if str(r["order_uid"]) not in done:
                ctx.open_pos[r["instrument"]].append(_clean(r))
    live = ctx.mt5.positions_get() or []
    known = {int(p["position_id"]) for lst in ctx.open_pos.values() for p in lst}
    for p in live:
        if getattr(p, "magic", None) == MAGIC and int(p.ticket) not in known and p.symbol in INSTRUMENTS:
            # an order was sent but its row never reached the CSV (crash): keep it consistent, never gate-valid
            bar = floor_hour(broker_to_utc(p.time, ctx.offset_hours))
            row = {"order_uid": entry_uid(p.symbol, bar), "role": "entry", "instrument": p.symbol, "side": 1 if p.type == 0 else -1,
                   "volume": p.volume, "fill_volume": p.volume, "status": "filled", "bar_open_utc": iso(bar), "position_id": int(p.ticket),
                   "fill_price": p.price_open, "recovered": 1, "session": session_of(server_of(ctx, bar)), "delay_after_bar_open_s": 1e9,
                   "slip_vs_bar_open_pips": float("nan"), "spread_pips": "", "send_to_result_s": "", "slip_vs_quote_pips": ""}
            ctx.store.append("orders", row)
            ctx.handled.add(row["order_uid"])
            ctx.open_pos[p.symbol].append(row)


def _clean(r: dict) -> dict:
    return {k: (None if (isinstance(v, float) and math.isnan(v)) else v) for k, v in r.items()}


# --------------------------------------------------------------------------- report -------------------
def assumed_pips(symbol: str) -> float:
    return ASSUMED_RT_POINTS[symbol] / PIP_POINTS


def _pct(x, q):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    return float(np.percentile(x, q)) if len(x) else float("nan")


def evaluate_g1(rts: pd.DataFrame) -> dict:
    per, any_short = {}, False
    v = rts[rts.valid_for_gate == 1] if len(rts) else rts
    for s in INSTRUMENTS:
        x = v[v.instrument == s]["all_in_cost_pips"].astype(float).values if len(v) else np.array([])
        n = int(len(x))
        a = assumed_pips(s)
        med = float(np.median(x)) if n else float("nan")
        rel = med / a - 1.0 if n else float("nan")
        short = n < MIN_ROUND_TRIPS
        any_short |= short
        per[s] = {"n_valid": n, "assumed_pips": a, "median_pips": med, "p90_pips": _pct(x, REPORT_PERCENTILE), "mean_pips": float(np.mean(x)) if n else float("nan"),
                  "rel_dev": rel, "insufficient": short, "pass": bool((not short) and abs(rel) <= GATE_G1_REL_TOL + 1e-12)}
    verdict = INSUFFICIENT_SAMPLE if any_short else ("PASS" if all(per[s]["pass"] for s in INSTRUMENTS) else "FAIL")
    return {"verdict": verdict, "per_instrument": per}


def strengthened_verdicts(ev: dict) -> list:
    """Published verdicts strengthened because the realized median EXCEEDS the assumed cost (only instruments with a sample)."""
    over = [s for s in INSTRUMENTS if not ev["per_instrument"][s]["insufficient"] and ev["per_instrument"][s]["rel_dev"] > 0]
    out = []
    for name, syms in VERDICT_DEPENDENCIES.items():
        hit = [s for s in syms if s in over]
        if hit:
            out.append((name, hit))
    return out


def build_report(orders: pd.DataFrame, rts: pd.DataFrame, events: pd.DataFrame) -> dict:
    ev = evaluate_g1(rts)
    v = rts[rts.valid_for_gate == 1] if len(rts) else rts
    comp, sess = {}, []
    for s in INSTRUMENTS:
        x = v[v.instrument == s] if len(v) else v
        comp[s] = {k: _pct(x[c].astype(float), 50) if len(x) else float("nan") for k, c in
                   (("entry_slip", "entry_slip_pips"), ("exit_slip", "exit_slip_pips"), ("commission", "commission_pips"),
                    ("entry_spread", "entry_spread_pips"), ("exit_spread", "exit_spread_pips"), ("entry_slip_quote", "entry_slip_quote_pips"),
                    ("exit_slip_quote", "exit_slip_quote_pips"), ("entry_latency_s", "entry_latency_s"), ("exit_latency_s", "exit_latency_s"),
                    ("swap_cost", "swap_cost_pips"), ("all_in_plus_swap", "all_in_plus_swap_pips"))}
        comp[s]["entry_latency_p90"] = _pct(x["entry_latency_s"].astype(float), 90) if len(x) else float("nan")
        comp[s]["exits_in_rollover"] = int(x["exit_in_rollover"].astype(float).sum()) if len(x) else 0
        for ses in ("Asian", "London", "Overlap", "NY", "Thin"):
            y = x[x.entry_session == ses]["all_in_cost_pips"].astype(float).values if len(x) else np.array([])
            sess.append({"instrument": s, "session": ses, "n": int(len(y)), "median": _pct(y, 50), "p90": _pct(y, REPORT_PERCENTILE),
                         "assumed": assumed_pips(s)})
    cnt = events.event.value_counts().to_dict() if len(events) else {}
    n_dec = sum(cnt.get(k, 0) for k in ("not_selected", "sent", "late", "no_bar", "stale_tick", "sample_complete", "cap_reached"))
    rej = int(((orders.status == "rejected").sum())) if len(orders) else 0
    return {"g1": ev, "components": comp, "sessions": sess, "events": cnt, "selected_share": (1 - cnt.get("not_selected", 0) / n_dec) if n_dec else float("nan"), "n_decisions": int(n_dec), "rejected_orders": rej,
            "n_orders": int(len(orders)), "strengthened": strengthened_verdicts(ev), "invalid_rts": int(((rts.valid_for_gate == 0).sum())) if len(rts) else 0}


def _f(x, f="{:.2f}"):
    return "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f.format(x)


def render(r: dict) -> str:
    g = r["g1"]
    L = ["# Study 20 -- execution audit on demo (random-direction minimum-lot market orders at H1 bar opens)", "",
         "Auto-generated by `src/study20_exec_audit.py --report`; no hand-entered numbers. Constants and gate G1 were committed in `9ce3c77` before any data existed. "
         "Measurement only: the P&L of the random trades is irrelevant.", "",
         f"**{DEMO_LOWER_BOUND_STATEMENT}**", "",
         "## Verdict", "", f"**G1 (realized median all-in cost within {GATE_G1_REL_TOL:.0%} of the Study 13a assumed cost, all four instruments): {g['verdict']}**", "",
         "| Instrument | valid round trips | assumed (pips) | realized median | realized p90 | realized mean | median vs assumed | G1 |", "|---|---|---|---|---|---|---|---|"]
    for s in INSTRUMENTS:
        p = g["per_instrument"][s]
        res = INSUFFICIENT_SAMPLE if p["insufficient"] else ("PASS" if p["pass"] else "FAIL")
        L.append(f"| {s} | {p['n_valid']} | {_f(p['assumed_pips'])} | {_f(p['median_pips'])} | {_f(p['p90_pips'])} | {_f(p['mean_pips'])} | "
                 f"{_f(p['rel_dev'] * 100, '{:+.0f}%')} | {res} |")
    L += ["", f"Minimum {MIN_ROUND_TRIPS} valid round trips per instrument for any verdict. All-in = entry slippage vs bar open + exit slippage vs bar open + commission "
          "(summed over every deal of the position, Bug #23); swap is reported separately.", "",
          "## What published verdicts does this strengthen?", ""]
    if g["verdict"] == INSUFFICIENT_SAMPLE and all(g["per_instrument"][s]["insufficient"] for s in INSTRUMENTS):
        L.append("Not yet evaluable (insufficient sample on every instrument).")
    elif r["strengthened"]:
        L.append("Realized median cost EXCEEDS the assumed cost for the instruments below, so these published verdicts (which rest on the Study 13a cost) are strengthened:")
        L.append("")
        L += [f"- {name} -- instruments with realized > assumed: {', '.join(hit)}" for name, hit in r["strengthened"]]
    else:
        L.append("Realized median cost does not exceed the assumed cost on any evaluated instrument: nothing is strengthened; where it is lower, "
                 "the cost-based verdicts are weakened but not overturned by this audit.")
    L += ["", "## Cost components (median over valid round trips, pips)", "",
          "| Instrument | entry slip vs bar open | exit slip vs bar open | commission | entry spread | exit spread | entry slip vs quote | exit slip vs quote | swap cost | latency entry med / p90 (s) | exits in Rollover |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in INSTRUMENTS:
        c = r["components"][s]
        L.append(f"| {s} | {_f(c['entry_slip'], '{:+.2f}')} | {_f(c['exit_slip'], '{:+.2f}')} | {_f(c['commission'])} | {_f(c['entry_spread'])} | {_f(c['exit_spread'])} | "
                 f"{_f(c['entry_slip_quote'], '{:+.2f}')} | {_f(c['exit_slip_quote'], '{:+.2f}')} | {_f(c['swap_cost'], '{:+.3f}')} | "
                 f"{_f(c['entry_latency_s'], '{:.2f}')} / {_f(c['entry_latency_p90'], '{:.2f}')} | {c['exits_in_rollover']} |")
    L += ["", "Slippage vs bar open contains the half-spread crossed plus any price drift between the bar open and the fill; latency is the clock-independent duration of the "
          "order_send call (the deal-time based latency is in orders.csv with a clock caveat).", "",
          "## All-in cost by entry session (median / p90 pips; n round trips; descriptive only)", "",
          "| Instrument | Session | n | median | p90 | assumed | median / assumed |", "|---|---|---|---|---|---|---|"]
    for x in r["sessions"]:
        ratio = x["median"] / x["assumed"] if np.isfinite(x["median"]) else float("nan")
        L.append(f"| {x['instrument']} | {x['session']} | {x['n']} | {_f(x['median'])} | {_f(x['p90'])} | {_f(x['assumed'])} | {_f(ratio, '{:.2f}x')} |")
    L += ["", "Sessions are the Study 13a server-time buckets of the ENTRY bar; cells with few round trips are noisy.", "",
          "## Run log", "",
          f"- Bars decided: {r['n_decisions']}; share selected for an order: {_f(r['selected_share'], '{:.2f}')} (pre-set probability {ORDER_PROB}).",
          f"- Event counts: {', '.join(f'{k} {v}' for k, v in sorted(r['events'].items())) or 'none'}.",
          f"- Orders sent/logged: {r['n_orders']}; rejected: {r['rejected_orders']}; round trips not valid for the gate: {r['invalid_rts']} (late, partial, recovered or missing-bar).", "",
          "## Limits", "",
          "- " + DEMO_LOWER_BOUND_STATEMENT,
          "- Minimum lot only: no market impact; commission is converted to pips at the minimum lot.",
          "- The cost is measured against the MT5 H1 bar Open (Bid-based), which is the price the backtests assume.",
          "- Orders for the four instruments are sent one after another within a bar open (seeded random order); the delay after the bar open is logged per order.", ""]
    return "\n".join(L)


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(p):
        return (f"Study 20 (execution audit on demo, `results/study20/FINDINGS.md`): NOT RUNNABLE ({NOT_RUNNABLE_DATE}) -- the Study 13a account was a "
                "prop-firm evaluation account that has expired; G1 never evaluated (N/A in the registry, not counted); code kept, guard placeholder kept")
    r = json.load(open(p, encoding="utf-8"))
    g = r["g1"]
    n = {s: g["per_instrument"][s]["n_valid"] for s in INSTRUMENTS}
    med = ", ".join(f"{s} {g['per_instrument'][s]['median_pips']:.2f} vs {g['per_instrument'][s]['assumed_pips']:.2f}" for s in INSTRUMENTS
                    if np.isfinite(g["per_instrument"][s]["median_pips"]))
    return (f"Study 20 (execution audit on demo, `results/study20/FINDINGS.md`): G1 {g['verdict']}; realized median vs assumed round-trip cost in pips: "
            f"{med or 'no data'}; valid round trips {n}")


def write_report(store: Store, out_dir: str) -> dict:
    r = build_report(store.read("orders"), store.read("roundtrips"), store.read("events"))
    with open(os.path.join(out_dir, "results.json"), "w", encoding="utf-8") as f:
        json.dump(r, f, indent=1, default=float)
    with open(os.path.join(out_dir, "FINDINGS.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render(r))
    return r


# --------------------------------------------------------------------------- live loop -----------------
def _detect_offset(mt5) -> int:
    bca.mt5 = mt5
    return int(bca._detect_broker_offset()["offset_hours"])


def run_loop(ctx: Ctx, max_hours: int | None = None) -> None:
    """Sleep to each hourly bar open, process it, repeat until every instrument has its valid round trips.  max_hours is for tests."""
    n = 0
    while not all_done(ctx):
        now = ctx.clock()
        nxt = floor_hour(now) + timedelta(hours=1)
        # catch up the CURRENT bar after a restart (late entries are skipped and logged; due exits are sent now)
        cur = floor_hour(now)
        if any(entry_uid(sym, cur) not in ctx.handled for sym in INSTRUMENTS):
            process_hour(ctx, cur)
            n += 1
            if max_hours is not None and n >= max_hours:
                return
            continue
        wait = (nxt - ctx.clock()).total_seconds() - 0.3
        if wait > 0:
            ctx.sleep(min(wait, 30.0))
            continue
        while ctx.clock() < nxt:
            ctx.sleep(0.01)
        process_hour(ctx, nxt)
        n += 1
        try:
            ctx.offset_hours = _detect_offset(ctx.mt5)         # DST can move it; done AFTER the orders of this bar
        except Exception as e:                                 # keep the previous offset
            print(f"[WARN] offset re-detect failed: {e}")
        if max_hours is not None and n >= max_hours:
            return


def _check_clock(ctx: Ctx) -> float:
    """Median tick age over a few ticks: a large value means this PC's clock is off (entries would be skipped as stale)."""
    ages = [q["age"] for _ in range(5) for s in INSTRUMENTS if (q := snapshot(ctx, s)) is not None for _ in [ctx.sleep(0.2)]]
    med = float(np.median(ages)) if ages else float("nan")
    if not np.isfinite(med) or abs(med) > MAX_TICK_AGE_S / 2:
        print(f"[WARN] median tick age {med:.2f}s: check this computer's clock (NTP) before trusting the audit")
    return med


def run(args) -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    import MetaTrader5 as mt5
    if not mt5.initialize():
        raise RuntimeError(f"MT5 initialize() failed: {mt5.last_error()}")
    try:
        info = assert_study20_account(mt5)                   # FIRST thing after connect.  No bypass exists.
        live_guard.startup_guard(mt5, __file__)             # account type + server first
        print(f"[MT5] demo account verified; server={info.server}; hedging; balance={info.balance:.2f}")
        off = _detect_offset(mt5)
        print(f"[MT5] broker offset UTC{off:+d}")
        out_dir = os.path.join(REPO, OUT_DIR)
        ctx = Ctx(mt5=mt5, store=Store(out_dir), offset_hours=off)
        for s in INSTRUMENTS:
            t = load_symbol_info(ctx, s)
            print(f"[{s}] pip={t[0]} tick_value={t[1]} tick_size={t[2]} volume_min={t[3]}")
        with open(os.path.join(out_dir, "run_meta.jsonl"), "a", encoding="utf-8") as f:       # no account login (public repo)
            f.write(json.dumps({"start_utc": iso(now_utc()), "offset_hours": off, "server": info.server, "instruments": INSTRUMENTS,
                                "order_prob": ORDER_PROB, "rng_seed": RNG_SEED, "hold_bars": HOLD_BARS, "check_only": bool(args.check_only)}) + "\n")
        if args.check_only:
            return
        resume_state(ctx)
        print(f"[resume] valid round trips {ctx.n_valid}; open { {k: len(v) for k, v in ctx.open_pos.items()} }")
        _check_clock(ctx)
        run_loop(ctx)
        write_report(ctx.store, out_dir)
        print("[done] 300 valid round trips per instrument; report written")
    finally:
        mt5.shutdown()


def main() -> None:
    _flag = live_guard.consume_flag()        # --i-understand-this-trades: required for any run that can place orders
    ap = argparse.ArgumentParser(description="Study 20 execution audit (DEMO account of the Study 13a broker only)")
    ap.add_argument("--check_only", action="store_true", help="connect, run the guards, read symbol info; send nothing")
    ap.add_argument("--report", action="store_true", help="regenerate results/study20/FINDINGS.md from the CSVs (no broker needed)")
    ap.add_argument("--note", action="store_true", help="regenerate the NOT RUNNABLE FINDINGS.md (no broker needed)")
    a = ap.parse_args()
    if a.note:
        os.makedirs(os.path.join(REPO, OUT_DIR), exist_ok=True)
        open(os.path.join(REPO, OUT_DIR, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render_not_runnable(REPO))
        print("note written")
        return
    if a.report:
        out_dir = os.path.join(REPO, OUT_DIR)
        write_report(Store(out_dir), out_dir)
        print("report written")
        return
    if not a.check_only and not _flag:
        live_guard.refuse(__file__, f"this run places orders; start it with {live_guard.FLAG}")
    run(a)



# ======================================================================================================
# AMENDMENT 2026-12-16 (outside the frozen constants above; the constants block is untouched)
# ======================================================================================================
# Study 20 is NOT RUNNABLE.  The Study 13a "broker" was a prop-firm evaluation account; it has expired and a new
# account on the same server cannot be opened, so the baseline account is no longer accessible and G1 was never
# evaluated (registry: N/A, neither pass nor fail).  The code and the placeholder guard are kept on purpose: the
# placeholder means this program can never place an order against any other server.
NOT_RUNNABLE_DATE = "2026-12-16"
NOT_RUNNABLE_REASON = ("the Study 13a account was a prop-firm evaluation account (not a retail broker demo); it has expired and a new "
                       "account on the same server cannot be opened, so the baseline account is no longer accessible")
FUTURE_WORK = ("A valid execution study needs a retail broker demo account. It must (1) re-run the Study 13a cost audit "
               "(`src/broker_cost_audit.py`) on that broker first, and only then (2) run the Study 20 execution audit against that "
               "new baseline (set `EXPECTED_SERVER` to that broker's server in its own commit before any data).")


def dependence_rows(repo: str = REPO) -> list:
    """Published verdicts that rest on the Study 13a cost figures, with numbers read from the existing results (no hand entry)."""
    rows = []
    pb = pd.read_csv(os.path.join(repo, "results", "execution_study", "exp2b_pair_breakeven.csv"))
    pb = pb[pb.measured_rt_pips.notna()]
    for r in pb.itertuples():
        be, ms = float(r.be_sharpe_hi), float(r.measured_rt_pips)
        if be < ms:
            rows.append(("H1 directional path (Exp 2b), " + r.ticker, "cost-conditional",
                         f"Sharpe-0.4 break-even {be:.3g} vs 13a measured {ms:.3g} pips RT: the true cost would have to be below "
                         f"{be / ms:.0%} of the measured figure to flip it. Holds unless the real cost is that much lower."))
        else:
            rows.append(("H1 directional path (Exp 2b), " + r.ticker, "cleared Exp 2b post-hoc",
                         f"break-even {be:.3g} vs measured {ms:.3g} pips RT; then failed the DJI30 robustness study (see next row)."))
    dj = json.load(open(os.path.join(repo, "results", "dji30_robustness", "results.json"), encoding="utf-8"))
    c4 = dj["check4"]
    rows.append(("DJI30 robustness study (closes H1 path)", "financing-conditional, NOT shown robust here",
                 f"fails G4 on financing: Sharpe {c4['sharpe_before']:.3f} before swap, {c4['sharpe_after']:.3f} after, gate 0.4; the swap rates "
                 f"are the 13a server's (long {c4['swap']['swap_long']}, short {c4['swap']['swap_short']}). A prop-firm server's swaps may differ from a "
                 "retail broker's, so this verdict is only as good as that swap table; it was not re-run here."))
    s17 = json.load(open(os.path.join(repo, "results", "study17", "results.json"), encoding="utf-8"))["eval"]["gates"]
    rows.append(("Study 17 candlestick patterns (KILLED)", "cost-independent",
                 f"killed on the GROSS gates S1 (gross Sharpe {s17['S1']['value']:+.3f} vs 0.3) and S4 (strategy at {s17['S4']['pctile_of_strategy']}th "
                 "percentile of the null); costs never entered those gates, so any change to the 13a cost cannot revive it."))
    s18 = json.load(open(os.path.join(repo, "results", "study18", "results.json"), encoding="utf-8"))["eval"]["gates"]
    per = s18["S1"]["per_instrument"]
    gap = {k: v["edge_pips"] / v["cost_pips"] for k, v in per.items()}
    best = max(gap, key=gap.get)
    rows.append(("Study 18 raw-price CNN (KILLED)", "cost-independent (closed by S4 alone)",
                 f"S4 (gross Sharpe vs the random-entry null; strategy at the {s18['S4']['pctile_of_strategy']}th percentile, needs > 95th) uses no cost and "
                 f"closes it by itself. S1 also fails against the 13a cost on all 7 instruments; the closest is {best} with edge {gap[best]:.0%} of its cost "
                 f"({per[best]['edge_pips']:.2f} vs {per[best]['cost_pips']:.2f} pips), and S1 needs 3 of 7, so a lower true cost would not change the verdict."))
    return rows


def dependence_summary(repo: str = REPO) -> str:
    """One paragraph for the README Limitations list, built from dependence_rows (numbers come from the existing results)."""
    pb = pd.read_csv(os.path.join(repo, "results", "execution_study", "exp2b_pair_breakeven.csv"))
    pb = pb[pb.measured_rt_pips.notna() & (pb.be_sharpe_hi < pb.measured_rt_pips)]
    ratios = {r.ticker: float(r.be_sharpe_hi) / float(r.measured_rt_pips) for r in pb.itertuples()}
    h1 = ", ".join(f"{k} {v:.0%}" for k, v in ratios.items())
    dj = json.load(open(os.path.join(repo, "results", "dji30_robustness", "results.json"), encoding="utf-8"))["check4"]
    s17 = json.load(open(os.path.join(repo, "results", "study17", "results.json"), encoding="utf-8"))["eval"]["gates"]
    s18 = json.load(open(os.path.join(repo, "results", "study18", "results.json"), encoding="utf-8"))["eval"]["gates"]
    return (f"H1 closure on {', '.join(ratios)} holds unless the true round-trip cost is below this share of the 13a figure ({h1}); "
            f"the DJI30 failure (Sharpe {dj['sharpe_after']:.3f} after the 13a server's swaps vs the 0.4 gate) is only as good as that swap table and was not re-run; "
            f"Study 17 (gross Sharpe {s17['S1']['value']:+.3f}) and Study 18 (S4: strategy at the {s18['S4']['pctile_of_strategy']}th percentile of the null) "
            "were closed on gross, cost-free gates and do not depend on the 13a cost. Detail: `results/study20/FINDINGS.md`")


def render_not_runnable(repo: str = REPO) -> str:
    L = [f"# Study 20 -- execution audit on demo: NOT RUNNABLE", "",
         "Auto-generated by `src/study20_exec_audit.py --note`; numbers are read from the existing results, none entered by hand.", "",
         f"## Amendment {NOT_RUNNABLE_DATE} (outside the frozen constants)", "",
         f"**Status: NOT RUNNABLE.** {NOT_RUNNABLE_REASON[0].upper()}{NOT_RUNNABLE_REASON[1:]}. G1 was never evaluated: in `results/gate_registry.csv` it is "
         "marked **N/A** (neither a pass nor a fail) and is not counted in the gate tally. No order was ever sent and no data exist.", "",
         "The code and tests are kept. `EXPECTED_SERVER` stays at its placeholder, so the guard refuses to run and the program can never trade against a "
         "server other than the one a future baseline names.", "",
         "## What this changes about Study 13a", "",
         "The Study 13a cost figures (spread, $5/lot commission, swaps) were measured on a **prop-firm evaluation account's server**, not on a retail "
         "broker's demo. Execution there is likely **simulated** rather than a retail broker's real fills, so the figures may not represent what a retail "
         "account pays. Direction of any error is unknown. Nothing published was recomputed.", "",
         "## Which published verdicts depend on the 13a cost figures", "",
         "| Verdict | Dependence on 13a | Why it still holds (or does not) |", "|---|---|---|"]
    L += [f"| {a} | {b} | {c} |" for a, b, c in dependence_rows(repo)]
    L += ["", "The hurdle table (descriptive, no gate) uses the same cost figures; its break-even accuracies shift with a different cost and no verdict rests on it.", "",
          "## Future work", "", FUTURE_WORK, ""]
    return "\n".join(L)


if __name__ == "__main__":
    main()
