"""Study 37 engine and gate statistics on SYNTHETIC data only (no real FX price or ETF price is read)."""
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import study37_month_end_fix as C  # noqa: E402
import study37_run as R  # noqa: E402


# ------------------------------------------------------------------------------------------------ clock
def test_clock_mapping_matches_study27_all_sample_weekday_hours():
    import study27_asian_sweep as s27
    days = [d for y in range(2018, 2027) for d in pd.date_range(f"{y}-03-20", f"{y}-04-05").append(pd.date_range(f"{y}-10-20", f"{y}-11-08"))]
    idx = pd.DatetimeIndex([d + pd.Timedelta(hours=h) for d in days if d.weekday() < 5 for h in range(3, 24)])
    want = s27.to_london(idx).tz_localize(None)
    assert (C.london_naive(idx) == want).all()


@pytest.mark.parametrize("day", ["2018-01-31", "2018-06-29", "2018-03-26", "2018-10-30", "2019-03-29", "2026-11-30"])
def test_window_opens_pick_server_17_and_18(day):
    idx = pd.date_range(f"{day} 00:00", periods=24, freq="h")
    op = pd.Series(np.arange(24, dtype=float) + 100.0, index=idx)          # open value = 100 + server hour
    w = C.window_opens(op)
    assert w[pd.Timestamp(day)] == (117.0, 118.0)                           # London 15:00 = server 17:00; 16:00 = server 18:00


def test_window_opens_drops_a_day_missing_either_bar():
    idx = pd.date_range("2018-01-31 00:00", periods=24, freq="h").delete(18)   # the 16:00 London bar is absent
    assert C.window_opens(pd.Series(1.0, index=idx)) == {}


# ------------------------------------------------------------------------------------------------ events and signal
def spy_index():
    return pd.bdate_range("2017-11-01", "2018-04-30")


def test_event_days_last_spy_day_previous_day_and_prior_month_end():
    ev = C.event_days(spy_index(), "2018-01", "2018-03")
    assert [e["month"] for e in ev] == ["2018-01", "2018-02", "2018-03"]
    assert ev[0]["t"] == pd.Timestamp("2018-01-31") and ev[0]["tm1"] == pd.Timestamp("2018-01-30") and ev[0]["p"] == pd.Timestamp("2017-12-29")
    assert ev[2]["t"] == pd.Timestamp("2018-03-30") and ev[2]["p"] == pd.Timestamp("2018-02-28")


def test_event_days_skip_a_missing_spy_day_and_count_full_calendar():
    idx = spy_index().delete(spy_index().get_loc(pd.Timestamp("2018-01-31")))
    assert C.event_days(idx, "2018-01", "2018-01")[0]["t"] == pd.Timestamp("2018-01-30")
    full = pd.bdate_range("2017-12-01", "2026-12-16")
    assert len(C.event_days(full)) == C.EXPECTED_MONTHS


def test_control_events_same_weekday_one_week_earlier_and_skip_non_spy_days():
    idx = spy_index()
    ev = C.event_days(idx, "2018-01", "2018-02")
    ce = C.control_events(ev, idx)
    assert [c["t"] for c in ce] == [pd.Timestamp("2018-01-24"), pd.Timestamp("2018-02-21")]
    assert ce[0]["tm1"] == pd.Timestamp("2018-01-23") and ce[0]["p"] == ev[0]["p"] and ce[0]["t"].weekday() == ev[0]["t"].weekday()
    holes = idx.delete(idx.get_loc(pd.Timestamp("2018-01-24")))
    assert [c["t"] for c in C.control_events(ev, holes)] == [pd.Timestamp("2018-02-21")]


def test_local_currency_conversion_and_inversion():
    # EUR gains 3% vs USD; EZU in USD +5%  =>  local return (1.05/1.03 - 1)
    assert C.local_return(0.05, 0.03) == pytest.approx(1.05 / 1.03 - 1)
    # round trip: USD return = (1 + local)(1 + fx) - 1
    assert (1 + C.local_return(0.05, 0.03)) * 1.03 - 1 == pytest.approx(0.05)
    close = pd.Series([150.0, 153.0], index=pd.to_datetime(["2018-01-02", "2018-01-30"]))
    # USDJPY rises 2%: the yen fell, so the foreign (JPY) return vs USD is C0/C1 - 1
    assert C.fx_return("USDJPY", close, pd.Timestamp("2018-01-02"), pd.Timestamp("2018-01-30")) == pytest.approx(150 / 153 - 1)
    assert C.fx_return("EURUSD", close, pd.Timestamp("2018-01-02"), pd.Timestamp("2018-01-30")) == pytest.approx(153 / 150 - 1)
    assert C.signal_x(0.01, 0.04) == pytest.approx(-3.0)                                   # foreign minus US, percentage points


def test_fx_close_uses_only_bars_up_to_the_date_and_gap_rule():
    close = pd.Series([1.0, 2.0, 3.0], index=pd.to_datetime(["2018-01-29", "2018-01-30", "2018-02-05"]))
    assert C.fx_close_on(close, "2018-01-30") == 2.0                    # a LATER bar (02-05) is never used
    assert C.fx_close_on(close, "2018-02-02") == 2.0                    # 3-day gap is allowed
    assert C.fx_close_on(close, "2018-02-03") is None                   # 4 days: dropped
    assert C.fx_close_on(close, "2018-01-28") is None


# ------------------------------------------------------------------------------------------------ trade conventions
def test_sign_conventions_us_outperformance_means_long_foreign_vs_usd():
    # x < 0: US outperformed -> long the foreign currency: buy EURUSD, SELL USDJPY
    e = C.trade("EURUSD", -2.0, 1.1000, 1.1010, 0.0, 0.0)
    j = C.trade("USDJPY", -2.0, 150.00, 149.90, 0.0, 0.0)
    assert e["L"] == 1 and e["direction"] == 1 and e["gross"] == pytest.approx(0.0010) and e["correct"] is True
    assert j["L"] == 1 and j["direction"] == -1 and j["gross"] == pytest.approx(0.10) and j["correct"] is True
    # x > 0: foreign outperformed -> short the foreign currency
    e2 = C.trade("EURUSD", +2.0, 1.1000, 1.1010, 0.0, 0.0)
    assert e2["L"] == -1 and e2["direction"] == -1 and e2["gross"] == pytest.approx(-0.0010) and e2["correct"] is False
    assert C.trade("EURUSD", 0.0, 1.1, 1.1, 0.0, 0.0) is None


def test_y_is_the_foreign_currency_return_and_costs_net_bp_alt_and_placebo():
    t = C.trade("USDJPY", -1.0, 150.0, 149.85, 0.02, 0.01)
    assert t["y_bp"] == pytest.approx(1e4 * -np.log(149.85 / 150.0))        # yen strengthened -> positive foreign-currency return
    assert t["net"] == pytest.approx(0.15 - 0.03) and t["net_bp"] == pytest.approx(1e4 * 0.12 / 150.0)
    assert t["net_alt_bp"] == pytest.approx(1e4 * (-0.15 - 0.03) / 150.0)
    assert t["placebo_bp"] == t["net_alt_bp"]                               # placebo (short foreign ccy) = opposite of L = +1
    u = C.trade("EURUSD", +1.0, 1.0, 1.0002, 0.0001, 0.00002)          # x > 0: short EURUSD; the price rose, so the trade loses
    assert u["net_bp"] == pytest.approx(-3.2) and u["placebo_bp"] == u["net_bp"]                  # L = -1 already is the short-foreign-currency position, so the placebo equals the strategy


def test_costs_come_from_study27_cost_price_after_bug30():
    if not os.path.exists(os.path.join(os.environ.get("AI_FOREX_DATA_DIR") or R.FX_DIR, "USDJPY_D1.csv")):
        pytest.skip("D1 data (data/study17_demo, pulled on the second device) not available on this machine")
    os.environ.setdefault("AI_FOREX_DATA_DIR", R.FX_DIR)
    import bug30_recompute as b30
    import study17_candlestick as s17
    import study18_cnn_raw as s18
    import study27_asian_sweep as s27
    saved = (s27.cost_price, dict(s27.RT_COST_POINTS), dict(s17.RT_COST_POINTS), dict(s18.RT_COST_POINTS), dict(s18.COST_PIPS), getattr(s27, "_orig_cost_price", None))
    try:
        b30.apply("fixed")
        so = b30.costs()["spread_only"]
        tot, sp, cm = s27.cost_price("EURUSD", 1.1)
        assert tot == pytest.approx(sp + cm) and sp == pytest.approx(so["EURUSD"] * s27.POINT_SIZE["EURUSD"]) and cm == pytest.approx(4.0 / 100000.0)
        tot, sp, cm = s27.cost_price("USDJPY", 150.0)
        assert sp == pytest.approx(so["USDJPY"] * s27.POINT_SIZE["USDJPY"]) and cm == pytest.approx(4.0 / 100000.0 * 150.0)   # USD commission through the contract size
    finally:                                                   # leave the global cost state as found
        s27.cost_price = saved[0]
        s27.RT_COST_POINTS.update(saved[1])
        s17.RT_COST_POINTS.update(saved[2])
        s18.RT_COST_POINTS.update(saved[3])
        s18.COST_PIPS.update(saved[4])
        if saved[5] is None and hasattr(s27, "_orig_cost_price"):
            del s27._orig_cost_price


# ------------------------------------------------------------------------------------------------ observations
def toy_inputs():
    spy = pd.bdate_range("2017-11-01", "2018-03-30")
    ev = C.event_days(spy, "2018-01", "2018-03")
    eq = {t: pd.Series(100.0, index=spy) for t in {"SPY", "EFA", "EZU", "VGK", "EWU", "EWJ", "EWA", "EWC"}}
    for e in ev:                                           # SPY +4%, EZU (USD) +5% in every month
        eq["SPY"].loc[e["tm1"]] = 104.0
        eq["EZU"].loc[e["tm1"]] = 105.0
        eq["EWJ"].loc[e["tm1"]] = 96.0
        eq["EFA"].loc[e["tm1"]] = 101.0
        eq["SPY"].loc[e["p"]] = eq["EZU"].loc[e["p"]] = eq["EWJ"].loc[e["p"]] = eq["EFA"].loc[e["p"]] = 100.0
    d1 = {p: pd.Series(1.0, index=spy) for p in C.PAIRS}
    for e in ev:
        d1["EURUSD"].loc[e["tm1"]] = 1.03                 # EUR +3% vs USD over the month
        d1["USDJPY"].loc[e["tm1"]] = 1.02                 # USDJPY +2% => JPY return 1/1.02 - 1
    opens = {p: {pd.Timestamp(e["t"]): (1.0, 1.0002) for e in ev} for p in C.PAIRS}
    return ev, eq, d1, opens


def cost0(pair, entry): return (0.0, 0.0, 0.0)


def test_build_observations_local_signal_and_other_modes():
    ev, eq, d1, opens = toy_inputs()
    obs, dropped = C.build_observations(ev, eq, d1, opens, cost0)
    by = {o["pair"]: o for o in obs if o["month"] == "2018-01"}
    assert by["EURUSD"]["x"] == pytest.approx(100 * ((1.05 / 1.03 - 1) - 0.04))
    assert by["USDJPY"]["x"] == pytest.approx(100 * ((0.96 / (1 / 1.02) - 1) - 0.04))
    assert by["GBPUSD"]["x"] == pytest.approx(100 * (0.0 - 0.04)) and all(v == 0 for v in dropped.values())
    raw, _ = C.build_observations(ev, eq, d1, opens, cost0, mode="raw")
    assert {o["pair"]: o["x"] for o in raw if o["month"] == "2018-01"}["EURUSD"] == pytest.approx(100 * (0.05 - 0.04))
    com, _ = C.build_observations(ev, eq, d1, opens, cost0, mode="common")
    assert [o["x"] for o in com if o["month"] == "2018-01"] == [pytest.approx(100 * (0.01 - 0.04))] * 5
    vg, _ = C.build_observations(ev, eq, d1, opens, cost0, proxy={**C.FOREIGN_PROXY, "EURUSD": "VGK"})
    assert {o["pair"]: o["x"] for o in vg if o["month"] == "2018-01"}["EURUSD"] == pytest.approx(100 * ((1.0 / 1.03 - 1) - 0.04))     # VGK flat in USD -> local return 1/1.03 - 1


def test_missing_window_bar_and_missing_d1_are_dropped_and_counted():
    ev, eq, d1, opens = toy_inputs()
    del opens["GBPUSD"][pd.Timestamp(ev[0]["t"])]
    d1["AUDUSD"] = d1["AUDUSD"][d1["AUDUSD"].index > pd.Timestamp(ev[0]["p"]) + pd.Timedelta(days=10)]
    obs, dropped = C.build_observations(ev, eq, d1, opens, cost0)
    assert dropped["no_window_bar"] == 1 and dropped["no_d1_close"] >= 1
    assert not any(o["pair"] == "GBPUSD" and o["month"] == "2018-01" for o in obs)


# ------------------------------------------------------------------------------------------------ statistics
def synth(slope, n_months=107, noise=8.0, seed=1, drift=0.0):
    rng = np.random.default_rng(seed)
    obs = []
    for mi in range(n_months):
        common = rng.normal(0, noise * 0.5)
        for p in C.PAIRS:
            x = float(rng.normal(0, 3.0))
            y = slope * x + common + rng.normal(0, noise) + drift
            s = C.PAIR_SIGN[p]
            o15 = 1.0
            o16 = float(np.exp(s * y / 1e4))
            t = C.trade(p, x, o15, o16, 0.0, 0.0)
            t.update({"month": "%04d-%02d" % (2018 + mi // 12, mi % 12 + 1), "date": ""})
            obs.append(t)
    return obs


def test_fe_slope_matches_ols_with_pair_dummies_even_with_missing_cells():
    rng = np.random.default_rng(3)
    obs = [o for o in synth(-1.4, 60, seed=3) if rng.random() > 0.15]
    sl = R.slope_stats(obs, draws=200)
    months = R.months_of(obs)
    X = np.array([[1.0 if o["pair"] == p else 0.0 for p in C.PAIRS] + [o["x"]] for o in obs])
    y = np.array([o["y_bp"] for o in obs])
    beta = np.linalg.lstsq(X, y, rcond=None)[0][-1]
    assert sl["slope"] == pytest.approx(beta) and sl["n_obs"] == len(obs) and sl["n_months"] == len(months)


def test_primary_detects_a_planted_negative_slope_and_not_a_null_or_positive_one():
    assert R.slope_stats(synth(-1.5))["p"] < 0.05
    assert R.slope_stats(synth(0.0, seed=5))["p"] > 0.05
    assert R.slope_stats(synth(+1.5, seed=6))["p"] > 0.9                    # the wrong sign never passes the one-sided test
    s = R.slope_stats(synth(-1.5))
    assert s["slope"] == pytest.approx(-1.5, abs=0.5) and s["mde"] == pytest.approx((R.Z_ALPHA + R.Z_POWER) * s["se"]) and s["t_cr1"] < -2


def test_bootstrap_is_month_clustered_and_seeded():
    a, b = R.slope_stats(synth(-1.0, seed=2)), R.slope_stats(synth(-1.0, seed=2))
    assert a == b
    idx = R._boot_idx(10)
    assert idx.shape == (C.BOOT_DRAWS, 10) and (R._counts(idx[:3], 10).sum(axis=1) == 10).all()


def test_permute_rows_keeps_each_months_five_signs_together():
    L = np.array([[1, -1, 1, 1, -1], [-1, -1, -1, 1, 1], [1, 1, 1, 1, 1], [-1, 1, -1, 1, -1]], dtype=float)
    P = R.permute_rows(L, np.random.default_rng(0))
    assert sorted(map(tuple, P)) == sorted(map(tuple, L))               # the same set of month vectors, only the month order changed
    assert P.sum() == L.sum()


def test_sign_null_centres_on_the_cost_drag_for_unrelated_signals_and_observed_beats_it_when_related():
    obs = synth(0.0, seed=8)
    mn, an = R.sign_null(obs)
    assert abs(np.nanmean(mn)) < 1.0 and 0.45 < np.nanmean(an) < 0.55
    good = synth(-3.0, seed=9)
    mn2, _ = R.sign_null(good)
    assert np.mean([o["net_bp"] for o in good]) > np.nanpercentile(mn2, 95)


def test_halves_split_at_ceil_half_of_the_valid_months():
    h = R.halves(synth(0.0, 107))
    assert [x["n_months"] for x in h] == [54, 53]


def test_verdict_rules():
    ok = {"evaluable": True, "P": {"pass": True}, **{g: {"pass": True} for g in C.GATES[1:]}}
    assert R.verdict(ok) == "CONFIRMED"
    for g in C.GATES[1:]:
        bad = {**ok, g: {"pass": False}}
        assert R.verdict(bad) == "NOT CONFIRMED"
    assert R.verdict({**ok, "P": {"pass": False}}) == "KILLED"
    assert R.verdict({**ok, "evaluable": False}) == "KILLED"


def test_evaluate_not_evaluable_and_a_full_synthetic_pass_and_kill():
    r = R.evaluate(synth(0.0, 30))
    assert r["evaluable"] is False and r["verdict"] == "KILLED"
    strong = R.evaluate(synth(-4.0, 107, noise=3.0, seed=11, drift=0.0))
    assert strong["evaluable"] and strong["P"]["pass"] and strong["G3"]["pass"] and strong["verdict"] in ("CONFIRMED", "NOT CONFIRMED")
    null = R.evaluate(synth(0.0, 107, seed=12))
    assert not null["P"]["pass"] and null["verdict"] == "KILLED"
    assert set(strong) >= {"P", "G1", "G2", "G3", "G4", "G5"}


def test_g2_placebo_is_always_long_usd_and_g2_needs_a_positive_paired_difference():
    obs = synth(-4.0, 107, noise=3.0, seed=13)
    g = R.stats_paired(obs)
    assert g["diff"] == pytest.approx(g["strategy_mean"] - g["placebo_mean"]) and g["diff"] > 0 and g["p"] < 0.05
    flipped = [dict(o, net_bp=o["placebo_bp"]) for o in obs]
    assert R.stats_paired(flipped)["diff"] == pytest.approx(0.0)


def test_control_day_regression_runs_on_the_same_function_and_run_guard(tmp_path, monkeypatch):
    ev, eq, d1, opens = toy_inputs()
    ce = C.control_events(ev, eq["SPY"].index)
    for e in ce:
        eq["SPY"].loc[e["tm1"]] = 103.0
        for p in C.PAIRS:
            opens[p][pd.Timestamp(e["t"])] = (1.0, 1.0001)
    cobs, _ = C.build_observations(ce, eq, d1, opens, cost0)
    assert len(cobs) == len(ce) * 5
    monkeypatch.setattr(R, "RES", str(tmp_path))
    (tmp_path / "gates.json").write_text("{}")
    with pytest.raises(SystemExit):
        R.run()


# ------------------------------------------------------------------------------------------------ end to end on synthetic inputs
def _synthetic_world(slope):
    import study37_report  # noqa: F401
    rng = np.random.default_rng(4)
    spy = pd.bdate_range("2017-11-01", "2026-12-16")
    ev = C.event_days(spy)
    base = {t: pd.Series(100.0, index=spy) for t in ("SPY", "EFA", "EZU", "VGK", "EWU", "EWJ", "EWA", "EWC")}
    d1 = {p: pd.Series(1.0, index=spy) for p in C.PAIRS}
    opens = {p: {} for p in C.PAIRS}
    for e in ev + C.control_events(ev, spy):
        rel = rng.normal(0, 0.03)                                     # US minus foreign, month to date
        base["SPY"].loc[e["tm1"]] = 100 * (1 + rel)
        for t in ("EFA", "EZU", "VGK", "EWU", "EWJ", "EWA", "EWC"):
            base[t].loc[e["tm1"]] = 100.0
        for p in C.PAIRS:
            y = slope * (-100 * rel) + rng.normal(0, 6)               # x = foreign - US = -100 rel (pp); y in bp of the foreign currency
            opens[p][pd.Timestamp(e["t"])] = (1.0, float(np.exp(C.PAIR_SIGN[p] * y / 1e4)))
    return base, d1, opens


def test_run_end_to_end_writes_outputs_once_renders_and_updates_a_registry_copy(tmp_path, monkeypatch):
    import json
    import shutil
    import study37_report as RP
    base, d1, opens = _synthetic_world(-1.4)
    monkeypatch.setattr(R, "RES", str(tmp_path))
    monkeypatch.setattr(R, "load_inputs", lambda: (base, d1, opens, lambda pair, entry: (0.00002, 0.00001, 0.00001)))
    out = R.run()
    assert out["events"] == C.EXPECTED_MONTHS and (tmp_path / "gates.json").exists() and (tmp_path / "trades.csv").exists()
    P = out["sets"]["primary"]
    assert P["evaluable"] and P["P"]["slope"] < 0 and P["verdict"] in ("CONFIRMED", "NOT CONFIRMED", "KILLED") and "control_day_report_only" in out
    with pytest.raises(SystemExit):
        R.run()
    o = json.load(open(tmp_path / "gates.json", encoding="utf-8"))
    md = RP.render(o)
    assert "## Verdict" in md and "Known limits" in md and "KILLED" in md or "CONFIRMED" in md
    reg = tmp_path / "gate_registry.csv"
    shutil.copy(os.path.join(R.REPO, "results", "gate_registry.csv"), reg)
    RP.update_registry(o, str(reg))
    rows = [ln for ln in open(reg, "rb").read().decode("utf-8").split("\r\n") if ln.startswith('"Study 37')]
    assert len(rows) == 5 and all("RESULT " in r for r in rows) and sum(1 for r in rows if "RESULT PASS" in r or "RESULT FAIL" in r) == 5


def test_load_inputs_parses_the_real_file_formats_from_synthetic_files(tmp_path, monkeypatch):
    import json
    import bug30_recompute as b30
    fx, eqd = tmp_path / "fx", tmp_path / "eq"
    fx.mkdir(), eqd.mkdir()
    monkeypatch.setattr(b30, "apply", lambda mode: None)
    monkeypatch.setattr(R, "FX_DIR", str(fx))
    monkeypatch.setattr(R, "EQ_DIR", str(eqd))
    h1 = pd.date_range("2018-01-31 00:00", periods=25, freq="h")                    # the 25th row is the bar still forming and is dropped
    for p in C.PAIRS:
        pd.DataFrame({"time": h1, "Open": np.arange(25) + 1.0, "High": 2.0, "Low": 0.5, "Close": 1.0, "Volume": 10}).to_csv(fx / (p + "_H1.csv"), index=False)
        pd.DataFrame({"time": pd.to_datetime(["2018-01-29", "2018-01-30", "2018-01-31"]), "Open": 1.0, "High": 2.0, "Low": 0.5, "Close": [1.0, 2.0, 3.0], "Volume": 1}).to_csv(fx / (p + "_D1.csv"), index=False)
    for t in {C.US_PROXY, C.COMMON_FOREIGN_REPORT_ONLY, C.EUR_PROXY_REPORT_ONLY, *C.FOREIGN_PROXY.values()}:
        json.dump([{"date": "2018-01-29T00:00:00.000Z", "adjClose": 10.0, "close": 99.0}, {"date": "2018-01-30T00:00:00.000Z", "adjClose": 11.0, "close": 99.0}], open(eqd / (t + ".json"), "w"))
    eq, d1, opens, cost_fn = R.load_inputs()
    assert eq["SPY"].iloc[-1] == 11.0 and eq["SPY"].index[0] == pd.Timestamp("2018-01-29")          # adjClose, not close
    assert opens["EURUSD"][pd.Timestamp("2018-01-31")] == (18.0, 19.0)                               # server 17:00 and 18:00 bars (Open = 1 + hour)
    assert list(d1["EURUSD"].index) == list(pd.to_datetime(["2018-01-29", "2018-01-30"])) and d1["EURUSD"].iloc[-1] == 2.0   # last D1 row dropped
    assert callable(cost_fn)
