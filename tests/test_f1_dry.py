"""Tests for the dry-run / shadow exits (f1_dry), the X2 / X3 shadows (f1_x, f1_cal), the frozen entry-time decision rule and their reports.  Fake MT5, tmp logs; no terminal, no network, never an order."""
import os
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import f1_cal as CAL  # noqa: E402
import f1_dry as DRY  # noqa: E402
import f1_jobs as J  # noqa: E402
import f1_log as L  # noqa: E402
import f1_report as RP  # noqa: E402
import f1_rules as R  # noqa: E402
import f1_signals as SG  # noqa: E402
import f1_x as X  # noqa: E402
from f1_fakes import FakeMT5, all_bars  # noqa: E402

MON = "2027-01-04"


def logs(tmp_path, start=False):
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


def exits(priv):
    return [r["payload"] for r in priv.records() if r["kind"] == "DRYRUN_EXIT"]


# ---------------------------------------------------------------------------------------------------------------------------------- the model
class TestModel:
    def test_swap_nights_counts_midnights_triple_on_wednesday_and_nothing_for_the_weekend(self):
        assert DRY.swap_nights("2027-01-04 01:00:20", "2027-01-04 23:55:00", 3) == 0                 # no midnight
        assert DRY.swap_nights("2027-01-04 01:00:20", "2027-01-05 01:00:00", 3) == 1                 # Monday night
        assert DRY.swap_nights("2027-01-06 01:00:20", "2027-01-07 01:00:00", 3) == 3                 # Wednesday night: triple
        assert DRY.swap_nights("2027-01-08 01:00:20", "2027-01-11 01:00:00", 3) == 0                 # Friday, Saturday, Sunday: none
        assert DRY.swap_nights("2027-01-04 01:00:20", "2027-01-11 01:00:00", 3) == 1 + 1 + 3 + 1 + 0 + 0 + 0   # Mon Tue Wed(3) Thu Fri Sat Sun

    def test_pnl_pays_the_spread_the_commission_and_the_swap(self):
        e = {"strategy": "S1", "symbol": "EURUSD", "side": 1, "point": 1e-5, "quote": 1.10010, "entry_server": "2027-01-04 01:00:20", "swap_long": -2.0, "swap_short": 1.0, "swap_mode": 1,
             "swap_rollover3days": 3, "r_price": 0.0100}
        m = DRY.model_pnl(e, 1.10050, "2027-01-05 23:55:00")                                         # exit at the bid
        assert m["gross_points"] == pytest.approx(40.0) and m["commission_points"] == pytest.approx(4.0)       # $4 per lot round trip = 4e-5 = 4 points on EURUSD
        assert m["swap_nights"] == 1 and m["swap_points"] == pytest.approx(-2.0) and m["net_points"] == pytest.approx(34.0)
        assert m["net_r"] == pytest.approx(34e-5 / 0.0100) and m["net_pips"] == pytest.approx(3.4)
        s = DRY.model_pnl({**e, "side": -1, "quote": 1.1005}, 1.1001, "2027-01-04 23:00:00")         # a short, no midnight: swap 0
        assert s["gross_points"] == pytest.approx(40.0) and s["swap_points"] == 0.0

    def test_commission_in_price_scales_with_the_quote_for_jpy_pairs(self):
        e = {"strategy": "X2", "symbol": "USDJPY", "side": 1, "point": 1e-3, "quote": 150.0, "entry_server": "2027-01-05 01:00:00", "r_price": 0.25}
        assert DRY.model_pnl(e, 150.0, "2027-01-05 03:00:00")["commission_points"] == pytest.approx(4.0 / 1e5 * 150.0 / 1e-3)       # 6 points = 0.6 pip


# ---------------------------------------------------------------------------------------------------------------------------------- S1 / S2 / S3 dry runs and S1C shadows
def s1_month(tmp_path, swaps=None, orders=False, start=False):
    """Monday 2027-01-04 entry job; returns (m, sig, priv, full bars, twentieth bar)."""
    sig, priv = logs(tmp_path, start)
    full = all_bars("2027-02-12", n=170)
    m = FakeMT5({p: b[b.index <= pd.Timestamp(MON)] for p, b in full.items()})
    if swaps:
        m.swaps = swaps
    c = Clock(f"{MON} 00:55:00")
    J.entry(m, sig, priv, orders=orders, now_fn=c.now, wait_fn=c.wait, out=lambda *_: None)
    idx = full["EURUSD"].index
    twentieth = idx[idx >= pd.Timestamp(MON)][19]
    return m, sig, priv, full, twentieth


class TestDryExits:
    def test_entry_logs_the_60s_window_directly(self, tmp_path):
        m, sig, priv, full, tw = s1_month(tmp_path)
        chk = [r["payload"] for r in priv.records() if r["kind"] == "DRYRUN_CHECK"]
        assert len(chk) == 5 and all(c["win_n"] == 3 and c["win_median_all"] is not None and c["entry_server"].startswith(f"{MON} 01:00:20") and c["entry_bar"].startswith(MON) and c["r_price"] == c["sd"] for c in chk)
        assert m.sent == []

    def test_s1_time_exit_at_the_20th_bar_is_scored_once(self, tmp_path):
        m, sig, priv, full, tw = s1_month(tmp_path, swaps={p: (-1.0, -1.0, 1) for p in R.S1_PAIRS})
        for p in R.S1_PAIRS:
            m.bars[p] = full[p][full[p].index <= tw]
        c = Clock(tw + pd.Timedelta(hours=23, minutes=55))
        J.daily(m, sig, priv, False, c.now, c.wait, out=lambda *_: None)
        ex = exits(priv)
        assert len(ex) == 5 and all(x["reason"] == "time_exit" and not x["late"] and x["exit_win_n"] == 3 and x["entry_win_n"] == 3 and x["net_r"] is not None for x in ex)
        assert all(x["swap_nights"] >= 10 and x["swap_points"] == pytest.approx(-x["swap_nights"]) for x in ex)         # held over many rollovers, swap -1 point a night
        assert all(x["commission_points"] > 0 and x["net_points"] == pytest.approx(x["gross_points"] - x["commission_points"] + x["swap_points"]) for x in ex)
        J.daily(m, sig, priv, False, c.now, c.wait, out=lambda *_: None)
        assert len(exits(priv)) == 5                                               # idempotent

    def test_a_stop_touched_on_an_h1_bar_closes_the_position_at_the_stop(self, tmp_path):
        m, sig, priv, full, tw = s1_month(tmp_path)
        e = next(r["payload"] for r in priv.records() if r["kind"] == "DRYRUN_CHECK" and r["payload"]["symbol"] == "EURUSD")
        lo, hi = (e["sl"] - 0.01, e["quote"] + 0.001) if e["side"] > 0 else (e["quote"] - 0.001, e["sl"] + 0.01)
        idx = pd.date_range(f"{MON} 01:00", periods=4, freq="h")
        m.intraday[("EURUSD", "H1")] = pd.DataFrame({"open": e["quote"], "high": [hi] * 4, "low": [e["quote"]] + [lo] * 3, "close": e["quote"]}, index=idx) if e["side"] > 0 else \
            pd.DataFrame({"open": e["quote"], "high": [e["quote"]] + [hi] * 3, "low": [lo] * 4, "close": e["quote"]}, index=idx)
        c = Clock(f"{MON} 23:55:00")
        J.daily(m, sig, priv, False, c.now, c.wait, out=lambda *_: None)
        x = next(x for x in exits(priv) if x["symbol"] == "EURUSD")
        assert x["reason"] == "sl" and x["exit_quote"] == pytest.approx(e["sl"]) and x["stop_target_basis"] == "H1" and x["net_r"] < -1.0 and x["exit_server"] == f"{MON} 02:00:00"

    def test_s2_dry_run_exits_at_1600_london(self, tmp_path):
        dates = pd.bdate_range("2026-12-01", "2027-01-28")

        def tiingo(sym, start, end):
            s = pd.Series(100.0, index=dates)
            if sym == "SPY":
                s[dates > pd.Timestamp("2026-12-31")] = 105.0
            return s[(s.index >= pd.Timestamp(start)) & (s.index <= pd.Timestamp(end))]
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars("2027-01-29"))
        c = Clock("2027-01-29 16:45:00")
        J.s2(m, sig, priv, orders=False, now_fn=c.now, wait_fn=c.wait, tiingo=tiingo, out=lambda *_: None)
        ex = exits(priv)
        assert len(ex) == 5 and all(x["entry_server"] == "2027-01-29 17:00:00" and x["exit_server"] == "2027-01-29 18:00:00" and not x["late"] and x["swap_nights"] == 0 and x["net_bp"] is not None for x in ex)
        assert m.sent == []

    def test_s3_dry_run_exits_on_the_fifth_bar_at_0100_20(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars("2027-01-28"))
        c = Clock("2027-01-28 00:55:00")
        J.entry(m, sig, priv, False, c.now, c.wait, out=lambda *_: None)
        assert [r["payload"]["symbol"] for r in priv.records() if r["kind"] == "DRYRUN_CHECK" and r["payload"]["strategy"] == "S3"] == ["EURUSD", "USDJPY"]
        b2 = all_bars("2027-02-04")
        for p in R.S1_PAIRS:
            m.bars[p] = b2[p]
        c.t = pd.Timestamp("2027-02-04 00:55:00")
        J.entry(m, sig, priv, False, c.now, c.wait, out=lambda *_: None)
        ex = [x for x in exits(priv) if x["strategy"] == "S3"]
        assert len(ex) == 2 and all(x["recorded_server"] >= "2027-02-04 01:00:20" and x["swap_nights"] >= 4 and x["net_bp"] is not None and not x["late"] for x in ex)

    def test_a_stale_tick_leaves_the_position_open_until_a_fresh_one(self, tmp_path):
        m, sig, priv, full, tw = s1_month(tmp_path)
        for p in R.S1_PAIRS:
            m.bars[p] = full[p][full[p].index <= tw]
        c = Clock(tw + pd.Timedelta(hours=23, minutes=55))
        m.tick_time = lambda: int((c.t - pd.Timestamp("1970-01-01")).total_seconds()) - 90000
        J.daily(m, sig, priv, False, c.now, c.wait, out=lambda *_: None)
        assert exits(priv) == []

    def test_s1c_shadow_is_entered_and_scored_even_when_orders_are_live(self, tmp_path):
        m, sig, priv, full, tw = s1_month(tmp_path, swaps={p: (1.5, 1.5, 1) for p in R.S1_PAIRS}, orders=True, start=True)
        sh = [r["payload"] for r in priv.records() if r["kind"] == "SHADOW_ENTRY"]
        assert len(sh) == 5 and all(x["strategy"] == "S1C" and x["sl"] is not None and x["tp"] is not None and x["win_n"] == 3 for x in sh)
        assert not [r for r in priv.records() if r["kind"] == "DRYRUN_CHECK"]                        # live: the real S1 orders are not modelled
        for p in R.S1_PAIRS:
            m.bars[p] = full[p][full[p].index <= tw]
        c = Clock(tw + pd.Timedelta(hours=23, minutes=55))
        J.daily(m, sig, priv, True, c.now, c.wait, out=lambda *_: None)
        ex = exits(priv)
        assert len(ex) == 5 and all(x["strategy"] == "S1C" and x["group"] == "S1C" and x["swap_points"] > 0 for x in ex)         # the swap is a credit on S1C by construction


# ---------------------------------------------------------------------------------------------------------------------------------- calendars and the X rules
class TestCalendar:
    def test_gotobi_placebo_and_holidays(self):
        import datetime as dt
        assert CAL.is_gotobi(dt.date(2027, 1, 5)) and not CAL.is_gotobi(dt.date(2027, 1, 4))
        assert not CAL.is_tokyo_business_day(dt.date(2027, 1, 11)) and CAL.is_tokyo_business_day(dt.date(2027, 1, 12))             # Coming of Age Day
        assert not CAL.is_london_business_day(dt.date(2027, 3, 26)) and CAL.is_london_business_day(dt.date(2027, 3, 25))            # Good Friday (Easter Monday 29 Mar is a bank holiday too)
        assert CAL.in_year_end_skip(dt.date(2027, 12, 30)) and not CAL.in_year_end_skip(dt.date(2027, 1, 4)) and CAL.in_year_end_skip(dt.date(2027, 1, 2))
        assert X.day_type("A1", "2027-01-05") == "gotobi" and X.day_type("A1", "2027-01-04") == "placebo" and X.day_type("A2", "2027-01-11") is None
        assert X.day_type("B_short", "2027-01-04") == "london" and X.day_type("B_short", "2027-12-27") is None and X.day_type("B_short", "2027-03-26") is None

    def test_rule_times_exactly_as_the_study_38_block(self):
        tl = X.timeline("2027-01-05", "2027-01-05")                          # a gotobi Tuesday in GMT
        ent = {(rule): t for t, ev in tl.items() for rule, _ in ev["entries"]}
        assert ent["A1"] == pd.Timestamp("2027-01-04 23:00:00") and ent["A2"] == pd.Timestamp("2027-01-05 00:55:30")
        assert ent["B_short"] == pd.Timestamp("2027-01-05 07:00:00") and ent["B_long"] == pd.Timestamp("2027-01-05 13:00:00")
        assert pd.Timestamp("2027-01-05 00:55:00") in tl and pd.Timestamp("2027-01-05 01:30:00") in tl and pd.Timestamp("2027-01-05 20:45:00") in tl
        lab = {l for ev in tl.values() for l, *_ in ev["samples"]}
        assert lab == {"UTC2300", "UTC0055", "UTC0130", "LON0700", "LON1300", "LON2045"}
        assert X.STOP_PIPS == {"A1": 25.0, "A2": 12.0, "B_short": 60.0, "B_long": 60.0}
        summer = X.timeline("2027-04-06", "2027-04-06")                      # BST: London 07:00 = 06:00 UTC
        assert pd.Timestamp("2027-04-06 06:00:00") in summer and pd.Timestamp("2027-04-06 19:45:00") in summer


def x_mt5(**kw):
    bars = all_bars("2027-01-05")
    m = FakeMT5(bars, **kw)
    m.quote = {"USDJPY": 150.0, "EURUSD": 1.1000}
    return m


class TestXJob:
    def test_a_gotobi_day_a1_a2_are_entered_scored_and_sampled_without_any_order(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = x_mt5()
        c = Clock(SG.server_from_utc(pd.Timestamp("2027-01-04 22:58:00")))
        r1 = X.x_job(m, sig, priv, c.now, c.wait)
        assert r1["state"] == "ok" and sig.has_key("X2-A1-gotobi-2027-01-05")
        s = next(r["payload"] for r in sig.records() if r["payload"].get("key") == "X2-A1-gotobi-2027-01-05")
        assert r1["acted"][0][1:] == ("A1", "SHADOW") and s["tag"] == "SHADOW_X2" and s["direction"] == 1 and s["stop_pips"] == 25.0 and s["entry_target_utc"] == "2027-01-04 23:00:00"
        ent = next(r["payload"] for r in priv.records() if r["kind"] == "SHADOW_ENTRY")
        assert ent["entry_server"] == "2027-01-05 01:00:02" and ent["quote"] == pytest.approx(150.00005) and ent["sl"] == pytest.approx(150.00005 - 0.25) and ent["win_n"] == 3
        c.t = SG.server_from_utc(pd.Timestamp("2027-01-05 00:53:00"))
        X.x_job(m, sig, priv, c.now, c.wait)                                  # A1 exit at 00:55:00, then (chained) A2 entry at 00:55:30
        c.t = SG.server_from_utc(pd.Timestamp("2027-01-05 01:28:00"))
        X.x_job(m, sig, priv, c.now, c.wait)                                  # A2 exit at 01:30:00
        ex = {x["key"]: x for x in exits(priv)}
        assert set(ex) == {"X2-A1-gotobi-2027-01-05", "X2-A2-gotobi-2027-01-05"}
        a1, a2 = ex["X2-A1-gotobi-2027-01-05"], ex["X2-A2-gotobi-2027-01-05"]
        assert a1["group"] == "X2-A1-G" and a1["reason"] == "time_exit" and a1["entry_quote"] == pytest.approx(150.00005) and a1["exit_quote"] == pytest.approx(149.99995)
        assert a1["gross_points"] == pytest.approx(-10.0)                       # paid the fake 1e-4 spread: bought at the ask, sold at the bid (the fake's point is 1e-5)
        assert a1["net_pips"] == pytest.approx((a1["gross_points"] - a1["commission_points"]) / 10) and a1["swap_nights"] == 0
        assert a2["side"] == -1 and a2["recorded_server"] >= "2027-01-05 03:30:00"
        labels = {r["payload"]["label"] for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"}
        assert labels == {"SPREAD_X_UTC2300", "SPREAD_X_UTC0055", "SPREAD_X_UTC0130"}
        assert m.sent == [] and m.checked == []                                # logging only: no order, not even an order check

    def test_idempotent_and_a_second_trigger_writes_nothing(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = x_mt5()
        c = Clock(SG.server_from_utc(pd.Timestamp("2027-01-04 22:58:00")))
        X.x_job(m, sig, priv, c.now, c.wait)
        n = (len(sig.records()), len(priv.records()))
        c.t = SG.server_from_utc(pd.Timestamp("2027-01-04 22:59:00"))
        X.x_job(m, sig, priv, c.now, c.wait)
        assert (len(sig.records()), len(priv.records())) == n

    def test_tokyo_holiday_gives_no_signal_and_no_sample(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = x_mt5()
        c = Clock(SG.server_from_utc(pd.Timestamp("2027-01-10 22:58:00")))          # D = Monday 11 Jan, a Tokyo holiday
        X.x_job(m, sig, priv, c.now, c.wait)
        ns = [r["payload"] for r in sig.records() if r["kind"] == "NO_SIGNAL"]
        assert ns and {n["reason"] for n in ns} == {"tokyo_holiday"}
        assert not [r for r in priv.records() if r["kind"] in ("SPREAD_SAMPLE", "SHADOW_ENTRY")] and not [r for r in sig.records() if r["kind"] == "SHADOW_SIGNAL" and r["payload"]["strategy"] == "X2"]

    def test_x3_long_and_short_on_a_london_day_and_the_london_holiday(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = x_mt5()
        for hh in ("2027-01-04 06:58:00", "2027-01-04 12:58:00", "2027-01-04 20:43:00"):
            c = Clock(SG.server_from_utc(pd.Timestamp(hh)))
            X.x_job(m, sig, priv, c.now, c.wait)
        ex = {x["key"]: x for x in exits(priv) if x["strategy"] == "X3"}
        assert set(ex) == {"X3-B_short-london-2027-01-04", "X3-B_long-london-2027-01-04"} and ex["X3-B_short-london-2027-01-04"]["side"] == -1 and ex["X3-B_long-london-2027-01-04"]["side"] == 1
        assert {r["payload"]["label"] for r in priv.records() if r["kind"] == "SPREAD_SAMPLE"} == {"SPREAD_X_LON0700", "SPREAD_X_LON1300", "SPREAD_X_LON2045"}
        sig2, priv2 = logs(tmp_path / "hol")
        c = Clock(SG.server_from_utc(pd.Timestamp("2027-03-26 06:58:00")))          # Good Friday
        X.x_job(m, sig2, priv2, c.now, c.wait)
        assert {r["payload"]["reason"] for r in sig2.records() if r["kind"] == "NO_SIGNAL"} == {"london_holiday"} and not priv2.records()

    def test_the_stop_is_checked_on_m1_bars_and_wins(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = x_mt5()
        idx = pd.date_range("2027-01-05 01:00", periods=60, freq="min")
        low = np.full(60, 149.99)
        low[10] = 149.60                                                         # 40 pips below: through the 25-pip stop
        m.intraday[("USDJPY", "M1")] = pd.DataFrame({"open": 150.0, "high": 150.05, "low": low, "close": 150.0}, index=idx)
        c = Clock(SG.server_from_utc(pd.Timestamp("2027-01-04 22:58:00")))
        X.x_job(m, sig, priv, c.now, c.wait)
        c.t = SG.server_from_utc(pd.Timestamp("2027-01-05 00:53:00"))
        X.x_job(m, sig, priv, c.now, c.wait)
        a1 = next(x for x in exits(priv) if x["key"] == "X2-A1-gotobi-2027-01-05")
        assert a1["reason"] == "sl" and a1["exit_quote"] == pytest.approx(150.00005 - 0.25) and a1["stop_target_basis"] == "M1" and a1["net_pips"] < -25.0

    def test_a_missed_entry_is_recorded_and_a_late_exit_is_flagged_or_voided(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = x_mt5()
        c = Clock(SG.server_from_utc(pd.Timestamp("2027-01-04 23:10:00")))          # 10 minutes after the A1 entry time
        X.x_job(m, sig, priv, c.now, c.wait)
        assert sig.has_key("MISSED-X2-A1-gotobi-2027-01-05") and not [r for r in priv.records() if r["kind"] == "SHADOW_ENTRY"]
        # an entry that was taken, then an exit found 45 minutes late: void, no P&L
        DRY.shadow_entry(m, priv, SG.server_from_utc(pd.Timestamp("2027-01-05 07:00:02")), key="X3-B_short-london-2027-01-05", strategy="X3", symbol="EURUSD", side=-1, group="X3-B_short-L",
                         sl=1.106, r_price=0.006, exit_server=str(SG.server_from_utc(pd.Timestamp("2027-01-05 13:00:00"))))
        out = DRY.process_exits(m, sig, priv, SG.server_from_utc(pd.Timestamp("2027-01-05 13:45:00")), {"X3"})
        assert len(out) == 1 and out[0]["void"] and out[0]["reason"] == "missed_exit" and "net_pips" not in out[0]


class TestDecisionRule:
    PAIRS = R.S1_PAIRS
    ONE_R = {p: 1000.0 for p in R.S1_PAIRS}

    @staticmethod
    def rec(date, label, sym, mean, median, p90, closed=False, win=True):
        pl = {"label": label, "symbol": sym, "server_time": f"{date} 01:00:20", "market_closed": closed, "spread_points": mean}
        if win:
            pl.update({"win_n": 40, "win_mean_all": mean, "win_median_all": median, "win_p90_all": p90, "win_share_pos": 0.5})
        return {"kind": "SPREAD_SAMPLE", "payload": pl}

    def data(self, bad=(), days=("2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08"), hi=None):
        out = []
        for d in days:
            for lab, _ in RP.DECISION_CANDIDATES:
                for s in self.PAIRS:
                    big = lab in bad
                    base = RP_13A[s]
                    out.append(self.rec(d, lab, s, base * (3 if big else 1), base * (2.5 if big else 1), base * (5 if big else 2)))
        return out

    def test_the_earliest_qualifying_candidate_wins(self):
        r = RP.decide_entry_time(self.data(), J.MEDIANS_13A, self.ONE_R)
        assert r["n_clean"] == 5 and r["decision"] == "SPREAD_H00M10" and r["status"] == "EARLIEST_QUALIFYING"

    def test_median_over_2x_or_p90_over_4x_disqualifies_and_the_next_earliest_wins(self):
        r = RP.decide_entry_time(self.data(bad=("SPREAD_H00M10", "SPREAD_H00M30")), J.MEDIANS_13A, self.ONE_R)
        assert r["decision"] == "SPREAD_H01" and not r["qualifies"]["SPREAD_H00M10"] and r["qualifies"]["SPREAD_H02"]
        only_p90 = [x for x in self.data()]
        for x in only_p90:
            if x["payload"]["label"] == "SPREAD_H00M10" and x["payload"]["symbol"] == "USDCAD":
                x["payload"]["win_p90_all"] = 4.01 * J.MEDIANS_13A["USDCAD"]
        assert RP.decide_entry_time(only_p90, J.MEDIANS_13A, self.ONE_R)["decision"] == "SPREAD_H00M30"
        edge = self.data()
        for x in edge:
            if x["payload"]["label"] == "SPREAD_H00M10":
                x["payload"]["win_median_all"], x["payload"]["win_p90_all"] = 2.0 * J.MEDIANS_13A[x["payload"]["symbol"]], 4.0 * J.MEDIANS_13A[x["payload"]["symbol"]]
        assert RP.decide_entry_time(edge, J.MEDIANS_13A, self.ONE_R)["decision"] == "SPREAD_H00M10"           # exactly 2x and 4x qualify

    def test_none_qualifies_the_lowest_summed_cost_in_r_wins_and_ties_go_to_the_earlier(self):
        rows = []
        for d in ("2027-01-04", "2027-01-05", "2027-01-06"):
            for lab, k in (("SPREAD_H00M10", 9.0), ("SPREAD_H00M30", 6.0), ("SPREAD_H01", 7.0), ("SPREAD_H02", 6.0)):
                for s in self.PAIRS:
                    rows.append(self.rec(d, lab, s, k * J.MEDIANS_13A[s], 3 * J.MEDIANS_13A[s], 9 * J.MEDIANS_13A[s]))
        r = RP.decide_entry_time(rows, J.MEDIANS_13A, self.ONE_R)
        assert r["status"] == "LOWEST_COST_IN_R" and r["decision"] == "SPREAD_H00M30" and r["n_clean"] == 3          # H00M30 and H02 tie: the earlier

    def test_fewer_than_three_clean_days_is_no_decision_and_bad_days_are_not_clean(self):
        d = self.data(days=("2027-01-04", "2027-01-05", "2027-01-06"))
        d.append(self.rec("2027-01-06", "SPREAD_H02", "EURUSD", 1, 1, 1, closed=True))          # a duplicate that is closed does not replace the valid one
        assert RP.decide_entry_time(d, J.MEDIANS_13A, self.ONE_R)["n_clean"] == 3
        d2 = [x for x in self.data(days=("2027-01-04", "2027-01-05", "2027-01-06")) if not (x["payload"]["server_time"].startswith("2027-01-06") and x["payload"]["label"] == "SPREAD_H02" and x["payload"]["symbol"] == "GBPUSD")]
        r = RP.decide_entry_time(d2, J.MEDIANS_13A, self.ONE_R)
        assert r["n_clean"] == 2 and r["status"] == "NO_DECISION" and r["decision"] is None
        assert "NO DECISION" in RP.render_decision(r, J.MEDIANS_13A)

    def test_only_window_samples_in_the_window_count(self):
        outside = self.data(days=("2027-01-11", "2027-01-12", "2027-01-13"))
        legacy = [self.rec(d, lab, s, 1, 1, 1, win=False) for d in ("2027-01-04", "2027-01-05", "2027-01-06") for lab, _ in RP.DECISION_CANDIDATES for s in self.PAIRS]
        assert RP.decide_entry_time(outside + legacy, J.MEDIANS_13A, self.ONE_R)["n_clean"] == 0
        hol = self.data(days=("2027-01-01", "2027-01-04", "2027-01-05"))
        assert RP.decide_entry_time(hol, J.MEDIANS_13A, self.ONE_R, window=("2027-01-01", "2027-01-08"))["n_clean"] == 2        # 1 Jan is a holiday

    def test_alias_and_the_render_name_the_amendment(self):
        d = [x for x in self.data(bad=("SPREAD_H00M10", "SPREAD_H00M30", "SPREAD_H01"))]
        for x in d:
            if x["payload"]["label"] == "SPREAD_H01":
                x["payload"]["label"] = "ENTRY_01_00"                         # the entry job's alias of SPREAD_H01
        r = RP.decide_entry_time(d, J.MEDIANS_13A, self.ONE_R)
        assert r["decision"] == "SPREAD_H02" and "Amendment 3" in RP.render_decision(r, J.MEDIANS_13A)


RP_13A = J.MEDIANS_13A


class TestSampling:
    def test_the_02_00_20_candidate_gets_a_60s_window_sample_every_weekday(self, tmp_path):
        assert 2 in J.SPREAD_HOURS and (0, 10) in J.SPREAD_EXTRA and (0, 30) in J.SPREAD_EXTRA
        sig, priv = logs(tmp_path)
        c = Clock("2027-01-05 01:57:00")
        res = J.spreads(FakeMT5(all_bars(MON)), sig, priv, False, c.now, c.wait, out=lambda *_: None)
        assert "SPREAD_H02" in res["sampled"]
        smp = [r["payload"] for r in priv.records() if r["kind"] == "SPREAD_SAMPLE" and r["payload"]["label"] == "SPREAD_H02"]
        assert len(smp) == 5 and all(s["win_n"] == 3 and s["server_time"].startswith("2027-01-05 02:00:20") for s in smp)

    def test_the_table_labels_name_the_current_and_the_candidate_times(self):
        assert RP.HOUR_LABEL["SPREAD_H01"] == "01:00:20 (current)" and RP.HOUR_LABEL["SPREAD_H02"] == "02:00:20 (candidate)"


class TestReport:
    def test_monthly_report_scores_the_dry_run_and_shadow_trades(self, tmp_path):
        m, sig, priv, full, tw = s1_month(tmp_path, swaps={p: (1.0, 1.0, 1) for p in R.S1_PAIRS})
        for p in R.S1_PAIRS:
            m.bars[p] = full[p][full[p].index <= tw]
        c = Clock(tw + pd.Timedelta(hours=23, minutes=55))
        J.daily(m, sig, priv, False, c.now, c.wait, out=lambda *_: None)
        txt = RP.monthly_report(priv.records(), sig.records(), tw.strftime("%Y-%m"))
        assert "Dry-run and shadow trades (MODELLED" in txt and "| S1 | R | 5 |" in txt and "| S1C | R | 5 |" in txt

    def test_x_spread_table_and_open_positions_are_listed(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = x_mt5()
        c = Clock(SG.server_from_utc(pd.Timestamp("2027-01-04 22:58:00")))
        X.x_job(m, sig, priv, c.now, c.wait)
        txt = RP.render_x_spreads(priv.records(), J.MEDIANS_13A)
        assert "| 23:00 UTC | USDJPY |" in txt and "| 01:30 UTC | USDJPY | n/a" in txt
        assert any("X2-A1-G" in ln and ln.rstrip().endswith("| 1 |") for ln in RP.dry_section(priv.records(), "2027-01"))

    def test_main_runs_shadowx_on_the_dry_logs_and_never_sends_an_order(self, tmp_path, monkeypatch):
        for name, rel in (("SIG_PATH", "sig.jsonl"), ("DRY_SIG_PATH", "dsig.jsonl"), ("PRIV_PATH", "priv.jsonl"), ("DRY_PRIV_PATH", "dpriv.jsonl")):
            monkeypatch.setattr(J, name, str(tmp_path / rel))
        m = x_mt5()
        monkeypatch.setattr(J, "connect", lambda *_a, **_k: m)
        monkeypatch.setattr(J, "server_now", lambda mt5=None, **_k: pd.Timestamp("2027-01-04 12:00:00"))        # no target within reach
        assert J.main(["shadowx", "--i-understand-this-trades", "--orders"]) == 0
        runs = [r["payload"] for r in L.ChainLog(str(tmp_path / "dsig.jsonl")).records() if r["kind"] == "RUN"]
        assert len(runs) == 1 and runs[0]["job"] == "shadowx" and runs[0]["result"] == "NOT_YET" and not (tmp_path / "sig.jsonl").exists() and m.sent == []


class TestQuoteSides:
    """With a NON-zero spread (the fake quotes bid = px - 5e-5, ask = px + 5e-5): longs enter at the ask and leave at the bid, shorts enter at the bid and leave at the ask, so an unchanged market costs exactly the spread."""
    SPREAD_PTS = 10.0                        # 1e-4 in the fake's 1e-5 points

    @staticmethod
    def _px(m, sym):
        return float(m.bars[sym]["close"].iloc[-1])

    def test_dry_run_entries_and_exits_s2_both_directions(self, tmp_path):
        dates = pd.bdate_range("2026-12-01", "2027-01-28")

        def tiingo(sym, start, end):
            s = pd.Series(100.0, index=dates)
            if sym == "SPY":
                s[dates > pd.Timestamp("2026-12-31")] = 105.0
            return s[(s.index >= pd.Timestamp(start)) & (s.index <= pd.Timestamp(end))]
        sig, priv = logs(tmp_path)
        m = FakeMT5(all_bars("2027-01-29"))
        c = Clock("2027-01-29 16:45:00")
        J.s2(m, sig, priv, orders=False, now_fn=c.now, wait_fn=c.wait, tiingo=tiingo, out=lambda *_: None)
        chk = {r["payload"]["symbol"]: r["payload"] for r in priv.records() if r["kind"] == "DRYRUN_CHECK"}
        ex = {x["symbol"]: x for x in exits(priv)}
        assert {x["side"] for x in ex.values()} == {1, -1}                       # the run has longs and shorts
        for sym, e in chk.items():
            px = self._px(m, sym)
            x = ex[sym]
            assert e["quote"] == pytest.approx(px + 5e-5 if e["side"] > 0 else px - 5e-5)            # long: ask, short: bid
            assert x["entry_quote"] == e["quote"] and x["exit_quote"] == pytest.approx(px - 5e-5 if x["side"] > 0 else px + 5e-5)      # exit: the reverse
            assert x["exit_bid"] == pytest.approx(px - 5e-5) and x["exit_ask"] == pytest.approx(px + 5e-5)
            assert x["gross_points"] == pytest.approx(-self.SPREAD_PTS)                              # unchanged market: the whole spread is lost

    def test_shadow_entry_and_exit_sides_and_the_stop_is_measured_from_the_paid_quote(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = x_mt5()
        t0 = pd.Timestamp("2027-01-05 07:00:02")
        for side, key in ((1, "SH-L"), (-1, "SH-S")):
            e = DRY.shadow_entry(m, priv, t0, key=key, strategy="X3", symbol="EURUSD", side=side, exit_server=str(t0 + pd.Timedelta(hours=1)))
            assert e["quote"] == pytest.approx(1.1000 + 5e-5 if side > 0 else 1.1000 - 5e-5)
        out = {x["key"]: x for x in DRY.process_exits(m, sig, priv, t0 + pd.Timedelta(hours=1), {"X3"})}
        assert out["SH-L"]["exit_quote"] == pytest.approx(1.1000 - 5e-5) and out["SH-S"]["exit_quote"] == pytest.approx(1.1000 + 5e-5)
        assert out["SH-L"]["gross_points"] == pytest.approx(-10.0) and out["SH-S"]["gross_points"] == pytest.approx(-10.0)
        sig2, priv2 = logs(tmp_path / "x")
        c = Clock(SG.server_from_utc(pd.Timestamp("2027-01-04 22:58:00")))
        X.x_job(x_mt5(), sig2, priv2, c.now, c.wait)
        a1 = next(r["payload"] for r in priv2.records() if r["kind"] == "SHADOW_ENTRY")
        assert a1["side"] == 1 and a1["quote"] == pytest.approx(150.00005) and a1["sl"] == pytest.approx(150.00005 - 0.25)      # X2 long: ask, stop 25 pips below it

    def test_without_bars_no_stop_is_assumed(self, tmp_path):
        """Stop and target exits are filled at the level (a bar price, exit_bid and exit_ask are None); with no bars nothing is assumed."""
        m, sig, priv, full, tw = s1_month(tmp_path)
        e = next(r["payload"] for r in priv.records() if r["kind"] == "DRYRUN_CHECK" and r["payload"]["symbol"] == "EURUSD")
        hit = DRY.sltp_touch(m, e, pd.Timestamp(f"{MON} 12:00:00"))
        assert hit is None                                                           # no bars in the fake: nothing is assumed


class TestShortStopSpread:
    """A SHORT stop is an ask-side order: it triggers when bar high + spread_est >= stop and fills at max(stop, open + spread_est), i.e. exactly at the stop when there is no gap; spread_est = that server hour's median 60 s window spread, else the 13a median."""

    def _run(self, tmp_path, high, samples=(), side=-1, low=1.0990, sl=1.1010):
        sig, priv = logs(tmp_path)
        m = x_mt5()
        t0 = pd.Timestamp("2027-01-05 08:00:02")
        for hour, med in samples:
            priv.append("SPREAD_SAMPLE", {"key": f"S-{hour}", "label": "SPREAD_H0", "symbol": "EURUSD", "server_time": f"2027-01-04 {hour:02d}:00:20", "market_closed": False,
                                          "win_n": 30, "win_mean_all": med, "win_median_all": med, "win_p90_all": med, "win_share_pos": 1.0})
        DRY.shadow_entry(m, priv, t0, key="K", strategy="X3", symbol="EURUSD", side=side, sl=sl, r_price=0.001, exit_server=str(t0 + pd.Timedelta(minutes=45)))
        m.intraday[("EURUSD", "M1")] = pd.DataFrame({"open": 1.1000, "high": [1.1000, high], "low": [1.0995, low], "close": 1.1000}, index=pd.to_datetime(["2027-01-05 08:00", "2027-01-05 08:30"]))
        return DRY.process_exits(m, sig, priv, pd.Timestamp("2027-01-05 09:00:00"), {"X3"})

    def test_13a_fallback_triggers_one_point_earlier_and_fills_above_the_stop(self, tmp_path):
        assert self._run(tmp_path / "a", high=1.10098)[0]["reason"] == "time_exit"                       # 1.10098 + 1e-5 < the stop
        x = self._run(tmp_path / "b", high=1.100995)[0]
        assert x["reason"] == "sl" and x["exit_quote"] == pytest.approx(1.1010) and x["stop_spread_est_source"] == "13a_median" and x["stop_spread_est_points"] == 1.00
        assert x["exit_server"] == "2027-01-05 08:30:00"
        assert self._run(tmp_path / "c", high=1.10095)[0]["reason"] == "time_exit"                      # 1.10095 + 1e-5 < the stop: no trigger

    def test_the_hours_sample_median_is_used_and_other_hours_are_not(self, tmp_path):
        x = self._run(tmp_path / "a", high=1.1009, samples=((8, 5.0), (8, 15.0), (8, 10.0), (9, 100.0)))     # hour 8 median 10 points = 1e-4; hour 9 is ignored
        assert x[0]["reason"] == "sl" and x[0]["stop_spread_est_points"] == 10.0 and x[0]["stop_spread_est_source"] == "sample_hour_median n=3"
        assert x[0]["exit_quote"] == pytest.approx(1.1010)                                                # no gap: the stop itself (open 1.1000 + 1e-4 < stop), not stop + spread_est
        assert x[0]["net_points"] == pytest.approx(x[0]["gross_points"] - x[0]["commission_points"]) and x[0]["gross_points"] == pytest.approx(-(1.1010 - 1.09995) / 1e-5)
        assert self._run(tmp_path / "b", high=1.1009, samples=((9, 100.0),))[0]["reason"] == "time_exit"       # only another hour has samples: the 13a fallback (1 point) does not reach the stop

    def test_a_gap_above_the_stop_fills_at_the_open_plus_the_spread(self, tmp_path):
        sig, priv = logs(tmp_path)
        m = x_mt5()
        t0 = pd.Timestamp("2027-01-05 08:00:02")
        DRY.shadow_entry(m, priv, t0, key="K", strategy="X3", symbol="EURUSD", side=-1, sl=1.1010, r_price=0.001, exit_server=str(t0 + pd.Timedelta(minutes=45)))
        m.intraday[("EURUSD", "M1")] = pd.DataFrame({"open": [1.1000, 1.1030], "high": [1.1000, 1.1040], "low": [1.0995, 1.1020], "close": 1.1030}, index=pd.to_datetime(["2027-01-05 08:00", "2027-01-05 08:30"]))
        x = DRY.process_exits(m, sig, priv, pd.Timestamp("2027-01-05 09:00:00"), {"X3"})[0]
        assert x["exit_quote"] == pytest.approx(1.1030 + 1e-5)             # gap: the open + spread_est (13a fallback 1 point)

    def test_longs_are_unchanged_by_the_spread_estimate(self, tmp_path):
        x = self._run(tmp_path, high=1.1000, side=1, low=1.0985, sl=1.0990, samples=((8, 50.0),))[0]       # a long stop triggers on the bid low and fills at min(stop, open), no spread added
        assert x["reason"] == "sl" and x["exit_quote"] == pytest.approx(1.0990) and x["stop_spread_est_points"] is None
