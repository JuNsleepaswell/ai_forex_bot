"""Study 22 (intraday momentum in US index CFDs): freeze test, clock mapping, calendar, panel/skip rules, trade returns, statistics, gates."""
import csv
import datetime as dt
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study22_intraday_mom as s22  # noqa: E402

GATES_COMMIT = "c77ee30"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"
D = dt.date


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study22_intraday_mom.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study22_intraday_mom.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        assert n(old[old.index(KEY):]) == n(new[new.index(KEY):new.index(IMPL_MARK)])

    def test_gate_values(self):
        assert s22.GATES == ("S1", "S2", "S3", "S4", "S5") and s22.GATES_THAT_KILL == ("S1", "S4", "S5")
        assert (s22.GATE_S1_GROSS_SHARPE, s22.GATE_S2_NET_SHARPE, s22.NULL_DRAWS, s22.GATE_S4_PERCENTILE, s22.MAX_TICK_AGE_S) == (0.5, 0.3, 1000, 95, 60)
        assert s22.PRIMARY == "US500" and s22.SIBLINGS == ("US30", "USTEC") and s22.DESCRIPTIVE_ONLY == ("USTEC",)

    def test_registered_once_with_five_gates(self):
        rows = list(csv.DictReader(open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8")))
        r = [x for x in rows if x["study"].startswith("Study 22")]
        assert len(r) == 1 and int(r[0]["gates"]) == s22.GATES_COUNTED_IN_TALLY == 5


class TestClockMapping:
    def test_us_rule_before_switch(self):
        # 2018-03-15: US DST on (since Mar 11), EU DST off (until Mar 25) -> server UTC+3 -> 09:30 ET = 13:30 UTC = 16:30 server
        assert s22.et_to_server(D(2018, 3, 15), "09:30") == dt.datetime(2018, 3, 15, 16, 30)
        assert s22.et_to_server(D(2018, 1, 16), "09:30") == dt.datetime(2018, 1, 16, 16, 30)      # winter: ET+7 as well
        assert s22.et_to_server(D(2019, 7, 16), "16:00") == dt.datetime(2019, 7, 16, 23, 0)

    def test_eu_rule_after_switch(self):
        # 2023-03-15: US DST on, EU DST off -> server UTC+2 -> 09:30 ET = 13:30 UTC = 15:30 server
        assert s22.et_to_server(D(2023, 3, 15), "09:30") == dt.datetime(2023, 3, 15, 15, 30)
        assert s22.et_to_server(D(2023, 7, 18), "16:00") == dt.datetime(2023, 7, 18, 23, 0)
        # 2023-11-02: US DST still on (until Nov 5), EU off -> UTC+2, 16:00 ET = 20:00 UTC = 22:00 server
        assert s22.et_to_server(D(2023, 11, 2), "16:00") == dt.datetime(2023, 11, 2, 22, 0)
        assert s22.et_to_server(D(2023, 12, 5), "16:00") == dt.datetime(2023, 12, 5, 23, 0)

    def test_eu_dst_boundaries(self):
        assert not s22.eu_dst(D(2024, 3, 30)) and s22.eu_dst(D(2024, 3, 31)) and s22.eu_dst(D(2024, 10, 26)) and not s22.eu_dst(D(2024, 10, 27))


class TestCalendar:
    def test_half_days(self):
        trading = {D(2018, 12, 24), D(2019, 7, 3), D(2021, 12, 24), D(2022, 7, 1)}
        assert s22.is_half_day(D(2018, 11, 23), trading)                  # Friday after Thanksgiving (Nov 22, 2018)
        assert s22.is_half_day(D(2018, 12, 24), trading) and s22.is_half_day(D(2019, 7, 3), trading)
        assert not s22.is_half_day(D(2021, 12, 24), {D(2021, 12, 24)})    # Friday Dec 24 is not Monday-Thursday
        assert not s22.is_half_day(D(2018, 11, 16), trading)              # an ordinary Friday in November
        assert not s22.is_half_day(D(2022, 7, 3), trading)                # Sunday, and not a trading day
        assert not s22.is_half_day(D(2019, 7, 3), set())                  # not a trading day


def _cal(days):
    return pd.DataFrame({"Open": 1.0, "Close": 1.0}, index=pd.DatetimeIndex(days)).rename_axis("Date")


def _row(sym, d, **kw):
    r = {"sym": sym, "date": d.isoformat()}
    for k in ("1000", "1530", "1600"):
        r.update({f"bid_{k}": 100.0, f"ask_{k}": 100.02, f"age_{k}": 0.5})
    for m in s22.VOL_COLS:
        r.update({f"bid_{m}": 100.0, f"ask_{m}": 100.02, f"age_{m}": 0.5})
    r.update(kw)
    return r


class TestPanel:
    days = [D(2023, 3, 6) + dt.timedelta(days=i) for i in range(5)]       # Mon..Fri

    def _run(self, rows):
        return s22.build_panel(pd.DataFrame(rows), _cal(self.days), "US500")

    def test_usable_day_needs_previous_close_so_first_day_is_skipped(self, monkeypatch):
        monkeypatch.setattr(s22, "SAMPLE_START", "2023-03-06")
        monkeypatch.setattr(s22, "SAMPLE_END", "2023-03-10")
        rows = [_row("US500", d, bid_1000=100.0 + i) for i, d in enumerate(self.days)]
        p, sk = self._run(rows)
        assert len(p) == 4 and set(sk.reason) == {"no_previous_close"}

    def test_stale_tick_skips_the_day_and_the_next_days_previous_close(self, monkeypatch):
        monkeypatch.setattr(s22, "SAMPLE_START", "2023-03-06")
        monkeypatch.setattr(s22, "SAMPLE_END", "2023-03-10")
        rows = [_row("US500", d, bid_1000=100.0 + i) for i, d in enumerate(self.days)]
        rows[2]["age_1530"] = 61.0                                         # Wednesday's entry price is stale
        p, sk = self._run(rows)
        dates = {d: r for d, r in zip(sk.date, sk.reason)}
        assert dates[self.days[2]] == "no_ticks_or_stale" and pd.Timestamp(self.days[2]) not in p.index
        rows[2]["age_1530"] = 60.0                                         # exactly 60 s is allowed
        p2, _ = self._run(rows)
        assert pd.Timestamp(self.days[2]) in p2.index

    def test_missing_previous_day_16h_close_skips(self, monkeypatch):
        monkeypatch.setattr(s22, "SAMPLE_START", "2023-03-06")
        monkeypatch.setattr(s22, "SAMPLE_END", "2023-03-10")
        rows = [_row("US500", d, bid_1000=100.0 + i) for i, d in enumerate(self.days)]
        rows[1]["age_1600"] = 90.0
        p, sk = self._run(rows)
        assert dict(zip(sk.date, sk.reason))[self.days[2]] == "no_previous_close"

    def test_zero_signal_no_trade_and_half_day_skip(self, monkeypatch):
        monkeypatch.setattr(s22, "SAMPLE_START", "2023-03-06")
        monkeypatch.setattr(s22, "SAMPLE_END", "2023-03-10")
        rows = [_row("US500", d, bid_1000=100.0) for d in self.days]       # r_pred == 0 every day
        p, sk = self._run(rows)
        assert len(p) == 0 and (sk.reason == "zero_signal").sum() == 4
        days = [D(2018, 12, 21), D(2018, 12, 24), D(2018, 12, 26)]          # Dec 24, 2018 (Monday) is a half-day
        monkeypatch.setattr(s22, "SAMPLE_START", "2018-12-21")
        monkeypatch.setattr(s22, "SAMPLE_END", "2018-12-26")
        p, sk = s22.build_panel(pd.DataFrame([_row("US500", d, bid_1000=100.0 + i) for i, d in enumerate(days)]), _cal(days), "US500")
        assert dict(zip(sk.date, sk.reason))[D(2018, 12, 24)] == "half_day"

    def test_sample_window_is_respected(self, monkeypatch):
        monkeypatch.setattr(s22, "SAMPLE_START", "2023-03-08")
        monkeypatch.setattr(s22, "SAMPLE_END", "2023-03-09")
        rows = [_row("US500", d, bid_1000=100.0 + i) for i, d in enumerate(self.days)]
        p, sk = self._run(rows)
        assert list(p.index.date) == [self.days[2], self.days[3]]


class TestTrades:
    def _panel(self, **kw):
        base = {"prev_close": 100.0, "bid_1000": 101.0, "bid_e": 100.0, "ask_e": 100.01, "bid_x": 100.10, "ask_x": 100.11, "bid_0930": 100.5, "fh_vol": 1e-4}
        base.update(kw)
        return pd.DataFrame([base], index=pd.DatetimeIndex(["2023-03-06"]))

    def test_long_formulas(self):
        t = s22.add_trades(self._panel())
        assert t.direction.iloc[0] == 1
        assert t.gross.iloc[0] == pytest.approx(np.log(100.10 / 100.0))
        assert t.net.iloc[0] == pytest.approx(np.log(100.10 / 100.01))                 # buys at the entry ask, sells at the exit bid
        assert t.cost.iloc[0] == pytest.approx(np.log(100.01 / 100.0)) and t.cost.iloc[0] > 0

    def test_short_formulas(self):
        t = s22.add_trades(self._panel(bid_1000=99.0, bid_x=99.90, ask_x=99.91))
        assert t.direction.iloc[0] == -1
        assert t.gross.iloc[0] == pytest.approx(-np.log(99.90 / 100.0))
        assert t.net.iloc[0] == pytest.approx(np.log(100.0 / 99.91))                   # sells at the entry bid, buys back at the exit ask
        assert t.cost.iloc[0] == pytest.approx(np.log(99.91 / 99.90)) and t.cost.iloc[0] > 0

    def test_open_only_signal_uses_0930_to_1000(self):
        t = s22.add_trades(self._panel(bid_0930=101.5), "open")
        assert t.direction.iloc[0] == -1                                                # 10:00 (101.0) below 09:30 (101.5)
        assert len(s22.add_trades(self._panel(bid_0930=np.nan), "open")) == 0


class TestStatistics:
    def test_sharpe_and_minimum_length(self):
        r = np.r_[np.ones(10) * 0.001, np.ones(10) * -0.0005, [0.0004]]
        assert s22.sharpe(r[:19]) != s22.sharpe(r[:19]) and np.isfinite(s22.sharpe(r))
        x = np.random.default_rng(0).normal(0.001, 0.01, 500)
        assert s22.sharpe(x) == pytest.approx(x.mean() / x.std(ddof=1) * np.sqrt(252))

    def test_wilson(self):
        p, lo, hi = s22.wilson(55, 100)
        assert p == 0.55 and 0.45 < lo < 0.46 and 0.64 < hi < 0.65
        assert np.isnan(s22.wilson(0, 0)[0])

    def test_null_is_deterministic_and_centred(self):
        path = np.random.default_rng(1).normal(0, 0.001, 800)
        a, b = s22.null_sharpes(path), s22.null_sharpes(path)
        assert (a == b).all() and len(a) == 1000 and abs(np.median(a)) < 0.2

    def test_break_even_accuracy_formula(self):
        idx = pd.date_range("2022-01-03", periods=60, freq="B")
        t = pd.DataFrame({"path": 5e-4, "spread_e_bp": 1.0, "spread_x_bp": 1.4, "gross": 5e-4, "net": 4.8e-4}, index=idx)
        y = s22.by_year(t).iloc[0]
        assert y.mean_abs_bp == pytest.approx(5.0) and y.cost_bp == pytest.approx(1.2) and y.p_be == pytest.approx(0.5 + 1.2 / 10.0)


def _trades(gross_mean, n=900, seed=3, cost=1e-4, sd=1e-3):
    idx = pd.bdate_range("2018-01-01", periods=n)
    rng = np.random.default_rng(seed)
    path = rng.normal(0, sd, n)
    d = np.where(rng.random(n) < 0.5, 1.0, -1.0)
    path = path + gross_mean * d                                                            # makes the chosen direction earn gross_mean
    t = pd.DataFrame({"direction": d, "path": path}, index=idx)
    t["gross"] = t.direction * t.path
    t["net"] = t.gross - cost
    return t


class TestGates:
    def test_strong_signal_passes_everything(self):
        r = s22.evaluate(_trades(4e-4))
        assert r["all_pass"] and not r["killed"] and r["failed_closing"] == []

    def test_no_signal_is_killed_on_s1_and_s4(self):
        r = s22.evaluate(_trades(0.0, seed=5))
        assert r["killed"] and "S1" in r["failed_closing"] and "S4" in r["failed_closing"]

    def test_s2_alone_failing_does_not_kill(self):
        t = _trades(4e-4)
        t["net"] = t.gross - 3.9e-4                       # costs eat nearly all of the edge: net Sharpe < 0.3 while gross is high
        r = s22.evaluate(t)
        assert r["gates"]["S1"]["pass"] and r["gates"]["S4"]["pass"] and not r["gates"]["S2"]["pass"]
        assert r["failed_closing"] == [k for k in ("S5",) if not r["gates"][k]["pass"]]        # S2 itself is never a closing gate

    def test_s3_is_on_gross_not_net(self):
        t = _trades(4e-4)
        t["net"] = t.gross - 1e-2                          # net deeply negative everywhere; gross unaffected
        r = s22.evaluate(t)
        assert r["gates"]["S3"]["pass"] and not r["gates"]["S5"]["pass"] and r["killed"] and r["failed_closing"] == ["S5"]

    def test_s5_looks_at_the_last_third(self):
        t = _trades(4e-4)
        last = t.index >= t.index[int(len(t) * 0.7)]
        t.loc[last, "net"] = t.loc[last, "gross"] - 1e-2   # only the recent third is unprofitable after costs
        r = s22.evaluate(t)
        assert not r["gates"]["S5"]["pass"] and r["killed"]
        assert r["sub"][-1]["net_sharpe"] < 0 < r["sub"][0]["net_sharpe"]

    def test_s1_threshold_is_strict(self, monkeypatch):
        t = _trades(4e-4)
        g = s22.sharpe(t.gross)
        monkeypatch.setattr(s22, "GATE_S1_GROSS_SHARPE", g)
        assert not s22.evaluate(t)["gates"]["S1"]["pass"]


class TestReport:
    def test_render_and_status_on_committed_data(self, tmp_path):
        r, _ = s22.run()
        txt = s22.render(r)
        for needle in ("Mapping validation", "by first-half-hour volatility", "Skipped days per year", "break-even accuracy", "descriptive only", "US30", "USTEC"):
            assert needle in txt
        assert r["validation"]["pass"] and r["validation"]["before"]["corr"] >= 0.95 and r["validation"]["after"]["corr"] >= 0.95
        assert "not yet run" in s22.readme_status(str(tmp_path))


class TestDecayLine:
    def test_correlation_interval_and_paper_comparison(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=4000)
        t = pd.DataFrame({"r_pred": x, "path": 0.126 * x + rng.normal(size=4000) * np.sqrt(1 - 0.126 ** 2)})
        d = s22.decay_line(t)
        assert d["paper_implied_corr"] == pytest.approx(np.sqrt(0.016)) and d["lo"] < d["corr"] < d["hi"] and d["paper_inside_ci"]
        assert d["ratio"] == pytest.approx(d["corr"] / np.sqrt(0.016))

    def test_rendered_line_present_with_the_measured_number(self):
        r, trades = s22.run()
        assert "Post-publication decay" in s22.render(r) and r["decay"]["corr"] == pytest.approx(np.corrcoef(trades["US500"].r_pred, trades["US500"].path)[0, 1])
