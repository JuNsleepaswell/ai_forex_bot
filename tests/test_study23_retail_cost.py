"""Study 23 (retail broker cost re-check): freeze test, account guard, clock and hour weights, spread mixture median, pip conversion,
decision rule C1 (pass / fail / incomplete), evaluation from measurement files, report rendering on the committed data."""
import csv
import datetime as dt
import os
import subprocess
import sys
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study23_retail_cost as s23  # noqa: E402

GATES_COMMIT = "af6d515"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"
D = dt.date


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study23_retail_cost.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study23_retail_cost.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        block = new[new.index(KEY):new.index(IMPL_MARK)]
        block = block[:block.rindex("# ====")]                      # the implementation header opens with a separator line
        assert n(old[old.index(KEY):]) == n(block)

    def test_rule_constants(self):
        assert s23.GATES == ("C1",) and s23.GATES_THAT_KILL == ("C1",) and s23.GATES_COUNTED_IN_TALLY == 1
        assert s23.GROSS_EDGE_PIPS == {"USDJPY": 0.533, "USDCAD": 0.750} and s23.GATED_PAIRS == ("USDJPY", "USDCAD")
        assert (s23.REQUIRED_SERVER, s23.REQUIRED_TRADE_MODE, s23.REQUIRED_MARGIN_MODE) == ("FusionMarkets-Demo", 0, 2)
        assert s23.MIN_TRADING_DAYS == 10 and s23.N_ROUND_TRIPS == 3 and s23.MIN_SUCCESSFUL_ROUND_TRIPS == 3

    def test_gross_edges_equal_the_committed_study18_results(self):
        r = pd.read_json(os.path.join(REPO, "results", "study18", "results.json"), typ="series")
        txt = open(os.path.join(REPO, "results", "study18", "FINDINGS.md"), encoding="utf-8").read()
        for p, e in s23.GROSS_EDGE_PIPS.items():
            assert f"| {p} | " in txt and f"{e:+.3f}" in txt
        assert r is not None

    def test_registered_once_with_one_gate(self):
        rows = list(csv.DictReader(open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8")))
        r = [x for x in rows if x["study"].startswith("Study 23")]
        assert len(r) == 1 and int(r[0]["gates"]) == s23.GATES_COUNTED_IN_TALLY == 1

    def test_no_login_in_source(self):
        txt = open(os.path.join(REPO, "src", "study23_retail_cost.py"), encoding="utf-8").read()
        assert "acct.login" not in txt and ".login" not in txt


class TestGuard:
    def ok(self, **kw):
        a = dict(server="FusionMarkets-Demo", trade_mode=0, margin_mode=2)
        a.update(kw)
        return NS(**a)

    def test_accepts_the_demo_hedging_account(self):
        assert s23.guard_problems(self.ok()) == []

    @pytest.mark.parametrize("kw", [{"server": "MetaQuotes-Demo"}, {"trade_mode": 2}, {"trade_mode": 1}, {"margin_mode": 0}, {"margin_mode": 1}])
    def test_rejects_each_violation(self, kw):
        assert len(s23.guard_problems(self.ok(**kw))) == 1

    def test_rejects_missing_account(self):
        assert s23.guard_problems(None)

    def test_require_guard_raises_and_never_returns_the_login(self):
        class M:
            @staticmethod
            def account_info():
                return NS(server="FusionMarkets-Demo", trade_mode=0, margin_mode=2, currency="USD", leverage=500, login=123456)
        out = s23.require_guard(M)
        assert "login" not in out and "123456" not in str(out)

        class Bad:
            @staticmethod
            def account_info():
                return NS(server="FusionMarkets-Live", trade_mode=2, margin_mode=2)
        with pytest.raises(RuntimeError, match="ACCOUNT GUARD"):
            s23.require_guard(Bad)

    def test_probe_refuses_when_algo_trading_is_off(self):
        class M:
            @staticmethod
            def terminal_info():
                return NS(trade_allowed=False)
        with pytest.raises(RuntimeError, match="algorithmic trading is disabled"):
            s23.commission_probe(M)


class TestClockAndHours:
    def test_server_offsets(self):
        assert s23.server_offset_hours(D(2018, 7, 10)) == 3 and s23.server_offset_hours(D(2018, 1, 10)) == 2
        assert s23.server_offset_hours(D(2018, 3, 15)) == 3          # US DST on, EU DST off: Eastern+7 -> UTC+3
        assert s23.server_offset_hours(D(2023, 3, 15)) == 2          # after the switch the EU rule applies
        assert s23.server_offset_hours(D(2023, 7, 15)) == 3

    def test_server_to_utc(self):
        u = s23.server_to_utc(pd.Series(pd.to_datetime(["2023-07-15 10:00", "2023-01-10 10:00"])))
        assert list(u) == [pd.Timestamp("2023-07-15 07:00"), pd.Timestamp("2023-01-10 08:00")]

    def test_hour_weights_split_entry_and_exit_equally(self):
        e = pd.Series(pd.to_datetime(["2023-01-10 08:00", "2023-01-10 08:30"]))
        x = pd.Series(pd.to_datetime(["2023-01-10 12:00", "2023-01-10 13:00"]))
        w = s23.hour_weights(e, x)
        assert w.sum() == pytest.approx(1) and w[8] == pytest.approx(0.5) and w[12] == pytest.approx(0.25) and w[13] == pytest.approx(0.25)

    def test_rollover_crossing(self):
        # winter: 17:00 New York = 22:00 UTC; summer: 21:00 UTC
        e = pd.Series(pd.to_datetime(["2023-01-10 20:00", "2023-01-10 23:00", "2023-07-10 19:00", "2023-07-10 21:30"]))
        x = pd.Series(pd.to_datetime(["2023-01-11 00:00", "2023-01-11 03:00", "2023-07-10 23:00", "2023-07-11 01:30"]))
        assert list(s23.crosses_rollover(e, x)) == [True, False, True, False]


class TestSpreadMixture:
    def hist(self):
        # hour 8: 100 ticks at 2 points; hour 20: 100 ticks at 10 points (one tick count each hour)
        return pd.DataFrame({"hour": [8, 20], "points": [2, 10], "n": [100, 100]})

    def test_weights_not_tick_counts_decide(self):
        h = pd.DataFrame({"hour": [8, 8, 20], "points": [2, 2, 10][:3], "n": [900, 100, 100]})
        h = pd.DataFrame({"hour": [8, 20], "points": [2, 10], "n": [1000, 10]})
        w = np.zeros(24)
        w[8], w[20] = 0.3, 0.7
        assert s23.weighted_quantile_points(h, w)["points"] == 10.0
        w[8], w[20] = 0.7, 0.3
        assert s23.weighted_quantile_points(h, w)["points"] == 2.0

    def test_uncovered_weight_is_reported_and_renormalised(self):
        w = np.zeros(24)
        w[8], w[20], w[3] = 0.5, 0.25, 0.25            # hour 3 has no ticks
        r = s23.weighted_quantile_points(self.hist(), w)
        assert r["uncovered_weight"] == pytest.approx(0.25) and r["points"] == 2.0

    def test_no_ticks_gives_none(self):
        w = np.full(24, 1 / 24)
        empty = pd.DataFrame({"hour": [], "points": [], "n": []})
        assert s23.weighted_quantile_points(empty, w)["points"] is None

    def test_spread_hist_drops_weekends_and_crossed_quotes(self):
        df = pd.DataFrame({"time_utc": pd.to_datetime(["2026-12-16 08:00", "2026-12-19 08:00", "2026-12-16 08:01", "2026-12-16 09:00"]),
                           "spread_points": [2.0, 2.0, np.nan, 5.0]})
        h = s23.spread_hist(df)
        assert h["n"].sum() == 2 and set(h["hour"]) == {8, 9}


class TestPipsAndDecision:
    def test_pip_values(self):
        assert s23.pip_value_usd_per_lot("EURUSD", 1.07) == pytest.approx(10.0)
        assert s23.pip_value_usd_per_lot("USDJPY", 160.0) == pytest.approx(6.25)       # 1000 JPY / 160
        assert s23.pip_value_usd_per_lot("USDCAD", 1.40) == pytest.approx(10 / 1.40)

    def test_commission_in_pips_uses_the_smaller_usd_base_pip_value(self):
        # $6 per lot round trip: EURUSD 0.6 pip, USDJPY at 160 -> 6 / 6.25 = 0.96 pip
        assert s23.commission_pips(6.0, "EURUSD", 1.07) == pytest.approx(0.6)
        assert s23.commission_pips(6.0, "USDJPY", 160.0) == pytest.approx(0.96)

    def test_c1_fail_when_both_at_or_above_edge(self):
        d = s23.decide({"USDJPY": 0.533, "USDCAD": 0.9})
        assert d["c1"] == "FAIL" and not d["per_pair"]["USDJPY"]["pass"]               # equal cost fails

    def test_c1_pass_when_one_pair_clears(self):
        d = s23.decide({"USDJPY": 0.9, "USDCAD": 0.74})
        assert d["c1"] == "PASS" and d["per_pair"]["USDCAD"]["margin"] == pytest.approx(0.01) and d["per_pair"]["USDCAD"]["pass"]

    def test_c1_incomplete_when_a_pair_is_unmeasured_even_if_the_other_passes(self):
        assert s23.decide({"USDJPY": 0.1, "USDCAD": None})["c1"] == "INCOMPLETE"
        assert s23.decide({})["c1"] == "INCOMPLETE"


class TestEvaluate:
    def syms(self, days):
        return {p: {"trading_days": days, "rate_mid": 150.0 if p == "USDJPY" else 1.4} for p in s23.ALL_SYMBOLS}

    def test_too_few_days_is_incomplete(self):
        ev = s23.evaluate({"symbols": self.syms(1)}, {}, {}, {})
        assert ev["decision"]["c1"] == "INCOMPLETE" and any("fewer than 10" in n for n in ev["notes"])

    def test_missing_measurements_is_incomplete_not_a_pass_or_fail(self):
        assert s23.evaluate({}, {}, {}, {})["decision"]["c1"] == "INCOMPLETE"

    def test_failed_reproduction_is_incomplete(self, tmp_path, monkeypatch):
        monkeypatch.setattr(s23, "REPO", str(tmp_path))
        os.makedirs(tmp_path / s23.OUT_DIR)
        for p in s23.GATED_PAIRS:
            pd.DataFrame({"hour": [8], "points": [3], "n": [10]}).to_csv(tmp_path / s23.OUT_DIR / f"spread_hist_{p}.csv", index=False)
        st = {p: {"hour_weights": [1.0 if h == 8 else 0.0 for h in range(24)]} for p in s23.GATED_PAIRS}
        comm = {p: {"n_ok": 3, "commission_per_lot_median": 6.0} for p in s23.GATED_PAIRS}
        bad = {p: {"reproduced": False} for p in s23.GATED_PAIRS}
        low = {p: {"n_ok": 3, "commission_per_lot_median": 1.0} for p in s23.GATED_PAIRS}      # below both edges: the bound does not decide
        assert s23.evaluate({"symbols": self.syms(12)}, low, st, bad)["decision"]["c1"] == "INCOMPLETE"
        good = {p: {"reproduced": True} for p in s23.GATED_PAIRS}
        ev = s23.evaluate({"symbols": self.syms(12)}, comm, st, good)
        # spread 3 points = 0.3 pip; commission $6/lot: USDJPY 6/(1000/150)=0.9 pip, USDCAD 6/(10/1.4)=0.84 pip
        assert ev["decision"]["per_pair"]["USDJPY"]["all_in"] == pytest.approx(0.3 + 0.9)
        assert ev["decision"]["per_pair"]["USDCAD"]["all_in"] == pytest.approx(0.3 + 0.84)
        assert ev["decision"]["c1"] == "FAIL"

    def test_two_of_three_round_trips_is_unmeasured(self, tmp_path, monkeypatch):
        monkeypatch.setattr(s23, "REPO", str(tmp_path))
        os.makedirs(tmp_path / s23.OUT_DIR)
        for p in s23.GATED_PAIRS:
            pd.DataFrame({"hour": [8], "points": [3], "n": [10]}).to_csv(tmp_path / s23.OUT_DIR / f"spread_hist_{p}.csv", index=False)
        st = {p: {"hour_weights": [1.0 if h == 8 else 0.0 for h in range(24)]} for p in s23.GATED_PAIRS}
        comm = {p: {"n_ok": 2, "commission_per_lot_median": 0.0} for p in s23.GATED_PAIRS}
        ok = {p: {"reproduced": True} for p in s23.GATED_PAIRS}
        assert s23.evaluate({"symbols": self.syms(12)}, comm, st, ok)["decision"]["c1"] == "INCOMPLETE"


class TestRecost:
    def test_reproduction_tolerance(self):
        mk = lambda n, e: [pd.DataFrame({"gross_pips": np.full(n, e)})] * 5  # noqa: E731
        assert s23.reproduction({"USDJPY": mk(19672, 0.5334)})["USDJPY"]["reproduced"]
        assert not s23.reproduction({"USDJPY": mk(19000, 0.5334)})["USDJPY"]["reproduced"]
        assert not s23.reproduction({"USDJPY": mk(19672, 0.60)})["USDJPY"]["reproduced"]


class TestReport:
    def test_render_and_status_on_committed_data(self):
        meas, comm, st = s23.load_json("measurements.json"), s23.load_json("commission.json"), s23.load_json("study18_repro.json")
        ev = s23.evaluate(meas, comm, st.get("hours", {}), st.get("repro", {}))
        txt = s23.render(meas, comm, st.get("hours", {}), st.get("repro", {}), ev)
        assert "C1" in txt and "Fusion Markets demo account" in txt and "MetaQuotes-Demo bar data" in txt and "Demo pricing may differ from live" in txt
        assert "login" not in txt.lower().replace("the login number is not recorded", "")
        assert s23.readme_status(REPO).startswith("Study 23")


class TestCommissionBound:
    def test_commission_at_or_above_edge_fails_the_pair_without_any_spread(self):
        d = s23.decide({}, commission={"USDJPY": 0.533, "USDCAD": 0.6})
        assert d["per_pair"]["USDJPY"]["decided_by"] == "commission bound" and not d["per_pair"]["USDJPY"]["pass"]
        assert d["c1"] == "INCOMPLETE" and d["per_pair"]["USDCAD"] is None        # 0.6 < 0.75: still undecided, never assumed

    def test_both_bounded_is_a_closing_fail(self):
        assert s23.decide({}, commission={"USDJPY": 0.9, "USDCAD": 0.8})["c1"] == "FAIL"

    def test_bound_does_not_override_a_measured_all_in_cost(self):
        d = s23.decide({"USDJPY": 0.4, "USDCAD": 0.5}, commission={"USDJPY": 0.1, "USDCAD": 0.1})
        assert d["c1"] == "PASS" and d["per_pair"]["USDJPY"]["decided_by"] == "all-in cost"

    def test_evaluate_reports_max_margin_without_ticks(self):
        full = {"n_ticks": 0, "first_utc": "NaT", "last_utc": "NaT", "d1_bars_in_window": 0, "session_weighted_median_points": None,
                "overall_median_points": None, "p90_points": None, "swap_long": 0.0, "swap_short": 0.0, "swap_mode": 1}
        syms = {p: {**full, "trading_days": 0, "rate_mid": 150.0 if p == "USDJPY" else 1.4} for p in s23.ALL_SYMBOLS}
        comm = {"USDJPY": {"n_ok": 3, "commission_per_lot_median": 6.0, "trips": []}, "USDCAD": {"n_ok": 3, "commission_per_lot_median": 3.0, "trips": []}}
        ev = s23.evaluate({"symbols": syms}, comm, {}, {})
        assert ev["parts"]["USDJPY"]["commission_pips"] == pytest.approx(0.9) and ev["decision"]["per_pair"]["USDJPY"]["decided_by"] == "commission bound"
        assert ev["parts"]["USDCAD"]["max_margin_pips"] == pytest.approx(0.75 - 3.0 / (10 / 1.4)) and ev["decision"]["c1"] == "INCOMPLETE"
        txt = s23.render({"symbols": syms}, comm, {}, {}, ev)
        assert "Logical bound" in txt and "commission bound" in txt


# --- Bug #28: a timed-out order may fill late -------------------------------------------------------------------------------
import order_state  # noqa: E402


class LateFillBroker:
    """order_send returns 10012 (timeout); the position only appears after `fill_after` polls of positions_get."""
    TRADE_ACTION_DEAL, ORDER_TYPE_BUY, ORDER_TYPE_SELL, POSITION_TYPE_BUY = 1, 0, 1, 0
    ORDER_TIME_GTC, ORDER_FILLING_IOC, TRADE_RETCODE_DONE, DEAL_ENTRY_IN = 0, 1, 10009, 0

    def __init__(self, fill_after=3, fills=True):
        self.polls, self.fill_after, self.fills, self.pos, self.sent = 0, fill_after, fills, [], []

    def order_send(self, req):
        self.sent.append(req)
        if req.get("position"):
            self.pos = [p for p in self.pos if p.ticket != req["position"]]
            return NS(retcode=10009)
        return NS(retcode=10012, comment="Request timeout", deal=0)

    def positions_get(self, symbol=None, ticket=None):
        self.polls += 1
        if self.fills and self.polls >= self.fill_after and not self.pos and not any(r.get("position") for r in self.sent):
            self.pos = [NS(ticket=777, magic=230_023, symbol="USDJPY", type=0)]
        return [p for p in self.pos if ticket is None or p.ticket == ticket]

    def history_deals_get(self, *a, **k):
        return []


class TestBug28LateFill:
    def test_reconcile_finds_a_late_fill_and_never_says_failed(self):
        b = LateFillBroker(fill_after=4)
        rec = order_state.reconcile_order(b, "USDJPY", 230_023, set(), window_s=30, interval_s=1, sleep=lambda s: None,
                                          clock=iter(range(0, 1000, 1)).__next__)
        assert rec == {"state": "filled", "tickets": [777]}

    def test_unobserved_order_is_possibly_filled_not_failed(self):
        b = LateFillBroker(fills=False)
        rec = order_state.reconcile_order(b, "USDJPY", 230_023, set(), window_s=5, interval_s=1, sleep=lambda s: None,
                                          clock=iter(range(0, 1000, 1)).__next__)
        assert rec["state"] == "unknown_possibly_filled" and rec["tickets"] == []

    def test_known_positions_are_not_mistaken_for_the_new_one(self):
        b = LateFillBroker(fills=False)
        b.pos = [NS(ticket=5, magic=230_023, symbol="USDJPY", type=0)]
        rec = order_state.reconcile_order(b, "USDJPY", 230_023, {5}, window_s=2, interval_s=1, sleep=lambda s: None,
                                          clock=iter(range(0, 1000, 1)).__next__)
        assert rec["state"] == "unknown_possibly_filled"

    def test_probe_closes_the_late_fill_and_stops_without_retry(self, monkeypatch):
        b = LateFillBroker(fill_after=2)
        b.terminal_info = lambda: NS(trade_allowed=True)
        b.symbol_info = lambda s: NS(volume_min=0.01, point=0.001)
        b.symbol_select = lambda s, f: True
        b.symbol_info_tick = lambda s: NS(ask=162.0, bid=161.99)
        monkeypatch.setattr(s23, "require_guard", lambda m: None)
        monkeypatch.setattr(s23.time, "sleep", lambda s: None)
        monkeypatch.setattr(s23, "RECONCILE_WINDOW_S", 5.0)
        monkeypatch.setattr(s23, "_recent_deals", lambda m: [])
        out = s23.commission_probe(b, ("USDJPY",))
        opens = [r for r in b.sent if not r.get("position")]
        assert len(opens) == 1                                  # no retry of the timed-out open
        assert out["USDJPY"]["stopped"] and out["USDJPY"]["trips"][0]["reconcile"] == "filled"
        assert out["USDJPY"]["trips"][0]["late_fills_closed"] == [True]
        assert b.pos == []                                      # the late fill was closed, nothing left untracked

    def test_position_ticket_comes_from_the_orders_own_deal(self):
        b = NS(history_deals_get=lambda ticket=None: [NS(position_id=4242)], positions_get=lambda symbol=None: [NS(ticket=1, magic=230_023, symbol="X")])
        assert order_state.position_ticket_of(b, NS(deal=9), "X", 230_023, set()) == 4242
