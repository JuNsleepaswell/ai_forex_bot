"""Study 18 (raw-price 1D CNN screen): pre-commitment, input construction / lookahead, windows, trading rule, model, engine."""
import csv
import glob
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study17_candlestick as s17  # noqa: E402
import study18_cnn_raw as s18  # noqa: E402

GATES_COMMIT = "4c131f2"
IMPL_MARK = "# IMPLEMENTATION (added after the constants were committed"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
torch = pytest.importorskip("torch")


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study18_cnn_raw.py"], cwd=REPO,
                                 capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study18_cnn_raw.py"), encoding="utf-8").read()
        a = old[old.index(KEY):].replace("\r\n", "\n").strip()
        b = new[new.index(KEY):new.index(IMPL_MARK)].replace("\r\n", "\n").strip()
        assert a == b

    def test_gate_values_and_closing_rule(self):
        assert (s18.GATE_S1_MIN_INSTRUMENTS, s18.N_INSTRUMENTS, s18.GATE_S1_MIN_TRADES) == (3, 7, 30)
        assert s18.GATE_S2_NET_SHARPE == 0.2 and s18.GATE_S3_MIN_POSITIVE_SUBPERIODS == 2 and s18.N_SUBPERIODS == 3
        assert (s18.GATE_S4_PERCENTILE, s18.PERM_RUNS) == (95, 500)
        assert s18.GATES_THAT_KILL == ("S1", "S4") and s18.GATES == ("S1", "S2", "S3", "S4")
        assert (s18.P_FLAT_LOW, s18.P_FLAT_HIGH, s18.HOLD_BARS) == (0.45, 0.55, 4)
        assert (s18.TRAIN_MONTHS, s18.TEST_MONTHS, s18.PURGE_BARS, s18.N_SEEDS) == (24, 3, 24, 5)
        assert (s18.H1_BARS, s18.H4_BARS, s18.D1_BARS) == (48, 20, 20)

    def test_gates_registered(self):
        rows = list(csv.DictReader(open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8")))
        r = [x for x in rows if x["study"].startswith("Study 18")]
        assert len(r) == 1 and int(r[0]["gates"]) == s18.GATES_COUNTED_IN_TALLY == 4

    def test_costs_sizing_identical_to_study17(self):
        assert s18.RT_COST_POINTS == s17.RT_COST_POINTS and s18.POINT_SIZE == s17.POINT_SIZE and s18.PIP_POINTS == s17.PIP_POINTS
        assert (s18.VOL_WINDOW, s18.RISK_PER_POSITION, s18.MAX_POSITION) == (s17.VOL_WINDOW, s17.RISK_PER_POSITION, s17.MAX_POSITION)
        assert s18.INSTRUMENTS == s17.INSTRUMENTS and s18.COST_PIPS["XAUUSD"] == pytest.approx(51.928)

    def test_no_indicator_inputs_in_cnn_path(self):
        src = open(os.path.join(REPO, "src", "study18_cnn_raw.py"), encoding="utf-8").read()
        cnn = src[src.index("def build_samples"):src.index("def baseline_features")].lower()
        for banned in ("pandas_ta", "rsi", "atr", "macd", "ewm(", "ema", "rolling(h1_bars).mean"):
            assert banned not in cnn, banned


def _bars(start, n, freq, rng, base=1.1, vol=0.0005):
    idx = pd.date_range(start, periods=n, freq=freq)
    r = rng.normal(0, vol, n)
    c = base * np.exp(np.cumsum(r))
    o = np.concatenate([[base], c[:-1]])
    w = np.abs(rng.normal(0, vol * 0.6, n))
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) + w, "Low": np.minimum(o, c) - w, "Close": c}, index=idx)


def _synth(seed=1, days=520):
    """Weekday-only synthetic market: hourly H1, 4-hourly H4, daily D1 built from one price path."""
    rng = np.random.default_rng(seed)
    days_idx = pd.bdate_range("2018-01-01", periods=days)
    hours = pd.DatetimeIndex([d + pd.Timedelta(hours=h) for d in days_idx for h in range(24)])
    r = rng.normal(0, 0.0005, len(hours))
    c = 1.1 * np.exp(np.cumsum(r))
    o = np.concatenate([[1.1], c[:-1]])
    w = np.abs(rng.normal(0, 0.0003, len(hours)))
    h1 = pd.DataFrame({"Open": o, "High": np.maximum(o, c) + w, "Low": np.minimum(o, c) - w, "Close": c}, index=hours)
    agg = {"Open": "first", "High": "max", "Low": "min", "Close": "last"}
    h4 = h1.resample("4h").agg(agg).dropna()
    d1 = h1.resample("D").agg(agg).dropna()
    return h1, h4, d1


@pytest.fixture(scope="module")
def synth():
    h1, h4, d1 = _synth()
    return h1, h4, d1, s18.build_samples("EURUSD", h1, h4, d1)


class TestInputs:
    def test_shapes_scaling_and_last_close_is_zero(self, synth):
        h1, h4, d1, S = synth
        assert len(S) > 5000
        assert S.X[0].shape[1:] == (4, 48) and S.X[1].shape[1:] == (4, 20) and S.X[2].shape[1:] == (4, 20)
        assert all(x.dtype == np.float32 and np.isfinite(x).all() for x in S.X)
        assert np.abs(S.X[0][:, 3, -1]).max() == 0.0                              # log(C_t / C_t) = 0

    def test_scaling_matches_definition(self, synth):
        h1, h4, d1, S = synth
        i = 1000
        t = S.times[i]
        k = h1.index.get_loc(t)
        win = h1.iloc[k - 47:k + 1]
        sigma = np.log(h1["Close"]).diff().iloc[k - 47:k + 1].std()                # ddof=1, 48 returns
        want = np.log(win["Open"].values / h1["Close"].iloc[k]) / sigma
        assert np.allclose(S.X[0][i, 0], want, rtol=1e-4, atol=1e-5)

    def test_future_data_cannot_change_inputs(self, synth):
        h1, h4, d1, S = synth
        i = 2000
        t, T = S.times[i], S.entry_time[i]
        h1b, h4b, d1b = h1.copy(), h4.copy(), d1.copy()
        h1b.loc[h1b.index > t, ["Open", "High", "Low", "Close"]] *= 3.0           # everything after the signal bar
        h4b.loc[h4b.index + pd.Timedelta(hours=4) > T, ["Open", "High", "Low", "Close"]] *= 3.0      # not-yet-completed H4
        d1b.loc[d1b.index + pd.Timedelta(days=1) > T, ["Open", "High", "Low", "Close"]] *= 3.0       # D1 containing T and later
        S2 = s18.build_samples("EURUSD", h1b, h4b, d1b)
        j = int(np.flatnonzero(S2.times == t)[0])
        for a, b in zip(S.X, S2.X):
            assert np.allclose(a[i], b[j], rtol=1e-5, atol=1e-6)

    def test_h4_d1_use_only_completed_bars(self, synth):
        h1, h4, d1, S = synth
        T = pd.DatetimeIndex([S.entry_time[3000]])
        for df, secs, n in ((h4, s18.H4_BAR_SECONDS, 20), (d1, s18.D1_BAR_SECONDS, 20)):
            pos, ok = s18._tf_gather(df, secs, T, n)
            assert ok[0] and df.index[pos[0]] + pd.Timedelta(seconds=secs) <= T[0]
            assert df.index[pos[0] + 1] + pd.Timedelta(seconds=secs) > T[0]       # the next bar is NOT complete

    def test_target_is_entry_open_to_exit_close_sign(self, synth):
        h1, h4, d1, S = synth
        i = 777
        k = h1.index.get_loc(S.times[i])
        assert S.entry_open[i] == h1["Open"].iloc[k + 1] and S.exit_close[i] == h1["Close"].iloc[k + 4]
        assert S.entry_time[i] == h1.index[k + 1] and S.exit_ts[i] == h1.index[k + 4] + pd.Timedelta(hours=1)
        assert S.y[i] == int(h1["Close"].iloc[k + 4] / h1["Open"].iloc[k + 1] - 1 > 0)

    def test_gap_in_trade_run_or_input_window_drops_sample(self):
        rng = np.random.default_rng(3)
        h1, h4, d1 = _synth(seed=3, days=300)
        S = s18.build_samples("EURUSD", h1, h4, d1)
        # remove 3 consecutive hours inside the hold of some sample -> that sample must disappear
        t = S.times[1500]
        k = h1.index.get_loc(t)
        h1g = h1.drop(h1.index[k + 2:k + 4])
        S2 = s18.build_samples("EURUSD", h1g, h4, d1)
        assert t not in set(S2.times)
        # a >100h hole inside the 48-bar input window invalidates samples whose window spans it
        t2 = S.times[3000]
        k2 = h1.index.get_loc(t2)
        h1h = h1.drop(h1.index[k2 - 30:k2 - 30 + 130])
        S3 = s18.build_samples("EURUSD", h1h, h4, d1)
        assert not any((x > h1.index[k2 - 31]) and (x < h1.index[k2 - 30 + 130] + pd.Timedelta(hours=48)) for x in S3.times)


class TestWindows:
    def test_windows_complete_and_rolling(self):
        w = s18.make_windows(pd.Timestamp("2026-12-15 11:00"))
        assert len(w) == 27 and w[0][1] == pd.Timestamp("2018-01-01") and w[0][2] == pd.Timestamp("2020-01-01")
        assert w[-1][3] == pd.Timestamp("2026-10-01")
        assert all(b[1] - a[1] > pd.Timedelta(days=88) for a, b in zip(w, w[1:]))
        assert s18.make_windows(pd.Timestamp("2019-12-31")) == []

    def test_split_has_purge_and_no_overlap(self, synth):
        h1, h4, d1, S = synth
        ts, te, xe = pd.Timestamp("2018-03-01"), pd.Timestamp("2019-03-01"), pd.Timestamp("2019-06-01")
        fit, val, test = s18.split_window(S.times, ts, te, xe)
        assert len(fit) and len(val) and len(test)
        assert S.times[fit].max() < S.times[val].min() and S.times[val].max() < te <= S.times[test].min()
        assert val[0] - fit[-1] >= s18.PURGE_BARS + 1                                # purge between fit and val
        n_tr = int(((S.times >= ts) & (S.times < te)).sum())
        assert len(fit) + len(val) + 2 * s18.PURGE_BARS == n_tr                      # two purges of PURGE_BARS samples
        assert abs(len(val) / (len(val) + len(fit) + s18.PURGE_BARS) - s18.VAL_FRAC) < 0.01
        assert S.times[test].max() < xe


class TestTradingRule:
    def test_thresholds_are_flat_inside_and_on_the_bounds(self):
        p = np.array([0.44, 0.45, 0.50, 0.55, 0.5500001, 0.30, 0.99])
        assert s18.signals(p).tolist() == [-1.0, 0.0, 0.0, 0.0, 1.0, -1.0, 1.0]

    def test_trade_frame_uses_next_open_and_exit_close(self, synth):
        h1, h4, d1, S = synth
        idx = np.array([10, 11, 12])
        tr = s18.trades_for(S, idx, np.array([0.9, 0.5, 0.1]), "cnn")
        assert len(tr) == 2 and tr["direction"].tolist() == [1.0, -1.0]
        assert (tr["entry_open"].values == S.entry_open[[10, 12]]).all() and (tr["exit_close"].values == S.exit_close[[10, 12]]).all()
        priced = s17.price_trades(tr, None, 0.0)
        assert (priced["cost"] > 0).all() and (priced["net"] < priced["gross"]).all()


class TestModel:
    def test_parameter_count_and_shapes(self):
        m = s18.build_model()
        assert s18.n_params(m) == s18.EXPECTED_N_PARAMS == 7649
        out = m(torch.zeros(5, 4, 48), torch.zeros(5, 4, 20), torch.zeros(5, 4, 20))
        assert out.shape == (5,)

    def _learnable(self, n=3000, seed=0):
        rng = np.random.default_rng(seed)
        X1 = rng.normal(0, 1, (n, 4, 48)).astype(np.float32)
        X4 = rng.normal(0, 1, (n, 4, 20)).astype(np.float32)
        XD = rng.normal(0, 1, (n, 4, 20)).astype(np.float32)
        y = (X1[:, 3, -1] + X1[:, 3, -2] > 0).astype(np.int64)                      # a pattern in the last two closes
        return (X1, X4, XD), y

    def test_trains_on_a_learnable_pattern_and_is_deterministic(self, monkeypatch):
        monkeypatch.setattr(s18, "MAX_EPOCHS", 8)
        X, y = self._learnable()
        sub = lambda a, b: tuple(x[a:b] for x in X)                                  # noqa: E731
        a = s18.train_one(sub(0, 2000), y[:2000], sub(2000, 2500), y[2000:2500], sub(2500, 3000), seed=1)
        b = s18.train_one(sub(0, 2000), y[:2000], sub(2000, 2500), y[2000:2500], sub(2500, 3000), seed=1)
        assert np.allclose(a[0], b[0])                                               # same seed -> identical predictions
        test_acc = float(((a[0] > 0.5) == (y[2500:3000] == 1)).mean())
        assert test_acc > 0.7 and a[1] > 0.7 and 1 <= a[3] <= 8 and 1 <= a[4] <= a[3]
        c = s18.train_one(sub(0, 2000), y[:2000], sub(2000, 2500), y[2000:2500], sub(2500, 3000), seed=2)
        assert not np.allclose(a[0], c[0])                                           # different seed -> different model

    def test_pure_noise_is_not_learnt(self, monkeypatch):
        monkeypatch.setattr(s18, "MAX_EPOCHS", 6)
        rng = np.random.default_rng(5)
        X = (rng.normal(0, 1, (2500, 4, 48)).astype(np.float32), rng.normal(0, 1, (2500, 4, 20)).astype(np.float32),
             rng.normal(0, 1, (2500, 4, 20)).astype(np.float32))
        y = rng.integers(0, 2, 2500)
        p, tra, vala, _, _ = s18.train_one(tuple(x[:1700] for x in X), y[:1700], tuple(x[1700:2100] for x in X), y[1700:2100],
                                          tuple(x[2100:] for x in X), seed=0)
        assert abs(float(((p > 0.5) == (y[2100:] == 1)).mean()) - 0.5) < 0.12


class TestEngine:
    def test_evaluate_gate_logic(self):
        idx = pd.bdate_range("2020-01-01", periods=900)
        zeros = {t: 0.0 for t in s18.INSTRUMENTS}
        good = {"pips": [{**{t: 5.0 for t in s18.INSTRUMENTS}} for _ in range(5)], "n": [{t: 500 for t in s18.INSTRUMENTS} for _ in range(5)],
                "gross_sh": [0.9] * 5, "net_sh": [0.5] * 5, "sub_net": [[0.4, 0.6, 0.2]] * 5}
        null = np.random.default_rng(0).normal(0, 0.3, 500)
        ev = s18.evaluate(good, null)
        assert ev["gates"]["S1"]["value"] == 6 and all(ev["gates"][k]["pass"] for k in s18.GATES) and not ev["killed"]
        # XAUUSD edge 5 pips < 51.9 pips cost -> fails there; others pass
        assert not ev["gates"]["S1"]["per_instrument"]["XAUUSD"]["pass"]
        bad = {**good, "pips": [{t: 0.1 for t in s18.INSTRUMENTS} for _ in range(5)], "gross_sh": [-0.4] * 5, "net_sh": [-3.0] * 5,
               "sub_net": [[-1, -1, 0.1]] * 5}
        e2 = s18.evaluate(bad, null)
        assert e2["killed"] and not e2["gates"]["S1"]["pass"] and not e2["gates"]["S4"]["pass"] and not e2["gates"]["S3"]["pass"]
        assert s18.verdict_text(e2).startswith("KILLED")
        few = {**good, "n": [{t: 5 for t in s18.INSTRUMENTS} for _ in range(5)]}
        assert not s18.evaluate(few, null)["gates"]["S1"]["pass"]                    # < 30 trades fails S1

    def test_null_replicates_counts_and_is_seeded(self, synth, monkeypatch):
        monkeypatch.setattr(s18, "PERM_RUNS", 12)
        h1, h4, d1, S = synth
        oos = {"EURUSD": np.arange(len(S) - 3000, len(S))}
        counts = [{"EURUSD": (30 + s, 20)} for s in range(5)]
        days = pd.bdate_range(S.entry_time[oos["EURUSD"]].min().normalize(), pd.Timestamp(S.exit_ts[-1]).normalize())
        a = s18.null_sharpes({"EURUSD": S}, oos, counts, days)
        b = s18.null_sharpes({"EURUSD": S}, oos, counts, days)
        assert len(a) == 12 and np.allclose(a, b, equal_nan=True) and np.isfinite(a).all()
        zero = s18.null_sharpes({"EURUSD": S}, oos, [{"EURUSD": (0, 0)}] * 5, days)
        assert np.isnan(zero).all()

    def test_wilson_interval(self):
        lo, hi = s18.wilson(520, 1000)
        assert lo < 0.52 < hi and 0.48 < lo and hi < 0.56
        assert np.isnan(s18.wilson(0, 0)[0])

    def test_end_to_end_tiny_walk_forward(self, monkeypatch):
        """Full pipeline on synthetic data with a tiny recipe: windows -> CNN -> trades -> gates -> render."""
        for k, v in dict(MAX_EPOCHS=2, PERM_RUNS=20, MIN_TRAIN_SAMPLES=500, TRAIN_MONTHS=6, TEST_MONTHS=2, STEP_MONTHS=2,
                         WF_ANCHOR="2018-01-01", SEEDS=(0, 1), N_SEEDS=2, P_FLAT_LOW=0.49, P_FLAT_HIGH=0.51).items():
            monkeypatch.setattr(s18, k, v)
        monkeypatch.setattr(s18, "INSTRUMENTS", ("EURUSD",))
        monkeypatch.setattr(s18, "CACHE_DIR", os.path.join(REPO, "results", "study18", "cache_test_tmp"))
        h1, h4, d1 = _synth(seed=7, days=420)
        S = {"EURUSD": s18.build_samples("EURUSD", h1, h4, d1)}
        # use the XGBoost path with synthetic features to avoid pandas_ta/process_h1 here
        monkeypatch.setattr(s18, "baseline_features", lambda t, h: pd.DataFrame(
            {"f1": np.log(h["Close"]).diff(4), "f2": np.log(h["High"] / h["Low"])}, index=h.index))
        res = s18.run_models(S, {"EURUSD": h1}, n_jobs=1, use_cache=False)
        assert set(res) == {"cnn", "xgb"} and res["cnn"]["EURUSD"]["p"].shape[0] == 2
        carry = pd.DataFrame({"EUR": [0.5]}, index=[pd.Timestamp("2019-01-31")])
        monkeypatch.setattr(s18, "COST_PIPS", {"EURUSD": 0.6})
        r = s18.run_study(S, res, carry, 0.5)
        assert r["eval"]["gates"].keys() == set(s18.GATES) and np.isfinite(r["eval"]["gross_sharpe"])
        o = s18.to_out(r)
        md = s18.render(o)
        assert "Study 18" in md and "Train vs test accuracy" in md and "XGBoost baseline" in md
        import shutil
        shutil.rmtree(os.path.join(REPO, "results", "study18", "cache_test_tmp"), ignore_errors=True)

    def test_resumed_run_equals_uninterrupted(self, monkeypatch, tmp_path):
        """A run that crashes part-way and is restarted gives results identical to an uninterrupted run,
        and the restart trains only the missing tasks."""
        for k, v in dict(MAX_EPOCHS=2, MIN_TRAIN_SAMPLES=500, TRAIN_MONTHS=6, TEST_MONTHS=2, STEP_MONTHS=2,
                         WF_ANCHOR="2018-01-01", SEEDS=(0, 1), N_SEEDS=2).items():
            monkeypatch.setattr(s18, k, v)
        monkeypatch.setattr(s18, "INSTRUMENTS", ("EURUSD",))
        h1, h4, d1 = _synth(seed=7, days=420)
        S = {"EURUSD": s18.build_samples("EURUSD", h1, h4, d1)}
        monkeypatch.setattr(s18, "baseline_features", lambda t, h: pd.DataFrame(
            {"f1": np.log(h["Close"]).diff(4), "f2": np.log(h["High"] / h["Low"])}, index=h.index))
        cnn_files = lambda root: [f for f in os.listdir(glob.glob(str(root / "*" / "tasks"))[0]) if f.startswith("cnn")]  # noqa: E731

        monkeypatch.setattr(s18, "CACHE_DIR", str(tmp_path / "full"))
        full = s18.run_models(S, {"EURUSD": h1}, n_jobs=1)
        n_tasks = len(cnn_files(tmp_path / "full"))
        assert n_tasks >= 4

        monkeypatch.setattr(s18, "CACHE_DIR", str(tmp_path / "resumed"))
        real, calls = s18.train_one, {"n": 0, "ran": 0}

        def crashing(*a, **kw):
            calls["n"] += 1
            if calls["n"] == 3:
                raise RuntimeError("simulated crash")
            return real(*a, **kw)
        monkeypatch.setattr(s18, "train_one", crashing)
        with pytest.raises(RuntimeError):
            s18.run_models(S, {"EURUSD": h1}, n_jobs=1)
        assert len(cnn_files(tmp_path / "resumed")) == 2                      # finished tasks were kept
        tdir = glob.glob(str(tmp_path / "resumed" / "*" / "tasks"))[0]
        open(os.path.join(tdir, "cnn_EURUSD_099_0.npz.tmp.npz"), "wb").write(b"junk")   # half-written file: ignored

        def counting(*a, **kw):
            calls["ran"] += 1
            return real(*a, **kw)
        monkeypatch.setattr(s18, "train_one", counting)
        resumed = s18.run_models(S, {"EURUSD": h1}, n_jobs=1)
        assert calls["ran"] == n_tasks - 2                                    # only the missing tasks were trained
        for m in ("cnn", "xgb"):
            a, b = full[m]["EURUSD"], resumed[m]["EURUSD"]
            assert np.array_equal(a["idx"], b["idx"]) and np.array_equal(a["p"], b["p"])
            assert [w["train_acc"] for w in a["win"]] == [w["train_acc"] for w in b["win"]]
            assert [w["test_acc"] for w in a["win"]] == [w["test_acc"] for w in b["win"]]

    def test_h4_loader_reads_h4_file_and_wrong_timeframe_is_refused(self, tmp_path):
        h1, h4, d1 = _synth(seed=3, days=40)
        h4.rename_axis("time").to_csv(tmp_path / "EURUSD_H4.csv")
        d1.rename_axis("time").to_csv(tmp_path / "EURUSD_D1.csv")
        got = s18.load_h4("EURUSD", str(tmp_path))
        assert len(got) == len(h4) - 1 and np.allclose(got["Close"].values, h4["Close"].values[:-1])
        with pytest.raises(ValueError):                       # the Study 18 first-run bug: daily bars passed as H4
            s18.build_samples("EURUSD", h1, d1, d1)
        with pytest.raises(ValueError):
            s18.build_samples("EURUSD", h1, h4, h4)

    def test_real_data_h4_and_d1_agree_with_h1(self):
        """On the real demo data, each completed H4/D1 bar used must reproduce the H1 prices it summarises."""
        d = s18.DATA_DIR
        if not all(os.path.exists(os.path.join(d, f"EURUSD_{k}.csv")) for k in ("H1", "H4", "D1")):
            pytest.skip("demo data not present")
        h1 = s18.load_bars("EURUSD", "H1", d)
        h4, d1 = s18.load_h4("EURUSD", d), s18.load_bars("EURUSD", "D1", d)
        S = s18.build_samples("EURUSD", h1, h4, d1)
        # last completed H4 bar at T: completes no later than T, and its close equals the H1 close of its last hour
        comp = h4.index + pd.Timedelta(hours=4)
        pos = comp.searchsorted(S.entry_time, side="right") - 1
        assert (comp[pos] <= S.entry_time).all() and (comp[pos] > S.entry_time - pd.Timedelta(hours=96)).all()
        o = h4.index[pos]
        c_h1 = h1["Close"].reindex(o + pd.Timedelta(hours=3)).values
        c_h4 = h4["Close"].values[pos]
        ok = np.isfinite(c_h1)
        assert ok.mean() > 0.9 and np.isclose(c_h1[ok], c_h4[ok], atol=1e-5).mean() > 0.95

    def test_readme_status_before_run(self, tmp_path):
        assert "not yet run" in s18.readme_status(str(tmp_path))
