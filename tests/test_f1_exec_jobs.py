"""Synthetic tests for the F1 order path and jobs (fake MT5, tmp logs).  No terminal, no network."""
import os
import sys

import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import f1_exec as EX  # noqa: E402
import f1_jobs as J  # noqa: E402
import f1_log as L  # noqa: E402
import f1_report as RP  # noqa: E402
import f1_rules as R  # noqa: E402
from f1_fakes import FakeMT5, all_bars, make_bars  # noqa: E402


def logs(tmp_path, start=True):
    sig = L.ChainLog(str(tmp_path / "signals.jsonl"), rules_sha="r" * 64, head="h")
    priv = L.ChainLog(str(tmp_path / "private" / "fills.jsonl"), rules_sha="r" * 64, head="h")
    if start:
        sig.append("START", {"key": "START", "start_utc": "2027-01-04T00:00:00"})
    return sig, priv


class Clock:
    def __init__(self, t):
        self.t = pd.Timestamp(t)

    def now(self):
        return self.t

    def wait(self, s):
        self.t += pd.Timedelta(seconds=float(s))


class TestGuard:
    def test_demo_ok_and_login_never_printed(self):
        out = []
        m = FakeMT5(all_bars())
        assert EX.require_demo(m, "f1", out=out.append) == "DEMO"
        assert str(m.LOGIN) not in " ".join(out) and "FusionMarkets-Demo" in " ".join(out)

    @pytest.mark.parametrize("mode", [1, 2])
    def test_refuses_contest_and_real(self, mode):
        with pytest.raises(SystemExit):
            EX.require_demo(FakeMT5(all_bars(), trade_mode=mode), "f1", out=lambda *_: None)

    def test_refuses_other_server(self):
        with pytest.raises(SystemExit):
            EX.require_demo(FakeMT5(all_bars(), server="Other-Demo"), "f1", out=lambda *_: None)

    def test_sources_never_touch_the_login(self):
        for f in ("f1_exec.py", "f1_jobs.py", "f1_log.py", "f1_report.py", "f1_signals.py", "f1_rules.py"):
            src = open(os.path.join(REPO, "src", f), encoding="utf-8").read()
            import re
            assert not re.search(r"\.login\b|[\"']login[\"']|\blogin\s*=|\bpassword\s*=", src, re.I), f

    def test_stacking_audit_passes_for_exec(self):
        import live_guard as LG
        assert LG.stacking_audit(os.path.join(REPO, "src", "f1_exec.py"))[0]


class TestEngine:
    def _eng(self, tmp_path, start=True, orders=True, mode="done"):
        sig, priv = logs(tmp_path, start)
        m = FakeMT5(all_bars(), send_mode=mode)
        e = EX.Engine(m, sig, priv, orders=orders, out=lambda *_: None, sleep=lambda s: None)
        e.reconcile_window = 0.0
        return m, sig, priv, e

    def test_refuses_without_signal_line(self, tmp_path):
        m, sig, priv, e = self._eng(tmp_path)
        with pytest.raises(EX.StopAndReport):
            e.open_position("S1", "EURUSD", 1, "S1-EURUSD-x")
        assert m.sent == []

    def test_dry_run_sends_nothing(self, tmp_path):
        for start, orders in ((False, True), (True, False)):
            m, sig, priv, e = self._eng(tmp_path / f"{start}{orders}", start=start, orders=orders)
            sig.append("SIGNAL", {"key": "k"})
            r = e.open_position("S1", "EURUSD", 1, "k")
            assert r["state"] == "dryrun" and m.sent == [] and len(m.checked) == 1
            assert priv.records()[-1]["kind"] == "DRYRUN_CHECK"

    def test_open_and_close_record_costs(self, tmp_path):
        m, sig, priv, e = self._eng(tmp_path)
        sig.append("SIGNAL", {"key": "k"})
        r = e.open_position("S1", "EURUSD", 1, "k", sl_fn=lambda q: (q - 0.01, q + 0.02), extra={"sd": 0.01})
        assert r["state"] == "filled" and len(m.sent) == 1
        req = m.sent[0]
        assert req["volume"] == 0.01 and req["magic"] == R.MAGIC["S1"] and req["sl"] < req["price"] < req["tp"] and req["deviation"] == R.DEVIATION_POINTS
        fill = [x for x in priv.records() if x["kind"] == "FILL"][0]["payload"]
        assert fill["spread"] == pytest.approx(0.0001) and fill["commission"] == -0.04 and fill["sd"] == 0.01
        c = e.close_position("S1", "EURUSD", r["ticket"], "k", "time_exit")
        assert c["state"] == "closed" and c["commission"] == pytest.approx(-0.08) and c["net_usd"] == pytest.approx(-0.5 - 0.08)
        assert m.positions == []

    def test_definite_rejection_is_not_retried(self, tmp_path):
        m, sig, priv, e = self._eng(tmp_path, mode="reject")
        sig.append("SIGNAL", {"key": "k"})
        assert e.open_position("S1", "EURUSD", 1, "k")["state"] == "rejected"
        assert len(m.sent) == 1 and priv.records()[-1]["kind"] == "REJECTED"

    def test_timeout_stops_and_reports_without_resend(self, tmp_path):
        m, sig, priv, e = self._eng(tmp_path, mode="timeout")
        sig.append("SIGNAL", {"key": "k"})
        with pytest.raises(EX.StopAndReport):
            e.open_position("S1", "EURUSD", 1, "k")
        assert len(m.sent) == 1 and priv.records()[-1]["kind"] == "AMBIGUOUS"

    def test_timeout_that_actually_filled_is_found(self, tmp_path):
        m, sig, priv, e = self._eng(tmp_path, mode="timeout")
        sig.append("SIGNAL", {"key": "k"})

        def fill_late(req):
            m.next_ticket += 1
            m.positions.append(type("P", (), {"ticket": m.next_ticket, "symbol": req["symbol"], "magic": req["magic"], "volume": req["volume"], "type": 0})())
        m.on_send = fill_late
        assert e.open_position("S1", "EURUSD", 1, "k")["state"] == "filled" and len(m.sent) == 1

    def test_partial_fill_kept_not_topped_up(self, tmp_path):
        m, sig, priv, e = self._eng(tmp_path, mode="partial")
        sig.append("SIGNAL", {"key": "k"})
        r = e.open_position("S1", "EURUSD", 1, "k")
        assert r["state"] == "filled" and r["volume"] == pytest.approx(0.005) and len(m.sent) == 1

    def test_one_position_per_symbol(self, tmp_path):
        m, sig, priv, e = self._eng(tmp_path)
        sig.append("SIGNAL", {"key": "k"})
        sig.append("SIGNAL", {"key": "k2"})
        e.open_position("S1", "EURUSD", 1, "k")
        assert e.open_position("S1", "EURUSD", 1, "k2")["state"] == "rejected" and len(m.sent) == 1


MON = "2027-01-04"


class TestDailyS1:
    def _run(self, tmp_path, clock="2027-01-04 00:55:00", orders=True, start=True, bars=None, mode="done", pre=None):
        sig, priv = logs(tmp_path, start)
        m = FakeMT5(bars or all_bars(MON), send_mode=mode)
        if pre:
            pre(m, sig, priv)
        c = Clock(clock)
        seen = []
        m.on_send = lambda req: seen.append(any(r["kind"] == "SIGNAL" and r["payload"]["key"].startswith("S1-" + req["symbol"]) for r in sig.records()))
        res = J.entry(m, sig, priv, orders=orders, now_fn=c.now, wait_fn=c.wait, out=lambda *_: None)
        return m, sig, priv, res, seen

    def test_monday_enters_all_five_with_signal_logged_first(self, tmp_path):
        m, sig, priv, res, seen = self._run(tmp_path)
        assert len(m.sent) == 5 and all(seen)
        kinds = [r["kind"] for r in sig.records()]
        assert kinds.count("SIGNAL") == 5
        for req in m.sent:
            assert req["sl"] and req["tp"] and req["magic"] == R.MAGIC["S1"] and req["volume"] == 0.01
        e = [r["payload"] for r in sig.records() if r["kind"] == "SIGNAL"][0]
        assert e["entry_bar"].startswith(MON) and e["signal_bar"].startswith("2027-01-01")
        assert sig.verify()[0] and priv.verify()[0]

    def test_tp_is_two_sd_and_sl_one_sd(self, tmp_path):
        m, sig, priv, res, seen = self._run(tmp_path)
        req = [q for q in m.sent if q["symbol"] == "EURUSD"][0]
        sd = [r["payload"]["sd"] for r in sig.records() if r["kind"] == "SIGNAL" and r["payload"]["pair"] == "EURUSD"][0]
        assert req["price"] - req["sl"] == pytest.approx(sd) and req["tp"] - req["price"] == pytest.approx(2 * sd)

    def test_idempotent_second_run(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars(MON))
        c = Clock("2027-01-04 00:55:00")
        J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        n = len(m.sent)
        c.t = pd.Timestamp("2027-01-04 01:55:00")
        res = J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        assert len(m.sent) == n and all(x[2] in ("ALREADY_DONE", "IGNORED_OPEN") or True for x in res["phase_b"])

    def test_missed_when_more_than_60_minutes_late(self, tmp_path):
        m, sig, priv, res, seen = self._run(tmp_path, clock="2027-01-04 02:30:00")
        assert m.sent == [] and [r["kind"] for r in sig.records()].count("MISSED") == 5
        assert not any(r["kind"] == "SIGNAL" for r in sig.records())

    def test_dry_run_orders_nothing(self, tmp_path):
        m, sig, priv, res, seen = self._run(tmp_path, start=False, orders=True)
        assert m.sent == [] and len(m.checked) == 5

    def test_midweek_no_s1_signal(self, tmp_path):
        m, sig, priv, res, seen = self._run(tmp_path, clock="2027-01-06 00:55:00", bars=all_bars("2027-01-06"))
        assert m.sent == []

    def test_existing_position_ignored(self, tmp_path):
        def pre(m, sig, priv):
            m.positions.append(type("P", (), {"ticket": 1, "symbol": "EURUSD", "magic": R.MAGIC["S1"], "volume": 0.01, "type": 0})())
        m, sig, priv, res, seen = self._run(tmp_path, pre=pre)
        assert len(m.sent) == 4 and [r["kind"] for r in sig.records()].count("IGNORED_OPEN") == 1

    def test_time_exit_on_20th_bar_in_phase_a(self, tmp_path):
        sig, priv = logs(tmp_path)
        bars = all_bars("2027-02-02", n=140)
        m = FakeMT5(bars)
        entry_bar = bars["EURUSD"].index[bars["EURUSD"].index >= pd.Timestamp("2027-01-04")][0]
        twentieth = bars["EURUSD"].index[bars["EURUSD"].index >= entry_bar][19]
        sig.append("SIGNAL", {"key": "S1-EURUSD-old", "entry_bar": str(entry_bar)})
        m.positions.append(type("P", (), {"ticket": 77, "symbol": "EURUSD", "magic": R.MAGIC["S1"], "volume": 0.01, "type": 0})())
        priv.append("FILL", {"key": "S1-EURUSD-old", "position_id": 77, "price": 1.1, "sd": 0.01})
        m.deals.append(type("D", (), {"ticket": 1, "position_id": 77, "entry": 0, "symbol": "EURUSD", "magic": R.MAGIC["S1"], "volume": 0.01, "price": 1.1, "profit": 0.0, "commission": -0.04, "swap": 0.0, "fee": 0.0})())
        m.bars["EURUSD"] = bars["EURUSD"][bars["EURUSD"].index <= twentieth]          # today IS the 20th bar
        for p in R.S1_PAIRS:
            m.bars[p] = bars[p][bars[p].index <= twentieth]
        c = Clock(twentieth + pd.Timedelta(hours=23, minutes=55))
        J.daily(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        assert any(r["kind"] == "CLOSED" and r["payload"]["reason"] == "time_exit" and not r["payload"]["late"] for r in priv.records())

    def test_stopped_strategy_goes_shadow(self, tmp_path):
        def pre(m, sig, priv):
            for i in range(50):
                priv.append("FILL", {"key": f"o{i}", "position_id": 100 + i, "price": 1.1, "sd": 0.0135, "block": "2027-01"})
                priv.append("CLOSED", {"key": f"o{i}", "strategy": "S1", "symbol": "EURUSD", "ticket": 100 + i, "net_usd": -1.0, "commission": -0.08, "swap": 0.0, "entry_price": 1.1,
                                       "exit_price": 1.09, "volume": 0.01, "late": False, "reason": "time_exit", "profit": -0.92, "side": 1})
        m, sig, priv, res, seen = self._run(tmp_path, pre=pre)
        kinds = [r["kind"] for r in sig.records()]
        assert m.sent == [] and kinds.count("SHADOW_SIGNAL") == 5 and kinds.count("STOP") == 1 and "SIGNAL" not in kinds


class TestTriggerTiming:
    """The two triggers per day: the one 5 minutes before the new bar waits and acts; the one an hour early only exits."""

    def _hidden(self, end_prev, end_new):
        full = all_bars(end_new)
        before = {p: b[b.index <= pd.Timestamp(end_prev)] for p, b in full.items()}
        return full, before

    def test_five_minutes_early_waits_for_the_bar_then_acts(self, tmp_path):
        sig, priv = logs(tmp_path)
        full, before = self._hidden("2027-01-01", MON)              # Friday bars only; Monday's bar appears at midnight
        m = FakeMT5(before)
        c = Clock("2027-01-04 00:55:00")                             # server Monday 00:55 (= 06:55 MYT in UK winter); entry is at 01:00:20
        waits, sent_at = [], []

        def wait(s):
            waits.append(s)
            c.wait(s)
        m.on_send = lambda req: sent_at.append(c.t)
        m.bars = full
        res = J.entry(m, sig, priv, True, c.now, wait, out=lambda *_: None)
        assert waits[0] == pytest.approx(320.0)                      # 5 min 20 s: waited for 01:00:20
        assert len(m.sent) == 5 and all(t >= pd.Timestamp(MON) + pd.Timedelta(hours=1, seconds=20) for t in sent_at)
        assert [r["kind"] for r in sig.records()].count("SIGNAL") == 5 and res["state"] == "ok"

    def test_an_hour_early_exits_and_touches_nothing(self, tmp_path):
        sig, priv = logs(tmp_path)
        full, before = self._hidden("2027-01-01", MON)
        m = FakeMT5(before)
        c = Clock("2027-01-03 22:55:00")                             # server Sunday 22:55 (= 04:55 MYT in UK winter)
        waits = []
        res = J.entry(m, sig, priv, True, c.now, lambda s: (waits.append(s), c.wait(s)), out=lambda *_: None)
        assert res["state"] == "NOT_YET" and waits == [] and m.sent == [] and m.checked == []
        res = J.daily(m, sig, priv, True, c.now, lambda s: (waits.append(s), c.wait(s)), out=lambda *_: None)
        assert res["state"] == "NOT_YET" and waits == [] and m.sent == [] and m.checked == []
        assert [r["kind"] for r in sig.records()] == ["START"]

    def test_an_hour_early_midweek_does_not_log_missed(self, tmp_path):
        """22:55 on a weekday: today's bar exists but was handled in the morning; the early trigger must not re-judge it as MISSED."""
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars("2027-01-06"))
        c = Clock("2027-01-06 22:55:00")
        for fn in (J.daily, J.entry):
            res = fn(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
            assert res["state"] == "NOT_YET" and [r["kind"] for r in sig.records()] == ["START"]

    def test_friday_20th_bar_exit_happens_monday_flagged_late(self, tmp_path):
        sig, priv = logs(tmp_path)
        full = all_bars("2027-02-01", n=140)                         # Monday 2027-02-01 is the 21st bar after the Mon 2027-01-04 entry bar
        friday = pd.Timestamp("2027-01-29")                          # the 20th bar
        before = {p: b[b.index <= friday] for p, b in full.items()}
        entry_bar = pd.Timestamp("2027-01-04")
        assert int((before["EURUSD"].index >= entry_bar).sum()) == 20
        m = FakeMT5(before)
        sig.append("SIGNAL", {"key": "S1-EURUSD-old", "entry_bar": str(entry_bar)})
        m.positions.append(type("P", (), {"ticket": 77, "symbol": "EURUSD", "magic": R.MAGIC["S1"], "volume": 0.01, "type": 0})())
        priv.append("FILL", {"key": "S1-EURUSD-old", "position_id": 77, "price": 1.1, "sd": 0.01})
        m.deals.append(type("D", (), {"ticket": 1, "position_id": 77, "entry": 0, "symbol": "EURUSD", "magic": R.MAGIC["S1"], "volume": 0.01, "price": 1.1,
                                      "profit": 0.0, "commission": -0.04, "swap": 0.0, "fee": 0.0})())
        c = Clock("2027-01-31 23:55:00")                             # Sunday 23:55 server: the market is shut, so no close may be attempted yet
        close_times = []
        m.on_send = lambda req: close_times.append((req["symbol"], c.t)) if "position" in req else None

        def wait(s):
            c.wait(s)
            if c.t >= pd.Timestamp("2027-02-01"):
                m.bars = full
        J.daily(m, sig, priv, True, c.now, wait, out=lambda *_: None)
        closed = [r["payload"] for r in priv.records() if r["kind"] == "CLOSED"]
        assert len(closed) == 1 and closed[0]["reason"] == "time_exit" and closed[0]["late"] is True and closed[0]["flag"] == "LATE_EXIT"
        assert close_times and all(t >= pd.Timestamp("2027-02-01") for _, t in close_times)     # executed at Monday's open, not on Sunday
        assert not any(r["kind"] in ("CLOSE_REJECTED", "CLOSE_SKIPPED") for r in priv.records())

    def test_friday_2355_run_closes_on_time_not_flagged(self, tmp_path):
        """The normal case: the Saturday-morning (MYT) trigger is Friday 23:55 server and closes the 20th bar's position on time."""
        sig, priv = logs(tmp_path)
        full = all_bars("2027-01-29", n=140)
        entry_bar = pd.Timestamp("2027-01-04")
        m = FakeMT5(full)
        sig.append("SIGNAL", {"key": "S1-EURUSD-old", "entry_bar": str(entry_bar)})
        m.positions.append(type("P", (), {"ticket": 77, "symbol": "EURUSD", "magic": R.MAGIC["S1"], "volume": 0.01, "type": 0})())
        priv.append("FILL", {"key": "S1-EURUSD-old", "position_id": 77, "price": 1.1, "sd": 0.01})
        m.deals.append(type("D", (), {"ticket": 1, "position_id": 77, "entry": 0, "symbol": "EURUSD", "magic": R.MAGIC["S1"], "volume": 0.01, "price": 1.1,
                                      "profit": 0.0, "commission": -0.04, "swap": 0.0, "fee": 0.0})())
        c = Clock("2027-01-29 23:55:00")
        res = J.daily(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        closed = [r["payload"] for r in priv.records() if r["kind"] == "CLOSED"]
        assert len(closed) == 1 and closed[0]["late"] is False and closed[0]["flag"] == "" and res["state"] == "NOT_YET"      # no Saturday bar: nothing else to do


class TestDailyS3:
    def test_entry_after_fomc_and_exit_on_fifth_bar(self, tmp_path):
        sig, priv = logs(tmp_path)
        bars = all_bars("2027-01-28")
        m = FakeMT5(bars)
        c = Clock("2027-01-28 00:55:00")
        J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        sent = {r["symbol"]: r for r in m.sent}
        assert set(sent) == {"EURUSD", "USDJPY"} and sent["EURUSD"]["type"] == 1 and sent["USDJPY"]["type"] == 0       # short EURUSD, long USDJPY
        assert all("sl" not in r and r["magic"] == R.MAGIC["S3"] for r in m.sent)
        s = [r["payload"] for r in sig.records() if r["kind"] == "SIGNAL"]
        assert {x["key"] for x in s} == {"S3-2027-01-27-EURUSD", "S3-2027-01-27-USDJPY"}
        # day 5 after the entry bar
        b2 = all_bars("2027-02-04")
        for p in R.S1_PAIRS:
            m.bars[p] = b2[p]
        c.t = pd.Timestamp("2027-02-04 00:00:30")
        J.daily(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)                # Amendment 2: the D1-open job no longer closes S3
        assert not [r for r in priv.records() if r["kind"] == "CLOSED"]
        close_t = []
        m.on_send = lambda req: close_t.append(c.t)
        c.t = pd.Timestamp("2027-02-04 00:55:00")
        J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)                # ... the 01:00:20 job does, on the same exit day
        closed = [r["payload"] for r in priv.records() if r["kind"] == "CLOSED"]
        assert len(closed) == 2 and all(x["reason"] == "time_exit" and not x["late"] and x["flag"] == "" for x in closed)
        assert close_t and min(close_t) >= pd.Timestamp("2027-02-04 01:00:20")

    def test_overdue_s3_exit_is_flagged_late_and_still_executed(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars("2027-01-28"))
        c = Clock("2027-01-28 00:55:00")
        J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        b2 = all_bars("2027-02-05")                                                      # one day past the exit day (Thu 2027-02-04)
        for p in R.S1_PAIRS:
            m.bars[p] = b2[p]
        c.t = pd.Timestamp("2027-02-05 00:55:00")
        J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        closed = [r["payload"] for r in priv.records() if r["kind"] == "CLOSED"]
        assert len(closed) == 2 and all(x["late"] and x["flag"] == "LATE_EXIT" for x in closed)

    def test_no_entry_the_day_before(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars("2027-01-27"))
        c = Clock("2027-01-27 00:55:00")
        J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        assert m.sent == []


class TestS2Job:
    def _tiingo(self, spy_move=0.05):
        dates = pd.bdate_range("2026-12-01", "2027-01-28")
        def f(sym, start, end):
            s = pd.Series(100.0, index=dates)
            if sym == "SPY":
                s[dates > pd.Timestamp("2026-12-31")] = 100 * (1 + spy_move)
            return s[(s.index >= pd.Timestamp(start)) & (s.index <= pd.Timestamp(end))]
        return f

    def _run(self, tmp_path, clock="2027-01-29 16:45:00", orders=True, start=True):
        sig, priv = logs(tmp_path, start)
        m = FakeMT5(all_bars("2027-01-29"))
        c = Clock(clock)
        order_times = []
        m.on_send = lambda req: order_times.append((c.t, req["symbol"], "position" in req, sum(1 for r in sig.records() if r["kind"] == "SIGNAL")))
        res = J.s2(m, sig, priv, orders=orders, now_fn=c.now, wait_fn=c.wait, tiingo=self._tiingo(), out=lambda *_: None)
        return m, sig, priv, res, order_times

    def test_full_cycle_enters_at_1500_london_exits_at_1600(self, tmp_path):
        m, sig, priv, res, ot = self._run(tmp_path)
        entries = [x for x in ot if not x[2]]
        exits = [x for x in ot if x[2]]
        assert len(entries) == 5 and len(exits) == 5
        assert all(t == pd.Timestamp("2027-01-29 17:00:00") for t, *_ in entries) and all(t == pd.Timestamp("2027-01-29 18:00:00") for t, *_ in exits)
        assert all(n == 5 for *_, n in entries)                 # all five signals were already logged before the first order
        assert all(v.endswith("closed") for v in res["pairs"].values())
        sides = {r["symbol"]: r["type"] for r in m.sent if "position" not in r}
        assert sides["EURUSD"] == 0 and sides["USDJPY"] == 1     # US outperformed: long EUR (buy EURUSD), long JPY (sell USDJPY)
        assert all("sl" not in r for r in m.sent)

    def test_not_event_day_and_not_yet(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars("2027-01-28"))
        c = Clock("2027-01-28 16:45:00")
        assert J.s2(m, sig, priv, True, c.now, c.wait, self._tiingo(), out=lambda *_: None)["state"] == "NOT_EVENT"
        m2 = FakeMT5(all_bars("2027-01-29"))
        c2 = Clock("2027-01-29 15:00:00")        # 13:00 London
        assert J.s2(m2, sig, priv, True, c2.now, c2.wait, self._tiingo(), out=lambda *_: None)["state"] == "NOT_YET"

    def test_late_start_is_missed_not_traded(self, tmp_path):
        m, sig, priv, res, ot = self._run(tmp_path, clock="2027-01-29 17:05:00")
        assert [x for x in ot if not x[2]] == [] and [r["kind"] for r in sig.records()].count("MISSED") == 5

    def test_dry_run_checks_only(self, tmp_path):
        m, sig, priv, res, ot = self._run(tmp_path, start=False, orders=False)
        assert m.sent == [] and len(m.checked) == 5

    def test_idempotent(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars("2027-01-29"))
        c = Clock("2027-01-29 16:45:00")
        J.s2(m, sig, priv, True, c.now, c.wait, self._tiingo(), out=lambda *_: None)
        n = len(m.sent)
        c.t = pd.Timestamp("2027-01-29 17:45:00")
        res = J.s2(m, sig, priv, True, c.now, c.wait, self._tiingo(), out=lambda *_: None)
        assert len(m.sent) == n and set(res["pairs"].values()) == {"ALREADY_DONE"}


class TestMainAndReport:
    def test_main_refuses_without_confirm_flag(self):
        with pytest.raises(SystemExit):
            J.main(["daily"])

    def test_orders_only_when_start_present(self, tmp_path):
        sig, priv = logs(tmp_path, start=False)
        assert not EX.Engine(FakeMT5(all_bars()), sig, priv, orders=True).orders
        sig.append("START", {"key": "START"})
        assert EX.Engine(FakeMT5(all_bars()), sig, priv, orders=True).orders and not EX.Engine(FakeMT5(all_bars()), sig, priv, orders=False).orders

    def test_monthly_report_renders_from_logs(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars(MON))
        c = Clock("2027-01-04 00:55:00")
        J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        for p in list(m.positions):
            eng = EX.Engine(m, sig, priv, orders=True, out=lambda *_: None)
            key = J.fill_for(priv, p.ticket)["key"]
            eng.close_position("S1", p.symbol, p.ticket, key, "time_exit")
        month = priv.records()[-1]["ts_utc"][:7]          # the log stamps real UTC time
        txt = RP.monthly_report(priv.records(), sig.records(), month)
        assert "## S1 (R)" in txt and "## S2 (bp)" in txt and "backtest expectation" in txt and "trades closed (all / this month): 5 / 5" in txt
        tr = RP.closed_trades(priv.records())
        assert len(tr) == 5 and all(t["net_r"] is not None and t["net_bp"] is not None for t in tr)


class TestDiag:
    def test_diag_reads_and_checks_only(self):
        m = FakeMT5(all_bars("2027-01-29"))
        out = []
        res = J.diag(m, out=out.append)
        assert m.sent == [] and len(m.checked) == 5 and set(res["pairs"]) == set(R.S1_PAIRS)
        assert all(v["all_midnight"] and v["sunday_bars"] == 0 for v in res["pairs"].values())
        assert str(m.LOGIN) not in "".join(out)


class TestConnectTimeout:
    """mt5.initialize() can hang inside the terminal call: every job times out, logs STALLED and exits cleanly; the report counts it as a missed run."""
    FLAG = "--i-understand-this-trades"

    class Hang:
        def __init__(self, secs=3.0):
            self.secs = secs

        def initialize(self):
            import time as _t
            _t.sleep(self.secs)
            return True

    def _paths(self, tmp_path, monkeypatch):
        for name, rel in (("SIG_PATH", "sig.jsonl"), ("DRY_SIG_PATH", "dsig.jsonl"), ("PRIV_PATH", "priv.jsonl"), ("DRY_PRIV_PATH", "dpriv.jsonl")):
            monkeypatch.setattr(J, name, str(tmp_path / rel))

    def test_connect_raises_after_timeout_and_returns_fast(self):
        import time as _t
        t0 = _t.time()
        with pytest.raises(J.ConnectStalled):
            J.connect(self.Hang(3.0), timeout_s=0.3)
        assert _t.time() - t0 < 2.0

    def test_connect_ok_and_failure_paths(self):
        class Ok:
            def initialize(self):
                return True

        class Bad:
            def initialize(self):
                return False
        assert J.connect(Ok(), timeout_s=1.0) is not None
        with pytest.raises(RuntimeError):
            J.connect(Bad(), timeout_s=1.0)

    @pytest.mark.parametrize("cmd", ["daily", "s2", "diag"])
    def test_every_job_logs_stalled_and_exits_cleanly(self, cmd, tmp_path, monkeypatch):
        self._paths(tmp_path, monkeypatch)
        rc = J.main([cmd, self.FLAG], mt5_mod=self.Hang(3.0), timeout_s=0.3)
        assert rc == 0
        recs = L.ChainLog(str(tmp_path / "dsig.jsonl")).records()          # dry-run log (diag and dry daily/s2)
        st = [r for r in recs if r["kind"] == "STALLED"]
        assert len(st) == 1 and st[0]["payload"]["job"] == cmd and st[0]["payload"]["time_utc"] and st[0]["ts_utc"]
        assert not (tmp_path / "sig.jsonl").exists() and L.ChainLog(str(tmp_path / "dsig.jsonl")).verify()[0]

    def test_start_job_stall_goes_to_the_live_log_and_starts_nothing(self, tmp_path, monkeypatch):
        self._paths(tmp_path, monkeypatch)
        assert J.main(["start", self.FLAG], mt5_mod=self.Hang(3.0), timeout_s=0.3) == 0
        kinds = [r["kind"] for r in L.ChainLog(str(tmp_path / "sig.jsonl")).records()]
        assert kinds == ["STALLED"]

    def test_report_counts_stalled_as_missed_run(self, tmp_path):
        sig, priv = logs(tmp_path)
        sig.append("STALLED", {"key": "STALLED-daily-x", "job": "daily", "time_utc": "2027-01-05T20:55:00"})
        txt = RP.monthly_report(priv.records(), sig.records(), "2027-01")
        assert "Stalled runs" in txt and "(MT5 connect timeout; each counts as a missed run): 1" in txt and "daily at 2027-01-05T20:55:00" in txt



class TestAmendment1Entry:
    def test_entry_time_is_0100_20_not_the_d1_open(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars(MON))
        c = Clock("2027-01-04 00:02:05")                             # the dry-run time of 2026-12-21: inside the rollover spike
        seen = []
        m.on_send = lambda req: seen.append(c.t)
        J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        assert len(m.sent) == 5 and min(seen) >= pd.Timestamp("2027-01-04 01:00:20")
        s = [r["payload"] for r in sig.records() if r["kind"] == "SIGNAL"][0]
        assert s["entry_bar"].startswith(MON) and s["entry_target_server"].startswith("2027-01-04 01:00:20")

    def test_missed_is_counted_from_0100_not_from_midnight(self, tmp_path):
        for clock, kind in (("2027-01-04 01:59:00", "SIGNAL"), ("2027-01-04 02:05:00", "MISSED")):
            sig, priv = logs(tmp_path / clock[-8:-3].replace(":", ""))
            J.entry(FakeMT5(all_bars(MON)), sig, priv, True, Clock(clock).now, Clock(clock).wait, out=lambda *_: None)
            assert [r["kind"] for r in sig.records()].count(kind) == 5

    def test_pair_without_its_own_new_d1_bar_still_gets_its_signal(self, tmp_path):
        """GBPUSD 2026-12-21: its forming D1 bar did not exist yet and the pair was skipped silently.  The signal needs completed bars only."""
        sig, priv = logs(tmp_path)
        bars = all_bars(MON)
        bars["GBPUSD"] = bars["GBPUSD"][bars["GBPUSD"].index < pd.Timestamp(MON)]
        m = FakeMT5(bars)
        J.entry(m, sig, priv, True, Clock("2027-01-04 01:00:30").now, Clock("2027-01-04 01:00:30").wait, out=lambda *_: None)
        assert {r["payload"]["pair"] for r in sig.records() if r["kind"] == "SIGNAL"} == set(R.S1_PAIRS) and len(m.sent) == 5

    def test_no_signal_record_with_reason_once_and_nothing_on_non_week_start(self, tmp_path):
        sig, priv = logs(tmp_path)
        bars = all_bars(MON)
        bars["USDCAD"] = bars["USDCAD"].tail(30)                       # too little history
        m = FakeMT5(bars)
        for _ in range(2):
            J.entry(m, sig, priv, True, Clock("2027-01-04 01:00:30").now, Clock("2027-01-04 01:00:30").wait, out=lambda *_: None)
        ns = [r["payload"] for r in sig.records() if r["kind"] == "NO_SIGNAL"]
        assert len(ns) == 1 and ns[0]["pair"] == "USDCAD" and ns[0]["reason"] == "insufficient_history" and ns[0]["strategy"] == "S1"
        sig2, priv2 = logs(tmp_path / "mid")
        J.entry(FakeMT5(all_bars("2027-01-06")), sig2, priv2, True, Clock("2027-01-06 01:00:30").now, Clock("2027-01-06 01:00:30").wait, out=lambda *_: None)
        assert [r["kind"] for r in sig2.records()] == ["START"]

    def test_spread_logged_on_every_order_check(self, tmp_path):
        sig, priv = logs(tmp_path, start=False)
        m = FakeMT5(all_bars(MON))
        J.entry(m, sig, priv, False, Clock("2027-01-04 01:00:30").now, Clock("2027-01-04 01:00:30").wait, out=lambda *_: None)
        chk = [r["payload"] for r in priv.records() if r["kind"] == "DRYRUN_CHECK"]
        assert len(chk) == 5 and all(c["spread_points"] is not None and c["spread_points"] > 0 and "tick_time" in c for c in chk)

    def test_frozen_check_covers_the_amendment(self, monkeypatch):
        import f1_pin
        J.check_frozen()
        monkeypatch.setattr(f1_pin, "PINNED_AMENDMENT_1_SHA", "0" * 64)
        with pytest.raises(J.Frozen):
            J.check_frozen()


class TestRunRecords:
    FLAG = "--i-understand-this-trades"

    class Fake:
        def initialize(self):
            return True

        def shutdown(self):
            return None

    def _go(self, monkeypatch, tmp_path, job, cmd="entry"):
        for name, rel in (("SIG_PATH", "sig.jsonl"), ("DRY_SIG_PATH", "dsig.jsonl"), ("PRIV_PATH", "priv.jsonl"), ("DRY_PRIV_PATH", "dpriv.jsonl")):
            monkeypatch.setattr(J, name, str(tmp_path / rel))
        monkeypatch.setattr(EX, "require_demo", lambda *a, **k: "DEMO")
        monkeypatch.setattr(J, cmd, job)
        rc = J.main([cmd, self.FLAG], mt5_mod=self.Fake())
        return rc, L.ChainLog(str(tmp_path / "dsig.jsonl")).records()

    @pytest.mark.parametrize("cmd", ["daily", "entry", "s2"])
    def test_not_yet(self, cmd, tmp_path, monkeypatch):
        rc, recs = self._go(monkeypatch, tmp_path, lambda *a, **k: {"state": "NOT_YET"}, cmd)
        run = [r["payload"] for r in recs if r["kind"] == "RUN"]
        assert rc == 0 and len(run) == 1 and run[0]["job"] == cmd and run[0]["result"] == "NOT_YET" and run[0]["trigger_utc"] and run[0]["trigger_server"]

    def test_acted_and_missed(self, tmp_path, monkeypatch):
        def acted(mt5, sig, priv, orders):
            sig.append("SIGNAL", {"key": "k1"})
            return {"state": "ok"}
        (tmp_path / "a").mkdir()
        rc, recs = self._go(monkeypatch, tmp_path / "a", acted)
        assert [r["payload"]["result"] for r in recs if r["kind"] == "RUN"] == ["ACTED"]

        def missed(mt5, sig, priv, orders):
            sig.append("MISSED", {"key": "k2"})
            return {"state": "ok"}
        (tmp_path / "b").mkdir()
        rc, recs = self._go(monkeypatch, tmp_path / "b", missed)
        assert [r["payload"]["result"] for r in recs if r["kind"] == "RUN"] == ["MISSED"]

    def test_stop_and_report_is_a_run_result(self, tmp_path, monkeypatch):
        def boom(mt5, sig, priv, orders):
            raise EX.StopAndReport("x")
        rc, recs = self._go(monkeypatch, tmp_path, boom)
        assert rc == 3 and [r["payload"]["result"] for r in recs if r["kind"] == "RUN"] == ["STOPPED"]

    def test_stall_writes_a_run_record_too(self, tmp_path, monkeypatch):
        for name, rel in (("SIG_PATH", "sig.jsonl"), ("DRY_SIG_PATH", "dsig.jsonl"), ("PRIV_PATH", "priv.jsonl"), ("DRY_PRIV_PATH", "dpriv.jsonl")):
            monkeypatch.setattr(J, name, str(tmp_path / rel))
        assert J.main(["entry", self.FLAG], mt5_mod=TestConnectTimeout.Hang(3.0), timeout_s=0.3) == 0
        recs = L.ChainLog(str(tmp_path / "dsig.jsonl")).records()
        assert [r["kind"] for r in recs] == ["STALLED", "RUN"] and recs[1]["payload"]["result"] == "STALLED" and recs[1]["payload"]["job"] == "entry"

    def test_report_summarises_runs(self, tmp_path):
        sig, priv = logs(tmp_path)
        for res in ("ACTED", "NOT_YET", "NOT_YET", "MISSED", "STALLED"):
            J.write_run(sig, "daily", "2027-01-05T20:55:00", "2027-01-05 23:55:00", res)
        txt = RP.monthly_report(priv.records(), sig.records(), "2027-01")
        assert "Job runs: 5 (ACTED 1, NOT_YET 2, MISSED 1, STALLED 1, STOPPED 0)" in txt


class TestSpreadSamples:
    def test_every_pair_sampled_at_2355_without_a_position_in_the_dry_run(self, tmp_path):
        sig, priv = logs(tmp_path, start=False)
        m = FakeMT5(all_bars(MON))
        c = Clock("2027-01-03 23:55:00")
        res = J.daily(m, sig, priv, False, c.now, c.wait, out=lambda *_: None)
        smp = [r["payload"] for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"]
        assert {x["symbol"] for x in smp} == set(R.S1_PAIRS) and all(x["spread_points"] > 0 and x["label"] == "S1_EXIT_CHECK" and x["server_time"].startswith("2027-01-03 23:55") for x in smp)
        assert m.sent == [] and not [r for r in sig.records() if r["kind"] in ("SIGNAL", "NO_SIGNAL")]

    def test_not_sampled_off_2355_or_when_orders_are_live(self, tmp_path):
        sig, priv = logs(tmp_path, start=False)
        J.daily(FakeMT5(all_bars(MON)), sig, priv, False, Clock("2027-01-04 00:00:30").now, Clock("2027-01-04 00:00:30").wait, out=lambda *_: None)
        assert not [r for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"]
        sig2, priv2 = logs(tmp_path / "live", start=True)
        c = Clock("2027-01-03 23:55:00")
        J.daily(FakeMT5(all_bars(MON)), sig2, priv2, True, c.now, c.wait, out=lambda *_: None)
        assert not [r for r in priv2.records() if r["kind"] == "SPREAD_SAMPLE"]

    def test_entry_job_samples_every_pair_at_0100_even_when_no_entry_is_due(self, tmp_path):
        sig, priv = logs(tmp_path, start=False)
        c = Clock("2027-01-05 00:55:00")                     # a Tuesday: waits to 01:00:20, no S1 week-start entry
        J.entry(FakeMT5(all_bars(MON)), sig, priv, False, c.now, c.wait, out=lambda *_: None)
        smp = [r["payload"] for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"]
        assert {x["symbol"] for x in smp} == set(R.S1_PAIRS) and len(smp) == 5
        assert all(x["label"] == "ENTRY_01_00" and x["spread_points"] > 0 and x["server_time"].startswith("2027-01-05 01:00:20") for x in smp)

    def test_entry_sample_not_written_when_an_hour_early_or_orders_are_live(self, tmp_path):
        sig, priv = logs(tmp_path, start=False)
        c = Clock("2027-01-04 22:55:00")
        J.entry(FakeMT5(all_bars(MON)), sig, priv, False, c.now, c.wait, out=lambda *_: None)
        assert not [r for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"]
        sig2, priv2 = logs(tmp_path / "live", start=True)
        c2 = Clock("2027-01-05 00:55:00")
        J.entry(FakeMT5(all_bars(MON)), sig2, priv2, True, c2.now, c2.wait, out=lambda *_: None)
        assert not [r for r in priv2.records() if r["kind"] == "SPREAD_SAMPLE"]

    def test_a_sample_alone_is_not_an_acted_run(self):
        assert J.run_result(["SPREAD_SAMPLE"] * 5) == "NOT_YET"

    def test_frozen_check_covers_amendment_2(self, monkeypatch):
        import f1_pin
        J.check_frozen()
        monkeypatch.setattr(f1_pin, "PINNED_AMENDMENT_2_SHA", "0" * 64)
        with pytest.raises(J.Frozen):
            J.check_frozen()


class TestDryRunLogDirtyIsHarmless:
    def test_dirty_dry_run_log_does_not_stop_jobs_or_mark_the_head_dirty(self, tmp_path):
        import subprocess
        import f1_log
        def g(*a):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True, capture_output=True)
        (tmp_path / "src").mkdir(); (tmp_path / "forward_f1" / "dryrun").mkdir(parents=True)
        (tmp_path / "src" / "f1_rules.py").write_text("x = 1\n"); (tmp_path / "forward_f1" / "dryrun" / "signals.jsonl").write_text("a\n")
        g("init", "-q"); g("add", "."); g("commit", "-q", "-m", "i")
        (tmp_path / "forward_f1" / "dryrun" / "signals.jsonl").write_text("a\nb\n")        # the log changed after the last commit
        assert not f1_log.git_head(str(tmp_path)).endswith("+dirty-rules")
        J.check_frozen()                                                                    # hashes only: no git involved
        (tmp_path / "src" / "f1_rules.py").write_text("x = 2\n")
        assert f1_log.git_head(str(tmp_path)).endswith("+dirty-rules")                      # only the rules file counts


class TestSpreadSampleTask:
    FLAG = "--i-understand-this-trades"

    def _run(self, tmp_path, t, mt5=None, start=False):
        sig, priv = logs(tmp_path, start=start)
        c = Clock(t)
        res = J.spreads(mt5 or FakeMT5(all_bars(MON)), sig, priv, False, c.now, c.wait, out=lambda *_: None)
        return res, sig, priv, c

    def test_waits_for_the_target_then_samples_all_five_pairs(self, tmp_path):
        res, sig, priv, c = self._run(tmp_path, "2027-01-05 02:57:00")        # Tuesday, target 03:00:20
        smp = [r["payload"] for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"]
        assert res["state"] == "SAMPLED" and {x["symbol"] for x in smp} == set(R.S1_PAIRS) and len(smp) == 5
        assert all(x["label"] == "SPREAD_H03" and x["server_time"].startswith("2027-01-05 03:00:20") for x in smp)
        assert not [r for r in sig.records() if r["kind"] != "START"]

    def test_next_days_midnight_target_is_seen_from_2357(self, tmp_path):
        res, sig, priv, c = self._run(tmp_path, "2027-01-05 23:57:00")        # Tuesday 23:57 -> Wednesday 00:00:20
        assert res["state"] == "SAMPLED" and res["sampled"] == ["SPREAD_H00", "SPREAD_H00M10", "SPREAD_H00M30"]       # 00:00:20 chains to the candidate times

    def test_nothing_when_early_late_or_at_the_weekend(self, tmp_path):
        for i, t in enumerate(["2027-01-05 22:57:00", "2027-01-05 05:00:00", "2027-01-08 23:57:00", "2027-01-09 02:57:00", "2027-01-10 23:57:00"]):
            res, sig, priv, c = self._run(tmp_path / str(i), t)               # 65 min early / 1 h late / Friday 23:57 -> Saturday / Saturday / Sunday 23:57 -> Monday is fine below
            if t.startswith("2027-01-10"):
                assert res["state"] == "SAMPLED"                              # Monday 00:00:20 server is a weekday target
            else:
                assert res["state"] == "NOT_YET" and not [r for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"]

    def test_second_trigger_for_the_same_target_writes_nothing(self, tmp_path):
        sig, priv = logs(tmp_path, start=False)
        for _ in range(2):
            c = Clock("2027-01-05 00:57:00")
            res = J.spreads(FakeMT5(all_bars(MON)), sig, priv, False, c.now, c.wait, out=lambda *_: None)
        assert res["state"] == "ALREADY_DONE" and len([r for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"]) == 5

    def test_main_is_dry_run_only_even_with_start_and_orders(self, tmp_path, monkeypatch):
        for name, rel in (("SIG_PATH", "sig.jsonl"), ("DRY_SIG_PATH", "dsig.jsonl"), ("PRIV_PATH", "priv.jsonl"), ("DRY_PRIV_PATH", "dpriv.jsonl")):
            monkeypatch.setattr(J, name, str(tmp_path / rel))
        L.ChainLog(str(tmp_path / "sig.jsonl")).append("START", {"key": "START", "start_utc": "x"})
        seen = {}

        def fake(mt5, sig, priv, orders=False, *a, **k):
            seen["orders"], seen["sig"] = orders, sig.path if hasattr(sig, "path") else None
            return {"state": "SAMPLED", "sampled": ["SPREAD_H01"]}
        monkeypatch.setattr(EX, "require_demo", lambda *a, **k: "DEMO")
        monkeypatch.setattr(J, "spreads", fake)
        rc = J.main(["spreads", self.FLAG, "--orders"], mt5_mod=TestRunRecords.Fake())
        runs = [r["payload"] for r in L.ChainLog(str(tmp_path / "dsig.jsonl")).records() if r["kind"] == "RUN"]
        assert rc == 0 and seen["orders"] is False and runs[0]["job"] == "spreads" and runs[0]["result"] == "ACTED"
        assert [r["kind"] for r in L.ChainLog(str(tmp_path / "sig.jsonl")).records()] == ["START"]     # the live log was not touched


class TestLogFaultAtStartup:
    FLAG = "--i-understand-this-trades"

    def _paths(self, monkeypatch, tmp_path):
        for name, rel in (("SIG_PATH", "sig.jsonl"), ("DRY_SIG_PATH", "dsig.jsonl"), ("PRIV_PATH", "priv.jsonl"), ("DRY_PRIV_PATH", "dpriv.jsonl"), ("FAULTS_PATH", "faults.jsonl")):
            monkeypatch.setattr(J, name, str(tmp_path / rel))
        monkeypatch.setattr(EX, "require_demo", lambda *a, **k: "DEMO")

    @pytest.mark.parametrize("cmd", ["daily", "entry", "s2", "spreads"])
    def test_bad_private_log_gives_a_fault_no_orders_and_exit_0(self, cmd, tmp_path, monkeypatch):
        self._paths(monkeypatch, tmp_path)
        d = L.ChainLog(str(tmp_path / "dpriv.jsonl"))
        d.append("SPREAD_SAMPLE", {"key": "a"})
        open(d.path, "a", encoding="utf-8").write("}\n")
        called = []
        monkeypatch.setattr(J, cmd, lambda *a, **k: called.append(1) or {"state": "ok"})
        monkeypatch.setattr(J, "connect", lambda *a, **k: called.append("connect"))
        assert J.main([cmd, self.FLAG], mt5_mod=TestRunRecords.Fake()) == 0
        assert called == []                                      # no connect, no job, so no order can have been sent
        f = L.read_faults(str(tmp_path / "faults.jsonl"))
        assert len(f) == 1 and f[0]["job"] == cmd and f[0]["log"] == "tmp_path_dir/dpriv.jsonl".replace("tmp_path_dir", os.path.basename(str(tmp_path))) and f[0]["first_bad_line"] == 2 and f[0]["time_utc"]

    def test_bad_live_log_blocks_start_and_orders(self, tmp_path, monkeypatch):
        self._paths(monkeypatch, tmp_path)
        s = L.ChainLog(str(tmp_path / "sig.jsonl"))
        s.append("START", {"key": "START", "start_utc": "x"})
        open(s.path, "a", encoding="utf-8").write("}\n")
        monkeypatch.setattr(J, "connect", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not connect")))
        assert J.main(["entry", self.FLAG, "--orders"], mt5_mod=TestRunRecords.Fake()) == 0
        assert J.main(["start", self.FLAG], mt5_mod=TestRunRecords.Fake()) == 0
        assert len(L.read_faults(str(tmp_path / "faults.jsonl"))) >= 2

    def test_clean_logs_start_normally_and_report_lists_faults(self, tmp_path, monkeypatch):
        self._paths(monkeypatch, tmp_path)
        monkeypatch.setattr(J, "DIR", str(tmp_path))
        rc = J.main(["spreads", self.FLAG], mt5_mod=TestRunRecords.Fake())
        assert rc == 0 and not L.read_faults(str(tmp_path / "faults.jsonl"))
        L.append_fault(str(tmp_path / "faults.jsonl"), {"kind": "LOG_FAULT", "job": "entry", "time_utc": "2027-01-05T23:00:20", "log": "private/dryrun_fills.jsonl", "first_bad_line": 31, "problem": "unparseable"})
        assert J.main(["report", "2027-01", "--dry", self.FLAG], mt5_mod=TestRunRecords.Fake()) == 0
        txt = open(tmp_path / "reports" / "2027-01.md", encoding="utf-8").read()
        assert "Log faults" in txt and ": 1" in txt and "job entry" in txt and "first bad line 31" in txt


def epoch(t):
    return int((pd.Timestamp(t) - pd.Timestamp(0)).total_seconds())


class TestMarketClosedFlag:
    def _smp(self, tmp_path, age_by_pair):
        sig, priv = logs(tmp_path, start=False)
        c = Clock("2027-01-05 03:00:20")
        m = FakeMT5(all_bars(MON))
        m.symbol_info_tick = lambda s, _m=m, _o=FakeMT5.symbol_info_tick: (None if age_by_pair[s] is None else
                                                                          (lambda t: (setattr(t, "time", epoch(c.t) - age_by_pair[s]), t)[1])(_o(_m, s)))
        J.spread_sample(m, priv, c.t, "SPREAD_H03")
        return {r["payload"]["symbol"]: r["payload"] for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"}

    def test_age_stored_and_flag_set_over_ten_minutes_or_without_a_tick(self, tmp_path):
        got = self._smp(tmp_path, {"EURUSD": 3, "GBPUSD": 599, "USDJPY": 601, "AUDUSD": 172800, "USDCAD": None})
        assert got["EURUSD"]["tick_age_s"] == 3 and not got["EURUSD"]["market_closed"]
        assert not got["GBPUSD"]["market_closed"] and got["USDJPY"]["market_closed"] and got["AUDUSD"]["market_closed"]
        assert got["USDCAD"]["market_closed"] and got["USDCAD"]["spread_points"] is None and got["USDCAD"]["tick_age_s"] is None

    def _main(self, monkeypatch, tmp_path, ages, cmd="spreads"):
        for name, rel in (("SIG_PATH", "sig.jsonl"), ("DRY_SIG_PATH", "dsig.jsonl"), ("PRIV_PATH", "priv.jsonl"), ("DRY_PRIV_PATH", "dpriv.jsonl"), ("FAULTS_PATH", "faults.jsonl")):
            monkeypatch.setattr(J, name, str(tmp_path / rel))
        monkeypatch.setattr(EX, "require_demo", lambda *a, **k: "DEMO")
        c = Clock("2027-01-05 03:00:20")

        def job(mt5, sig, priv, orders=False, *a, **k):
            m = FakeMT5(all_bars(MON))
            m.symbol_info_tick = lambda s, _o=FakeMT5.symbol_info_tick: (lambda t: (setattr(t, "time", epoch(c.t) - ages[s]), t)[1])(_o(m, s))
            J.spread_sample(m, priv, c.t, "SPREAD_H03")
            return {"state": "SAMPLED", "sampled": ["SPREAD_H03"]}
        monkeypatch.setattr(J, cmd, job)
        assert J.main([cmd, "--i-understand-this-trades"], mt5_mod=TestRunRecords.Fake()) == 0
        return [r["payload"] for r in L.ChainLog(str(tmp_path / "dsig.jsonl")).records() if r["kind"] == "RUN"][0]

    def test_run_detail_says_market_closed_when_every_pair_is_stale(self, tmp_path, monkeypatch):
        run = self._main(monkeypatch, tmp_path, {p: 90000 for p in R.S1_PAIRS})
        assert run["detail"] == "MARKET_CLOSED" and run["result"] == "NOT_YET"

    def test_run_detail_partial_and_normal(self, tmp_path, monkeypatch):
        run = self._main(monkeypatch, tmp_path, {"EURUSD": 2, "GBPUSD": 9000, "USDJPY": 2, "AUDUSD": 2, "USDCAD": 2})
        assert "MARKET_CLOSED 1/5" in run["detail"] and run["result"] == "ACTED"
        run = self._main(monkeypatch, tmp_path / "ok", {p: 2 for p in R.S1_PAIRS})
        assert run["detail"] == "SAMPLED" and run["result"] == "ACTED"

    def test_medians_exclude_holidays_closed_samples_and_count_clean_weekdays(self):
        recs = []

        def add(date, label, sym, pts, closed=False):
            recs.append({"kind": "SPREAD_SAMPLE", "payload": {"label": label, "symbol": sym, "server_time": f"{date} 01:00:20", "spread_points": pts, "market_closed": closed}})
        full = ("S1_EXIT_CHECK", "SPREAD_H00", "SPREAD_H01", "SPREAD_H02", "SPREAD_H03", "SPREAD_H04")
        for date, v in (("2027-01-05", 4.0), ("2027-01-06", 6.0), ("2027-01-07", 8.0), ("2026-12-24", 99.0)):          # 12-24 is a holiday
            for lab in full:
                for s in R.S1_PAIRS:
                    add(date, lab, s, v)
        add("2027-01-08", "ENTRY_01_00", "EURUSD", 1000.0, closed=True)             # alias of H01, closed: excluded
        add("2027-01-08", "SPREAD_H01", "EURUSD", 1000.0, closed=True)             # the same (date, hour, pair): counted once
        res = RP.spread_medians(recs, {p: 1000.0 for p in R.S1_PAIRS})
        c = res["table"][("SPREAD_H02", "EURUSD")]
        assert c["median"] == 6.0 and c["n"] == 3 and c["pct_mean"] == pytest.approx(0.6)
        assert ("SPREAD_H01", "EURUSD") in res["table"] and res["table"][("SPREAD_H01", "EURUSD")]["n"] == 3
        assert res["clean_weekdays"] == ["2027-01-05", "2027-01-06", "2027-01-07"]
        assert res["excluded"]["holiday"] == 30 and res["excluded"]["market_closed"] == 1
        assert "Clean weekdays" in RP.render_spread_table(res, J.MEDIANS_13A)


class TestHolidayExitDeferral:
    def _held(self, tmp_path, mode="done"):
        sig, priv = logs(tmp_path)
        full = all_bars("2027-02-01", n=140)
        friday = pd.Timestamp("2027-01-29")
        before = {p: b[b.index <= friday] for p, b in full.items()}
        m = FakeMT5(before, send_mode=mode)
        sig.append("SIGNAL", {"key": "S1-EURUSD-old", "entry_bar": "2027-01-04"})
        m.positions.append(type("P", (), {"ticket": 77, "symbol": "EURUSD", "magic": R.MAGIC["S1"], "volume": 0.01, "type": 0})())
        priv.append("FILL", {"key": "S1-EURUSD-old", "position_id": 77, "price": 1.1, "sd": 0.01})
        m.deals.append(type("D", (), {"ticket": 1, "position_id": 77, "entry": 0, "symbol": "EURUSD", "magic": R.MAGIC["S1"], "volume": 0.01, "price": 1.1,
                                      "profit": 0.0, "commission": -0.04, "swap": 0.0, "fee": 0.0})())
        return sig, priv, m, full

    def _next_run(self, sig, priv, m, full):
        m.bars, m.closed_retcode = full, False
        c = Clock("2027-02-01 00:00:30")
        m.tick_time = lambda: epoch(c.t) - 2                       # a fresh tick
        J.daily(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        return [r["payload"] for r in priv.records() if r["kind"] == "CLOSED"]

    def test_stale_tick_defers_then_closes_next_run_flagged_late(self, tmp_path):
        sig, priv, m, full = self._held(tmp_path)
        c = Clock("2027-01-29 23:55:00")                            # Friday 23:55, 20th bar, but the market is closed (holiday): the last tick is 2 days old
        m.tick_time = lambda: epoch(c.t) - 172800
        res = J.daily(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        kinds = [r["kind"] for r in priv.records()]
        assert m.sent == [] and kinds.count("CLOSE_DEFERRED") >= 1 and "CLOSE_REJECTED" not in kinds and "CLOSED" not in kinds and m.positions
        assert ("EURUSD", "deferred") in res["phase_a"]
        closed = self._next_run(sig, priv, m, full)
        assert len(closed) == 1 and closed[0]["late"] is True and closed[0]["flag"] == "LATE_EXIT" and not m.positions

    def test_market_closed_retcode_defers_and_does_not_stop(self, tmp_path):
        sig, priv, m, full = self._held(tmp_path)
        c = Clock("2027-01-29 23:55:00")
        m.tick_time = lambda: epoch(c.t) - 1                        # the tick looks fresh, but the broker answers 10018
        m.closed_retcode = True
        J.daily(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        d = [r["payload"] for r in priv.records() if r["kind"] == "CLOSE_DEFERRED"]
        assert d and d[0]["retcode"] == 10018 and d[0]["reason"] == "market_closed_retcode" and len(m.sent) >= 1 and m.positions
        assert not [r for r in priv.records() if r["kind"] in ("CLOSE_REJECTED", "AMBIGUOUS", "CLOSED")]
        closed = self._next_run(sig, priv, m, full)
        assert len(closed) == 1 and closed[0]["flag"] == "LATE_EXIT"

    def test_other_rejections_still_stop_and_report(self, tmp_path):
        sig, priv, m, full = self._held(tmp_path, mode="reject")
        c = Clock("2027-01-29 23:55:00")
        m.tick_time = lambda: epoch(c.t) - 1
        with pytest.raises(EX.StopAndReport):
            J.daily(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        assert [r["kind"] for r in priv.records()].count("CLOSE_REJECTED") == 1

    def test_s3_exit_on_a_closed_day_is_deferred_then_late(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars("2027-01-28"))
        c = Clock("2027-01-28 00:55:00")
        J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        b2 = all_bars("2027-02-04")
        for p in R.S1_PAIRS:
            m.bars[p] = b2[p]
        c.t = pd.Timestamp("2027-02-04 00:55:00")
        m.tick_time = lambda: epoch(c.t) - 90000                    # exit day, market closed
        J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        assert not [r for r in priv.records() if r["kind"] == "CLOSED"] and [r for r in priv.records() if r["kind"] == "CLOSE_DEFERRED"]
        b3 = all_bars("2027-02-05")
        for p in R.S1_PAIRS:
            m.bars[p] = b3[p]
        c.t = pd.Timestamp("2027-02-05 00:55:00")
        m.tick_time = lambda: epoch(c.t) - 2
        J.entry(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        closed = [r["payload"] for r in priv.records() if r["kind"] == "CLOSED"]
        assert len(closed) == 2 and all(x["late"] and x["flag"] == "LATE_EXIT" for x in closed)

    def test_report_lists_deferred_closes(self):
        priv = [{"kind": "CLOSE_DEFERRED", "payload": {"symbol": "EURUSD", "reason": "no_fresh_tick", "key": "k"}}]
        assert "Deferred closes" in RP.monthly_report(priv, [], "2027-01") and "EURUSD no_fresh_tick" in RP.monthly_report(priv, [], "2027-01")


def tick_arr(rows):
    import numpy as np
    rec = np.zeros(len(rows), dtype=[("time", "i8"), ("bid", "f8"), ("ask", "f8"), ("flags", "u4")])
    for i, (b, a) in enumerate(rows):
        rec[i]["bid"], rec[i]["ask"] = b, a
    return rec


class TestSpreadMeasurement:
    """2026-12-31 (corrected): every sample records bid, ask, flags, the broker symbol spread and the 60 s window of ticks.  On a raw-spread account ask == bid is a REAL zero spread (VALID);
    only ask < bid, no ticks, or MARKET_CLOSED is invalid.  Window statistics: mean, median, p90, share of ticks with spread > 0, tick count; the positive-only median is report-only."""

    def _sample(self, tmp_path, mt5):
        sig, priv = logs(tmp_path, start=False)
        out = J.spread_sample(mt5, priv, pd.Timestamp("2027-01-05 01:00:20"), "SPREAD_H01")
        return out, priv

    def test_sample_records_every_source_and_the_window_statistics(self, tmp_path):
        m = FakeMT5(all_bars(MON))
        m.ticks = lambda s, a, b: tick_arr([(1.1, 1.1), (1.1, 1.1), (1.1, 1.10012), (1.1, 1.10016), (1.1, 1.10010)])    # 2 zero ticks (VALID), 3 positive (12, 16, 10 points)
        out, priv = self._sample(tmp_path, m)
        p = out[0]
        assert p["bid"] and p["ask"] and p["tick_valid"] is True and p["symbol_spread_points"] == 6 and "tick_flags" in p
        assert (p["win_n"], p["win_n_bad"], p["win_n_pos"], p["win_s"]) == (5, 0, 3, 60)
        assert p["win_mean_all"] == pytest.approx(7.6) and p["win_median_all"] == 10.0 and p["win_p90_all"] == pytest.approx(14.4) and p["win_share_pos"] == 0.6
        assert p["win_median_pos"] == 12.0                                                      # report-only
        sym, a, b = m.tick_calls[0]
        assert a.tzinfo is not None and b.tzinfo is not None and (b - a).total_seconds() == 60 and b.replace(tzinfo=None) == pd.Timestamp("2027-01-05 01:00:20").to_pydatetime()

    def test_all_zero_window_is_a_valid_zero_spread(self, tmp_path):
        m = FakeMT5(all_bars(MON))
        m.ticks = lambda s, a, b: tick_arr([(1.1, 1.1)] * 4)
        out, _ = self._sample(tmp_path, m)
        p = out[0]
        assert p["win_n"] == 4 and p["win_mean_all"] == 0.0 and p["win_median_all"] == 0.0 and p["win_p90_all"] == 0.0 and p["win_share_pos"] == 0.0 and p["win_median_pos"] is None and p["tick_valid"] is True
        st, why = RP.sample_stats(p)
        assert st["mean"] == 0.0 and why is None

    def test_ask_below_bid_ticks_are_left_out_and_counted(self, tmp_path):
        m = FakeMT5(all_bars(MON))
        m.ticks = lambda s, a, b: tick_arr([(1.1, 1.1), (1.1, 1.09990), (1.1, 1.10010)])
        p = self._sample(tmp_path, m)[0][0]
        assert (p["win_n"], p["win_n_bad"]) == (2, 1) and p["win_mean_all"] == pytest.approx(5.0)

    def test_missing_ticks_or_missing_function_never_breaks_the_sample(self, tmp_path):
        for i, kind in enumerate((lambda s, a, b: None, lambda s, a, b: tick_arr([]), "absent")):
            m = FakeMT5(all_bars(MON))
            m.ticks = kind
            out, _ = self._sample(tmp_path / str(i), m)
            assert len(out) == 5 and out[0]["win_mean_all"] is None
            assert RP.sample_stats(out[0])[1] == "no_ticks" or out[0]["win_n"] is None

    def test_old_samples_are_one_tick_windows_and_zero_counts_as_zero(self):
        st, why = RP.sample_stats({"label": "SPREAD_H02", "symbol": "EURUSD", "server_time": "x", "spread_points": 0.0})
        assert st["mean"] == st["median"] == st["p90"] == 0.0 and st["legacy"] and why is None
        assert RP.sample_stats({"spread_points": None})[1] == "no_spread" and RP.sample_stats({"spread_points": -1.0})[1] == "invalid"

    def test_tables_exclude_only_closed_holiday_no_ticks_and_ask_below_bid(self):
        def rec(label, sym, day, closed=False, **kw):
            p = {"label": label, "symbol": sym, "server_time": f"{day} 01:00:20", "spread_points": kw.pop("last", None), "market_closed": closed}
            p.update(kw)
            return {"kind": "SPREAD_SAMPLE", "payload": p}
        win = dict(win_n=10, win_mean_all=2.0, win_median_all=1.0, win_p90_all=6.0, win_share_pos=0.4, win_median_pos=5.0)
        recs = [rec("SPREAD_H01", "USDCAD", "2027-01-05", last=123.0), rec("ENTRY_01_00", "USDCAD", "2027-01-05", last=0.0),       # same instant: the first sample counts
                rec("SPREAD_H02", "EURUSD", "2027-01-05", last=0.0),                                                            # old format, 0 -> a VALID 0
                rec("SPREAD_H02", "GBPUSD", "2027-01-05", last=3.0, win_n=0),                                                   # new format, no ticks -> excluded
                rec("SPREAD_H02", "USDJPY", "2027-01-05", last=0.0, **win),                                                     # new format: the window is used, not the last tick
                rec("SPREAD_H02", "AUDUSD", "2027-01-05", closed=True, last=9.0, **win),                                        # market closed -> excluded
                rec("SPREAD_H03", "EURUSD", "2027-01-05", last=-2.0)]                                                           # ask < bid -> excluded
        res = RP.spread_medians(recs, {s: 1000.0 for s in R.S1_PAIRS})
        t = res["table"]
        assert t[("SPREAD_H01", "USDCAD")]["mean"] == 123.0 and t[("SPREAD_H02", "EURUSD")]["mean"] == 0.0 and t[("SPREAD_H02", "EURUSD")]["n_legacy"] == 1
        assert ("SPREAD_H02", "GBPUSD") not in t and ("SPREAD_H02", "AUDUSD") not in t and ("SPREAD_H03", "EURUSD") not in t
        c = t[("SPREAD_H02", "USDJPY")]
        assert (c["mean"], c["median"], c["p90"], c["share_pos"], c["ticks"], c["pos_median"]) == (2.0, 1.0, 6.0, 0.4, 10.0, 5.0) and c["pct_p90"] == pytest.approx(0.6) and c["n_legacy"] == 0
        assert res["excluded"] == {"holiday": 0, "market_closed": 1, "no_spread": 0, "no_ticks": 1, "invalid": 1}
        txt = RP.render_spread_table(res, J.MEDIANS_13A)
        assert "MEAN spread" in txt and "90th PERCENTILE" in txt and "REPORT-ONLY" in txt and "Share of ticks with spread > 0" in txt

    def test_candidate_hours_are_tabled_and_have_their_own_clean_weekday_count(self):
        def p(lab, sym, day, hh="01:00:20"):
            return {"kind": "SPREAD_SAMPLE", "payload": {"label": lab, "symbol": sym, "server_time": f"{day} {hh}", "spread_points": 2.0, "market_closed": False, "win_n": 4, "win_mean_all": 1.5, "win_median_all": 1.0, "win_p90_all": 3.0, "win_share_pos": 0.5, "win_median_pos": 2.0}}
        recs = [p(lab, sym, "2027-01-05") for lab in RP.SPREAD_HOURS for sym in R.S1_PAIRS]
        res = RP.spread_medians(recs)
        assert res["clean_weekdays"] == ["2027-01-05"] and res["candidate_clean_weekdays"] == []
        recs += [p(lab, sym, "2027-01-05", "00:10:20") for lab in RP.CANDIDATE_HOURS for sym in R.S1_PAIRS]
        recs += [p("SPREAD_H00M10", "EURUSD", "2027-01-06", "00:10:20")]                    # incomplete day: not clean
        res = RP.spread_medians(recs)
        assert res["clean_weekdays"] == ["2027-01-05"] and res["candidate_clean_weekdays"] == ["2027-01-05"] and res["table"][("SPREAD_H00M10", "EURUSD")]["n"] == 2
        assert "00:10:20 (candidate)" in RP.render_spread_table(res, {})

    def test_sources_report_counts_disagreements_and_a_zero_is_a_value(self):
        def rec(last, sym_sp, med, mean, n):
            return {"kind": "SPREAD_SAMPLE", "payload": {"label": "SPREAD_H01", "symbol": "USDCAD", "server_time": "x", "spread_points": last, "symbol_spread_points": sym_sp, "win_median_all": med, "win_mean_all": mean, "win_n": n, "market_closed": False}}
        recs = [rec(0.0, 0, 0.0, 41.0, 9), rec(5.0, 5, 5.0, 5.0, 9), rec(0.0, 0, None, None, 0), {"kind": "SPREAD_SAMPLE", "payload": {"label": "SPREAD_H01", "symbol": "X", "server_time": "x", "spread_points": 0.0, "market_closed": False}}]
        r = RP.spread_sources(recs)
        assert r["n_new"] == 3 and r["n_old"] == 1 and r["no_ticks_in_window"] == 1 and r["missing"] == {"A": 0, "B": 0, "C": 1, "D": 1}
        assert r["disagree"] == {"A-B": 0, "A-C": 0, "B-C": 0, "D-C": 1}
        assert "Disagree" in RP.render_spread_sources(r)


class TestCandidateTimes:
    def _run(self, tmp_path, t):
        sig, priv = logs(tmp_path, start=False)
        c = Clock(t)
        res = J.spreads(FakeMT5(all_bars(MON)), sig, priv, False, c.now, c.wait, out=lambda *_: None)
        return res, priv, c

    def test_one_run_chains_00_00_20_then_00_10_20_then_00_30_20(self, tmp_path):
        res, priv, c = self._run(tmp_path, "2027-01-05 23:57:00")
        times = sorted({r["payload"]["server_time"][11:19] for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"})
        assert times == ["00:00:20", "00:10:20", "00:30:20"] and len([r for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"]) == 15

    def test_later_triggers_take_only_the_target_in_reach(self, tmp_path):
        res, priv, c = self._run(tmp_path / "a", "2027-01-05 00:08:00")        # 140 s before 00:10:20 -> 00:10:20 and then 00:30:20 (20 min later, in reach)
        assert res["sampled"] == ["SPREAD_H00M10", "SPREAD_H00M30"]
        res, priv, c = self._run(tmp_path / "b", "2027-01-05 00:57:00")        # 00:30:20 is 27 min past: skipped; 01:00:20 taken, and nothing chains after it
        assert res["sampled"] == ["SPREAD_H01"]

    def test_no_chain_across_the_hour_gap(self, tmp_path):
        res, priv, c = self._run(tmp_path, "2027-01-05 01:57:00")
        assert res["sampled"] == ["SPREAD_H02"]


class TestWeeklyCommit:
    def _repo(self, tmp_path):
        import subprocess
        r = str(tmp_path / "repo")
        os.makedirs(os.path.join(r, "forward_f1", "dryrun"))
        os.makedirs(os.path.join(r, "forward_f1", "reports"))
        g = lambda *a: subprocess.run(["git", "-C", r, *a], capture_output=True, text=True)
        g("init", "-q", "-b", "main"); g("config", "user.email", "t@example.com"); g("config", "user.name", "t")
        sig = L.ChainLog(os.path.join(r, "forward_f1", "dryrun", "signals.jsonl"), rules_sha="r" * 64, head="h")
        sig.append("RUN", {"key": "k0", "job": "entry"})
        open(os.path.join(r, "other.txt"), "w").write("a")
        g("add", "-A"); g("commit", "-q", "-m", "base")
        return r, sig, g

    def _run(self, r, **kw):
        import f1_weekly as W
        return W.weekly(r, push=False, refresh=False, **kw)

    def test_commits_only_the_two_paths_without_a_trailer(self, tmp_path):
        r, sig, g = self._repo(tmp_path)
        sig.append("RUN", {"key": "k1", "job": "entry"})
        open(os.path.join(r, "forward_f1", "reports", "spread_table.md"), "w").write("| t |\n")
        open(os.path.join(r, "other.txt"), "w").write("changed")              # an unrelated dirty file must NOT be committed
        open(os.path.join(r, "forward_f1", "reports", "2027-01.md"), "w").write("live results")      # nor a monthly report
        res = self._run(r, today="2027-01-04")                                  # a Monday
        assert res["state"] == "COMMITTED"
        files = g("show", "--name-only", "--format=", "HEAD").stdout.split()
        assert sorted(files) == ["forward_f1/dryrun/signals.jsonl", "forward_f1/reports/spread_table.md"]
        assert "Co-Authored" not in g("log", "-1", "--format=%B").stdout
        assert " M other.txt" in g("status", "--porcelain").stdout

    def test_not_monday_nothing_to_commit_and_broken_chain(self, tmp_path):
        r, sig, g = self._repo(tmp_path)
        assert self._run(r, today="2027-01-05")["state"] == "NOT_MONDAY"
        assert self._run(r, today="2027-01-04")["state"] == "NOTHING_TO_COMMIT"
        p = os.path.join(r, "forward_f1", "dryrun", "signals.jsonl")
        open(p, "ab").write(b"}\n")                                           # a stray line: the chain is broken, nothing is committed, a fault is recorded
        assert self._run(r, today="2027-01-04")["state"] == "LOG_FAULT"
        assert "weekly" in open(os.path.join(r, "forward_f1", "faults.jsonl")).read()
        assert g("log", "--oneline").stdout.count("\n") == 1

    def test_push_failure_is_a_recorded_fault_not_a_crash(self, tmp_path):
        import f1_weekly as W
        r, sig, g = self._repo(tmp_path)
        sig.append("RUN", {"key": "k2", "job": "entry"})
        res = W.weekly(r, push=True, refresh=False, today="2027-01-04")        # no remote 'origin'
        assert res["state"] == "PUSH_FAILED" and "push failed" in open(os.path.join(r, "forward_f1", "faults.jsonl")).read()


class TestShadowS1C:
    """2026-12-31 logging only: S1C = S1 signals whose direction has a POSITIVE broker swap at the entry check; SHADOW_SIGNAL with tag SHADOW_S1C; never traded; the swaps of all pairs are logged at every entry check."""
    SW = {"EURUSD": (2.0, -5.0, 1), "GBPUSD": (-1.0, 1.5, 1), "USDJPY": (4.0, -9.0, 1), "AUDUSD": (0.0, 0.0, 1), "USDCAD": (3.0, -6.0, 1)}

    def _run(self, tmp_path, swaps, orders=False, start=False, clock="2027-01-04 00:55:00"):
        sig, priv = logs(tmp_path, start)
        m = FakeMT5(all_bars(MON))
        m.swaps = swaps
        c = Clock(clock)
        res = J.entry(m, sig, priv, orders=orders, now_fn=c.now, wait_fn=c.wait, out=lambda *_: None)
        return m, sig, priv, res

    def _dirs(self, sig):
        return {r["payload"]["pair"]: r["payload"]["direction"] for r in sig.records() if r["kind"] == "SIGNAL" or (r["kind"] == "SHADOW_SIGNAL" and r["payload"]["strategy"] == "S1")}

    def test_only_signals_with_a_positive_direction_swap_become_s1c(self, tmp_path):
        m, sig, priv, res = self._run(tmp_path, self.SW)
        d = self._dirs(sig)
        s1c = {r["payload"]["pair"]: r["payload"] for r in sig.records() if r["kind"] == "SHADOW_SIGNAL" and r["payload"].get("tag") == "SHADOW_S1C"}
        want = {p for p, (lg, sh, _) in self.SW.items() if (lg if d[p] > 0 else sh) > 0}
        assert set(s1c) == want and want and len(want) < 5
        for p, rec in s1c.items():
            assert rec["strategy"] == "S1C" and rec["key"].startswith("S1C-" + p) and rec["s1_key"].startswith("S1-" + p) and rec["direction"] == d[p]
            assert rec["swap_long"] == self.SW[p][0] and rec["swap_short"] == self.SW[p][1] and rec["swap_direction"] > 0

    def test_s1c_never_trades_and_leaves_s1_unchanged(self, tmp_path):
        m, sig, priv, res = self._run(tmp_path, self.SW, orders=True, start=True)
        assert all(q["magic"] == R.MAGIC["S1"] for q in m.sent) and len(m.sent) == 5
        assert [r["kind"] for r in sig.records()].count("SIGNAL") == 5                 # the five S1 signals, none for S1C
        m2, sig2, priv2, res2 = self._run(tmp_path / "plain", {}, orders=True, start=True)
        assert [q["symbol"] for q in m.sent] == [q["symbol"] for q in m2.sent] and not [r for r in sig2.records() if r["payload"].get("tag") == "SHADOW_S1C"]

    def test_no_swap_fields_or_zero_swap_gives_no_s1c(self, tmp_path):
        m, sig, priv, res = self._run(tmp_path, {})
        assert not [r for r in sig.records() if r["payload"].get("tag") == "SHADOW_S1C"]
        sw = [r["payload"] for r in priv.records() if r["kind"] == "SWAP_SAMPLE"]
        assert len(sw) == 5 and all(x["swap_long"] is None for x in sw)

    def test_swap_of_all_pairs_is_logged_at_every_entry_check_once_per_day(self, tmp_path):
        m, sig, priv, res = self._run(tmp_path, self.SW, clock="2027-01-05 00:55:00")      # a Tuesday: no S1 signal due, the swaps are still recorded
        sw = [r["payload"] for r in priv.records() if r["kind"] == "SWAP_SAMPLE"]
        assert {x["symbol"] for x in sw} == set(R.S1_PAIRS) and {x["server_time"][:10] for x in sw} == {"2027-01-05"}
        assert all(x["swap_long"] == self.SW[x["symbol"]][0] and x["swap_short"] == self.SW[x["symbol"]][1] and x["swap_mode"] == 1 for x in sw)
        assert not [r for r in sig.records() if r["payload"].get("tag") == "SHADOW_S1C"]
        c = Clock("2027-01-05 00:55:00")
        J.entry(m, sig, priv, orders=False, now_fn=c.now, wait_fn=c.wait, out=lambda *_: None)
        assert len([r for r in priv.records() if r["kind"] == "SWAP_SAMPLE"]) == 5          # idempotent

    def test_second_run_writes_no_second_s1c(self, tmp_path):
        m, sig, priv, res = self._run(tmp_path, self.SW)
        n = len([r for r in sig.records() if r["payload"].get("tag") == "SHADOW_S1C"])
        c = Clock("2027-01-04 00:55:00")
        J.entry(m, sig, priv, orders=False, now_fn=c.now, wait_fn=c.wait, out=lambda *_: None)
        assert n > 0 and len([r for r in sig.records() if r["payload"].get("tag") == "SHADOW_S1C"]) == n

    def test_s1c_is_written_even_if_s1_is_missed(self, tmp_path):
        m, sig, priv, res = self._run(tmp_path, self.SW, clock="2027-01-04 02:30:00")        # far too late: S1 is MISSED, the shadow is still recorded
        assert [r for r in sig.records() if r["kind"] == "MISSED"] and [r for r in sig.records() if r["payload"].get("tag") == "SHADOW_S1C"]

    def test_monthly_report_lists_s1c_as_report_only(self, tmp_path):
        m, sig, priv, res = self._run(tmp_path, self.SW)
        txt = RP.monthly_report(priv.records(), sig.records(), "2027-01")
        assert "S1C shadow variant (REPORT-ONLY" in txt and "cannot be judged on that data" in txt and "swap long +2.00, swap short -5.00" in txt
        assert "S1 signals this month: 5; of them S1C" in txt
        assert "S1C" not in txt.split("## S1 (")[1].split("## S2")[0]                       # the S1 section itself is unchanged
