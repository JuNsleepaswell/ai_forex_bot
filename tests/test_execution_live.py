"""
tests/test_execution_live.py -- behavioural tests for execution_live_study.py and
execution_live_report.py.  No MetaTrader5 terminal: a small FakeMT5 implements just
the calls the study makes, so the REAL order / fill / round-trip code paths run.

Covers: demo-mode guard (mock a live account), commission grouping by position_id
(Bug #23), slippage sign convention, unfilled limit orders counted, gates returning
INSUFFICIENT SAMPLE below the minimum, bar staleness (Bug #5), append-only store,
restart resync, feature reconciliation, and harness-equivalence of signal + model.
"""

import os
import sys
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

import execution_live_report as rep
import execution_live_study as els
import execution_study as es

FIXED_NOW = datetime(2026, 12, 14, 10, 0, 3, tzinfo=timezone.utc)   # Monday
OFFSET = 2                                                          # broker UTC+2


# ---------------------------------------------------------------------------
# Fake broker
# ---------------------------------------------------------------------------

class FakeMT5:
    ACCOUNT_TRADE_MODE_DEMO, ACCOUNT_TRADE_MODE_CONTEST, ACCOUNT_TRADE_MODE_REAL = 0, 1, 2
    TRADE_ACTION_DEAL, TRADE_ACTION_PENDING, TRADE_ACTION_REMOVE = 1, 5, 8
    ORDER_TYPE_BUY, ORDER_TYPE_SELL, ORDER_TYPE_BUY_LIMIT, ORDER_TYPE_SELL_LIMIT = 0, 1, 2, 3
    ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = 0, 1, 2
    ORDER_TIME_GTC = 0
    TRADE_RETCODE_DONE, TRADE_RETCODE_PLACED = 10009, 10008
    ORDER_STATE_CANCELED, ORDER_STATE_FILLED, ORDER_STATE_PARTIAL = 2, 4, 3
    DEAL_ENTRY_IN, DEAL_ENTRY_OUT = 0, 1
    SYMBOL_TRADE_MODE_FULL = 4
    TIMEFRAME_H1 = 16385

    def __init__(self, trade_mode=0, entry_commission=-0.05):
        self.trade_mode = trade_mode
        self.bid, self.ask = 1.10000, 1.10002
        self.sent, self.deals, self.positions = [], [], []
        self.pending, self.hist_orders = {}, {}
        self._t = 1000
        self.entry_commission = entry_commission

    # --- account / symbol
    def account_info(self):
        return SimpleNamespace(login=77, trade_mode=self.trade_mode, server="Fake", balance=1000.0)

    def symbol_info(self, s):
        return SimpleNamespace(point=1e-5, trade_tick_value=1.0, trade_tick_size=1e-5,
                               volume_min=0.01, filling_mode=2, trade_mode=4)

    def symbol_info_tick(self, s):
        ts = els._now().timestamp() + OFFSET * 3600
        return SimpleNamespace(bid=self.bid, ask=self.ask, time=int(ts), time_msc=int(ts * 1000))

    # --- orders
    def _deal(self, req, price, entry, pos_id, commission):
        self._t += 1
        ts = els._now().timestamp() + OFFSET * 3600
        d = SimpleNamespace(ticket=self._t, order=self._t, position_id=pos_id,
                            type=0 if req["type"] in (0, 2) else 1, entry=entry,
                            volume=req["volume"], price=price, commission=commission,
                            magic=req["magic"], comment=req["comment"],
                            time=int(ts), time_msc=int(ts * 1000))
        self.deals.append(d)
        return d

    def order_send(self, req):
        self.sent.append(req)
        a = req["action"]
        if a == self.TRADE_ACTION_DEAL:
            buy = req["type"] == self.ORDER_TYPE_BUY
            price = self.ask if buy else self.bid
            if "position" in req:
                pos = next(p for p in self.positions if p.ticket == req["position"])
                d = self._deal(req, price, self.DEAL_ENTRY_OUT, pos.ticket, 0.0)
                self.positions.remove(pos)
            else:
                pid = self._t + 1
                d = self._deal(req, price, self.DEAL_ENTRY_IN, pid, self.entry_commission)
                self.positions.append(SimpleNamespace(
                    ticket=pid, symbol=req["symbol"], magic=req["magic"], type=0 if buy else 1,
                    volume=req["volume"], comment=req["comment"], price_open=price))
            return SimpleNamespace(retcode=self.TRADE_RETCODE_DONE, deal=d.ticket, order=d.ticket,
                                   comment="", price=price, volume=req["volume"])
        if a == self.TRADE_ACTION_PENDING:
            self._t += 1
            self.pending[self._t] = req
            self.hist_orders[self._t] = SimpleNamespace(state=1, position_id=0)
            return SimpleNamespace(retcode=self.TRADE_RETCODE_PLACED, deal=0, order=self._t,
                                   comment="placed", price=req["price"], volume=req["volume"])
        if a == self.TRADE_ACTION_REMOVE:
            self.pending.pop(req["order"], None)
            self.hist_orders[req["order"]].state = self.ORDER_STATE_CANCELED
            return SimpleNamespace(retcode=self.TRADE_RETCODE_DONE, deal=0, order=req["order"], comment="")
        raise AssertionError(a)

    def fill_pending(self, ticket):
        req = self.pending.pop(ticket)
        d = self._deal(req, req["price"], self.DEAL_ENTRY_IN, ticket, self.entry_commission)
        self.positions.append(SimpleNamespace(
            ticket=ticket, symbol=req["symbol"], magic=req["magic"],
            type=0 if req["type"] == self.ORDER_TYPE_BUY_LIMIT else 1,
            volume=req["volume"], comment=req["comment"], price_open=req["price"]))
        self.hist_orders[ticket] = SimpleNamespace(state=self.ORDER_STATE_FILLED, position_id=ticket)

    # --- queries
    def orders_get(self, ticket=None, **kw):
        out = [SimpleNamespace(ticket=t, symbol=r["symbol"], magic=r["magic"])
               for t, r in self.pending.items() if ticket is None or t == ticket]
        return tuple(out)

    def history_orders_get(self, ticket=None, **kw):
        return [self.hist_orders[ticket]] if ticket in self.hist_orders else []

    def history_deals_get(self, *a, ticket=None, position=None, **kw):
        if ticket is not None:
            return [d for d in self.deals if d.ticket == ticket]
        if position is not None:
            return [d for d in self.deals if d.position_id == position]
        return list(self.deals)

    def positions_get(self, symbol=None, **kw):
        return tuple(p for p in self.positions if symbol is None or p.symbol == symbol)


class StubModel:
    def __init__(self, p=0.5):
        self.p = p

    def predict_proba(self, X):
        return np.array([[1 - self.p, self.p]])


CLOCK = {"now": FIXED_NOW}


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    CLOCK["now"] = FIXED_NOW
    monkeypatch.setattr(els, "_now", lambda: CLOCK["now"])
    monkeypatch.setattr(time, "sleep", lambda s: None)


def _bars(last_server: pd.Timestamp, n=400, seed=1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range(end=last_server, periods=n, freq="h")
    c = 1.10 * np.exp(np.cumsum(rng.normal(0, 3e-4, n)))
    o = np.concatenate([[c[0]], c[:-1]])
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) + 1e-4, "Low": np.minimum(o, c) - 1e-4,
                         "Close": c, "Volume": 100.0}, index=idx)


def _expected_bar() -> pd.Timestamp:
    return pd.Timestamp(els.expected_closed_bar_server_time(CLOCK["now"], OFFSET))


def _ctx(tmp_path, mt5=None, p=0.5):
    mt5 = mt5 or FakeMT5()
    ctx = els.Ctx(mt5=mt5, store=els.Store(str(tmp_path)), offset_hours=OFFSET)
    st = els.InstState(symbol="EURUSD", pip_size=1e-4, model=StubModel(p),
                       model_cutoff=pd.Timestamp("2026-01-01"))
    ctx.states["EURUSD"] = st
    return ctx, st, mt5


def _step(ctx, st, p, hours_ahead=0):
    """Process the bar that closed `hours_ahead` hours after FIXED_NOW, model probability p."""
    st.model.p = p
    CLOCK["now"] = FIXED_NOW + timedelta(hours=hours_ahead)
    return els.process_bar(ctx, st, _bars(_expected_bar()))


# ---------------------------------------------------------------------------
# Demo-mode guard
# ---------------------------------------------------------------------------

class TestDemoGuard:
    def test_accepts_demo(self):
        assert els.assert_demo_account(FakeMT5(trade_mode=0)).login == 77

    @pytest.mark.parametrize("mode", [1, 2])
    def test_refuses_contest_and_real(self, mode):
        with pytest.raises(els.LiveAccountRefused):
            els.assert_demo_account(FakeMT5(trade_mode=mode))

    def test_refuses_when_account_info_missing(self):
        m = FakeMT5()
        m.account_info = lambda: None
        with pytest.raises(els.LiveAccountRefused):
            els.assert_demo_account(m)

    def test_order_chokepoint_refuses_real_and_never_sends(self):
        m = FakeMT5(trade_mode=2)
        with pytest.raises(els.LiveAccountRefused):
            els._order_send(m, {"action": 1})
        assert m.sent == []

    def test_run_aborts_before_touching_symbols_or_orders(self, monkeypatch):
        m = FakeMT5(trade_mode=2)
        m.initialize = lambda: True
        calls = []
        m.shutdown = lambda: calls.append("shutdown")
        m.symbol_select = lambda *a: calls.append("symbol_select") or True
        monkeypatch.setattr(els, "_mt5_import", lambda: m)
        with pytest.raises(els.LiveAccountRefused):
            els.run(SimpleNamespace(dry_run=False, check_only=False))
        assert calls == ["shutdown"] and m.sent == []

    def test_no_cli_flag_bypasses_the_guard(self, monkeypatch):
        import argparse
        seen = {}
        orig = argparse.ArgumentParser.add_argument

        def spy(self, *a, **k):
            seen.setdefault("opts", []).append(a[0])
            return orig(self, *a, **k)

        monkeypatch.setattr(argparse.ArgumentParser, "add_argument", spy)
        monkeypatch.setattr(els, "run", lambda args: None)
        monkeypatch.setattr(sys, "argv", ["x", "--i-understand-this-trades"])   # the startup flag is consumed before argparse, it is not a guard bypass
        els.main()
        assert set(seen["opts"]) - {"-h"} == {"--check_only", "--dry_run"}

    def test_guard_runs_before_any_other_mt5_call_in_run(self):
        src = open(os.path.join(REPO, "src", "execution_live_study.py"), encoding="utf-8").read()
        body = src[src.index("def run(args)"):]
        assert body.index("assert_demo_account(mt5)") < body.index("_detect_broker_offset")
        assert body.index("assert_demo_account(mt5)") < body.index("prepare_instrument")


# ---------------------------------------------------------------------------
# Commission grouping (Bug #23)
# ---------------------------------------------------------------------------

def _deal(pos, comm, typ=0, vol=0.01):
    return SimpleNamespace(position_id=pos, commission=comm, type=typ, volume=vol)


class TestCommissionGrouping:
    def test_entry_leg_only_charge_is_not_doubled(self):
        deals = [_deal(1, -0.05), _deal(1, 0.0, typ=1)]
        g = els.group_deals_by_position(deals)
        assert els.round_trip_commission_cost(g[1]) == pytest.approx(0.05)

    def test_zero_commission_exit_leg_is_kept_in_the_group(self):
        g = els.group_deals_by_position([_deal(1, -0.05), _deal(1, 0.0, typ=1)])
        assert len(g[1]) == 2     # a `commission != 0` filter would silently drop the exit leg

    def test_legs_of_different_positions_are_not_mixed(self):
        deals = [_deal(1, -0.05), _deal(1, 0.0, 1), _deal(2, -0.10, vol=0.02), _deal(2, 0.0, 1, 0.02)]
        g = els.group_deals_by_position(deals)
        assert els.round_trip_commission_cost(g[1]) == pytest.approx(0.05)
        assert els.round_trip_commission_cost(g[2]) == pytest.approx(0.10)

    def test_both_legs_charged_are_summed(self):
        g = els.group_deals_by_position([_deal(3, -0.025), _deal(3, -0.025, 1)])
        assert els.round_trip_commission_cost(g[3]) == pytest.approx(0.05)

    def test_balance_deals_ignored(self):
        g = els.group_deals_by_position([_deal(9, 0.0, typ=2), _deal(1, -0.05)])
        assert 9 not in g

    def test_eurusd_commission_is_half_a_pip(self):
        assert els.commission_money_to_pips(0.05, 0.01, 1.0, 1e-5, 1e-4) == pytest.approx(0.5)

    def test_round_trip_row_uses_position_grouping(self, tmp_path):
        ctx, st, m = _ctx(tmp_path)
        _step(ctx, st, 0.70)                       # entry (arm M), buy
        _step(ctx, st, 0.50, hours_ahead=1)         # signal goes flat next bar -> exit
        rts = ctx.store.read("roundtrips")
        assert len(rts) == 1
        r = rts.iloc[0]
        assert r["commission_money"] == pytest.approx(0.05)
        assert r["commission_pips"] == pytest.approx(0.5)
        # entry: market buy at ask => +half spread (0.1 pip); exit: sell at bid => +half spread
        assert r["entry_slip_mid_pips"] == pytest.approx(0.1, abs=1e-6)
        assert r["exit_slip_mid_pips"] == pytest.approx(0.1, abs=1e-6)
        assert r["all_in_cost_pips"] == pytest.approx(0.7, abs=1e-6)
        assert r["valid_for_gate"] == 1 and r["arm"] == "M"


# ---------------------------------------------------------------------------
# Slippage sign convention
# ---------------------------------------------------------------------------

class TestSlippageSign:
    def test_buy_above_reference_is_a_cost(self):
        v = els.slippage(+1, 1.10002, 1.10001)
        assert v > 0 and v == pytest.approx(1e-5)

    def test_sell_below_reference_is_a_cost(self):
        v = els.slippage(-1, 1.10000, 1.10001)
        assert v > 0 and v == pytest.approx(1e-5)

    def test_price_improvement_is_negative(self):
        assert els.slippage(+1, 1.10000, 1.10001) < 0      # limit buy filled at the bid
        assert els.slippage(-1, 1.10002, 1.10001) < 0      # limit sell filled at the ask

    def test_fill_at_reference_is_zero(self):
        assert els.slippage(+1, 1.1, 1.1) == 0 == els.slippage(-1, 1.1, 1.1)

    def test_market_buy_at_ask_costs_half_spread_vs_mid(self):
        bid, ask = 1.10000, 1.10002
        assert els.slippage(+1, ask, (bid + ask) / 2) == pytest.approx((ask - bid) / 2)

    def test_to_pips(self):
        assert els.to_pips(1e-5, 1e-4) == pytest.approx(0.1)


# ---------------------------------------------------------------------------
# Arm logic, limit orders, unfilled counting
# ---------------------------------------------------------------------------

class TestArms:
    def test_alternation(self):
        assert [els.next_arm(i) for i in range(5)] == ["M", "L", "M", "L", "M"]

    def test_limit_price_never_crosses_the_spread(self):
        # buy rounds the mid DOWN, sell rounds it UP (toward the passive side)
        assert els.limit_price_for(+1, 1.10000, 1.10003, 1e-5) == pytest.approx(1.10001)
        assert els.limit_price_for(-1, 1.10000, 1.10003, 1e-5) == pytest.approx(1.10002)
        assert els.limit_price_for(+1, 1.10000, 1.10001, 1e-5) <= 1.10001
        assert els.limit_price_for(+1, 1.10000, 1.10002, 1e-5, mode="passive") == pytest.approx(1.10000)
        assert els.limit_price_for(-1, 1.10000, 1.10002, 1e-5, mode="passive") == pytest.approx(1.10002)

    def test_transition_classification(self):
        assert els.classify_transition(1, 0) == (True, True)
        assert els.classify_transition(1, 1) == (False, False)
        assert els.classify_transition(0, 1) == (True, False)
        assert els.classify_transition(-1, 1) == (True, True)     # reversal = exit + entry

    def test_unfilled_limit_is_recorded_and_opens_a_phantom(self, tmp_path):
        ctx, st, m = _ctx(tmp_path)
        st.n_entry_signals = 1                                   # next entry is arm L
        row = _step(ctx, st, 0.70)
        assert row["arm_assigned"] == "L" and st.pending is not None
        st.pending["deadline"] = time.monotonic() - 1            # timeout elapsed
        assert els.service_pending(ctx, st) == "cancelled"
        o = ctx.store.read("orders")
        assert list(o["status"]) == ["UNFILLED_CANCELLED"]
        assert st.open_pos is None and st.open_phantom is not None
        ph = ctx.store.read("phantoms")
        assert list(ph["event"]) == ["OPEN"]
        # the strategy flips flat later: phantom closes with a measured gross edge
        m.bid, m.ask = 1.10050, 1.10052
        _step(ctx, st, 0.50, hours_ahead=1)
        ph = ctx.store.read("phantoms")
        assert list(ph["event"]) == ["OPEN", "CLOSE"]
        assert ph.iloc[1]["gross_edge_pips"] == pytest.approx(
            (1.10051 - ph.iloc[0]["mid"]) / 1e-4, abs=1e-6)
        # and the report counts it
        al = rep.arm_l_stats("EURUSD", rep.load_tables(str(tmp_path)), {}, {})
        assert al["n_signals"] == 1 and al["n_unfilled"] == 1 and al["n_filled_orders"] == 0
        assert al["g2"]["fill_rate"] == 0.0 and al["g2"]["n_phantoms_resolved"] == 1

    def test_filled_limit_becomes_an_arm_l_position_at_or_better_than_mid(self, tmp_path):
        ctx, st, m = _ctx(tmp_path)
        st.n_entry_signals = 1
        _step(ctx, st, 0.70)
        m.fill_pending(st.pending["ticket"])
        assert els.service_pending(ctx, st) == "filled"
        o = ctx.store.read("orders").iloc[0]
        assert o["status"] == "FILLED" and o["arm"] == "L"
        assert o["slip_vs_mid_pips"] <= 0 + 1e-9                 # passive fill: no cost vs mid
        assert st.open_pos["arm"] == "L"

    def test_cancel_race_fill_is_not_called_unfilled(self, tmp_path):
        ctx, st, m = _ctx(tmp_path)
        st.n_entry_signals = 1
        _step(ctx, st, 0.70)
        m.fill_pending(st.pending["ticket"])                     # fills just before we look
        st.pending["deadline"] = time.monotonic() - 1
        assert els.service_pending(ctx, st) == "filled"
        assert list(ctx.store.read("orders")["status"]) == ["FILLED"]


# ---------------------------------------------------------------------------
# Bar staleness / timezone (Bug #4, #5)
# ---------------------------------------------------------------------------

class TestBarHandling:
    def test_expected_bar_uses_server_time(self):
        # 10:00:03 UTC, server UTC+2 -> server 12:00:03 -> bar that closed opened 11:00 server
        assert els.expected_closed_bar_server_time(FIXED_NOW, 2) == datetime(2026, 12, 14, 11, 0)

    def test_freshness_states(self):
        exp = datetime(2026, 12, 14, 11, 0)
        assert els.check_bar_freshness(pd.Timestamp(exp), exp, None) == "OK"
        assert els.check_bar_freshness(pd.Timestamp(exp), exp, pd.Timestamp(exp)) == "STALE_BAR"
        assert els.check_bar_freshness(pd.Timestamp(exp) - pd.Timedelta(hours=1), exp, None) == "BAR_LATE"
        assert els.check_bar_freshness(pd.Timestamp(exp) + pd.Timedelta(hours=2), exp, None) == "BAR_MISMATCH"

    def test_same_bar_twice_sends_one_order(self, tmp_path):
        ctx, st, m = _ctx(tmp_path)
        _step(ctx, st, 0.70)
        r2 = _step(ctx, st, 0.70)
        assert r2["status"] == "STALE_BAR"
        assert len([r for r in m.sent if r["action"] == FakeMT5.TRADE_ACTION_DEAL]) == 1

    def test_broker_time_conversion(self):
        ep = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc).timestamp()     # pseudo-UTC 12:00
        assert els.broker_to_utc(ep, 2) == datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)

    def test_unfilled_signal_is_not_chased_on_persistence(self, tmp_path):
        ctx, st, m = _ctx(tmp_path)
        st.n_entry_signals = 1
        _step(ctx, st, 0.70)
        st.pending["deadline"] = time.monotonic() - 1
        els.service_pending(ctx, st)
        n0 = len(m.sent)
        _step(ctx, st, 0.70, hours_ahead=1)               # next bar, same long signal
        assert len(m.sent) == n0                          # no new order: not a transition


# ---------------------------------------------------------------------------
# Gates
# ---------------------------------------------------------------------------

BE = {"status": "interp", "value": 0.70}


class TestGates:
    def test_insufficient_sample_never_pass_or_fail(self):
        for costs in ([0.1] * 299, [9.0] * 299):             # would pass / would fail with data
            g = els.evaluate_g1(costs, BE)
            assert g["verdict"] == els.INSUFFICIENT_SAMPLE
        assert els.evaluate_g1([], BE)["verdict"] == els.INSUFFICIENT_SAMPLE

    def test_exactly_min_sample_gets_a_verdict(self):
        assert els.evaluate_g1([0.1] * 300, BE)["verdict"] == "PASS"
        assert els.evaluate_g1([9.0] * 300, BE)["verdict"] == "FAIL"

    def test_g1_needs_both_median_and_p90(self):
        costs = [0.3] * 250 + [0.9] * 50                     # median fine, p90 above break-even
        g = els.evaluate_g1(costs, BE)
        assert g["median"] < 0.70 < g["p90"] and g["verdict"] == "FAIL"

    def test_g1_is_strict_below(self):
        assert els.evaluate_g1([0.70] * 300, BE)["verdict"] == "FAIL"

    def test_g1_without_breakeven_is_not_evaluable_not_a_pass(self):
        assert els.evaluate_g1([0.1] * 300, None)["verdict"].startswith("NOT EVALUABLE")

    def test_g1_grid_bounds_bug18(self):
        above = {"status": "above_grid", "value": None, "lo": 0.90}
        below = {"status": "below_grid", "value": None, "hi": 0.40}
        assert els.evaluate_g1([0.5] * 300, above)["verdict"] == "PASS"
        assert els.evaluate_g1([1.5] * 300, above)["verdict"].startswith("INDETERMINATE")
        assert els.evaluate_g1([0.5] * 300, below)["verdict"] == "FAIL"
        assert els.evaluate_g1([0.2] * 300, below)["verdict"].startswith("INDETERMINATE")

    def test_g1_marginal_annotation_is_symmetric(self):
        assert "marginal pass" in els.evaluate_g1([0.68] * 300, BE)["annotation"]
        assert "near-miss" in els.evaluate_g1([0.72] * 300, BE)["annotation"]

    def _g2(self, n_l=300, n_m=300, n_sig=400, e_f=1.0, e_ph=(1.0,), sm=(0.1,), sl=(-0.1,)):
        return els.evaluate_g2(n_l_filled=n_l, n_l_rt=n_l, n_l_signals=n_sig,
                               edge_filled=[e_f] * 10, edge_phantom=list(e_ph),
                               slip_entry_m=list(sm), slip_entry_l=list(sl), n_m_rt=n_m)

    def test_g2_insufficient_sample_for_either_arm(self):
        assert self._g2(n_l=299)["verdict"] == els.INSUFFICIENT_SAMPLE
        assert self._g2(n_m=299)["verdict"] == els.INSUFFICIENT_SAMPLE

    def test_g2_pass_when_adverse_selection_is_cheaper_than_savings(self):
        g = self._g2(e_f=1.0, e_ph=(1.1,))           # E_all-E_filled ~0.009 <= S=0.2; fill 0.75
        assert g["verdict"] == "PASS" and g["g2a"] and g["g2b"]

    def test_g2_fails_on_adverse_selection(self):
        g = self._g2(e_f=0.0, e_ph=(5.0,) * 10)      # missed trades far better than filled
        assert g["g2a"] and not g["g2b"] and g["verdict"] == "FAIL"

    def test_g2_fails_on_fill_rate(self):
        g = self._g2(n_l=300, n_sig=1000)
        assert not g["g2a"] and g["verdict"] == "FAIL"


# ---------------------------------------------------------------------------
# Report statistics
# ---------------------------------------------------------------------------

def _tables(**kw):
    t = {k: pd.DataFrame(columns=f) for k, (_, f) in els.Store.FILES.items()}
    t.update(kw)
    return t


class TestReport:
    def test_fill_rate_counts_every_l_order(self):
        o = pd.DataFrame({"instrument": "EURUSD", "arm": "L", "role": "entry",
                          "status": ["FILLED"] * 3 + ["UNFILLED_CANCELLED"] * 7,
                          "order_uid": [f"u{i}" for i in range(10)],
                          "latency_send_to_fill_s": 1.0})
        ph = pd.DataFrame({"event": "CLOSE", "instrument": "EURUSD",
                           "order_uid": [f"u{i}" for i in range(3, 10)],
                           "gross_edge_pips": 2.0})
        al = rep.arm_l_stats("EURUSD", _tables(orders=o, phantoms=ph), {}, {})
        assert al["g2"]["fill_rate"] == pytest.approx(0.3)
        assert al["n_unfilled"] == 7 and al["g2"]["n_phantoms_resolved"] == 7
        assert al["n_phantoms_open"] == 0

    def test_spread_at_signal_exceeds_session_median_is_detected(self):
        rows = []
        for i in range(200):                        # ordinary bars, spread 0.2 pip
            rows.append({"instrument": "EURUSD", "status": "OK", "is_entry_signal": 0,
                         "session": "London", "spread_pips": 0.2, "pip_size": 1e-4})
        for i in range(20):                         # entry signals fire at wide spread
            rows.append({"instrument": "EURUSD", "status": "OK", "is_entry_signal": 1,
                         "session": "London", "spread_pips": 0.5, "pip_size": 1e-4})
        sp = rep.spread_at_signal("EURUSD", pd.DataFrame(rows))
        assert sp["med_signal"] == pytest.approx(0.5)
        assert sp["med_matched"] == pytest.approx(0.2)       # bucket median is dominated by ordinary bars
        assert sp["ratio_signal_over_matched"] == pytest.approx(2.5)
        assert sp["diff_ci"][0] > 0

    def test_render_reports_insufficient_sample_everywhere_without_data(self):
        md = rep.render(_tables(), {}, "")
        assert els.INSUFFICIENT_SAMPLE in md
        assert "**PASS**" not in md and "**FAIL**" not in md

    def test_load_breakevens_bounds_from_csv(self, tmp_path):
        p = tmp_path / "be.csv"
        pd.DataFrame([{"ticker": "EURUSD", "be_sharpe_hi_status": "interp", "be_sharpe_hi": 0.7,
                       "grid_lo": 0.4, "grid_hi": 0.9},
                      {"ticker": "GBPUSD", "be_sharpe_hi_status": "above_grid", "be_sharpe_hi": np.nan,
                       "grid_lo": 0.4, "grid_hi": 0.9},
                      {"ticker": "AUDUSD", "be_sharpe_hi_status": "below_grid", "be_sharpe_hi": np.nan,
                       "grid_lo": 0.4, "grid_hi": 0.9}]).to_csv(p, index=False)
        be = rep.load_breakevens(str(p))
        assert be["EURUSD"]["value"] == 0.7
        assert be["GBPUSD"] == {"status": "above_grid", "value": None, "lo": 0.9}
        assert be["AUDUSD"] == {"status": "below_grid", "value": None, "hi": 0.4}

    def test_missing_breakeven_file_gives_empty_dict(self, tmp_path):
        assert rep.load_breakevens(str(tmp_path / "nope.csv")) == {}


# ---------------------------------------------------------------------------
# Persistence and restart
# ---------------------------------------------------------------------------

class TestPersistence:
    def test_store_is_append_only_across_restarts(self, tmp_path):
        s1 = els.Store(str(tmp_path))
        s1.append("signals", {"instrument": "EURUSD", "status": "OK"})
        s2 = els.Store(str(tmp_path))                      # simulated restart: must not truncate
        s2.append("signals", {"instrument": "USDJPY", "status": "OK"})
        assert list(s2.read("signals")["instrument"]) == ["EURUSD", "USDJPY"]

    def test_intent_is_written_before_the_order_is_sent(self, tmp_path):
        ctx, st, m = _ctx(tmp_path)
        order = {}

        def spy(req):
            order["intents_at_send"] = len(ctx.store.read("intents"))
            return FakeMT5.order_send(m, req)

        m.order_send = spy
        _step(ctx, st, 0.70)
        assert order["intents_at_send"] == 1

    def test_resync_restores_open_position_arm_and_counters(self, tmp_path):
        ctx, st, m = _ctx(tmp_path)
        _step(ctx, st, 0.70)                               # arm M entry, position now open
        assert len(m.positions) == 1
        # --- restart: fresh process state, same CSVs and same broker
        ctx2 = els.Ctx(mt5=m, store=els.Store(str(tmp_path)), offset_hours=OFFSET)
        st2 = els.InstState(symbol="EURUSD", pip_size=1e-4, model=StubModel(0.7))
        ctx2.states["EURUSD"] = st2
        els.resync_from_broker(ctx2)
        assert st2.open_pos is not None and st2.open_pos["arm"] == "M" and st2.open_pos["side"] == 1
        assert st2.prev_target == 1 and st2.n_entry_signals == 1

    def test_resync_marks_position_closed_while_offline_as_not_for_gate(self, tmp_path):
        ctx, st, m = _ctx(tmp_path)
        _step(ctx, st, 0.70)
        m.positions.clear()                                # closed behind our back
        ctx2 = els.Ctx(mt5=m, store=els.Store(str(tmp_path)), offset_hours=OFFSET)
        ctx2.states["EURUSD"] = els.InstState(symbol="EURUSD", pip_size=1e-4)
        els.resync_from_broker(ctx2)
        r = ctx2.store.read("roundtrips")
        assert len(r) == 1 and r.iloc[0]["valid_for_gate"] == 0
        assert ctx2.states["EURUSD"].open_pos is None

    def test_resync_recovers_intent_that_filled_but_was_never_recorded(self, tmp_path):
        ctx, st, m = _ctx(tmp_path)
        m.order_send_orig = m.order_send

        def crash_after_send(req):
            res = FakeMT5.order_send(m, req)
            raise KeyboardInterrupt                         # process dies right after the fill
        m.order_send = crash_after_send
        with pytest.raises(KeyboardInterrupt):
            _step(ctx, st, 0.70)
        assert len(ctx.store.read("orders")) == 0 and len(ctx.store.read("intents")) == 1
        ctx2 = els.Ctx(mt5=m, store=els.Store(str(tmp_path)), offset_hours=OFFSET)
        ctx2.states["EURUSD"] = els.InstState(symbol="EURUSD", pip_size=1e-4)
        els.resync_from_broker(ctx2)
        o = ctx2.store.read("orders")
        assert list(o["status"]) == ["FILLED"] and o.iloc[0]["recovered"] == 1


# ---------------------------------------------------------------------------
# Harness equivalence and feature reconciliation
# ---------------------------------------------------------------------------

class TestHarnessEquivalence:
    def test_target_matches_execution_study_signal(self):
        p = np.linspace(0.0, 1.0, 1001)
        ref = es._proba_to_sigs(p, min_hold=els.LIVE_MIN_HOLD_BARS)
        mine = np.array([els.target_from_proba(x) for x in p], float)
        assert np.array_equal(ref, mine)

    def test_thresholds_are_the_harness_thresholds(self):
        assert els.LONG_THR == es.LONG_THR == 0.58 and els.SHORT_THR == es.SHORT_THR

    def test_live_model_equals_walkforward_median_over_30_seeds(self):
        rng = np.random.default_rng(3)
        n = 600
        X = rng.normal(size=(n, len(els.FEATURE_COLS)))
        y = (X[:, 0] + rng.normal(size=n) > 0).astype(int)
        Xt = rng.normal(size=(50, len(els.FEATURE_COLS)))
        df = pd.DataFrame(X, columns=els.FEATURE_COLS)
        df["_label"] = y
        assert els.N_LIVE_SEEDS == es.N_SEEDS == 30
        live = els.train_live_model(df).predict_proba(Xt)[:, 1]
        wf = es._fit_window_seeds(X, y, Xt, es.N_SEEDS, es.N_ESTIMATORS, "cpu")
        assert np.array_equal(live, np.median(wf, axis=1))

    def test_training_window_respects_purge_and_length(self):
        bars = _bars(pd.Timestamp("2026-12-14 11:00"), n=10_500, seed=5)
        from live_audusd_xgb import compute_features
        feats = compute_features(bars)
        tdf = els.build_training_frame(feats, "EURUSD")
        assert len(tdf) == es.TRAIN_HOURS
        assert tdf.index[-1] < feats.index[-es.PURGE_BARS]
        assert set(tdf["_label"].unique()) <= {0, 1}

    def test_instrument_set_and_min_sample(self):
        assert els.INSTRUMENTS == ["DJI30"]   # only ticker whose Sharpe-0.4 break-even > measured cost
        assert els.MIN_ROUND_TRIPS == 300


class TestReconcile:
    def _super_from(self, bars, shift_h):
        from live_audusd_xgb import compute_features
        b = bars.copy()
        b.index = b.index + pd.Timedelta(hours=shift_h)
        return compute_features(b)

    def test_passes_when_live_and_training_features_agree(self):
        bars = _bars(pd.Timestamp("2026-03-03 02:00"), n=1500, seed=7)
        res = els.reconcile_live_features(bars, self._super_from(bars, 0))
        assert res["ok"], res
        assert res["shift_hours"] == 0 and res["n_compared"] >= els.RECONCILE_MIN_ROWS
        assert res["max_rel"] <= els.RECONCILE_TOL

    def test_detects_training_data_in_a_different_timezone_convention(self):
        bars = _bars(pd.Timestamp("2026-03-03 02:00"), n=1500, seed=7)
        res = els.reconcile_live_features(bars, self._super_from(bars, -2))
        assert res["ok"] and res["shift_hours"] == -2

    def test_fails_when_one_feature_drifts(self):
        bars = _bars(pd.Timestamp("2026-03-03 02:00"), n=1500, seed=7)
        sup = self._super_from(bars, 0)
        sup["H1_ZScore_50"] = sup["H1_ZScore_50"] * (1 + 1e-3)
        res = els.reconcile_live_features(bars, sup)
        assert not res["ok"] and res["worst"] == "H1_ZScore_50"

    def test_fails_when_bars_cannot_be_aligned(self):
        bars = _bars(pd.Timestamp("2026-03-03 02:00"), n=1500, seed=7)
        other = _bars(pd.Timestamp("2026-03-03 02:00"), n=1500, seed=99)
        res = els.reconcile_live_features(bars, self._super_from(other, 0))
        assert not res["ok"] and "align" in res["reason"]
