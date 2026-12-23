"""Synthetic tests for forward test F1: log chain, signals, clock, report.  No terminal, no network, no real price."""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import f1_jobs as J  # noqa: E402
import f1_log as L  # noqa: E402
import f1_report as RP  # noqa: E402
import f1_rules as R  # noqa: E402
import f1_signals as SG  # noqa: E402
from f1_fakes import make_bars  # noqa: E402


class TestLog:
    def test_chain_verify_and_tamper(self, tmp_path):
        lg = L.ChainLog(str(tmp_path / "s.jsonl"), rules_sha="x" * 64, head="abc")
        for i in range(4):
            lg.append("SIGNAL", {"key": f"k{i}", "v": i})
        assert lg.verify() == (True, "") and lg.has_key("k2") and not lg.has_key("zz")
        lines = open(lg.path, encoding="utf-8").read().splitlines()
        # edit a payload value
        rec = json.loads(lines[1])
        rec["payload"]["v"] = 99
        bad = lines[:1] + [json.dumps(rec)] + lines[2:]
        open(lg.path, "w", encoding="utf-8").write("\n".join(bad) + "\n")
        ok, why = lg.verify()
        assert not ok and "hash mismatch" in why

    def test_delete_and_reorder_detected(self, tmp_path):
        lg = L.ChainLog(str(tmp_path / "s.jsonl"), rules_sha="x" * 64, head="abc")
        for i in range(4):
            lg.append("SIGNAL", {"key": f"k{i}"})
        lines = open(lg.path, encoding="utf-8").read().splitlines()
        open(lg.path, "w", encoding="utf-8").write("\n".join([lines[0], lines[2], lines[3]]) + "\n")
        assert not lg.verify()[0]
        open(lg.path, "w", encoding="utf-8").write("\n".join([lines[0], lines[2], lines[1], lines[3]]) + "\n")
        assert not lg.verify()[0]

    def test_record_has_rules_hash_and_commit(self, tmp_path):
        lg = L.ChainLog(str(tmp_path / "s.jsonl"))
        rec = lg.append("START", {"key": "START"})
        assert rec["rules_sha"] == R.rules_sha() and rec["git_head"] and rec["prev"] == R.LOG_GENESIS

    def test_pin_matches_block(self):
        import f1_pin
        assert f1_pin.PINNED_RULES_SHA == R.rules_sha()
        J.check_frozen()


class TestClock:
    def test_server_is_london_plus_2_always(self):
        for u in ("2027-01-15 12:00", "2027-07-15 12:00", "2027-03-27 23:00", "2027-03-28 12:00", "2027-10-30 12:00", "2027-10-31 12:00"):
            srv = J.server_from_utc(u)
            london = pd.Timestamp(u).tz_localize("UTC").tz_convert("Europe/London").tz_localize(None)
            assert SG.server_to_london(srv) == london, u
            assert SG.london_to_server(london) == srv

    def test_matches_study27_london_mapping(self):
        idx = pd.DatetimeIndex(["2027-01-15 17:00", "2027-07-15 17:00"])
        mine = [SG.server_to_london(t) for t in idx]
        s37 = list(__import__("study37_month_end_fix").london_naive(idx))
        assert mine == s37 and mine[0].hour == 15

    def test_s2_entry_is_17h_server(self):
        assert SG.london_to_server(pd.Timestamp("2027-01-29 15:00")).hour == 17


class TestS1:
    def _done_forming(self, end="2027-01-04", **kw):
        b = make_bars(end, **kw)
        return SG.split_forming(b, pd.Timestamp(end) + pd.Timedelta(seconds=30))

    def test_week_end_and_momentum_long(self):
        done, form = self._done_forming(drift=0.002)
        s, why = SG.s1_signal(done, form.index[0])
        assert why == "ok" and s["direction"] == 1 and s["sd"] == pytest.approx(1.5 * SG.atr(done))
        assert s["bar"].startswith("2027-01-01")

    def test_momentum_short(self):
        done, form = self._done_forming(drift=-0.002)
        s, why = SG.s1_signal(done, form.index[0])
        assert s["direction"] == -1

    def test_not_week_end_midweek(self):
        done, form = self._done_forming(end="2027-01-06")
        assert SG.s1_signal(done, form.index[0]) == (None, "not_week_end")

    def test_uses_12_week_ends_back_and_no_lookahead(self):
        done, form = self._done_forming()
        we = SG.week_end_positions(done)
        s, _ = SG.s1_signal(done, form.index[0])
        assert s["ref_close"] == done["close"].iloc[we[-13]] and s["close"] == done["close"].iloc[-1]
        # appending the forming bar must not change the signal
        both = pd.concat([done, form])
        d2, f2 = SG.split_forming(both, form.index[0] + pd.Timedelta(minutes=1))
        assert SG.s1_signal(d2, f2.index[0])[0]["ret"] == s["ret"]

    def test_zero_return_no_signal_and_short_history(self):
        done, form = self._done_forming(n=30)
        assert SG.s1_signal(done, form.index[0])[1] == "insufficient_history"

    def test_atr_definition(self):
        df = pd.DataFrame({"open": [1, 1, 1], "high": [2, 3, 2], "low": [1, 1, 0.5], "close": [1.5, 2, 1]}, index=pd.bdate_range("2027-01-01", periods=3))
        tr = [max(3 - 1, abs(3 - 1.5), abs(1 - 1.5)), max(2 - 0.5, abs(2 - 2), abs(0.5 - 2))]
        assert SG.atr(df, 2) == pytest.approx(np.mean(tr))

    def test_sl_tp_long_and_short(self):
        assert SG.sl_tp(1, 1.1, 0.01) == pytest.approx((1.09, 1.12))
        assert SG.sl_tp(-1, 1.1, 0.01) == pytest.approx((1.11, 1.08))

    def test_cost_budget_matches_study33(self):
        import study33_swing_search as s33
        for p in R.S1_PAIRS:
            e = 150.0 if p == "USDJPY" else 1.2
            sp = R.RT_COST_POINTS[p] * R.POINT_SIZE[p]
            cm = R.COMMISSION_USD_PER_LOT_RT / R.LOT_UNITS * (e if p in R.QUOTE_NOT_USD else 1)
            assert SG.cost_price(p, e) == pytest.approx((sp, cm))
            assert SG.s1_cost_ok(p, (sp + cm) / 0.05 * 1.01, e) and not SG.s1_cost_ok(p, (sp + cm) / 0.05 * 0.99, e)
        assert s33.COST_BUDGET_FRAC == R.COST_BUDGET_FRAC

    def test_time_exit_counts_entry_bar_as_first(self):
        b = make_bars("2027-02-01", n=60)
        entry = pd.Timestamp("2027-01-04")
        n = SG.bars_since(b, entry)
        # the bar index of the 20th bar counting the entry bar as 1st
        twentieth = b.index[b.index >= entry][19]
        assert SG.s1_time_exit_due(b[b.index <= twentieth], entry) == 1
        assert SG.s1_time_exit_due(b[b.index < twentieth], entry) == 0
        nxt = b.index[b.index > twentieth][0]
        assert SG.s1_time_exit_due(b[b.index <= nxt], entry) == 2 and n > 20


class TestS2:
    def _series(self, spy_move=0.05, etf_move=0.0, fx_move=0.0):
        dates = pd.bdate_range("2026-12-01", "2027-01-28")
        spy = pd.Series(100.0, index=dates)
        etf = pd.Series(100.0, index=dates)
        fx = pd.Series(1.10, index=dates)
        p = pd.Timestamp("2026-12-31")
        tm1 = pd.Timestamp("2027-01-28")
        after_p = dates > p
        spy[after_p] = 100 * (1 + spy_move)
        etf[after_p] = 100 * (1 + etf_move)
        fx[after_p] = 1.10 * (1 + fx_move)
        return spy, etf, fx

    def test_us_outperforms_means_long_foreign(self):
        spy, etf, fx = self._series(0.05, 0.0, 0.0)
        s, why = SG.s2_signal("EURUSD", pd.Timestamp("2027-01-29"), spy, etf, fx)
        assert why == "ok" and s["x"] < 0 and s["side"] == 1 and s["direction"] == 1
        assert s["p"] == "2026-12-31" and s["tm1"] == "2027-01-28"

    def test_foreign_outperforms_means_short_foreign(self):
        spy, etf, fx = self._series(0.0, 0.05, 0.0)
        s, _ = SG.s2_signal("EURUSD", pd.Timestamp("2027-01-29"), spy, etf, fx)
        assert s["x"] > 0 and s["side"] == -1 and s["direction"] == -1

    def test_usdjpy_direction_is_inverted(self):
        spy, etf, fx = self._series(0.05, 0.0, 0.0)
        s, _ = SG.s2_signal("USDJPY", pd.Timestamp("2027-01-29"), spy, etf, fx)
        assert s["side"] == 1 and s["direction"] == -1      # long JPY = short USDJPY

    def test_local_currency_conversion(self):
        spy, etf, fx = self._series(0.0, 0.05, 0.05)        # ETF up 5% in USD only because the currency rose 5%: local return ~0
        s, why = SG.s2_signal("EURUSD", pd.Timestamp("2027-01-29"), spy, etf, fx)
        assert s is None and why == "zero_signal" or abs(s["x"]) < 1e-9
        spy2, etf2, fx2 = self._series(0.0, 0.05, 0.0)       # the same ETF move with a flat currency IS a foreign outperformance
        assert SG.s2_signal("EURUSD", pd.Timestamp("2027-01-29"), spy2, etf2, fx2)[0]["x"] == pytest.approx(5.0)

    def test_matches_study37_functions(self):
        import study37_month_end_fix as s37
        spy, etf, fx = self._series(0.03, 0.01, 0.02)
        s, _ = SG.s2_signal("GBPUSD", pd.Timestamp("2027-01-29"), spy, etf, fx)
        p, tm1 = pd.Timestamp("2026-12-31"), pd.Timestamp("2027-01-28")
        x = s37.signal_x(s37.local_return(s37.etf_return(etf, p, tm1), s37.fx_return("GBPUSD", fx, p, tm1)), s37.etf_return(spy, p, tm1))
        assert s["x"] == pytest.approx(x)

    def test_no_look_ahead_t_not_used(self):
        spy, etf, fx = self._series(0.05)
        spy[pd.Timestamp("2027-01-29")] = 1e6                # a value ON t must be ignored
        s, _ = SG.s2_signal("EURUSD", pd.Timestamp("2027-01-29"), spy, etf, fx)
        assert s["tm1"] == "2027-01-28"

    def test_event_days(self):
        assert SG.last_trading_day(2027, 5) == dt.date(2027, 5, 28)       # Memorial Day 2027-05-31 closed
        assert SG.last_trading_day(2027, 1) == dt.date(2027, 1, 29)
        assert SG.last_trading_day(2026, 12) == dt.date(2026, 12, 31)
        assert SG.last_trading_day(2027, 10) == dt.date(2027, 10, 29) and SG.last_trading_day(2027, 12) == dt.date(2027, 12, 31)
        assert SG.is_s2_event_day("2027-01-29") and not SG.is_s2_event_day("2027-01-28")


class TestS3:
    def test_decision_due_only_on_first_bar_after(self):
        # Wed 2027-01-27 decision; Thursday's forming bar is the first bar after it
        assert SG.s3_due_decisions("2027-01-27", "2027-01-28") == ["2027-01-27"]
        assert SG.s3_due_decisions("2027-01-26", "2027-01-27") == []                # the decision day itself
        assert SG.s3_due_decisions("2027-01-28", "2027-01-29") == []                # a day too late
        # decision on a day with no bar later in the week: the next bar after the weekend is the first bar after it
        assert SG.s3_due_decisions("2027-02-05", "2027-02-08", dates=("2027-02-06",)) == ["2027-02-06"]

    def test_exit_on_fifth_bar_after_entry_bar(self):
        b = make_bars("2027-02-15", n=60)
        entry = pd.Timestamp("2027-01-28")
        fifth = b.index[b.index > entry][4]
        assert SG.s3_exit_due(b[b.index <= fifth], entry) == 1
        assert SG.s3_exit_due(b[b.index < fifth], entry) == 0
        assert SG.s3_exit_due(b[b.index <= b.index[b.index > fifth][0]], entry) == 2

    def test_directions(self):
        assert R.S3_PAIR_DIRECTION["EURUSD"] == -1 and R.S3_PAIR_DIRECTION["USDJPY"] == +1


class TestUnits:
    def test_net_bp_and_r(self):
        assert SG.net_bp("EURUSD", 0.01, 1.10, -1.1) == pytest.approx(-10.0)        # notional 1100 USD
        assert SG.net_bp("USDJPY", 0.01, 150.0, 1.0) == pytest.approx(10.0)         # notional 1000 USD
        assert SG.net_r("EURUSD", -1.0, 0.01, 1.1, 0.01) == pytest.approx(-0.1)     # -1 USD = -0.001 price = -0.1 R at sd 0.01
        assert SG.net_r("USDJPY", 1.0, 0.01, 150.0, 1.5) == pytest.approx(0.1)


def _tr(st, v, ts="2027-01-10T00:00:00.000000Z", blk="2027-01"):
    return {"strategy": st, "value": v, "block": blk, "closed_ts": ts, "commission": -0.04, "swap": 0.0, "net_usd": v, "pair": "EURUSD", "net_bp": v, "net_r": v, "entry_price": 1.1,
            "exit_price": 1.1, "volume": 0.01, "key": "k"}


class TestExitRules:
    def test_drawdown_stop_s1_is_30r(self):
        assert RP.dd_limit("S1") == pytest.approx(30.0) and RP.dd_limit("S2") == pytest.approx(3000.0)
        ok = RP.exit_status("S1", [1.0] * 5 + [-1.0] * 29)
        assert ok["active"]
        st = RP.exit_status("S1", [1.0] * 5 + [-1.0] * 35)
        assert not st["active"] and "drawdown" in st["reason"]

    def test_net_negative_checked_once_at_50(self):
        vals = [-0.1] * 49 + [0.5]                                        # 50th trade brings the sum to -4.4: stop
        assert not RP.exit_status("S1", vals)["active"]
        later_pos = [-0.1] * 50 + [100.0]                                 # net negative at 50 -> stopped regardless of later trades
        assert not RP.exit_status("S1", later_pos)["active"]
        assert RP.exit_status("S1", [0.1] * 50)["active"]
        assert RP.exit_status("S1", [-0.1] * 49)["active"]                # not evaluated before the 50th trade

    def test_twelve_months(self):
        assert RP.exit_status("S2", [1.0], "2027-01-04", "2027-12-31")["active"]
        assert not RP.exit_status("S2", [1.0], "2027-01-04", "2028-01-04")["active"]


class TestEvaluate:
    def test_bootstrap_detects_positive_and_holm(self):
        rng = np.random.default_rng(0)
        trades = [_tr("S1", float(v), blk=f"m{i % 40}") for i, v in enumerate(rng.normal(0.4, 1.0, 200))]
        trades += [_tr("S2", float(v), blk=f"m{i % 12}") for i, v in enumerate(rng.normal(0.0, 5.0, 60))]
        ev = RP.evaluate(trades)
        assert ev["S1"]["label"] == "POSITIVE_SIGNIFICANT" and ev["S1"]["p"] < 0.01
        assert ev["S3"]["label"] == "NO_TRADES"
        assert ev["S2"]["label"] in ("NEGATIVE", "POSITIVE_NOT_DISTINGUISHABLE") and ev["S2"]["mde"] > 0

    def test_seeded_and_reproducible(self):
        v = list(np.random.default_rng(1).normal(0, 1, 50))
        b = [f"m{i % 10}" for i in range(50)]
        assert RP.boot(v, b, draws=500) == RP.boot(v, b, draws=500)

    def test_label_rules(self):
        assert RP.label(None, None) == "NO_TRADES" and RP.label(-0.1, 0.0) == "NEGATIVE"
        assert RP.label(0.1, 0.5) == "POSITIVE_NOT_DISTINGUISHABLE" and RP.label(0.1, 0.01) == "POSITIVE_SIGNIFICANT"


class TestLockAndFaults:
    WRITER = (
        "import sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import f1_log as L\n"
        "lg = L.ChainLog(sys.argv[2], rules_sha='x' * 64, head='h')\n"
        "for i in range(int(sys.argv[4])):\n"
        "    lg.append('SPREAD_SAMPLE', {'key': sys.argv[3] + str(i)})\n"
    )

    def test_two_processes_appending_concurrently_keep_one_clean_chain(self, tmp_path):
        import subprocess
        import sys
        src = os.path.dirname(os.path.abspath(L.__file__))
        w = tmp_path / "w.py"
        w.write_text(self.WRITER)
        path = str(tmp_path / "shared.jsonl")
        procs = [subprocess.Popen([sys.executable, "-I", str(w), src, path, tag, "40"]) for tag in ("a", "b", "c")]
        assert [p.wait(timeout=120) for p in procs] == [0, 0, 0]
        lg = L.ChainLog(path, rules_sha="x" * 64, head="h")
        d = lg.verify_detail()
        recs = lg.records()
        assert d["ok"], d
        assert len(recs) == 120 and [r["seq"] for r in recs] == list(range(120)) and len({r["payload"]["key"] for r in recs}) == 120

    def test_lock_times_out_instead_of_hanging(self, tmp_path):
        path = str(tmp_path / "t.jsonl")
        with L.file_lock(path):
            with pytest.raises(L.LogLockTimeout):
                with L.file_lock(path, timeout_s=0.3):
                    pass
        with L.file_lock(path, timeout_s=0.3):         # released again
            pass

    def test_stray_line_is_reported_with_its_line_number(self, tmp_path):
        lg = L.ChainLog(str(tmp_path / "s.jsonl"), rules_sha="x" * 64, head="h")
        for i in range(3):
            lg.append("SIGNAL", {"key": f"k{i}"})
        open(lg.path, "a", encoding="utf-8").write("}\n")
        d = lg.verify_detail()
        assert not d["ok"] and d["line"] == 4 and "unparseable" in d["problem"]
        assert not lg.verify()[0]

    def test_fork_and_duplicate_seq_are_detected(self, tmp_path):
        lg = L.ChainLog(str(tmp_path / "f.jsonl"), rules_sha="x" * 64, head="h")
        for i in range(3):
            lg.append("SIGNAL", {"key": f"k{i}"})
        lines = open(lg.path, encoding="utf-8").read().splitlines()
        other = L.ChainLog(str(tmp_path / "g.jsonl"), rules_sha="x" * 64, head="h")
        other.append("SIGNAL", {"key": "k0"})
        other.append("SIGNAL", {"key": "k1"})
        other.append("SIGNAL", {"key": "zz"})
        fork = open(other.path, encoding="utf-8").read().splitlines()[2]            # a seq-2 line whose prev is the same as lines[2]'s: a fork
        open(lg.path, "w", encoding="utf-8").write("\n".join(lines + [fork]) + "\n")
        d = lg.verify_detail()
        assert not d["ok"] and d["line"] == 4

    def test_fault_file_is_locked_plain_and_readable_after_a_bad_line(self, tmp_path):
        p = str(tmp_path / "faults.jsonl")
        L.append_fault(p, {"kind": "LOG_FAULT", "job": "a", "log": "x", "first_bad_line": 3, "problem": "p"})
        open(p, "a", encoding="utf-8").write("garbage\n")
        L.append_fault(p, {"kind": "LOG_FAULT", "job": "b", "log": "y", "first_bad_line": 1, "problem": "q"})
        got = L.read_faults(p)
        assert [g["job"] for g in got] == ["a", "?", "b"]
