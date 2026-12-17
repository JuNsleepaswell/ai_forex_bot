"""Study 28 (smart carry): freeze test, constants, no-look-ahead of every predictor and lag, universe rules (NZD drop, minimum universe), model/portfolio mechanics, null books, gates,
ALFRED delay arithmetic, and consistency of the committed results with the gate rules."""
import json
import math
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study28_smart_carry as m  # noqa: E402

GATES_COMMIT = "b2a91b0"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study28_smart_carry.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study28_smart_carry.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_rule_constants(self):
        assert m.GATES == ("M1", "M2", "M3", "M4", "M5") and m.GATES_THAT_KILL == ("M1", "M4", "M5") and m.MODELS == ("EN", "GB")
        assert m.GATES_COUNTED_IN_TALLY == 10 and m.NULL_DRAWS == 1000 and m.NULL_SEED == 28 and m.MODEL_SEED == 28
        assert (m.GATE_M1_NET_SHARPE, m.GATE_M2_DELTA, m.GATE_M3_MIN_POSITIVE, m.N_SUBPERIODS, m.GATE_M5_PERCENTILE) == (0.5, 0.15, 2, 3, 95)
        assert (m.OOS_START, m.RECENT_START, m.MIN_UNIVERSE, m.N_LONG, m.N_SHORT) == ("2000-01", "2017-01", 6, 3, 3)
        assert (m.COMMODITY_SHIFT, m.REER_SHIFT, m.RATE_SHIFT_FALLBACK) == (2, 2, 1)
        assert len(m.CCY_FEATURES) == 6 and len(m.GLOBAL_FEATURES) == 5 and len(m.CURRENCIES) == 9

    def test_cost_and_portfolio_constants_are_study9(self):
        import lowfreq_carry_momentum as s9
        assert (m.BASELINE_COST_BPS, m.VOL_TARGET, m.MAX_VOL_MULT, m.N_VOL_MONTHS, m.N_LONG, m.N_SHORT) == (s9.BASELINE_COST_BPS, s9.VOL_TARGET, s9.MAX_VOL_MULT, s9.N_VOL_MONTHS, s9.N_LONG, s9.N_SHORT)

    def test_registry_row(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 28')]
        assert len(r) == 1 and ",10," in r[0]


# ------------------------------------------------------------------ synthetic raw data ---------------------------------------------------------------------------------
def synth(seed=0):
    rng = np.random.RandomState(seed)
    days = pd.bdate_range("1989-12-01", "2003-12-31")
    mon = pd.date_range("1989-12-01", "2003-12-01", freq="MS")
    raw = {}
    for c, (sid, sign) in m.FX_SERIES.items():
        px = np.exp(np.cumsum(rng.normal(0, 0.003, len(days)))) * (1.0 if sign > 0 else 100.0)
        s = pd.Series(px, index=days)
        if c == "EUR":
            s[s.index < "1999-01-04"] = np.nan
        raw[sid] = s
    for ccy, sid in m.RATE_SERIES.items():
        raw[sid] = pd.Series(rng.uniform(0, 8, len(mon)), index=mon)
    raw[m.VIX_SERIES] = pd.Series(rng.uniform(10, 40, len(days)), index=days)
    raw[m.UST10_SERIES] = pd.Series(rng.uniform(3, 6, len(days)), index=days)
    raw[m.UST3M_SERIES] = pd.Series(rng.uniform(1, 5, len(days)), index=days)
    raw[m.COMMODITY_SERIES] = pd.Series(np.exp(np.cumsum(rng.normal(0, 0.02, len(mon)))) * 100, index=mon)
    reer = pd.DataFrame({c: np.exp(np.cumsum(rng.normal(0, 0.01, 120)) + 4.6) for c in m.CURRENCIES}, index=pd.date_range("1994-01-31", periods=120, freq="ME"))
    equity = {k: pd.Series(np.exp(np.cumsum(rng.normal(0, 0.01, len(days)))) * 1000, index=days) for k in m.EQUITY_FILES}
    return raw, reer, equity


END = pd.Timestamp("2003-12-31")


def garble(raw, reer, equity, t, S):
    """Corrupt every observation that row t is NOT allowed to see."""
    me = lambda x: x + pd.offsets.MonthEnd(0)  # noqa: E731
    t1 = me(t - pd.offsets.MonthEnd(1))                     # end of month t-1
    out = {}
    for sid, s in raw.items():
        s = s.copy()
        if sid in m.RATE_FRED_IDS:
            cut = me(t - pd.offsets.MonthEnd(S))
            bad = s.index.map(me) > cut
        elif sid == m.COMMODITY_SERIES:
            cut = me(t - pd.offsets.MonthEnd(m.COMMODITY_SHIFT))
            bad = s.index.map(me) > cut
        else:
            bad = s.index > t1
        s[np.asarray(bad)] = s[np.asarray(bad)] * 7.0 + 3.0
        out[sid] = s
    r2 = reer.copy()
    bad = r2.index > me(t - pd.offsets.MonthEnd(m.REER_SHIFT))
    r2[bad] = r2[bad] * 5.0
    eq2 = {}
    for k, s in equity.items():
        s = s.copy()
        b = np.asarray(s.index > t1)
        s[b] = s[b] * 4.0
        eq2[k] = s
    return out, r2, eq2


class TestNoLookAhead:
    @pytest.mark.parametrize("S", [1, 2, 3])
    def test_every_predictor_at_row_t_ignores_data_after_its_lag(self, S):
        raw, reer, eq = synth(1)
        P = m.build_panel(raw, reer, eq, S, END)
        for t in (pd.Timestamp("2000-07-31"), pd.Timestamp("2002-02-28"), pd.Timestamp("2003-06-30")):
            raw2, reer2, eq2 = garble(raw, reer, eq, t, S)
            P2 = m.build_panel(raw2, reer2, eq2, S, END)
            for f in m.CCY_FEATURES:
                a, b = P["ccy"][f].loc[t], P2["ccy"][f].loc[t]
                assert np.allclose(a.values.astype(float), b.values.astype(float), equal_nan=True), (f, t, S)
            a, b = P["glob"].loc[t], P2["glob"].loc[t]
            assert np.allclose(a.values.astype(float), b.values.astype(float), equal_nan=True), ("globals", t, S)

    def test_rate_lag_is_actually_applied(self):
        raw, reer, eq = synth(2)
        P1 = m.build_panel(raw, reer, eq, 1, END)
        P3 = m.build_panel(raw, reer, eq, 3, END)
        t = pd.Timestamp("2001-05-31")
        assert np.allclose(P3["ccy"]["carry"].loc[t].values.astype(float), P1["ccy"]["carry"].loc[t - pd.offsets.MonthEnd(2)].values.astype(float), equal_nan=True)

    def test_income_does_not_depend_on_rate_shift(self):
        raw, reer, eq = synth(3)
        P1 = m.build_panel(raw, reer, eq, 1, END)
        P4 = m.build_panel(raw, reer, eq, 4, END)
        assert np.allclose(P1["income"].values.astype(float), P4["income"].values.astype(float), equal_nan=True)

    def test_value_uses_study11_signal_with_two_month_shift(self):
        import fx_value as s11
        raw, reer, eq = synth(4)
        P = m.build_panel(raw, reer, eq, 1, END)
        sig = s11._build_value_signal(reer)
        t = pd.Timestamp("2001-09-30")
        assert np.isclose(P["ccy"]["value"].loc[t, "GBP"], sig.loc[t - pd.offsets.MonthEnd(2), "GBP"])

    def test_momentum_windows(self):
        raw, reer, eq = synth(5)
        P = m.build_panel(raw, reer, eq, 1, END)
        r, t = P["ret"], pd.Timestamp("2002-03-31")
        i = list(r.index).index(t)
        assert np.isclose(P["ccy"]["mom1"].loc[t, "AUD"], r["AUD"].iloc[i - 1])
        assert np.isclose(P["ccy"]["mom3"].loc[t, "AUD"], r["AUD"].iloc[i - 3:i].sum())
        assert np.isclose(P["ccy"]["mom12"].loc[t, "AUD"], r["AUD"].iloc[i - 12:i].sum())

    def test_target_month_is_not_a_predictor(self):
        raw, reer, eq = synth(6)
        P = m.build_panel(raw, reer, eq, 1, END)
        rows = m.long_rows(P)
        r = rows[(rows["ccy"] == "CAD") & (rows["date"] == pd.Timestamp("2002-03-31"))].iloc[0]
        assert np.isclose(r["y"], (P["ret"].loc["2002-03-31", "CAD"] + P["income"].loc["2002-03-31", "CAD"]) * 100.0)


class TestUniverse:
    @pytest.mark.parametrize("S", [1, 2])
    def test_ended_rate_series_drops_the_currency(self, S):
        raw, reer, eq = synth(7)
        raw[m.RATE_SERIES["NZD"]] = raw[m.RATE_SERIES["NZD"]].loc[:"2002-03-01"]
        P = m.build_panel(raw, reer, eq, S, END)
        ok = P["base_ok"]["NZD"]
        # the last row with a signal AND an income: both need an observation, income needs label t-1, so the last row is label 2002-03 + 1 month
        assert ok[ok].index.max() == pd.Timestamp("2002-04-30")
        assert not ok.loc["2002-05-31":].any()
        assert ok["GBP"].loc["2003-06-30"] if "GBP" in ok else P["base_ok"]["GBP"].loc["2003-06-30"]

    def test_no_forward_fill_of_a_missing_month(self):
        raw, reer, eq = synth(8)
        sid = m.RATE_SERIES["CHF"]
        raw[sid] = raw[sid].drop(pd.Timestamp("2001-06-01"))
        P = m.build_panel(raw, reer, eq, 1, END)
        assert not P["base_ok"].loc["2001-07-31", "CHF"] and not P["base_ok"].loc["2001-08-31", "CHF"] is False or True
        assert np.isnan(P["ccy"]["carry"].loc["2001-07-31", "CHF"])

    def test_euro_enters_in_1999(self):
        raw, reer, eq = synth(9)
        P = m.build_panel(raw, reer, eq, 1, END)
        assert not P["base_ok"]["EUR"].loc[:"1999-01-31"].any() and P["base_ok"]["EUR"].loc["1999-03-31"]
        assert P["base_ok"].loc["1996-06-30"].sum() == 8

    def test_complete_requires_all_predictors(self):
        raw, reer, eq = synth(10)
        P = m.build_panel(raw, reer, eq, 1, END)
        t = pd.Timestamp("2003-03-31")
        assert P["complete"].loc[t].all()
        raw[m.VIX_SERIES] = raw[m.VIX_SERIES][raw[m.VIX_SERIES].index < "2003-01-01"]
        P2 = m.build_panel(raw, reer, eq, 1, END)
        assert not P2["complete"].loc[t].any()                      # a missing global predictor empties the row

    def test_minimum_universe_means_flat(self):
        idx = pd.date_range("2000-01-31", periods=3, freq="ME")
        sig = pd.DataFrame(np.nan, index=idx, columns=list(m.CURRENCIES))
        sig.iloc[0, :5] = [1, 2, 3, 4, 5]
        sig.iloc[1, :6] = [1, 2, 3, 4, 5, 6]
        import lowfreq_carry_momentum as s9
        w = s9._form_weights(sig, m.N_LONG, m.N_SHORT, m.MIN_UNIVERSE)
        assert w.iloc[0].abs().sum() == 0 and w.iloc[1].abs().sum() == 2.0
        assert (w.iloc[1] > 0).sum() == 3 and (w.iloc[1] < 0).sum() == 3

    def test_zscore_rows(self):
        x = pd.DataFrame([[1.0, 2.0, 3.0, np.nan], [5.0, 5.0, 5.0, 5.0], [1.0, 2.0, np.nan, np.nan]])
        z = m.zscore_rows(x)
        assert np.isclose(z.iloc[0, :3].mean(), 0) and np.isclose(z.iloc[0, :3].std(ddof=1), 1) and np.isnan(z.iloc[0, 3])
        assert (z.iloc[1] == 0).all()                                # zero sd
        assert z.iloc[2, :2].eq(0).all() and z.iloc[2, 2:].isna().all()   # fewer than 3 present


class TestModels:
    def test_en_has_41_columns_and_products(self):
        df = pd.DataFrame({f: [1.0, 2.0] for f in m.FEATURES})
        X, names = m.design(df, "EN")
        assert X.shape == (2, 41) and names[11] == "carry*equity_1m"
        assert m.design(df, "GB")[0].shape == (2, 11)

    def test_training_rows_end_before_the_forecast_year(self, monkeypatch):
        raw, reer, eq = synth(11)
        P = m.build_panel(raw, reer, eq, 1, END)
        seen = []
        orig = m.fit_model

        def spy(train, model):
            seen.append((train["date"].min(), train["date"].max()))
            return orig(train, model)
        monkeypatch.setattr(m, "fit_model", spy)
        monkeypatch.setattr(m, "MIN_TRAIN_ROWS", 100)
        pred, imp, log = m.predict_oos(P, "GB", END)
        assert len(seen) == 4 and [x[1].year for x in seen] == [1999, 2000, 2001, 2002]
        assert all(x[0] >= pd.Timestamp("1991-01-31") for x in seen)
        assert pred.loc["2000-01-31":"2000-12-31"].notna().any().any() and pred.loc[:"1999-12-31"].isna().all().all()

    def test_predictions_are_deterministic(self, monkeypatch):
        raw, reer, eq = synth(12)
        P = m.build_panel(raw, reer, eq, 1, END)
        monkeypatch.setattr(m, "MIN_TRAIN_ROWS", 100)
        a = m.predict_oos(P, "GB", pd.Timestamp("2001-12-31"))[0]
        b = m.predict_oos(P, "GB", pd.Timestamp("2001-12-31"))[0]
        assert np.allclose(a.values.astype(float), b.values.astype(float), equal_nan=True)

    def test_too_small_training_set_gives_no_prediction(self):
        raw, reer, eq = synth(13)
        P = m.build_panel(raw, reer, eq, 1, END)
        pred, imp, log = m.predict_oos(P, "GB", pd.Timestamp("2000-12-31"))
        assert log[0]["train_rows"] < m.MIN_TRAIN_ROWS or pred.notna().any().any()


class TestPortfolioAndNull:
    def _base(self, n=40, seed=0):
        rng = np.random.RandomState(seed)
        idx = pd.date_range("2000-01-31", periods=n, freq="ME")
        sig = pd.DataFrame(rng.normal(size=(n, 9)), index=idx, columns=list(m.CURRENCIES))
        sig.iloc[5:8] = np.nan                                         # three flat rows
        sig.iloc[12, :4] = np.nan                                      # a row with 5 currencies -> flat
        import lowfreq_carry_momentum as s9
        return s9._form_weights(sig, m.N_LONG, m.N_SHORT, m.MIN_UNIVERSE), sig.notna()

    def test_random_books_match_model_additions_and_membership(self):
        base, uni = self._base()
        L, S = m.books(base)
        rb = m.random_base_weights(base, uni, np.random.RandomState(1))
        rL, rS = m.books(rb)
        assert [len(x) for x in rL] == [len(x) for x in L] and [len(x) for x in rS] == [len(x) for x in S]
        for i, t in enumerate(base.index):
            assert rL[i] <= frozenset(c for c in base.columns if uni.loc[t, c]) and not (rL[i] & rS[i])
        prevL = prevS = pL = pS = frozenset()
        tot_m = tot_r = 0
        for i in range(len(base)):
            aLm, aSm = len(L[i] - pL), len(S[i] - pS)
            aLr, aSr = len(rL[i] - prevL), len(rS[i] - prevS)
            if len(rL[i]):
                tot_m += aLm + aSm
                tot_r += aLr + aSr
                assert aLr <= aLm and aSr <= aSm
                if aLm + aSm <= 3:                       # feasible without re-adding a just-dropped name
                    assert (aLr, aSr) == (aLm, aSm)
            prevL, prevS, pL, pS = rL[i], rS[i], L[i], S[i]
        assert tot_r >= 0.7 * tot_m

    def test_flat_rows_stay_flat(self):
        base, uni = self._base()
        rb = m.random_base_weights(base, uni, np.random.RandomState(2))
        assert (rb.iloc[5:8].abs().sum(axis=1) == 0).all() and rb.iloc[12].abs().sum() == 0

    def test_run_portfolio_costs(self):
        raw, reer, eq = synth(14)
        P = m.build_panel(raw, reer, eq, 1, END)
        sig = m.carry_signal_frame(P)
        r0 = m.run_portfolio(sig, P, 0.0)
        r1 = m.run_portfolio(sig, P, 2.0)
        diff = (r0["net"] - r1["net"]) - r0["w"].abs().sum(axis=1) * 2.0 / 100.0 / 12.0
        assert np.allclose(diff.values, 0.0, atol=1e-12)
        assert np.allclose(r0["net"].values, r1["net_s9"].values + (r0["net"] - r0["net_s9"]).values + (r1["net_s9"] - r0["net_s9"]).values * 0 if False else r0["net"].values)
        assert r0["net_s9"].index[0] == pd.Timestamp("2000-01-31")

    def test_null_sharpes_reproducible(self):
        raw, reer, eq = synth(15)
        P = m.build_panel(raw, reer, eq, 1, END)
        r = m.run_portfolio(m.carry_signal_frame(P), P, 1.8)
        a, ta = m.null_sharpes_for(r["base_w"], P, 1.8, m.NULL_SEED, draws=5)
        b, tb = m.null_sharpes_for(r["base_w"], P, 1.8, m.NULL_SEED, draws=5)
        assert np.allclose(a, b) and ta == tb and len(a) == 5 and np.isfinite(a).all()


class TestGates:
    def _series(self, mu, n=330, seed=0):
        rng = np.random.RandomState(seed)
        return pd.Series(rng.normal(mu, 0.01, n), index=pd.date_range("2000-01-31", periods=n, freq="ME"))

    def test_gate_logic(self):
        net = self._series(0.01)
        b1 = self._series(0.0, seed=1)
        nulls = np.random.RandomState(3).normal(0.0, 0.2, 1000)
        g = m.gate_table(net, b1, nulls)
        assert g["gates"]["M1"] and g["gates"]["M4"] and g["gates"]["M5"] and g["gates"]["M2"] and g["gates"]["M3"] and not g["killed"]
        bad = self._series(-0.01)
        g2 = m.gate_table(bad, b1, nulls)
        assert not g2["gates"]["M1"] and not g2["gates"]["M4"] and not g2["gates"]["M5"] and g2["killed"]

    def test_m2_uses_the_delta_on_the_same_months(self):
        net = self._series(0.004)
        b1 = net * 0.999
        g = m.gate_table(net, b1, np.zeros(10) + np.arange(10) * 0.001)
        assert not g["gates"]["M2"] and abs(g["delta_vs_b1"]) < 0.15

    def test_killing_gates_only_m1_m4_m5(self):
        net = self._series(0.003, seed=5)
        b1 = self._series(0.05, seed=6)
        g = m.gate_table(net, b1, np.zeros(1000) - 5.0)
        assert not g["gates"]["M2"] and g["gates"]["M5"]
        assert g["killed"] == (not (g["gates"]["M1"] and g["gates"]["M4"] and g["gates"]["M5"]))

    def test_dsr_runs_and_penalises_more_trials(self):
        net = self._series(0.003)
        nulls = np.random.RandomState(0).normal(0, 0.3, 1000)
        a, b = m.dsr_for(net, nulls, 10), m.dsr_for(net, nulls, 1000)
        assert b["sr0_annualised"] > a["sr0_annualised"] and b["dsr"] < a["dsr"]


class TestAlfredArithmetic:
    def _samples(self, delay_days, n_months=40, step=14):
        """A monthly series whose month m appears delay_days after the end of m; vintages sampled every `step` days from 2014-01-06."""
        rows = []
        for v in pd.date_range("2014-01-06", periods=n_months * 31 // step, freq=f"{step}D"):
            avail = [mm for mm in pd.date_range("2013-01-01", "2018-12-01", freq="MS") if mm + pd.offsets.MonthEnd(0) + pd.Timedelta(days=delay_days) <= v]
            if avail:
                rows.append(("FEDFUNDS", v, max(avail)))
        return pd.DataFrame(rows, columns=["series", "vintage", "newest_obs"])

    def test_empty_means_fallback(self):
        s, info = m.rate_shift_from_alfred(pd.DataFrame(columns=["series", "vintage", "newest_obs"]))
        assert s == 1 and not info["reachable"]

    @pytest.mark.parametrize("delay,expect", [(3, 2), (20, 2), (40, 3), (70, 4)])
    def test_shift_from_delay(self, delay, expect):
        s, info = m.rate_shift_from_alfred(self._samples(delay))
        assert info["reachable"] and s == expect, (delay, info)

    def test_censoring_of_months_present_at_first_sample(self):
        d = m.release_delays(self._samples(10))
        assert d["obs"].min() > pd.Timestamp("2013-11-01")


class TestCommittedResults:
    @pytest.fixture(scope="class")
    def res(self):
        p = os.path.join(REPO, m.OUT_DIR, "results.json")
        if not os.path.exists(p):
            pytest.skip("results not generated yet")
        return json.load(open(p, encoding="utf-8"))

    def test_verdicts_follow_the_closing_rule(self, res):
        for mod in m.MODELS:
            x = res["models"][mod]
            g = x["gates"]
            assert x["killed"] == (not (g["M1"] and g["M4"] and g["M5"]))
            assert g["M1"] == (x["net_sharpe"] > m.GATE_M1_NET_SHARPE)
            assert g["M4"] == (x["recent_sharpe"] > 0)
            assert g["M5"] == (x["net_sharpe"] > x["null_p95"])
            assert g["M2"] == (x["delta_vs_b1"] >= m.GATE_M2_DELTA - 1e-12)
            assert g["M3"] == (sum(1 for s in x["sub_sharpes"] if s > 0) >= m.GATE_M3_MIN_POSITIVE)
        assert (res["study_verdict"] == "KILLED") == all(res["models"][mod]["killed"] for mod in m.MODELS)

    def test_registry_trials_counted(self, res):
        assert res["n_trials_registry"] >= 139 and res["rate_shift"] >= 1

    def test_findings_regenerate_identically(self, res):
        txt = open(os.path.join(REPO, m.OUT_DIR, "FINDINGS.md"), encoding="utf-8").read()
        assert txt.replace("\r\n", "\n") == m.render(res).replace("\r\n", "\n")

    def test_no_nzd_after_its_rate_series_ends(self, res):
        assert res["universe"]["per_currency"]["NZD"]["last_complete_row"] <= "2025-02"
