"""Study 20 (execution audit on demo): freeze test, guard, schedule, cost definition, resume, gate, report.
No broker is ever contacted: a FakeMT5 with a deterministic market stands in."""
import csv
import os
import subprocess
import sys
from collections import namedtuple
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study17_candlestick as s17  # noqa: E402
import study20_exec_audit as s20  # noqa: E402

GATES_COMMIT = "9ce3c77"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"
UTC = timezone.utc


# =========================================================================== pre-commit =================
def _norm_block(text: str) -> str:
    """Constants block with the single allowed post-commit edit (the EXPECTED_SERVER value) neutralised."""
    out = []
    for ln in text.replace("\r\n", "\n").split("\n"):
        out.append('EXPECTED_SERVER = "<server>"' if ln.startswith("EXPECTED_SERVER =") else ln)
    return "\n".join(out).strip()


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study20_exec_audit.py"], cwd=REPO, capture_output=True,
                                 text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study20_exec_audit.py"), encoding="utf-8").read()
        assert _norm_block(old[old.index(KEY):]) == _norm_block(new[new.index(KEY):new.index(IMPL_MARK)])

    @pytest.mark.xfail(strict=True, reason="Study 20 is NOT RUNNABLE (amendment 2026-12-16): the placeholder guard is deliberately kept. "
                                           "Remove this marker only when a future retail-broker baseline sets EXPECTED_SERVER.")
    def test_expected_server_is_set(self):
        """Fails while EXPECTED_SERVER is still the placeholder (kept as a strict xfail so setting it is a deliberate, visible act)."""
        assert s20.EXPECTED_SERVER != s20.SERVER_PLACEHOLDER, "EXPECTED_SERVER is still the placeholder"

    def test_gate_and_design_values(self):
        assert s20.GATES == ("G1",) and s20.GATES_COUNTED_IN_TALLY == 1 and s20.GATE_G1_REL_TOL == 0.20
        assert s20.INSTRUMENTS == ("EURUSD", "USDJPY", "GBPUSD", "AUDUSD") and s20.MIN_ROUND_TRIPS == 300
        assert (s20.HOLD_BARS, s20.ORDER_PROB, s20.REPORT_PERCENTILE, s20.PIP_POINTS) == (4, 0.5, 90, 10)
        assert s20.ENTRY_SESSIONS == ("Asian", "London", "Overlap", "NY", "Thin")

    def test_assumed_costs_are_the_study13a_figures_every_backtest_uses(self):
        for k in s20.INSTRUMENTS:
            assert s20.ASSUMED_RT_POINTS[k] == s17.RT_COST_POINTS[k]
        assert s20.PIP_POINTS == s17.PIP_POINTS

    def test_gate_registered_once(self):
        rows = list(csv.DictReader(open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8")))
        r = [x for x in rows if "Study 20" in x["study"]]
        assert len(r) == 1 and s20.GATES_COUNTED_IN_TALLY == 1          # frozen constant: what it WAS registered as
        assert r[0]["gates"] == "N/A"                                   # amendment 2026-12-16: never evaluated, not counted, not pass/fail

    def test_na_gate_is_not_counted_in_the_tally(self):
        import readme_counts
        rows = list(csv.DictReader(open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8")))
        assert readme_counts.count_gates() == sum(int(x["gates"]) for x in rows if x["gates"] != "N/A")

    def test_placeholder_still_refuses_so_it_can_never_run_elsewhere(self):
        assert s20.EXPECTED_SERVER == s20.SERVER_PLACEHOLDER
        with pytest.raises(s20.LiveAccountRefused, match="placeholder"):
            s20.assert_study20_account(FakeMT5(FakeClock(datetime(2026, 3, 2, tzinfo=UTC))))

    def test_not_runnable_note_is_generated_from_results_and_matches_the_file(self):
        txt = s20.render_not_runnable(REPO)
        for needle in ("NOT RUNNABLE", "prop-firm", "N/A", "simulated", "retail broker demo account", "re-run the Study 13a cost audit",
                       "Study 17", "Study 18", "DJI30", "EURUSD", "cost-independent"):
            assert needle in txt
        assert open(os.path.join(REPO, "results", "study20", "FINDINGS.md"), encoding="utf-8").read().replace("\r\n", "\n") == txt


# =========================================================================== fake broker ===============
Acct = namedtuple("Acct", "trade_mode server login margin_mode balance")
SymInfo = namedtuple("SymInfo", "point trade_tick_value trade_tick_size volume_min visible filling_mode")
Tick = namedtuple("Tick", "bid ask time time_msc")
Result = namedtuple("Result", "retcode order deal price volume comment")
Deal = namedtuple("Deal", "ticket order position_id type entry volume price commission swap time time_msc")
Pos = namedtuple("Pos", "ticket symbol type volume price_open time magic")


class FakeClock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += timedelta(seconds=s)


class FakeMT5:
    ACCOUNT_TRADE_MODE_DEMO, ACCOUNT_TRADE_MODE_REAL = 0, 2
    ACCOUNT_MARGIN_MODE_RETAIL_NETTING, ACCOUNT_MARGIN_MODE_RETAIL_HEDGING = 0, 2
    TRADE_ACTION_DEAL, ORDER_TYPE_BUY, ORDER_TYPE_SELL, ORDER_TIME_GTC = 1, 0, 1, 0
    ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = 0, 1, 2
    TRADE_RETCODE_DONE, TIMEFRAME_H1 = 10009, 16385

    def __init__(self, clock, server="Broker-Demo", trade_mode=0, margin_mode=2, spread_pips=0.8, offset=3, commission_entry=-0.05):
        self.clock, self.server, self.trade_mode, self.margin_mode = clock, server, trade_mode, margin_mode
        self.spread, self.offset, self.comm = spread_pips * 1e-4, offset, commission_entry
        self.mid, self.tick_lag_s, self.sends, self.fail_next, self.extra_slip = 1.1, 0.2, 0, 0, 0.0
        self.deals, self.positions, self._tk = {}, {}, 1000

    def _srv_epoch(self, t):
        return int(t.timestamp()) + self.offset * 3600

    def account_info(self):
        return Acct(self.trade_mode, self.server, 123, self.margin_mode, 10000.0)

    def symbol_info(self, s):
        return SymInfo(1e-5, 1.0, 1e-5, 0.01, True, 1)

    def symbol_select(self, s, v):
        return True

    def symbol_info_tick(self, s):
        t = self.clock() - timedelta(seconds=self.tick_lag_s)
        return Tick(self.mid - self.spread / 2, self.mid + self.spread / 2, self._srv_epoch(t), self._srv_epoch(t) * 1000 + t.microsecond // 1000)

    def copy_rates_from_pos(self, s, tf, k, n):
        h = self.clock().replace(minute=0, second=0, microsecond=0) - timedelta(hours=k)
        return np.array([(self._srv_epoch(h), self.mid - self.spread / 2)], dtype=[("time", "i8"), ("open", "f8")])

    def order_send(self, req):
        self.sends += 1
        self.clock.sleep(0.15)
        if self.fail_next > 0:
            self.fail_next -= 1
            return Result(10006, 0, 0, 0.0, 0.0, "rejected")
        self._tk += 1
        t = self.clock()
        buy = req["type"] == self.ORDER_TYPE_BUY
        price = (self.mid + self.spread / 2 if buy else self.mid - self.spread / 2) + (self.extra_slip if buy else -self.extra_slip)
        if "position" in req:
            pid = req["position"]
            del self.positions[pid]
            entry_flag, comm = 1, 0.0
        else:
            pid = self._tk
            self.positions[pid] = Pos(pid, req["symbol"], 0 if buy else 1, req["volume"], price, self._srv_epoch(t), req["magic"])
            entry_flag, comm = 0, self.comm
        d = Deal(self._tk, self._tk, pid, 0 if buy else 1, entry_flag, req["volume"], price, comm, 0.0, self._srv_epoch(t), self._srv_epoch(t) * 1000)
        self.deals[d.ticket] = d
        return Result(self.TRADE_RETCODE_DONE, self._tk, d.ticket, price, req["volume"], "ok")

    def history_deals_get(self, ticket=None, position=None):
        if ticket is not None:
            return (self.deals[ticket],) if ticket in self.deals else ()
        return tuple(d for d in self.deals.values() if d.position_id == position)

    def positions_get(self, ticket=None, symbol=None):
        if ticket is not None:
            return (self.positions[ticket],) if ticket in self.positions else None
        return tuple(self.positions.values())

    def last_error(self):
        return (0, "ok")


def _ctx(tmp_path, start=datetime(2026, 3, 2, 5, 0, 0, tzinfo=UTC), **kw):
    clock = FakeClock(start)
    mt5 = FakeMT5(clock, **kw)
    ctx = s20.Ctx(mt5=mt5, store=s20.Store(str(tmp_path)), offset_hours=3, sleep=clock.sleep, clock=clock)
    for s in s20.INSTRUMENTS:
        s20.load_symbol_info(ctx, s)
    return ctx, clock, mt5


@pytest.fixture
def server_ok(monkeypatch):
    monkeypatch.setattr(s20, "EXPECTED_SERVER", "Broker-Demo")


# =========================================================================== guard ====================
class TestGuard:
    def test_placeholder_refuses_even_on_a_demo_account(self):
        m = FakeMT5(FakeClock(datetime(2026, 3, 2, tzinfo=UTC)))
        with pytest.raises(s20.LiveAccountRefused, match="placeholder"):
            s20.assert_study20_account(m)

    def test_real_account_refused(self, server_ok):
        with pytest.raises(s20.LiveAccountRefused):
            s20.assert_study20_account(FakeMT5(FakeClock(datetime(2026, 3, 2, tzinfo=UTC)), trade_mode=2))

    @pytest.mark.parametrize("srv", ["MetaQuotes-Demo", "FundingPips-Demo", "", "broker-demo"])
    def test_other_servers_refused(self, server_ok, srv):
        with pytest.raises(s20.LiveAccountRefused, match="not the Study 13a"):
            s20.assert_study20_account(FakeMT5(FakeClock(datetime(2026, 3, 2, tzinfo=UTC)), server=srv))

    def test_netting_account_refused(self, server_ok):
        with pytest.raises(s20.LiveAccountRefused, match="hedging"):
            s20.assert_study20_account(FakeMT5(FakeClock(datetime(2026, 3, 2, tzinfo=UTC)), margin_mode=0))

    def test_correct_account_passes(self, server_ok):
        assert s20.assert_study20_account(FakeMT5(FakeClock(datetime(2026, 3, 2, tzinfo=UTC)))).server == "Broker-Demo"

    def test_order_chokepoint_reasserts_guard_and_sends_nothing_when_refused(self, monkeypatch):
        m = FakeMT5(FakeClock(datetime(2026, 3, 2, tzinfo=UTC)), trade_mode=2)
        monkeypatch.setattr(s20, "EXPECTED_SERVER", "Broker-Demo")
        with pytest.raises(s20.LiveAccountRefused):
            s20._order_send(m, {"x": 1})
        assert m.sends == 0

    def test_no_bypass_flag_env_var_or_second_order_path(self):
        src = open(os.path.join(REPO, "src", "study20_exec_audit.py"), encoding="utf-8").read()
        body = src[src.index(IMPL_MARK):]
        assert "os.environ" not in src and "getenv" not in src
        assert body.count(".order_send(") == 1                      # only inside _order_send
        flags = [ln for ln in body.splitlines() if "add_argument(" in ln]
        assert len(flags) == 3 and all(("--check_only" in f or "--report" in f or "--note" in f) for f in flags)


# =========================================================================== schedule ================
class TestSchedule:
    def test_draw_is_deterministic_and_has_the_preset_probability(self):
        t0 = datetime(2026, 1, 5, tzinfo=UTC)
        draws = [s20.bar_draw("EURUSD", t0 + timedelta(hours=i)) for i in range(6000)]
        assert draws == [s20.bar_draw("EURUSD", t0 + timedelta(hours=i)) for i in range(6000)]
        assert abs(np.mean([d[0] for d in draws]) - s20.ORDER_PROB) < 0.025
        assert abs(np.mean([d[1] for d in draws]) - 0.0) < 0.05
        assert any(s20.bar_draw("EURUSD", t0 + timedelta(hours=i)) != s20.bar_draw("USDJPY", t0 + timedelta(hours=i)) for i in range(50))   # per-instrument draws

    def test_instrument_order_is_a_seeded_permutation_with_no_fixed_last(self):
        t0 = datetime(2026, 1, 5, tzinfo=UTC)
        orders = [s20.instrument_order(t0 + timedelta(hours=i)) for i in range(400)]
        assert all(sorted(o) == sorted(s20.INSTRUMENTS) for o in orders)
        assert orders == [s20.instrument_order(t0 + timedelta(hours=i)) for i in range(400)]
        assert {o[-1] for o in orders} == set(s20.INSTRUMENTS)

    def test_entry_eligibility(self):
        mon = datetime(2026, 3, 2)           # a Monday, server clock
        e = lambda d, h: s20.entry_allowed(d.replace(hour=h))      # noqa: E731
        assert e(mon, 0) == (False, "session_rollover")
        assert e(mon, 1)[0] and e(mon, 8)[0] and e(mon, 13)[0] and e(mon, 17)[0] and e(mon, 20)[0] and e(mon, 23)[0]
        fri = datetime(2026, 3, 6)
        assert e(fri, 19)[0] and e(fri, 20) == (False, "friday_late") and e(fri, 23) == (False, "friday_late")
        assert e(datetime(2026, 3, 7), 10) == (False, "weekend") and e(datetime(2026, 3, 8), 10) == (False, "weekend")

    def test_exit_due_four_bars_later(self):
        t = datetime(2026, 3, 2, 8, tzinfo=UTC)
        assert s20.due_time(t) == t + timedelta(hours=4)


# =========================================================================== cost definition =========
class TestCostDefinition:
    def test_slippage_sign(self):
        assert s20.slip_pips(1, 1.10008, 1.10000, 1e-4) == pytest.approx(0.8)        # buy filled above the reference: a cost
        assert s20.slip_pips(-1, 1.09992, 1.10000, 1e-4) == pytest.approx(0.8)       # sell filled below: a cost
        assert s20.slip_pips(1, 1.09999, 1.10000, 1e-4) == pytest.approx(-0.1)

    def test_commission_summed_over_every_deal_not_just_nonzero(self):
        Dl = namedtuple("Dl", "position_id type volume commission swap")
        deals = [Dl(7, 0, 0.01, -0.05, 0.0), Dl(7, 1, 0.01, 0.0, 0.0)]
        entry = {"order_uid": "EURUSD|x", "instrument": "EURUSD", "side": 1, "position_id": 7, "fill_volume": 0.01, "slip_vs_bar_open_pips": 0.8,
                 "delay_after_bar_open_s": 0.3, "bar_open_utc": "2026-03-02T05:00:00.000Z", "bar_open_server": "2026-03-02T08:00:00.000Z", "session": "London",
                 "bar_open_price": 1.1, "fill_price": 1.10008, "spread_pips": 0.8, "slip_vs_quote_pips": 0.0, "send_to_result_s": 0.1, "recovered": None}
        exit_ = dict(entry, order_uid="EURUSD|x|exit", slip_vs_bar_open_pips=0.0, delay_after_bar_open_s=0.4, bar_open_utc="2026-03-02T09:00:00.000Z",
                     bar_open_server="2026-03-02T12:00:00.000Z", session="London")
        r = s20.rt_row(entry, exit_, deals, 1.0, 1e-5, 1e-4)
        assert r["commission_pips"] == pytest.approx(0.5)             # $0.05 on 0.01 lot = 0.5 pip: a round-trip charge booked on the entry leg
        assert r["all_in_cost_pips"] == pytest.approx(0.8 + 0.0 + 0.5) and r["valid_for_gate"] == 1
        late = dict(exit_, delay_after_bar_open_s=s20.MAX_EXIT_DELAY_S + 1)
        assert s20.rt_row(entry, late, deals, 1.0, 1e-5, 1e-4)["valid_for_gate"] == 0
        part = dict(exit_, fill_volume=0.005)
        assert s20.rt_row(entry, part, deals, 1.0, 1e-5, 1e-4)["valid_for_gate"] == 0

    def test_swap_reported_separately_from_all_in(self):
        Dl = namedtuple("Dl", "position_id type volume commission swap")
        deals = [Dl(7, 0, 0.01, -0.05, 0.0), Dl(7, 1, 0.01, 0.0, -0.02)]
        sw, pips = s20.swap_cost_pips(deals, 0.01, 1.0, 1e-5, 1e-4)
        assert sw == pytest.approx(-0.02) and pips == pytest.approx(0.2)     # a $0.02 charge on 0.01 lot = 0.2 pip cost


# =========================================================================== simulated runs ==========
def _small(monkeypatch, n=4):
    monkeypatch.setattr(s20, "MIN_ROUND_TRIPS", n)


def _run(ctx, hours=200):
    s20.run_loop(ctx, max_hours=hours)


class TestSimulation:
    def test_costs_exits_and_stop(self, tmp_path, monkeypatch, server_ok):
        _small(monkeypatch, 4)
        ctx, clock, mt5 = _ctx(tmp_path)
        s20.resume_state(ctx)
        _run(ctx)
        rts = ctx.store.read("roundtrips")
        v = rts[rts.valid_for_gate == 1]
        for sym in s20.INSTRUMENTS:
            assert (v.instrument == sym).sum() == 4                   # stopped at the pre-set count, not beyond
        # constant market, 0.8 pip spread, 0.5 pip commission: all-in is the spread plus the commission, for both directions
        assert np.allclose(v.all_in_cost_pips.astype(float), 0.8 + 0.5, atol=1e-6)
        for r in v.itertuples():
            assert (s20.parse_iso(r.exit_bar_utc) - s20.parse_iso(r.entry_bar_utc)) == timedelta(hours=4)
            assert r.entry_session in s20.ENTRY_SESSIONS and r.entry_delay_s < s20.MAX_ENTRY_DELAY_S
        orders = ctx.store.read("orders")
        assert orders.role.value_counts().to_dict() == {"entry": len(v), "exit": len(v)}
        assert mt5.positions_get() == () and s20.all_done(ctx)
        assert ctx.store.read("events").event.isin(["not_selected", "sent", "sample_complete", "cap_reached", "not_eligible", "late"]).all()

    def test_late_start_logs_late_and_sends_nothing(self, tmp_path, monkeypatch, server_ok):
        _small(monkeypatch, 4)
        bar = next(b for b in (datetime(2026, 3, 2, 5, tzinfo=UTC) + timedelta(hours=i) for i in range(40))
                   if any(s20.bar_draw(s, b)[0] for s in s20.INSTRUMENTS) and s20.entry_allowed((b + timedelta(hours=3)).replace(tzinfo=None))[0])
        ctx, clock, mt5 = _ctx(tmp_path, start=bar + timedelta(seconds=30))           # process restarted 30 s after the bar open
        s20.resume_state(ctx)
        s20.process_hour(ctx, bar)
        ev = ctx.store.read("events")
        assert mt5.sends == 0 and (ev.event == "late").any() and set(ev.event) <= {"not_selected", "late"}

    def test_stale_tick_is_not_traded(self, tmp_path, monkeypatch, server_ok):
        ctx, clock, mt5 = _ctx(tmp_path)
        mt5.tick_lag_s = s20.MAX_TICK_AGE_S + 3
        s20.resume_state(ctx)
        bar = datetime(2026, 3, 2, 5, 0, tzinfo=UTC)
        t = next(b for b in (bar + timedelta(hours=i) for i in range(40))
                 if all(s20.bar_draw("EURUSD", b)[0] for _ in [0]) and s20.entry_allowed((b + timedelta(hours=3)).replace(tzinfo=None))[0])
        clock.t = t + timedelta(seconds=0.5)
        assert s20.try_entry(ctx, "EURUSD", t) == "stale_tick" and mt5.sends == 0

    def test_open_position_cap(self, tmp_path, monkeypatch, server_ok):
        ctx, clock, mt5 = _ctx(tmp_path)
        s20.resume_state(ctx)
        ctx.open_pos["EURUSD"] = [{"order_uid": f"u{i}"} for i in range(s20.MAX_OPEN_PER_INSTRUMENT)]
        t = next(b for b in (datetime(2026, 3, 2, 5, tzinfo=UTC) + timedelta(hours=i) for i in range(40))
                 if s20.bar_draw("EURUSD", b)[0] and s20.entry_allowed((b + timedelta(hours=3)).replace(tzinfo=None))[0])
        clock.t = t + timedelta(seconds=0.5)
        assert s20.try_entry(ctx, "EURUSD", t) == "cap_reached" and mt5.sends == 0

    def test_rejected_entry_is_logged_and_never_retried(self, tmp_path, server_ok):
        ctx, clock, mt5 = _ctx(tmp_path)
        s20.resume_state(ctx)
        t = next(b for b in (datetime(2026, 3, 2, 5, tzinfo=UTC) + timedelta(hours=i) for i in range(40))
                 if s20.bar_draw("EURUSD", b)[0] and s20.entry_allowed((b + timedelta(hours=3)).replace(tzinfo=None))[0])
        clock.t = t + timedelta(seconds=0.5)
        mt5.fail_next = 1
        assert s20.try_entry(ctx, "EURUSD", t) == "rejected"
        assert s20.try_entry(ctx, "EURUSD", t) == "handled" and mt5.sends == 1 and not ctx.open_pos.get("EURUSD")

    def test_exit_retries_until_filled_and_is_flagged_late(self, tmp_path, server_ok):
        ctx, clock, mt5 = _ctx(tmp_path)
        s20.resume_state(ctx)
        t = next(b for b in (datetime(2026, 3, 2, 5, tzinfo=UTC) + timedelta(hours=i) for i in range(40))
                 if s20.bar_draw("EURUSD", b)[0] and s20.entry_allowed((b + timedelta(hours=3)).replace(tzinfo=None))[0])
        clock.t = t + timedelta(seconds=0.5)
        assert s20.try_entry(ctx, "EURUSD", t) == "filled"
        clock.t = s20.due_time(t) + timedelta(seconds=0.5)
        mt5.fail_next = 3                                          # three rejected exits (5 s apart) before one fills
        assert s20.do_exit(ctx, "EURUSD", ctx.open_pos["EURUSD"][0])
        rt = ctx.store.read("roundtrips").iloc[0]
        assert rt.valid_for_gate == 0 and rt.exit_delay_s > s20.MAX_EXIT_DELAY_S      # 15 s late: kept but not gate-valid
        assert (ctx.store.read("orders").status == "rejected").sum() == 3

    def test_every_order_goes_through_the_guard(self, tmp_path, monkeypatch, server_ok):
        _small(monkeypatch, 2)
        ctx, clock, mt5 = _ctx(tmp_path)
        s20.resume_state(ctx)
        seen = []
        real = s20.assert_study20_account
        monkeypatch.setattr(s20, "assert_study20_account", lambda m: (seen.append(1), real(m))[1])
        _run(ctx, 30)
        assert len(seen) >= mt5.sends > 0


class TestResume:
    def _final(self, ctx):
        o, r = ctx.store.read("orders"), ctx.store.read("roundtrips")
        return (sorted(zip(o.order_uid, o.role, o.status)), sorted(zip(r.rt_uid, r.valid_for_gate.astype(int), r.all_in_cost_pips.round(6))))

    def test_resumed_run_equals_uninterrupted(self, tmp_path, monkeypatch, server_ok):
        _small(monkeypatch, 4)
        a, _, _ = _ctx(tmp_path / "full")
        s20.resume_state(a)
        _run(a)
        full = self._final(a)

        b, clock, mt5 = _ctx(tmp_path / "crash")
        s20.resume_state(b)
        real_append, n = b.store.append, {"rt": 0}

        def crashing(name, row):                         # die after the 3rd exit order was logged, before its round-trip row
            if name == "roundtrips":
                n["rt"] += 1
                if n["rt"] == 3:
                    raise RuntimeError("simulated crash")
            return real_append(name, row)
        b.store.append = crashing
        with pytest.raises(RuntimeError):
            _run(b)
        # restart: a new process, same CSVs, same broker
        c = s20.Ctx(mt5=mt5, store=s20.Store(str(tmp_path / "crash")), offset_hours=3, sleep=clock.sleep, clock=clock)
        for s in s20.INSTRUMENTS:
            s20.load_symbol_info(c, s)
        s20.resume_state(c)
        _run(c)
        resumed = self._final(c)
        assert len({u for u, _, _ in resumed[0]}) == len(resumed[0])               # no duplicated order uid
        assert resumed == full

    def test_resume_never_redecides_a_handled_bar(self, tmp_path, monkeypatch, server_ok):
        _small(monkeypatch, 4)
        ctx, clock, mt5 = _ctx(tmp_path)
        s20.resume_state(ctx)
        s20.process_hour(ctx, datetime(2026, 3, 2, 5, tzinfo=UTC))
        n_orders, n_events = len(ctx.store.read("orders")), len(ctx.store.read("events"))
        ctx2 = s20.Ctx(mt5=mt5, store=s20.Store(str(tmp_path)), offset_hours=3, sleep=clock.sleep, clock=clock)
        for s in s20.INSTRUMENTS:
            s20.load_symbol_info(ctx2, s)
        s20.resume_state(ctx2)
        s20.process_hour(ctx2, datetime(2026, 3, 2, 5, tzinfo=UTC))
        assert len(ctx2.store.read("orders")) == n_orders and len(ctx2.store.read("events")) == n_events

    def test_orphan_position_is_recovered_but_never_gate_valid(self, tmp_path, monkeypatch, server_ok):
        _small(monkeypatch, 4)
        ctx, clock, mt5 = _ctx(tmp_path)
        mt5.positions[555] = Pos(555, "EURUSD", 0, 0.01, 1.1, mt5._srv_epoch(clock()), s20.MAGIC)      # sent, row lost in a crash
        mt5.deals[555] = Deal(555, 555, 555, 0, 0, 0.01, 1.1, -0.05, 0.0, 0, 0)
        s20.resume_state(ctx)
        assert len(ctx.open_pos["EURUSD"]) == 1 and ctx.store.read("orders").recovered.iloc[0] == 1
        clock.t += timedelta(hours=5)
        s20.process_hour(ctx, s20.floor_hour(clock()))
        rts = ctx.store.read("roundtrips")
        assert len(rts) >= 1 and (rts[rts.position_id == 555].valid_for_gate == 0).all()


# =========================================================================== gate and report ===========
def _rts(median_by_sym, n=300, spread=0.0):
    rows = []
    for s, med in median_by_sym.items():
        for i in range(n):
            rows.append({"rt_uid": f"{s}{i}", "instrument": s, "all_in_cost_pips": med + (i % 3 - 1) * spread, "valid_for_gate": 1,
                         "entry_session": "London", "exit_in_rollover": 0, **{c: 0.1 for c in ("entry_slip_pips", "exit_slip_pips", "commission_pips", "entry_spread_pips",
                         "exit_spread_pips", "entry_slip_quote_pips", "exit_slip_quote_pips", "entry_latency_s", "exit_latency_s", "swap_cost_pips", "all_in_plus_swap_pips")}})
    return pd.DataFrame(rows)


class TestGateAndReport:
    A = {k: v / 10 for k, v in s20.ASSUMED_RT_POINTS.items()}

    def test_g1_pass_within_20_percent(self):
        ev = s20.evaluate_g1(_rts({k: a * 1.19 for k, a in self.A.items()}))
        assert ev["verdict"] == "PASS" and all(p["pass"] for p in ev["per_instrument"].values())
        assert s20.evaluate_g1(_rts({k: a * 0.81 for k, a in self.A.items()}))["verdict"] == "PASS"

    def test_g1_fails_if_one_instrument_is_outside_either_way(self):
        hi = {k: a for k, a in self.A.items()}
        hi["USDJPY"] = self.A["USDJPY"] * 1.25
        assert s20.evaluate_g1(_rts(hi))["verdict"] == "FAIL"
        lo = {k: a for k, a in self.A.items()}
        lo["GBPUSD"] = self.A["GBPUSD"] * 0.75
        ev = s20.evaluate_g1(_rts(lo))
        assert ev["verdict"] == "FAIL" and not ev["per_instrument"]["GBPUSD"]["pass"]

    def test_insufficient_sample_gives_no_verdict(self):
        r = _rts({k: a for k, a in self.A.items()})
        r = r[~((r.instrument == "AUDUSD") & (r.index % 300 > 298))]            # one instrument 299 valid
        ev = s20.evaluate_g1(r)
        assert ev["verdict"] == s20.INSUFFICIENT_SAMPLE and ev["per_instrument"]["AUDUSD"]["insufficient"] and not ev["per_instrument"]["AUDUSD"]["pass"]

    def test_invalid_round_trips_do_not_count(self):
        r = _rts({k: a for k, a in self.A.items()})
        r.loc[r.instrument == "EURUSD", "valid_for_gate"] = 0
        assert s20.evaluate_g1(r)["per_instrument"]["EURUSD"]["n_valid"] == 0

    def test_strengthened_verdicts_only_when_realized_exceeds_assumed(self):
        over = s20.evaluate_g1(_rts({k: a * 1.5 for k, a in self.A.items()}))
        names = dict(s20.strengthened_verdicts(over))
        assert any("H1 directional" in k for k in names) and any("Study 17" in k for k in names) and any("Study 18" in k for k in names)
        under = s20.evaluate_g1(_rts({k: a * 0.5 for k, a in self.A.items()}))
        assert s20.strengthened_verdicts(under) == []
        assert dict(s20.strengthened_verdicts(s20.evaluate_g1(_rts({**self.A, "GBPUSD": self.A["GBPUSD"] * 2}))))["Study 17 candlestick patterns: KILLED (S1, S2, S3, S4 fail)"] == ["GBPUSD"]

    def test_render_has_the_required_statements_and_no_gate_verdict_when_empty(self):
        empty = s20.render(s20.build_report(pd.DataFrame(columns=s20.ORDER_FIELDS), pd.DataFrame(columns=s20.RT_FIELDS), pd.DataFrame(columns=s20.EVENT_FIELDS)))
        assert "LOWER BOUND" in empty and s20.INSUFFICIENT_SAMPLE in empty and "Not yet evaluable" in empty
        full = s20.render(s20.build_report(pd.DataFrame(columns=s20.ORDER_FIELDS), _rts({k: a * 1.5 for k, a in self.A.items()}), pd.DataFrame(columns=s20.EVENT_FIELDS)))
        assert "FAIL" in full and "strengthened" in full and "by entry session" in full and "| EURUSD | London | 300 |" in full

    def test_readme_status_before_and_after(self, tmp_path):
        assert "NOT RUNNABLE" in s20.readme_status(str(tmp_path))
        d = tmp_path / "results" / "study20"
        d.mkdir(parents=True)
        rep = s20.build_report(pd.DataFrame(columns=s20.ORDER_FIELDS), _rts({k: a * 1.5 for k, a in self.A.items()}), pd.DataFrame(columns=s20.EVENT_FIELDS))
        import json
        json.dump(rep, open(d / "results.json", "w"), default=float)
        st = s20.readme_status(str(tmp_path))
        assert "G1 FAIL" in st and "EURUSD" in st

    def test_demo_lower_bound_statement_is_in_findings_text(self):
        assert "LOWER BOUND" in s20.DEMO_LOWER_BOUND_STATEMENT and "live" in s20.DEMO_LOWER_BOUND_STATEMENT
