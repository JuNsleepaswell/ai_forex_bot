#!/usr/bin/env python3
"""

STATUS (2026-12-14): BUILT, NOT RUN -- closed by the post-hoc DJI30 robustness study
(src/dji30_robustness.py: G4 financing gate failed).  Code kept; do not start it without a
new, documented decision.

execution_live_study.py -- live execution study (DEMO ACCOUNT ONLY).

Question: the H1 directional path was declared "closed" against a stale cost
assumption (README, Bug #23).  Study 13a measured the broker's EURUSD median
round trip at 6 pts (0.6 pip).  Exp 2b (execution_study.py) resolves the
break-even.  This study measures what the signal ACTUALLY costs to trade at the
moment it fires -- spread at signal time, slippage, commission, fill rate of a
passive order, and adverse selection -- on a demo account at minimum lot.

NOT a profit test.  Minimum lot, demo money.  The only verdicts are the cost /
execution gates below; no Sharpe or P&L gate exists here.

NAMING NOTE: the repo already has a "Study 13b" (src/study13b.py, the backtest on
USDJPY/NDX100/DJI30).  This study was requested under the same label; its outputs
are in results/execution_live/ so the two cannot be confused on disk.

Design (pre-committed; see constants and gates below, written before any data):
  * Signal: the Exp 2 / Exp 2b signal -- XGBClassifier(100 trees, depth 4, lr 0.05),
    seed 0 (one of the 30 walk-forward seeds), 13 features, label = sign of the
    4-bar forward return, thresholds 0.58/0.42, no minimum hold (best_h = 1),
    360-day trailing window, retrain every 720 bars, 24-bar purge.
    NOT the 0.65 / 12-bar parameters in live_audusd_xgb.py (a different config).
  * Position logic: target in {-1, 0, +1} re-evaluated at each closed H1 bar.
    A position change happens only on a TRANSITION of the target.  No chasing:
    an entry signal that does not fill is not re-sent on later bars.
  * Arms alternate by ENTRY SIGNAL per instrument (M, L, M, L, ...):
      Arm M: market order (taker).
      Arm L: limit order at the bar-close mid (rounded to the passive side),
             cancelled after LIMIT_TIMEOUT_S if unfilled.
    EXITS are market orders in both arms (an unfilled exit is unbounded exposure).
    The arm therefore changes the ENTRY cost; the RT cost sums both legs.
  * Unfilled Arm L signals are tracked as phantom trades (decision mid -> mid at
    the bar where the real position would have closed) so adverse selection is
    measured rather than hidden.

Safety:
  * assert_demo_account() runs at startup AND inside the single order chokepoint
    (_order_send) before every order.  There is no flag to bypass it.
  * Minimum lot (symbol_info.volume_min) only.  No leverage logic, no stops.

Usage (run it yourself; this file is never run by tests):
  python src/execution_live_study.py --check_only      # connect, demo guard, features reconcile
  python src/execution_live_study.py --dry_run         # signals + spreads logged, no orders
  python src/execution_live_study.py                   # the study
Report:
  python src/execution_live_report.py
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import pickle
import sys
import time
import uuid
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

# ===========================================================================
# PRE-COMMITTED DESIGN CONSTANTS AND GATES
# Written 2026-12-13 before any live data existed.  Never adjusted afterwards.
# ===========================================================================

# Restricted to DJI30 on 2026-12-13 after Exp 2b (post-hoc extended grid): DJI30 is the ONLY
# ticker whose Sharpe-0.4 cost break-even (see EXP2B_PAIR_CSV) exceeds its Study 13a measured
# cost.  EURUSD / USDJPY / NDX100 do not clear it, so no execution arm can pass G1 there and
# running them would only spend demo time.  The code is instrument-generic; to study another
# instrument, add it here AND document why in FINDINGS.
INSTRUMENTS          = ["DJI30"]
CONTROL_INSTRUMENTS  = frozenset()   # DJI30 is now the subject, not a control
MAGIC                = 20261213
ARMS                 = ("M", "L")

# --- Minimum sample ---------------------------------------------------------
# No verdict of any kind (pass OR fail) below this many completed round trips
# per arm per instrument; the report prints "INSUFFICIENT SAMPLE".
# Rationale: p90 of a cost distribution is the second gate statistic.  The
# standard error of a sample 90th percentile with n=300 is roughly
# sqrt(0.9*0.1/300)/f(q90); with n < 300 the p90 estimate is dominated by two or
# three observations, so a fail could be a single spread spike.  300 is also the
# user's stated floor.  Arm L counts FILLED round trips.
MIN_ROUND_TRIPS = 300
INSUFFICIENT_SAMPLE = "INSUFFICIENT SAMPLE"

# --- G1: all-in round-trip cost vs the Exp 2b break-even ---------------------
# Statistic: per completed round trip, all_in = entry_slip_vs_mid_pips
#   + exit_slip_vs_mid_pips + commission_pips (commission summed over every deal
#   of the position_id, Bug #23).  slip_vs_mid is measured against the mid at the
#   signal decision moment, so it contains half the spread at that moment plus
#   any slippage and any price move between decision and fill.
# PASS iff BOTH median(all_in) AND p90(all_in) are strictly below the Exp 2b
# crossing of fleet-pair median net Sharpe = GATE_E2B_SHARPE_HI (0.4) for that
# instrument (results/execution_study/exp2b_pair_breakeven.csv).
# Rationale for median AND p90: the median says the typical trade is
# affordable; a 0.4-Sharpe edge has no slack, so a fat tail (spread widening at
# the exact moment the signal fires, e.g. news hours) can erase it even when the
# median is fine.  p90 (not p99) because with 300+ trades p99 is 3 observations.
# A break-even outside the Exp 2b grid is a BOUND, never a number (Bug #18):
# the comparison is then PASS/FAIL only if the bound decides it, else
# INDETERMINATE.  An instrument with no Exp 2b break-even gets NOT EVALUABLE.
G1_P90               = 90

# --- G2: Arm L only -- fill rate and adverse selection ------------------------
# G2a: fill_rate = filled L entries / all L entry signals >= GATE_G2_MIN_FILL_RATE.
# Rationale: below half, the passive arm forgoes most signals, so what remains
# is a different (self-selected) trade set and trade count halves; the strategy
# edge decays within 1-2 bars so waiting for a fill is not free.  0.50 is a floor
# for "worth studying", not a target.
GATE_G2_MIN_FILL_RATE = 0.50
# G2b (adverse selection): gross edge = side * (exit decision mid - entry decision
# mid) in pips, measured identically for filled trades and for unfilled phantoms.
#   E_all    = mean gross edge over ALL Arm L entry signals (filled + phantom)
#   E_filled = mean gross edge over FILLED Arm L trades
#   S        = cost saved per filled trade = mean(M entry slip_vs_mid) - mean(L entry slip_vs_mid)
# PASS iff (E_all - E_filled) <= S, i.e. what passivity loses by filling the
# worse subset is no more than what it saves in entry cost.  Means, not medians,
# because adverse selection lives in the tail (a limit order that fills when the
# market runs through it).
# G2 passes only if G2a AND G2b pass.  Sample: >= MIN_ROUND_TRIPS filled Arm L
# trades AND >= MIN_ROUND_TRIPS Arm M round trips (S needs both arms).
GATE_G2_ADVERSE_SELECTION_TOL = 0.0   # extra pips of tolerance beyond S; none granted

# Arm L timeout.  The signal's edge accrues over the next H1 bar; 120 s forfeits
# <= 3.4% of that bar while giving a 1-pip-spread book time to trade through a
# mid-price limit.  Cancel is attempted at exactly this age.
LIMIT_TIMEOUT_S      = 120
LIMIT_POLL_S         = 0.5
LIMIT_PRICE_MODE     = "mid"      # "mid" (default) or "passive" (bid for buy / ask for sell)

# --- Execution parameters ----------------------------------------------------
DECISION_DELAY_S     = 3          # seconds after the top of the hour before polling for the bar
BAR_WAIT_MAX_S       = 90         # max seconds to wait for the new closed bar to appear (Bug #5)
BAR_POLL_S           = 1.0
MAX_TICK_AGE_S       = 30         # tick older than this at decision time => no decision
MIN_DEVIATION_POINTS = 10
DEVIATION_SPREAD_MULT = 3         # deviation = max(MIN, mult * spread in points); wide on purpose:
                                  # we want to MEASURE slippage, not reject on it
EXIT_ALWAYS_MARKET   = True

# --- Signal / model (must equal the walk-forward harness; asserted in tests) ---
N_LIVE_SEEDS         = 30   # == execution_study.N_SEEDS (asserted in tests): same ensemble as Exp 2/2b
LIVE_MIN_HOLD_BARS   = 1          # == Exp 1 best_h used by Exp 2 / 2b
HISTORY_BARS         = 9500       # >= TRAIN_HOURS + PURGE + 182 warm-up + gap-mask slack
RECONCILE_TOL        = 1e-6       # relative; reconcile_features.REL_TOL
RECONCILE_WARMUP     = 400        # rows of the MT5 history excluded from comparison (indicator warm-up)
RECONCILE_N_ROWS     = 200        # compared rows (tail of the MT5/SUPER overlap)
RECONCILE_MIN_ROWS   = 50
RECONCILE_MIN_CLOSE_MATCH = 0.95  # fraction of overlapping closes that must agree to align timestamps

# Per-instrument gap threshold for training-data masking (hours) -- same values as
# study13b.GAP_THRESH (FX Study 2 default was 200 h; study13b uses 100 h).
GAP_THRESH = {"EURUSD": 200.0, "USDJPY": 100.0, "NDX100": 100.0, "DJI30": 100.0}

# Study 13a session-weighted MEDIAN SPREAD (spread only), in points, for the
# report's "does the median understate cost at signal time" comparison.
#   EURUSD: results/broker_costs/FINDINGS.md  (1 spread + 5 commission = 6 pts)
#   USDJPY/NDX100/DJI30: study13b.INSTR_COSTS comments (1.33 / 160.00 / 100.00 spread)
STUDY13A_SPREAD_MED_PTS = {"EURUSD": 1.00, "USDJPY": 1.33, "NDX100": 160.0, "DJI30": 100.0}
# Point size of each symbol at this broker (Study 13a):  1 pip = 10 pts for FX.
STUDY13A_POINT = {"EURUSD": 0.00001, "USDJPY": 0.001, "NDX100": 0.01, "DJI30": 0.01}

OUT_DIR_DEFAULT      = os.path.join("results", "execution_live")
OUT_DIR_DRYRUN       = os.path.join("results", "execution_live_dryrun")
EXP2B_PAIR_CSV       = os.path.join("results", "execution_study", "exp2b_pair_breakeven.csv")

# ===========================================================================
# Imports from the existing harness (single source of truth for the signal)
# ===========================================================================

_SRC = os.path.dirname(os.path.abspath(__file__))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from execution_study import (                                    # noqa: E402
    FEATURE_LOOKBACK, FORWARD_BARS, GAP_MASK_MIN_H, LONG_THR, N_ESTIMATORS,
    PURGE_BARS, SHORT_THR, TEST_HOURS, TRAIN_HOURS, _mask_gap_bars,
    _marginal_str, _max_feature_lookback, _pip_size,
)
from live_audusd_xgb import FEATURE_COLS, compute_features      # noqa: E402
import reconcile_features as rf                                   # noqa: E402
import broker_cost_audit as bca                                   # noqa: E402
import live_guard                                                 # noqa: E402
import order_state                                                # noqa: E402
from types import SimpleNamespace                                 # noqa: E402

# ===========================================================================
# CSV schemas (append-only)
# ===========================================================================

SIGNAL_FIELDS = [
    "bar_time_server", "bar_time_utc", "decision_time_utc", "instrument", "status",
    "p_up", "target", "prev_target", "is_transition", "is_entry_signal", "arm_assigned",
    "bar_close", "bid", "ask", "mid", "spread_price", "spread_pips", "pip_size",
    "point", "tick_value", "tick_size", "tick_age_s", "session", "offset_hours",
    "latency_bar_close_to_decision_s", "model_cutoff_utc", "dry_run",
]
INTENT_FIELDS = [
    "order_uid", "created_utc", "instrument", "arm", "role", "side", "volume", "order_type",
    "signal_bar_time_utc", "signal_bar_close", "decision_time_utc", "bid", "ask",
    "decision_mid", "spread_pips", "limit_price", "timeout_s", "deviation_points",
]
ORDER_FIELDS = [
    "order_uid", "instrument", "arm", "role", "side", "volume", "order_type", "status",
    "signal_bar_time_utc", "signal_bar_close", "decision_time_utc", "bid", "ask",
    "decision_mid", "spread_pips", "limit_price", "timeout_s", "send_time_utc",
    "result_time_utc", "retcode", "retcode_comment", "order_ticket", "deal_ticket",
    "position_id", "fill_time_utc", "fill_price", "filled_volume",
    "latency_send_to_fill_s", "slip_vs_mid_price", "slip_vs_mid_pips",
    "slip_vs_quote_pips", "deal_commission_money", "pip_size", "tick_value",
    "tick_size", "recovered",
]
RT_FIELDS = [
    "rt_uid", "instrument", "arm", "entry_uid", "exit_uid", "position_id", "side", "volume",
    "entry_decision_utc", "entry_fill_utc", "exit_decision_utc", "exit_fill_utc",
    "entry_mid", "entry_fill", "exit_mid", "exit_fill",
    "entry_spread_pips", "exit_spread_pips", "entry_slip_mid_pips", "exit_slip_mid_pips",
    "commission_money", "commission_pips", "all_in_cost_pips",
    "gross_edge_pips", "net_pips_realised", "pip_size", "valid_for_gate", "note",
]
PHANTOM_FIELDS = [
    "event", "phantom_uid", "order_uid", "instrument", "side", "utc", "mid", "pip_size",
    "gross_edge_pips",
]

# ===========================================================================
# Safety: demo-only guard
# ===========================================================================

class LiveAccountRefused(RuntimeError):
    """Raised when the connected MT5 account is not a demo account."""


def assert_demo_account(mt5) -> object:
    """Abort unless the connected account is a DEMO account.

    Compares account_info().trade_mode with mt5.ACCOUNT_TRADE_MODE_DEMO.  No
    argument, environment variable or flag disables this.  Unknown / missing
    account info is treated as refusal.
    """
    info = mt5.account_info()
    if info is None:
        raise LiveAccountRefused("account_info() returned None -- cannot prove the account is demo")
    if info.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
        raise LiveAccountRefused(
            f"REFUSING TO RUN: account {getattr(info, 'login', '?')} trade_mode="
            f"{info.trade_mode} is not ACCOUNT_TRADE_MODE_DEMO "
            f"({mt5.ACCOUNT_TRADE_MODE_DEMO}).  This study trades demo accounts only."
        )
    return info


MAX_POSITIONS_PER_SYMBOL = live_guard.MAX_POSITIONS_PER_SYMBOL   # stacking audit: enforced in send_market (entries) and send_limit via live_guard.position_slot_free
RECONCILE_WINDOW_S = 30.0   # Bug #28: how long to look for a late fill after a non-DONE result before declaring anything


def _order_send(mt5, request: dict):
    """The ONLY place an order leaves this program.  Re-asserts demo mode first."""
    assert_demo_account(mt5)
    return mt5.order_send(request)


# ===========================================================================
# Pure helpers (no MT5, unit-tested)
# ===========================================================================

def slippage(side: int, fill_price: float, ref_price: float) -> float:
    """Signed execution cost in price units.  POSITIVE = worse for us.

    side = +1 for a buy, -1 for a sell.  A buy filled above the reference, or a
    sell filled below it, is a cost.  With ref = decision mid, a market buy at
    the ask has slippage = +half spread.
    """
    return side * (fill_price - ref_price)


def to_pips(price_diff: float, pip_size: float) -> float:
    return price_diff / pip_size


def pip_size_for(avg_close: float) -> float:
    """Same convention as every other study in the repo (price > 10 => 0.01)."""
    return _pip_size(avg_close)


def commission_money_to_pips(comm_money: float, volume: float, tick_value: float,
                             tick_size: float, pip_size: float) -> float:
    """Convert a commission charge (positive = cost, account currency) to pips.

    money per 1.0 price unit per lot = tick_value / tick_size.
    EURUSD: $0.05 on 0.01 lot, tick_value 1.0, tick_size 1e-5 -> 0.5 pip.
    """
    per_price_unit = volume * tick_value / tick_size
    if per_price_unit <= 0:
        return float("nan")
    return (comm_money / per_price_unit) / pip_size


def group_deals_by_position(deals) -> dict:
    """{position_id: [deal, ...]} for BUY/SELL deals only (type 0/1).

    Bug #23: commission must be summed over EVERY leg of the position.  Filtering
    on commission != 0 would silently drop the zero-commission exit leg and make
    a per-round-trip charge indistinguishable from a per-side one.
    """
    out: dict = {}
    for d in (deals or []):
        if getattr(d, "type", None) in (0, 1) and getattr(d, "volume", 0) > 0:
            out.setdefault(d.position_id, []).append(d)
    return out


def round_trip_commission_cost(position_deals) -> float:
    """Commission cost of one position, summed over all its deals.  Positive = charged."""
    return -float(sum(d.commission for d in position_deals))


def target_from_proba(p_up: float) -> int:
    """+1 / -1 / 0.  Identical to execution_study._proba_to_sigs for min_hold <= 1."""
    if p_up > LONG_THR:
        return 1
    if p_up < 1.0 - SHORT_THR:
        return -1
    return 0


def next_arm(n_prior_entry_signals: int) -> str:
    """Alternate by entry signal per instrument: M, L, M, L, ..."""
    return ARMS[n_prior_entry_signals % 2]


def limit_price_for(side: int, bid: float, ask: float, tick_size: float,
                    mode: str = LIMIT_PRICE_MODE) -> float:
    """Passive limit price, rounded so the order never crosses the spread.

    mode 'mid': the quote mid, rounded DOWN to the tick for a buy and UP for a
    sell (toward the passive side).  mode 'passive': bid for a buy, ask for a sell.
    """
    if mode == "passive":
        return bid if side > 0 else ask
    mid = (bid + ask) / 2.0
    ticks = mid / tick_size
    eps = 1e-9
    n = np.floor(ticks + eps) if side > 0 else np.ceil(ticks - eps)
    px = float(n * tick_size)
    # never cross: buy <= ask - 0, sell >= bid
    return min(px, ask) if side > 0 else max(px, bid)


def classify_transition(target: int, prev_target: int) -> tuple[bool, bool]:
    """(is_transition, is_entry_signal).  An entry signal = transition to non-zero."""
    is_tr = target != prev_target
    return is_tr, bool(is_tr and target != 0)


def spread_pips_from(bid: float, ask: float, pip_size: float) -> float:
    return (ask - bid) / pip_size


def broker_to_utc(pseudo_epoch_s: float, offset_hours: int) -> datetime:
    """Broker timestamps encode server-local time as a pseudo-UTC epoch (Bug #4)."""
    return datetime.fromtimestamp(pseudo_epoch_s - offset_hours * 3600, tz=timezone.utc)


def expected_closed_bar_server_time(now_utc: datetime, offset_hours: int) -> datetime:
    """Open time (server pseudo-UTC, naive) of the H1 bar that closed most recently."""
    srv = (now_utc + timedelta(hours=offset_hours)).replace(tzinfo=None)
    return srv.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)


def check_bar_freshness(last_bar_server: pd.Timestamp, expected: datetime,
                        last_processed: pd.Timestamp | None) -> str:
    """'OK', 'STALE_BAR' (already processed), 'BAR_LATE' (feed behind) or 'BAR_MISMATCH'."""
    lb = pd.Timestamp(last_bar_server)
    if last_processed is not None and lb <= pd.Timestamp(last_processed):
        return "STALE_BAR"
    exp = pd.Timestamp(expected)
    if lb == exp:
        return "OK"
    if lb < exp:
        return "BAR_LATE"
    return "BAR_MISMATCH"


# ---------------------------------------------------------------------------
# Gate evaluation (pure; used by the report and by tests)
# ---------------------------------------------------------------------------

def compare_cost_to_breakeven(cost: float, be: dict | None) -> str:
    """'PASS' / 'FAIL' / 'INDETERMINATE' / 'NOT EVALUABLE' for cost < break-even.

    be is an Exp 2b crossing dict {'status','value','lo','hi'}; None => no reference.
      interp     : decided by value
      above_grid : break-even >= lo.  cost < lo => PASS; else INDETERMINATE
      below_grid : break-even <  hi.  cost >= hi => FAIL; else INDETERMINATE
    """
    if be is None or not np.isfinite(cost):
        return "NOT EVALUABLE"
    st = be.get("status")
    if st == "interp":
        return "PASS" if cost < be["value"] else "FAIL"
    if st == "above_grid":
        return "PASS" if cost < be["lo"] else "INDETERMINATE"
    if st == "below_grid":
        return "FAIL" if cost >= be["hi"] else "INDETERMINATE"
    return "NOT EVALUABLE"


def evaluate_g1(all_in_pips, be: dict | None, min_rt: int = MIN_ROUND_TRIPS) -> dict:
    """G1 for one (instrument, arm).  Below min_rt: INSUFFICIENT SAMPLE, never pass/fail."""
    x = np.asarray([v for v in all_in_pips if np.isfinite(v)], float)
    n = len(x)
    out = {"gate": "G1", "n": n, "verdict": INSUFFICIENT_SAMPLE, "median": None,
           "p90": None, "be": be, "annotation": ""}
    if n:
        out["median"] = float(np.median(x))
        out["p90"] = float(np.percentile(x, G1_P90))
    if n < min_rt:
        return out
    v_med = compare_cost_to_breakeven(out["median"], be)
    v_p90 = compare_cost_to_breakeven(out["p90"], be)
    out["verdict_median"], out["verdict_p90"] = v_med, v_p90
    if "NOT EVALUABLE" in (v_med, v_p90):
        out["verdict"] = "NOT EVALUABLE (no Exp 2b break-even for this instrument)"
    elif "FAIL" in (v_med, v_p90):
        out["verdict"] = "FAIL"
    elif "INDETERMINATE" in (v_med, v_p90):
        out["verdict"] = "INDETERMINATE (break-even is only a grid bound)"
    else:
        out["verdict"] = "PASS"
    if be and be.get("status") == "interp":
        # symmetric marginal annotation on the binding statistic (the larger cost)
        out["annotation"] = _marginal_str(be["value"], max(out["median"], out["p90"]))
    return out


def evaluate_g2(n_l_filled: int, n_l_rt: int, n_l_signals: int, edge_filled, edge_phantom,
                slip_entry_m, slip_entry_l, n_m_rt: int,
                min_rt: int = MIN_ROUND_TRIPS) -> dict:
    """G2 (Arm L).  See the gate comment block for definitions.

    n_l_signals counts EVERY Arm L entry signal (filled, unfilled, rejected); the fill
    rate is n_l_filled / n_l_signals with n_l_filled = filled ORDERS (a filled position
    that has not closed yet is still a fill).  The minimum-sample rule counts COMPLETED
    round trips (n_l_rt, n_m_rt).  edge_phantom = gross edge of resolved unfilled signals.
    """
    ef = np.asarray([v for v in edge_filled if np.isfinite(v)], float)
    ep = np.asarray([v for v in edge_phantom if np.isfinite(v)], float)
    sm = np.asarray([v for v in slip_entry_m if np.isfinite(v)], float)
    sl = np.asarray([v for v in slip_entry_l if np.isfinite(v)], float)
    fill_rate = (n_l_filled / n_l_signals) if n_l_signals else float("nan")
    out = {"gate": "G2", "n_l_filled": n_l_filled, "n_l_rt": n_l_rt, "n_l_signals": n_l_signals,
           "n_m_rt": n_m_rt, "n_phantoms_resolved": len(ep), "fill_rate": fill_rate,
           "verdict": INSUFFICIENT_SAMPLE, "e_filled": None, "e_all": None,
           "saved": None, "adverse_cost": None, "g2a": None, "g2b": None, "annotation": ""}
    if len(ef):
        out["e_filled"] = float(ef.mean())
    if len(ef) or len(ep):
        out["e_all"] = float(np.concatenate([ef, ep]).mean())
    if len(sm) and len(sl):
        out["saved"] = float(sm.mean() - sl.mean())
    if out["e_all"] is not None and out["e_filled"] is not None:
        out["adverse_cost"] = out["e_all"] - out["e_filled"]
    if n_l_rt < min_rt or n_m_rt < min_rt:
        return out
    g2a = bool(fill_rate >= GATE_G2_MIN_FILL_RATE)
    if out["adverse_cost"] is None or out["saved"] is None:
        out["verdict"] = "NOT EVALUABLE (missing edge or slippage data)"
        out["g2a"] = g2a
        return out
    g2b = bool(out["adverse_cost"] <= out["saved"] + GATE_G2_ADVERSE_SELECTION_TOL)
    out["g2a"], out["g2b"] = g2a, g2b
    out["verdict"] = "PASS" if (g2a and g2b) else "FAIL"
    out["annotation"] = (_marginal_str(fill_rate, GATE_G2_MIN_FILL_RATE)
                         + _marginal_str(out["saved"], out["adverse_cost"]))
    return out


# ---------------------------------------------------------------------------
# Feature reconciliation (reuses reconcile_features.py)
# ---------------------------------------------------------------------------

def align_super_to_bars(bars: pd.DataFrame, super_df: pd.DataFrame,
                        max_shift_h: int = 4) -> tuple[int | None, float]:
    """Find the hour shift s such that super_df.index == bars.index + s on matching Close.

    Returns (shift_hours, close_match_fraction).  This is how the training
    dataset's timezone convention (server pseudo-UTC vs true UTC; Bug #4) is
    established from the data rather than assumed.  None if nothing matches.
    """
    best, best_frac = None, 0.0
    for s in range(-max_shift_h, max_shift_h + 1):
        shifted = bars["Close"].copy()
        shifted.index = bars.index + pd.Timedelta(hours=s)
        common = shifted.index.intersection(super_df.index)[-3000:]
        if len(common) < RECONCILE_MIN_ROWS:
            continue
        a = shifted.loc[common].values.astype(float)
        b = super_df.loc[common, "Close"].values.astype(float)
        frac = float(np.mean(np.abs(a - b) <= 1e-9 * np.maximum(np.abs(b), 1e-12)))
        if frac > best_frac:
            best, best_frac = s, frac
    if best is None or best_frac < RECONCILE_MIN_CLOSE_MATCH:
        return None, best_frac
    return best, best_frac


def reconcile_live_features(bars: pd.DataFrame, super_df: pd.DataFrame,
                            tol: float = RECONCILE_TOL, n_rows: int = RECONCILE_N_ROWS) -> dict:
    """Live feature code vs the training dataset, on overlapping bars.

    bars: raw MT5 OHLCV (index = broker pseudo-UTC, naive).  super_df: SUPER csv
    (naive index).  Features are computed with the live path
    (live_audusd_xgb.compute_features) on `bars` re-indexed into the dataset's
    time convention, then diffed with reconcile_features._diff_entry (relative
    tolerance `tol`; absolute floor for ~0 reference values).  Also diffs against
    reconcile_features._recompute (the independent offline reimplementation).
    """
    res = {"ok": False, "reason": "", "shift_hours": None, "n_compared": 0,
           "max_rel": float("nan"), "worst": None, "close_match": 0.0, "n_mismatch": 0}
    shift, frac = align_super_to_bars(bars, super_df)
    res["close_match"] = frac
    if shift is None:
        res["reason"] = (f"cannot align timestamps: best Close match {frac:.3f} < "
                         f"{RECONCILE_MIN_CLOSE_MATCH}")
        return res
    res["shift_hours"] = shift
    b = bars.copy()
    b.index = b.index + pd.Timedelta(hours=shift)
    live = compute_features(b)
    offline = rf._recompute(b)
    common = live.index.intersection(super_df.index)
    common = common[RECONCILE_WARMUP:] if len(common) > RECONCILE_WARMUP + RECONCILE_MIN_ROWS else common
    common = common[-n_rows:]
    common = [t for t in common if live.loc[t, FEATURE_COLS].notna().all()]
    if len(common) < RECONCILE_MIN_ROWS:
        res["reason"] = f"only {len(common)} comparable rows (< {RECONCILE_MIN_ROWS})"
        return res
    max_rel, worst, n_bad = 0.0, None, 0
    for t in common:
        for c in FEATURE_COLS:
            for ref in (float(super_df.loc[t, c]), float(offline.loc[t, c])):
                e = rf._diff_entry(float(live.loc[t, c]), ref, tol)
                if e["rel_diff"] > max_rel:
                    max_rel, worst = e["rel_diff"], c
                n_bad += int(e["mismatch"])
    res.update(n_compared=len(common), max_rel=max_rel, worst=worst, n_mismatch=n_bad,
               ok=(n_bad == 0))
    if n_bad:
        res["reason"] = f"{n_bad} feature value(s) differ by > {tol:g} (worst: {worst}, rel {max_rel:.3g})"
    return res


# ---------------------------------------------------------------------------
# Training (same recipe as execution_study._collect_oos / _fit_window_seeds)
# ---------------------------------------------------------------------------

def build_training_frame(feat_df: pd.DataFrame, instrument: str) -> pd.DataFrame:
    """Rows eligible for training at 'now' = the last row of feat_df.

    Mirrors _collect_oos: forward-return label over FORWARD_BARS, dropna, gap mask
    (instrument threshold), then the trailing TRAIN_HOURS rows ending PURGE_BARS
    before now (the walk-forward purge between train end and first test bar).
    """
    df = feat_df.copy()
    df["_fwd_ret"] = df["Close"].pct_change(FORWARD_BARS).shift(-FORWARD_BARS)
    df = df.dropna(subset=FEATURE_COLS + ["_fwd_ret", "Close"]).copy()
    df["_label"] = (df["_fwd_ret"] > 0).astype(int)
    max_lb = _max_feature_lookback(FEATURE_COLS)
    df, _n_removed, _n_gaps = _mask_gap_bars(df, GAP_THRESH.get(instrument, GAP_MASK_MIN_H),
                                             max_lb, instrument)
    purge_cut = feat_df.index[-PURGE_BARS]
    df = df[df.index < purge_cut]
    return df.iloc[-TRAIN_HOURS:]


class EnsembleModel:
    """N_LIVE_SEEDS XGBClassifiers; predict_proba returns the MEDIAN P(up) across seeds.

    The backtest's signal is the per-seed probability, summarised by the median across
    seeds; here the median probability is thresholded directly so live and backtest use
    the same 30 fitted models per window (same hyper-parameters, same seeds 0..29).
    """

    def __init__(self, models: list):
        self.models = models

    def predict_proba(self, X) -> np.ndarray:
        p = np.median(np.column_stack([m.predict_proba(X)[:, 1].astype(np.float64) for m in self.models]), axis=1)
        return np.column_stack([1.0 - p, p])


def train_live_model(train_df: pd.DataFrame) -> EnsembleModel:
    """30 XGBClassifiers identical to execution_study._fit_window_seeds (seeds 0..29)."""
    from xgboost import XGBClassifier
    X = train_df[FEATURE_COLS].values
    y = train_df["_label"].values
    if len(np.unique(y)) < 2:
        raise RuntimeError("training labels are single-class")
    models = []
    for seed in range(N_LIVE_SEEDS):
        clf = XGBClassifier(
            n_estimators=N_ESTIMATORS, max_depth=4, learning_rate=0.05,
            subsample=0.8, colsample_bytree=0.8, eval_metric="logloss", verbosity=0,
            n_jobs=1, random_state=seed,
        )
        clf.fit(X, y)
        models.append(clf)
    return EnsembleModel(models)


# ---------------------------------------------------------------------------
# CSV append-only store
# ---------------------------------------------------------------------------

class Store:
    """Append-only CSV tables under out_dir.  Every write is flushed + fsynced."""

    FILES = {"signals": ("signals.csv", SIGNAL_FIELDS),
             "intents": ("intents.csv", INTENT_FIELDS),
             "orders": ("orders.csv", ORDER_FIELDS),
             "roundtrips": ("roundtrips.csv", RT_FIELDS),
             "phantoms": ("phantoms.csv", PHANTOM_FIELDS)}

    def __init__(self, out_dir: str):
        self.dir = out_dir
        os.makedirs(out_dir, exist_ok=True)
        for name, (fn, fields) in self.FILES.items():
            p = os.path.join(out_dir, fn)
            if not os.path.exists(p):
                with open(p, "w", newline="", encoding="utf-8") as f:
                    csv.DictWriter(f, fieldnames=fields).writeheader()

    def path(self, name: str) -> str:
        return os.path.join(self.dir, self.FILES[name][0])

    def append(self, name: str, row: dict) -> None:
        fields = self.FILES[name][1]
        with open(self.path(name), "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writerow({k: row.get(k, "") for k in fields})
            f.flush()
            os.fsync(f.fileno())

    def read(self, name: str) -> pd.DataFrame:
        try:
            return pd.read_csv(self.path(name))
        except (FileNotFoundError, pd.errors.EmptyDataError):
            return pd.DataFrame(columns=self.FILES[name][1])


def _iso(dt: datetime | None) -> str:
    return "" if dt is None else dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ===========================================================================
# MT5 layer
# ===========================================================================

def _mt5_import():
    import MetaTrader5 as mt5
    return mt5


@dataclass
class InstState:
    symbol: str
    pip_size: float = 0.0
    model: object = None
    model_cutoff: pd.Timestamp | None = None
    feature_shift_h: int = 0
    prev_target: int = 0
    last_processed_bar: pd.Timestamp | None = None
    last_decision_bar: pd.Timestamp | None = None     # contiguity check for no-chase
    n_entry_signals: int = 0
    bars_since_train: int = 0
    open_pos: dict | None = None        # {position_id, side, volume, entry_uid, arm, entry_mid, entry_decision, ...}
    open_phantom: dict | None = None    # {phantom_uid, order_uid, side, mid, utc}
    pending: dict | None = None         # live Arm L order being serviced
    unknown_order: bool = False         # Bug #28: an order of ours may have filled late; no new entries until restart/resync


@dataclass
class Ctx:
    mt5: object
    store: Store
    offset_hours: int
    states: dict = field(default_factory=dict)
    dry_run: bool = False


def _filling_for(mt5, symbol: str, pending: bool) -> int:
    info = mt5.symbol_info(symbol)
    mask = info.filling_mode if info is not None else 0
    if pending:
        return mt5.ORDER_FILLING_RETURN
    if mask & 1:
        return mt5.ORDER_FILLING_FOK
    if mask & 2:
        return mt5.ORDER_FILLING_IOC
    return mt5.ORDER_FILLING_RETURN


def snapshot_quote(ctx: Ctx, st: InstState) -> dict | None:
    """Fresh bid/ask at the decision moment, or None if the tick is stale/absent."""
    mt5 = ctx.mt5
    tick = mt5.symbol_info_tick(st.symbol)
    if tick is None or tick.bid <= 0 or tick.ask <= 0:
        return None
    now = _now()
    tick_time = broker_to_utc(getattr(tick, "time_msc", tick.time * 1000) / 1000.0, ctx.offset_hours)
    age = (now - tick_time).total_seconds()
    si = mt5.symbol_info(st.symbol)
    return {"bid": float(tick.bid), "ask": float(tick.ask),
            "mid": (float(tick.bid) + float(tick.ask)) / 2.0, "time": now,
            "tick_time": tick_time, "tick_age_s": age,
            "tick_value": float(si.trade_tick_value), "tick_size": float(si.trade_tick_size),
            "point": float(si.point)}


def _fetch_deals_for_position(mt5, position_id: int):
    """Position-keyed query (no datetime bounds => no Bug #22 exposure)."""
    deals = mt5.history_deals_get(position=position_id)
    return list(deals) if deals else []


def _wait_for_deal(mt5, position_id: int, want_entry: str, tries: int = 10, pause: float = 0.2):
    """Poll until the entry/exit deal of a position shows in history."""
    for _ in range(tries):
        deals = _fetch_deals_for_position(mt5, position_id)
        want = mt5.DEAL_ENTRY_IN if want_entry == "in" else mt5.DEAL_ENTRY_OUT
        legs = [d for d in deals if d.entry == want]
        if legs:
            return legs[-1], deals
        time.sleep(pause)
    return None, []


def _record_order(ctx: Ctx, rec: dict) -> None:
    ctx.store.append("orders", rec)


def _make_intent(ctx: Ctx, st: InstState, uid: str, arm: str, role: str, side: int,
                 volume: float, order_type: str, sig: dict, q: dict,
                 limit_price: float | None, deviation: int) -> dict:
    spread_pips = spread_pips_from(q["bid"], q["ask"], st.pip_size)
    rec = {"order_uid": uid, "created_utc": _iso(_now()), "instrument": st.symbol,
           "arm": arm, "role": role, "side": side, "volume": volume,
           "order_type": order_type, "signal_bar_time_utc": _iso(sig["bar_utc"]),
           "signal_bar_close": sig["bar_close"], "decision_time_utc": _iso(q["time"]),
           "bid": q["bid"], "ask": q["ask"], "decision_mid": q["mid"],
           "spread_pips": round(spread_pips, 4),
           "limit_price": "" if limit_price is None else limit_price,
           "timeout_s": LIMIT_TIMEOUT_S if order_type == "limit" else "",
           "deviation_points": deviation}
    ctx.store.append("intents", rec)      # BEFORE sending: a crash after this is recoverable
    return rec


def _order_row(intent: dict, st: InstState, q: dict, **kw) -> dict:
    row = {k: intent.get(k, "") for k in ORDER_FIELDS}
    row.update({"pip_size": st.pip_size, "tick_value": q["tick_value"],
                "tick_size": q["tick_size"], "recovered": 0})
    row.update(kw)
    return row


def _finish_fill(ctx: Ctx, st: InstState, intent: dict, q: dict, side: int,
                 deal, send_time: datetime, result_time: datetime,
                 order_ticket: int, retcode, retcode_comment: str, status: str = "FILLED") -> dict:
    fill_price = float(deal.price)
    fill_time = broker_to_utc(getattr(deal, "time_msc", deal.time * 1000) / 1000.0,
                              ctx.offset_hours)
    quote_ref = q["ask"] if side > 0 else q["bid"]
    slip_mid = slippage(side, fill_price, q["mid"])
    slip_quote = slippage(side, fill_price, quote_ref)
    row = _order_row(
        intent, st, q, status=status, send_time_utc=_iso(send_time),
        result_time_utc=_iso(result_time), retcode=retcode,
        retcode_comment=retcode_comment, order_ticket=order_ticket,
        deal_ticket=deal.ticket, position_id=deal.position_id,
        fill_time_utc=_iso(fill_time), fill_price=fill_price,
        filled_volume=float(deal.volume),
        latency_send_to_fill_s=round((fill_time - send_time).total_seconds(), 3),
        slip_vs_mid_price=slip_mid, slip_vs_mid_pips=round(to_pips(slip_mid, st.pip_size), 4),
        slip_vs_quote_pips=round(to_pips(slip_quote, st.pip_size), 4),
        deal_commission_money=-float(deal.commission))
    _record_order(ctx, row)
    return row


def send_market(ctx: Ctx, st: InstState, uid: str, arm: str, role: str, side: int,
                volume: float, sig: dict, q: dict, position_ticket: int | None = None) -> dict:
    """Market order (Arm M entry, and every exit).  Returns the orders.csv row."""
    mt5 = ctx.mt5
    spread_pts = (q["ask"] - q["bid"]) / q["point"]
    dev = int(max(MIN_DEVIATION_POINTS, DEVIATION_SPREAD_MULT * spread_pts))
    intent = _make_intent(ctx, st, uid, arm, role, side, volume, "market", sig, q, None, dev)
    req = {"action": mt5.TRADE_ACTION_DEAL, "symbol": st.symbol, "volume": volume,
           "type": mt5.ORDER_TYPE_BUY if side > 0 else mt5.ORDER_TYPE_SELL,
           "price": q["ask"] if side > 0 else q["bid"], "deviation": dev,
           "magic": MAGIC, "comment": uid, "type_time": mt5.ORDER_TIME_GTC,
           "type_filling": _filling_for(mt5, st.symbol, False)}
    if position_ticket is not None:
        req["position"] = position_ticket
    if position_ticket is None and not live_guard.position_slot_free(mt5, st.symbol, MAGIC, MAX_POSITIONS_PER_SYMBOL):
        row = _order_row(intent, st, q, status="BLOCKED_POSITION_LIMIT", send_time_utc=_iso(_now()), result_time_utc=_iso(_now()),
                         retcode="", retcode_comment=f"{st.symbol} already holds {MAX_POSITIONS_PER_SYMBOL} position(s)/order(s) of this script")
        _record_order(ctx, row)
        print(f"[{st.symbol}] entry REFUSED: MAX_POSITIONS_PER_SYMBOL={MAX_POSITIONS_PER_SYMBOL} already reached")
        return row
    known = {p.ticket for p in (mt5.positions_get(symbol=st.symbol) or []) if p.magic == MAGIC}
    send_time = _now()
    res = _order_send(mt5, req)
    result_time = _now()
    if res is None or res.retcode not in (mt5.TRADE_RETCODE_DONE, order_state.RETCODE_PARTIAL):
        # Bug #28: a non-DONE result (above all a 10012 timeout) does not mean the order failed.  Look for the fill first.
        # A definite refusal (10004/10006/10013-10016/10019) executed nothing: no waiting.  Ambiguous outcomes are looked up.
        window = RECONCILE_WINDOW_S if order_state.is_ambiguous(res) else 0.0
        if window == 0.0:
            rec, late_pos = {"state": "rejected", "tickets": []}, None
        elif position_ticket is None:
            rec = order_state.reconcile_order(mt5, st.symbol, MAGIC, known, window_s=window)
            late_pos = rec["tickets"][0] if rec["state"] == "filled" else None
        else:
            rec = order_state.reconcile_close(mt5, st.symbol, position_ticket, window_s=window)
            late_pos = position_ticket if rec["state"] == "closed" else None
        if late_pos is not None:
            deal, _ = _wait_for_deal(mt5, late_pos, "out" if role == "exit" else "in")
            if deal is not None:
                return _finish_fill(ctx, st, intent, q, side, deal, send_time, result_time, late_pos,
                                    "" if res is None else res.retcode, "late fill found after a non-DONE result (Bug #28)")
        unknown = order_state.is_ambiguous(res) or late_pos is not None
        if unknown:
            st.unknown_order = True
            print(f"[{st.symbol}] ORDER STATE UNKNOWN (possibly filled): no new entries until restart/resync; check the account")
        row = _order_row(intent, st, q, status="UNKNOWN_POSSIBLY_FILLED" if unknown else ("REJECTED" if res is not None else "SEND_FAILED"),
                         send_time_utc=_iso(send_time), result_time_utc=_iso(result_time),
                         retcode="" if res is None else res.retcode,
                         retcode_comment="" if res is None else res.comment)
        _record_order(ctx, row)
        return row
    if order_state.is_partial(res):
        return _finish_partial(ctx, st, intent, q, side, role, volume, res, None, send_time, result_time)
    deal = None
    if getattr(res, "deal", 0):
        dl = mt5.history_deals_get(ticket=res.deal)
        deal = dl[0] if dl else None
    if deal is None:   # fall back to position-keyed lookup
        pos_id = position_ticket if position_ticket is not None else getattr(res, "order", 0)
        deal, _ = _wait_for_deal(mt5, pos_id, "out" if role == "exit" else "in")
    if deal is None:
        row = _order_row(intent, st, q, status="SEND_FAILED", send_time_utc=_iso(send_time),
                         result_time_utc=_iso(result_time), retcode=res.retcode,
                         retcode_comment="DONE but deal not found in history", order_ticket=res.order)
        _record_order(ctx, row)
        return row
    return _finish_fill(ctx, st, intent, q, side, deal, send_time, result_time,
                        res.order, res.retcode, res.comment)


def _finish_partial(ctx, st, intent, q, side, role, requested, res, deal, send_time, result_time) -> dict:
    """10010: the filled part is real.  Volume, price and commission come from deal history (summed over the position's deals of this
    leg); the shortfall is logged and the remainder is NOT resubmitted."""
    mt5 = ctx.mt5
    entry = mt5.DEAL_ENTRY_OUT if role == "exit" else mt5.DEAL_ENTRY_IN
    fill = order_state.fill_from_deals(mt5, res, entry)
    if fill is None:                                   # filled part cannot be read: unknown state, block entries, do not guess a volume
        st.unknown_order = True
        row = _order_row(intent, st, q, status="UNKNOWN_POSSIBLY_FILLED", send_time_utc=_iso(send_time), result_time_utc=_iso(result_time),
                         retcode=res.retcode, retcode_comment="PARTIAL but deals not found in history")
        _record_order(ctx, row)
        return row
    agg = SimpleNamespace(price=fill["price"], volume=fill["volume"], commission=fill["commission"], ticket=fill["deals"][-1].ticket,
                          position_id=fill["position_id"], time=fill["deals"][-1].time,
                          time_msc=getattr(fill["deals"][-1], "time_msc", fill["deals"][-1].time * 1000))
    print(order_state.shortfall_message(st.symbol, requested, fill["volume"]))
    note = f"PARTIAL: requested {requested}, filled {fill['volume']}, shortfall {round(requested - fill['volume'], 8)}; remainder not resubmitted"
    if role == "exit":     # only part of the position closed: it stays open; `volume` (the entered size) is kept for the round-trip maths
        left = round((st.open_pos.get("remaining_volume", st.open_pos["volume"]) if st.open_pos else 0.0) - fill["volume"], 8)
        if st.open_pos is not None:
            st.open_pos["remaining_volume"] = left
        return _finish_fill(ctx, st, intent, q, side, agg, send_time, result_time, res.order, res.retcode, note + f"; {left} still open",
                            status="PARTIAL_EXIT")
    return _finish_fill(ctx, st, intent, q, side, agg, send_time, result_time, res.order, res.retcode, note)


def send_limit(ctx: Ctx, st: InstState, uid: str, side: int, volume: float,
               sig: dict, q: dict) -> dict | None:
    """Place the Arm L entry.  Non-blocking: returns a pending-order dict to service,
    or None if placement failed (the failure row is already written)."""
    mt5 = ctx.mt5
    price = limit_price_for(side, q["bid"], q["ask"], q["tick_size"])
    spread_pts = (q["ask"] - q["bid"]) / q["point"]
    dev = int(max(MIN_DEVIATION_POINTS, DEVIATION_SPREAD_MULT * spread_pts))
    intent = _make_intent(ctx, st, uid, "L", "entry", side, volume, "limit", sig, q, price, dev)
    req = {"action": mt5.TRADE_ACTION_PENDING, "symbol": st.symbol, "volume": volume,
           "type": mt5.ORDER_TYPE_BUY_LIMIT if side > 0 else mt5.ORDER_TYPE_SELL_LIMIT,
           "price": price, "deviation": dev, "magic": MAGIC, "comment": uid,
           "type_time": mt5.ORDER_TIME_GTC,
           "type_filling": _filling_for(mt5, st.symbol, True)}
    if not live_guard.position_slot_free(mt5, st.symbol, MAGIC, MAX_POSITIONS_PER_SYMBOL):
        _record_order(ctx, _order_row(intent, st, q, status="BLOCKED_POSITION_LIMIT", send_time_utc=_iso(_now()), result_time_utc=_iso(_now()),
                                      retcode="", retcode_comment=f"{st.symbol} already holds {MAX_POSITIONS_PER_SYMBOL} position(s)/order(s) of this script"))
        print(f"[{st.symbol}] limit entry REFUSED: MAX_POSITIONS_PER_SYMBOL={MAX_POSITIONS_PER_SYMBOL} already reached")
        return None
    known_pos = {p.ticket for p in (mt5.positions_get(symbol=st.symbol) or []) if p.magic == MAGIC}
    known_ord = {o.ticket for o in (mt5.orders_get(symbol=st.symbol) or []) if o.magic == MAGIC}
    send_time = _now()
    res = _order_send(mt5, req)
    result_time = _now()
    if res is None or res.retcode not in (mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_PLACED):
        # Bug #28: the pending order (or even a fill) may exist although the call did not return PLACED.
        if order_state.is_ambiguous(res):
            rec = order_state.reconcile_order(mt5, st.symbol, MAGIC, known_pos, window_s=RECONCILE_WINDOW_S, known_orders=known_ord)
        else:
            rec = {"state": "rejected", "tickets": []}                  # definite refusal: nothing to wait for
        if rec["state"] == "pending":
            res = SimpleNamespace(retcode=mt5.TRADE_RETCODE_PLACED, order=rec["tickets"][0],
                                  comment="pending order found after a non-PLACED result (Bug #28)")
        else:
            unknown = order_state.is_ambiguous(res) or rec["state"] == "filled"
            if unknown:
                st.unknown_order = True
                print(f"[{st.symbol}] ORDER STATE UNKNOWN (possibly filled): no new entries until restart/resync; check the account")
            _record_order(ctx, _order_row(
                intent, st, q, status="UNKNOWN_POSSIBLY_FILLED" if unknown else ("REJECTED" if res is not None else "SEND_FAILED"),
                send_time_utc=_iso(send_time), result_time_utc=_iso(result_time),
                retcode="" if res is None else res.retcode,
                retcode_comment="" if res is None else res.comment))
            return None
    return {"uid": uid, "intent": intent, "side": side, "volume": volume, "sig": sig, "q": q,
            "ticket": res.order, "send_time": send_time, "result_time": result_time,
            "deadline": time.monotonic() + LIMIT_TIMEOUT_S, "retcode": res.retcode,
            "retcode_comment": res.comment, "cancel_sent": False}


def _history_order_filled(mt5, ticket: int):
    """(state, deal) for a pending order that is no longer in orders_get()."""
    ho = None
    for _ in range(5):                       # history can lag the order removal by a moment
        ho = mt5.history_orders_get(ticket=ticket)
        if ho:
            break
        time.sleep(0.2)
    if not ho:
        return None, None
    o = ho[0]
    if o.state in (mt5.ORDER_STATE_FILLED, mt5.ORDER_STATE_PARTIAL):
        deal, _ = _wait_for_deal(mt5, o.position_id, "in")
        return o.state, deal
    return o.state, None


def service_pending(ctx: Ctx, st: InstState) -> str:
    """Advance one pending Arm L order.  Returns 'filled' | 'cancelled' | 'waiting' | 'lost'.

    Writes the final orders.csv row.  On cancel (unfilled), a phantom trade is opened
    so the missed trade's gross edge is measured (adverse-selection accounting).
    """
    mt5 = ctx.mt5
    p = st.pending
    live = mt5.orders_get(ticket=p["ticket"])
    still_open = bool(live)
    if still_open and time.monotonic() < p["deadline"]:
        return "waiting"
    if still_open:                                   # timeout: cancel it
        if not p["cancel_sent"]:
            _order_send(mt5, {"action": mt5.TRADE_ACTION_REMOVE, "order": p["ticket"],
                              "magic": MAGIC})
            p["cancel_sent"] = True
            time.sleep(0.3)
        live = mt5.orders_get(ticket=p["ticket"])
        if live:                                     # cancel not yet effective
            if time.monotonic() > p["deadline"] + 15:
                _record_order(ctx, _order_row(p["intent"], st, p["q"], status="NOT_FOUND_AFTER_RESTART",
                                              retcode_comment="cancel did not complete"))
                st.pending = None
                return "lost"
            return "waiting"
    # no longer pending: filled, or cancelled/expired/rejected.  Race-safe: ask history.
    state, deal = _history_order_filled(mt5, p["ticket"])
    if deal is not None:
        row = _finish_fill(ctx, st, p["intent"], p["q"], p["side"], deal, p["send_time"],
                           p["result_time"], p["ticket"], p["retcode"], p["retcode_comment"])
        st.pending = None
        _on_entry_filled(ctx, st, row, p["sig"], p["q"])
        return "filled"
    if state in (mt5.ORDER_STATE_FILLED, mt5.ORDER_STATE_PARTIAL):
        # filled but the deal is not visible yet: do NOT call it unfilled.  Resync adopts
        # the open position as an ORPHAN (excluded from gates).
        _record_order(ctx, _order_row(p["intent"], st, p["q"], status="FILLED_DEAL_MISSING",
                                      order_ticket=p["ticket"]))
        st.pending = None
        return "lost"
    row = _order_row(p["intent"], st, p["q"], status="UNFILLED_CANCELLED",
                     send_time_utc=_iso(p["send_time"]), result_time_utc=_iso(p["result_time"]),
                     retcode=p["retcode"], retcode_comment=p["retcode_comment"],
                     order_ticket=p["ticket"])
    _record_order(ctx, row)
    phantom = {"phantom_uid": uuid.uuid4().hex[:8], "order_uid": p["uid"], "side": p["side"],
               "mid": p["q"]["mid"], "utc": p["q"]["time"]}
    st.open_phantom = phantom
    ctx.store.append("phantoms", {"event": "OPEN", "phantom_uid": phantom["phantom_uid"],
                                  "order_uid": p["uid"], "instrument": st.symbol,
                                  "side": p["side"], "utc": _iso(phantom["utc"]),
                                  "mid": phantom["mid"], "pip_size": st.pip_size})
    st.pending = None
    return "cancelled"


def _on_entry_filled(ctx: Ctx, st: InstState, order_row: dict, sig: dict, q: dict) -> None:
    st.open_pos = {"position_id": int(order_row["position_id"]), "side": int(order_row["side"]),
                   "volume": float(order_row["filled_volume"]),
                   "entry_uid": order_row["order_uid"], "arm": order_row["arm"],
                   "entry_mid": float(order_row["decision_mid"]),
                   "entry_fill": float(order_row["fill_price"]),
                   "entry_decision": q["time"], "entry_fill_utc": order_row["fill_time_utc"],
                   "entry_spread_pips": float(order_row["spread_pips"]),
                   "entry_slip_mid_pips": float(order_row["slip_vs_mid_pips"])}


def close_phantom(ctx: Ctx, st: InstState, exit_mid: float, exit_time: datetime) -> None:
    ph = st.open_phantom
    if ph is None:
        return
    edge = ph["side"] * (exit_mid - ph["mid"]) / st.pip_size
    ctx.store.append("phantoms", {"event": "CLOSE", "phantom_uid": ph["phantom_uid"],
                                  "order_uid": ph["order_uid"], "instrument": st.symbol,
                                  "side": ph["side"], "utc": _iso(exit_time), "mid": exit_mid,
                                  "pip_size": st.pip_size, "gross_edge_pips": round(edge, 4)})
    st.open_phantom = None


def finalize_round_trip(ctx: Ctx, st: InstState, exit_row: dict, valid: bool = True,
                        note: str = "") -> dict:
    """Write the roundtrips.csv row.  Commission is summed over ALL deals of the
    position_id (Bug #23), never over a commission != 0 filter."""
    mt5 = ctx.mt5
    pos = st.open_pos
    deals = _fetch_deals_for_position(mt5, pos["position_id"])
    comm_money = round_trip_commission_cost(group_deals_by_position(deals).get(pos["position_id"], []))
    si = mt5.symbol_info(st.symbol)
    comm_pips = commission_money_to_pips(comm_money, pos["volume"], float(si.trade_tick_value),
                                         float(si.trade_tick_size), st.pip_size)
    side = pos["side"]
    exit_mid = float(exit_row["decision_mid"]) if exit_row.get("decision_mid", "") != "" else float("nan")
    exit_fill = float(exit_row["fill_price"]) if exit_row.get("fill_price", "") != "" else float("nan")
    exit_slip = float(exit_row["slip_vs_mid_pips"]) if exit_row.get("slip_vs_mid_pips", "") != "" else float("nan")
    exit_sp = float(exit_row["spread_pips"]) if exit_row.get("spread_pips", "") != "" else float("nan")
    all_in = pos["entry_slip_mid_pips"] + exit_slip + comm_pips
    row = {"rt_uid": uuid.uuid4().hex[:8], "instrument": st.symbol, "arm": pos["arm"],
           "entry_uid": pos["entry_uid"], "exit_uid": exit_row.get("order_uid", ""),
           "position_id": pos["position_id"], "side": side, "volume": pos["volume"],
           "entry_decision_utc": _iso(pos["entry_decision"]),
           "entry_fill_utc": pos["entry_fill_utc"],
           "exit_decision_utc": exit_row.get("decision_time_utc", ""),
           "exit_fill_utc": exit_row.get("fill_time_utc", ""),
           "entry_mid": pos["entry_mid"], "entry_fill": pos["entry_fill"],
           "exit_mid": exit_mid, "exit_fill": exit_fill,
           "entry_spread_pips": pos["entry_spread_pips"], "exit_spread_pips": exit_sp,
           "entry_slip_mid_pips": pos["entry_slip_mid_pips"], "exit_slip_mid_pips": exit_slip,
           "commission_money": round(comm_money, 6), "commission_pips": round(comm_pips, 4),
           "all_in_cost_pips": round(all_in, 4),
           "gross_edge_pips": round(side * (exit_mid - pos["entry_mid"]) / st.pip_size, 4),
           "net_pips_realised": round(side * (exit_fill - pos["entry_fill"]) / st.pip_size - comm_pips, 4),
           "pip_size": st.pip_size, "valid_for_gate": int(valid and pos["arm"] in ARMS), "note": note}
    ctx.store.append("roundtrips", row)
    st.open_pos = None
    return row


# ---------------------------------------------------------------------------
# One closed bar for one instrument
# ---------------------------------------------------------------------------

def process_bar(ctx: Ctx, st: InstState, bars: pd.DataFrame, model_cutoff_utc: str = "") -> dict:
    """Decision for the most recent closed bar of `st.symbol`.  Returns the signals row.

    bars: raw MT5 closed bars (index = broker pseudo-UTC, naive), newest last.
    """
    now = _now()
    expected = expected_closed_bar_server_time(now, ctx.offset_hours)
    last_bar = bars.index[-1]
    fresh = check_bar_freshness(last_bar, expected, st.last_processed_bar)
    base = {"bar_time_server": str(last_bar), "bar_time_utc": _iso(
                last_bar.to_pydatetime().replace(tzinfo=timezone.utc) - timedelta(hours=ctx.offset_hours)),
            "decision_time_utc": _iso(now), "instrument": st.symbol, "status": fresh,
            "offset_hours": ctx.offset_hours, "pip_size": st.pip_size,
            "model_cutoff_utc": model_cutoff_utc, "dry_run": int(ctx.dry_run),
            "prev_target": st.prev_target}
    if fresh != "OK":
        ctx.store.append("signals", base)
        return base

    feats = compute_features(bars.set_axis(bars.index + pd.Timedelta(hours=st.feature_shift_h)))
    row_f = feats.iloc[-1]
    if not np.all(np.isfinite(row_f[FEATURE_COLS].astype(float).values)):
        base["status"] = "FEATURE_NAN"
        ctx.store.append("signals", base)
        st.last_processed_bar = last_bar
        return base
    p_up = float(st.model.predict_proba(row_f[FEATURE_COLS].astype(float).values.reshape(1, -1))[0, 1])
    target = target_from_proba(p_up)

    q = snapshot_quote(ctx, st)
    if q is None or q["tick_age_s"] > MAX_TICK_AGE_S:
        base.update(status="NO_FRESH_TICK", p_up=p_up, target=target)
        ctx.store.append("signals", base)
        st.last_processed_bar = last_bar
        return base

    # no-chase / gap rule: if any bar between the last decision and this one was never
    # processed (downtime), prev_target may be stale -> trust the broker state instead.
    # Market closures (weekends) are NOT gaps: no bar exists in the feed for them.
    contiguous = (st.last_decision_bar is not None
                  and not ((bars.index > st.last_decision_bar) & (bars.index < last_bar)).any())
    # With no open position the logged prev_target is kept, so an unfilled signal that is
    # still on after a restart is NOT re-sent (no chase); with one, the broker side wins.
    if not contiguous and st.open_pos is not None:
        st.prev_target = st.open_pos["side"]
    is_tr, is_entry = classify_transition(target, st.prev_target)
    arm = next_arm(st.n_entry_signals) if is_entry else ""
    close_srv = pd.Timestamp(last_bar) + pd.Timedelta(hours=1)      # bar close, server time
    sess = bca._assign_session(close_srv.hour, close_srv.minute)
    sig_row = dict(base, status="OK", p_up=round(p_up, 6), target=target,
                   prev_target=st.prev_target, is_transition=int(is_tr),
                   is_entry_signal=int(is_entry), arm_assigned=arm,
                   bar_close=float(row_f["Close"]), bid=q["bid"], ask=q["ask"], mid=q["mid"],
                   spread_price=q["ask"] - q["bid"],
                   spread_pips=round(spread_pips_from(q["bid"], q["ask"], st.pip_size), 4),
                   point=q["point"], tick_value=q["tick_value"], tick_size=q["tick_size"],
                   tick_age_s=round(q["tick_age_s"], 3), session=sess,
                   latency_bar_close_to_decision_s=round(
                       (now - (last_bar.to_pydatetime().replace(tzinfo=timezone.utc)
                               - timedelta(hours=ctx.offset_hours) + timedelta(hours=1))).total_seconds(), 2))
    ctx.store.append("signals", sig_row)
    st.last_processed_bar = last_bar
    st.last_decision_bar = last_bar
    sig = {"bar_utc": datetime.fromisoformat(base["bar_time_utc"].replace("Z", "+00:00")),
           "bar_close": sig_row["bar_close"]}

    if is_tr:
        # 1) exits / phantom close happen on EVERY transition (target changed)
        if st.open_phantom is not None:
            close_phantom(ctx, st, q["mid"], q["time"])
        if st.open_pos is not None and not ctx.dry_run and st.open_pos["side"] != target:
            pos = st.open_pos
            exit_uid = uuid.uuid4().hex[:8]
            ex = send_market(ctx, st, exit_uid, pos["arm"], "exit", -pos["side"], pos.get("remaining_volume", pos["volume"]),
                             sig, q, position_ticket=pos["position_id"])
            if ex["status"] == "FILLED":
                finalize_round_trip(ctx, st, ex)
            else:
                print(f"[{st.symbol}] EXIT {ex['status']} retcode={ex.get('retcode')} -- position stays open")
        # 2) entry (fresh quote: time has passed if an exit was just sent)
        if is_entry:
            st.n_entry_signals += 1
            if not ctx.dry_run and st.open_pos is None and not st.unknown_order:
                si = ctx.mt5.symbol_info(st.symbol)
                vol = float(si.volume_min)
                uid = uuid.uuid4().hex[:8]
                qe = snapshot_quote(ctx, st) or q
                if arm == "M":
                    en = send_market(ctx, st, uid, "M", "entry", target, vol, sig, qe)
                    if en["status"] == "FILLED":
                        _on_entry_filled(ctx, st, en, sig, qe)
                else:
                    st.pending = send_limit(ctx, st, uid, target, vol, sig, qe)
        # If the exit failed the position is still open on the OLD side: keep prev_target
        # so the next bar sees a transition again and retries the exit.
        if st.open_pos is None or st.open_pos["side"] == target:
            st.prev_target = target
    return sig_row


def service_all_pending(ctx: Ctx) -> None:
    """Block (bounded) until every pending Arm L order is resolved."""
    while any(s.pending for s in ctx.states.values()):
        for st in ctx.states.values():
            if st.pending:
                service_pending(ctx, st)
        time.sleep(LIMIT_POLL_S)


# ---------------------------------------------------------------------------
# Startup: connect, models, reconcile, resync
# ---------------------------------------------------------------------------

def fetch_history(mt5, symbol: str, n: int = HISTORY_BARS) -> pd.DataFrame:
    rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 1, n)
    if rates is None or len(rates) < TRAIN_HOURS + PURGE_BARS + 400:
        got = 0 if rates is None else len(rates)
        raise RuntimeError(f"{symbol}: need >= {TRAIN_HOURS + PURGE_BARS + 400} H1 bars, got {got}. "
                           f"Scroll the chart / raise 'Max bars in chart' in MT5.")
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")          # naive pseudo-UTC, as the SUPER data
    df = df.set_index("time").sort_index().rename(columns={
        "open": "Open", "high": "High", "low": "Low", "close": "Close", "tick_volume": "Volume"})
    return df[["Open", "High", "Low", "Close", "Volume"]]


def prepare_instrument(ctx: Ctx, symbol: str, retrain: bool = True) -> InstState:
    mt5 = ctx.mt5
    st = InstState(symbol=symbol)
    if not mt5.symbol_select(symbol, True):
        raise RuntimeError(f"symbol_select({symbol}) failed: {mt5.last_error()}")
    si = mt5.symbol_info(symbol)
    if si is None or si.trade_mode != mt5.SYMBOL_TRADE_MODE_FULL:
        raise RuntimeError(f"{symbol}: trading not fully enabled (trade_mode={getattr(si, 'trade_mode', None)})")
    bars = fetch_history(mt5, symbol)
    st.pip_size = pip_size_for(float(bars["Close"].mean()))
    super_path = os.path.join("data", f"{symbol}_SUPER_dataset.csv")
    if not os.path.exists(super_path):
        raise RuntimeError(f"{super_path} missing -- cannot reconcile features for {symbol}")
    sdf = rf._load_super(super_path)
    sdf.index = sdf.index.tz_localize(None)
    rec = reconcile_live_features(bars, sdf)
    print(f"[reconcile] {symbol}: ok={rec['ok']} shift={rec['shift_hours']}h compared={rec['n_compared']} "
          f"max_rel={rec['max_rel']:.3g} worst={rec['worst']} close_match={rec['close_match']:.3f}")
    if not rec["ok"]:
        raise RuntimeError(f"{symbol}: feature reconciliation FAILED: {rec['reason']}.  No orders sent.")
    st.feature_shift_h = int(rec["shift_hours"])
    b = bars.copy()
    b.index = b.index + pd.Timedelta(hours=st.feature_shift_h)
    feats = compute_features(b)
    if retrain:
        tdf = build_training_frame(feats, symbol)
        st.model = train_live_model(tdf)
        st.model_cutoff = tdf.index[-1]
        print(f"[train] {symbol}: {len(tdf)} rows, cutoff {st.model_cutoff}")
    return st


def resync_from_broker(ctx: Ctx) -> None:
    """Rebuild in-memory state from CSVs + broker after a (re)start.

    1. Cancel stray pending orders with our magic.
    2. Resolve intents that never reached orders.csv (crash mid-order) from broker history.
    3. Re-attach open positions to their entry rows; write NOT-for-gate rows for
       positions closed while we were down.
    4. Replay phantoms and counters from the CSVs.
    Datetime-bounded history queries go through _to_server_bounds (Bug #22).
    """
    mt5, store = ctx.mt5, ctx.store
    orders = store.read("orders")
    intents = store.read("intents")
    sigs = store.read("signals")
    rts = store.read("roundtrips")
    ph = store.read("phantoms")

    for o in (mt5.orders_get() or []):
        if o.magic == MAGIC:
            print(f"[resync] cancelling stray pending order {o.ticket} ({o.symbol})")
            _order_send(mt5, {"action": mt5.TRADE_ACTION_REMOVE, "order": o.ticket, "magic": MAGIC})

    # 2. unresolved intents
    done = set(orders["order_uid"].astype(str)) if len(orders) else set()
    unresolved = intents[~intents["order_uid"].astype(str).isin(done)] if len(intents) else intents
    if len(unresolved):
        t0 = pd.to_datetime(unresolved["created_utc"]).min().to_pydatetime().replace(tzinfo=None) - timedelta(hours=1)
        srv_from, srv_to = bca._to_server_bounds(t0, datetime.utcnow(), ctx.offset_hours)
        deals = mt5.history_deals_get(srv_from.replace(tzinfo=timezone.utc),
                                      srv_to.replace(tzinfo=timezone.utc)) or []
        by_comment = {d.comment: d for d in deals if d.magic == MAGIC}
        for _, it in unresolved.iterrows():
            d = by_comment.get(str(it["order_uid"]))
            st = ctx.states.get(it["instrument"])
            base = {k: it.get(k, "") for k in ORDER_FIELDS}
            if d is not None and st is not None:
                side = int(it["side"])
                fill_time = broker_to_utc(getattr(d, "time_msc", d.time * 1000) / 1000.0, ctx.offset_hours)
                slip = slippage(side, float(d.price), float(it["decision_mid"]))
                base.update(status="FILLED", position_id=d.position_id, deal_ticket=d.ticket,
                            fill_time_utc=_iso(fill_time), fill_price=float(d.price),
                            filled_volume=float(d.volume), slip_vs_mid_price=slip,
                            slip_vs_mid_pips=round(to_pips(slip, st.pip_size), 4),
                            deal_commission_money=-float(d.commission), pip_size=st.pip_size, recovered=1)
            else:
                base.update(status="NOT_FOUND_AFTER_RESTART", recovered=1)
            store.append("orders", base)
        orders = store.read("orders")

    # 3. open positions
    open_by_sym = {p.symbol: p for p in (mt5.positions_get() or []) if p.magic == MAGIC}
    for sym, st in ctx.states.items():
        st.n_entry_signals = int(((sigs["instrument"] == sym) & (sigs.get("is_entry_signal", 0) == 1)
                                  & (sigs.get("dry_run", 0) == int(ctx.dry_run))).sum()) if len(sigs) else 0
        ok_sigs = sigs[(sigs["instrument"] == sym) & (sigs["status"] == "OK")] if len(sigs) else sigs
        if len(ok_sigs):
            st.prev_target = int(ok_sigs.iloc[-1]["target"])
            st.last_processed_bar = pd.Timestamp(ok_sigs.iloc[-1]["bar_time_server"])
        pos = open_by_sym.get(sym)
        if pos is not None:
            m = orders[(orders["order_uid"].astype(str) == str(pos.comment)) & (orders["status"] == "FILLED")]
            if len(m):
                r = m.iloc[-1].to_dict()
                _on_entry_filled(ctx, st, r, {}, {"time": pd.to_datetime(r["decision_time_utc"]).to_pydatetime()})
            else:
                st.open_pos = {"position_id": pos.ticket, "side": 1 if pos.type == 0 else -1,
                               "volume": pos.volume, "entry_uid": str(pos.comment), "arm": "ORPHAN",
                               "entry_mid": float("nan"), "entry_fill": pos.price_open,
                               "entry_decision": _now(), "entry_fill_utc": "",
                               "entry_spread_pips": float("nan"), "entry_slip_mid_pips": float("nan")}
                print(f"[resync] {sym}: open position {pos.ticket} has no entry row -> ORPHAN (excluded from gates)")
            st.prev_target = st.open_pos["side"]
        # filled entries with no RT row and no open position => closed while down
        real_open = st.open_pos
        have_rt = set(rts["entry_uid"].astype(str)) if len(rts) else set()
        filled = orders[(orders["instrument"] == sym) & (orders["role"] == "entry")
                        & (orders["status"] == "FILLED")] if len(orders) else orders
        for _, e in filled.iterrows():
            if str(e["order_uid"]) in have_rt:
                continue
            if pos is not None and int(pos.ticket) == int(e["position_id"]):
                continue
            st.open_pos = {"position_id": int(e["position_id"]), "side": int(e["side"]),
                           "volume": float(e["filled_volume"]), "entry_uid": e["order_uid"],
                           "arm": e["arm"], "entry_mid": float(e["decision_mid"]),
                           "entry_fill": float(e["fill_price"]),
                           "entry_decision": pd.to_datetime(e["decision_time_utc"]).to_pydatetime(),
                           "entry_fill_utc": e["fill_time_utc"],
                           "entry_spread_pips": float(e["spread_pips"]),
                           "entry_slip_mid_pips": float(e["slip_vs_mid_pips"])}
            finalize_round_trip(ctx, st, {"order_uid": "", "decision_time_utc": "", "fill_time_utc": ""},
                                valid=False, note="CLOSED_WHILE_OFFLINE")
        st.open_pos = real_open
        # phantoms: open = OPEN event without CLOSE
        if len(ph):
            p_sym = ph[ph["instrument"] == sym]
            closed = set(p_sym[p_sym["event"] == "CLOSE"]["phantom_uid"])
            openp = p_sym[(p_sym["event"] == "OPEN") & (~p_sym["phantom_uid"].isin(closed))]
            if len(openp):
                r = openp.iloc[-1]
                st.open_phantom = {"phantom_uid": r["phantom_uid"], "order_uid": r["order_uid"],
                                   "side": int(r["side"]), "mid": float(r["mid"]),
                                   "utc": pd.to_datetime(r["utc"]).to_pydatetime()}
        print(f"[resync] {sym}: prev_target={st.prev_target} entry_signals={st.n_entry_signals} "
              f"open_pos={'yes' if st.open_pos else 'no'} phantom={'yes' if st.open_phantom else 'no'}")


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def _sleep_until_next_bar(extra_s: float) -> None:
    now = _now()
    secs = (60 - now.minute) * 60 - now.second - now.microsecond / 1e6 + extra_s
    print(f"[WAIT] next bar close in {secs/60:.1f} min")
    time.sleep(max(secs, 1.0))


def fetch_recent_bars(mt5, symbol: str, n: int = 500) -> pd.DataFrame | None:
    """Last n CLOSED H1 bars (start_pos=1 skips the forming bar), naive pseudo-UTC index."""
    rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 1, n)
    if rates is None or len(rates) == 0:
        return None
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")
    df = df.set_index("time").sort_index().rename(columns={
        "open": "Open", "high": "High", "low": "Low", "close": "Close", "tick_volume": "Volume"})
    return df[["Open", "High", "Low", "Close", "Volume"]]


def process_hour(ctx: Ctx) -> None:
    """Handle the bar that just closed for every instrument, round-robin.

    Polls all instruments together so a closed market (indices outside their hours)
    cannot delay the decision moment of the others (a per-instrument wait would).
    Bug #5: an instrument is processed only when its newest closed bar is the expected
    one AND newer than the last processed bar; otherwise it keeps polling until
    BAR_WAIT_MAX_S, then logs the skip reason and moves on.
    """
    waiting = set(ctx.states)
    last_seen: dict = {}
    deadline = time.monotonic() + BAR_WAIT_MAX_S
    while waiting:
        for sym in sorted(waiting):
            st = ctx.states[sym]
            try:
                bars = fetch_recent_bars(ctx.mt5, sym)
                if bars is None:
                    continue
                last_seen[sym] = bars
                exp = expected_closed_bar_server_time(_now(), ctx.offset_hours)
                status = check_bar_freshness(bars.index[-1], exp, st.last_processed_bar)
                if status in ("BAR_LATE", "STALE_BAR") and time.monotonic() < deadline:
                    continue
                waiting.discard(sym)
                if status == "OK":
                    maybe_retrain(ctx, st, bars)
                row = process_bar(ctx, st, bars, model_cutoff_utc=str(st.model_cutoff))
                if row["status"] == "OK":
                    st.bars_since_train += 1
                print(f"[{sym}] {row.get('bar_time_server')} status={row['status']} "
                      f"p_up={row.get('p_up', '')} target={row.get('target', '')} "
                      f"spread={row.get('spread_pips', '')}p arm={row.get('arm_assigned', '')}")
            except LiveAccountRefused:
                raise
            except Exception as e:                      # one instrument must not stop the others
                waiting.discard(sym)
                print(f"[ERROR] {sym}: {type(e).__name__}: {e}")
        if waiting:
            if time.monotonic() >= deadline + 1:
                break
            time.sleep(BAR_POLL_S)


def maybe_retrain(ctx: Ctx, st: InstState, bars: pd.DataFrame) -> None:
    if st.bars_since_train < TEST_HOURS:
        return
    st.bars_since_train = 0
    hist = fetch_history(ctx.mt5, st.symbol)
    hist.index = hist.index + pd.Timedelta(hours=st.feature_shift_h)
    tdf = build_training_frame(compute_features(hist), st.symbol)
    st.model, st.model_cutoff = train_live_model(tdf), tdf.index[-1]
    print(f"[retrain] {st.symbol}: cutoff {st.model_cutoff} ({len(tdf)} rows)")


def run(args) -> None:
    mt5 = _mt5_import()
    if not mt5.initialize():
        raise RuntimeError(f"MT5 initialize() failed: {mt5.last_error()}")
    try:
        info = assert_demo_account(mt5)          # FIRST thing after connect.  No bypass flag exists.
        live_guard.startup_guard(mt5, __file__)  # account type + server first
        print(f"[MT5] demo account {info.login} server={info.server} balance={info.balance:.2f}")
        bca.mt5 = mt5
        off = bca._detect_broker_offset()
        offset_hours = int(off["offset_hours"])
        print(f"[MT5] broker offset UTC{offset_hours:+d}")

        out_dir = OUT_DIR_DRYRUN if args.dry_run else OUT_DIR_DEFAULT
        ctx = Ctx(mt5=mt5, store=Store(out_dir), offset_hours=offset_hours, dry_run=args.dry_run)
        with open(os.path.join(out_dir, "run_meta.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"start_utc": _iso(_now()), "offset_hours": offset_hours,
                                "account": int(info.login), "server": info.server,
                                "dry_run": bool(args.dry_run), "instruments": INSTRUMENTS,
                                "limit_timeout_s": LIMIT_TIMEOUT_S, "limit_price_mode": LIMIT_PRICE_MODE,
                                "long_thr": LONG_THR, "short_thr": SHORT_THR,
                                "n_estimators": N_ESTIMATORS, "n_seeds": N_LIVE_SEEDS, "signal": "median_proba_across_seeds"}) + "\n")
        for sym in INSTRUMENTS:
            ctx.states[sym] = prepare_instrument(ctx, sym, retrain=not args.check_only)
        print("[reconcile] all instruments PASSED (feature diff <= 1e-6 vs training dataset)")
        if args.check_only:
            return
        resync_from_broker(ctx)

        while True:
            _sleep_until_next_bar(DECISION_DELAY_S)
            assert_demo_account(mt5)
            try:
                ctx.offset_hours = int(bca._detect_broker_offset()["offset_hours"])   # DST can move it
            except RuntimeError as e:
                print(f"[WARN] offset re-detect failed ({e}); keeping UTC{ctx.offset_hours:+d}")
            process_hour(ctx)
            service_all_pending(ctx)
    finally:
        mt5.shutdown()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    live_guard.require_flag(__file__)         # refuses to run without --i-understand-this-trades (removes it from argv)
    ap = argparse.ArgumentParser(description="Live execution study (DEMO ONLY)")
    ap.add_argument("--check_only", action="store_true",
                    help="connect, demo guard, broker offset, feature reconciliation; send nothing")
    ap.add_argument("--dry_run", action="store_true",
                    help="log signals and spreads to results/execution_live_dryrun/, send no orders")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
