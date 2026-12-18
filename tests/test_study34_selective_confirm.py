"""Tests for Study 34 (selective confirmation).  Synthetic data only: no confirmation outcome is read by any test."""
import os
import pickle
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study34_selective_confirm as m  # noqa: E402

GATES_COMMIT = "0965c6c"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study34_selective_confirm.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study34_selective_confirm.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_requested_values(self):
        assert (m.MODEL, m.TICKER, m.N_SEEDS) == ("xgb", "GBPUSD", 5)
        assert m.SELECTION_WINDOWS == tuple(range(14)) and m.CONFIRMATION_WINDOWS == tuple(range(14, 27))
        assert set(m.SELECTION_WINDOWS).isdisjoint(m.CONFIRMATION_WINDOWS)
        assert (m.SELECTION_QUANTILE, m.ALPHA, m.BOOT_DRAWS, m.BOOT_SEED, m.MIN_TRADES, m.GATES_COUNTED_IN_TALLY) == (0.99, 0.05, 10_000, 34, 50, 2)
        assert m.CONF_THRESHOLD == 0.18896979093551636 and m.GATES == ("A", "B")

    def test_two_registry_rows(self):
        rows = [ln for ln in open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().splitlines() if ln.startswith('"Study 34')]
        assert len(rows) == 2 and " Gate A (" in rows[0] and " Gate B (" in rows[1]


def _frame(n_sel=200, n_conf=120, seed=0):
    rng = np.random.default_rng(seed)
    k = np.r_[np.full(n_sel, 3), np.full(n_conf, 20)]
    conf = rng.uniform(0, 0.4, len(k))
    t = pd.Timestamp("2020-01-06") + pd.to_timedelta(np.arange(len(k)) * 6, unit="h")
    return pd.DataFrame({"k": k, "entry_time": t, "exit_ts": t + pd.Timedelta(hours=4), "entry_open": 1.25, "exit_close": 1.2505, "size": 1.0, "y": rng.integers(0, 2, len(k)),
                         "p_med": 0.5 + conf, "conf": conf, "direction": 1.0})


class TestThreshold:
    def test_hand_quantile_selection_only(self):
        fr = _frame()
        sel = fr[fr.k == 3].conf.to_numpy()
        assert m.selection_threshold(fr) == pytest.approx(np.quantile(sel, 0.99))

    def test_confirmation_data_does_not_move_it(self):
        fr = _frame()
        a = m.selection_threshold(fr)
        fr2 = fr.copy()
        fr2.loc[fr2.k == 20, "conf"] = 99.0
        fr2.loc[fr2.k == 20, "y"] = 1
        assert m.selection_threshold(fr2) == a

    def test_real_predictions_reproduce_the_frozen_number(self):
        path = os.environ.get("S34_PRED", "")
        if not path or not os.path.exists(path):
            pytest.skip("predictions pickle not available")
        fr = m.load_frame(path)
        assert m.selection_threshold(fr) == pytest.approx(m.CONF_THRESHOLD, abs=1e-12)
        assert int(fr.k.isin(m.SELECTION_WINDOWS).sum()) == m.N_SELECTION_SAMPLES


class TestLoad:
    def test_median_across_seeds_and_window_mapping(self, tmp_path):
        p = np.array([[0.9, 0.2, 0.5, 0.55], [0.6, 0.3, 0.5, 0.45], [0.7, 0.1, 0.5, 0.10], [0.4, 0.4, 0.5, 0.60], [0.8, 0.25, 0.5, 0.52]])
        res = {"xgb": {"GBPUSD": {"p": p, "idx": np.array([0, 1, 2, 3]), "win": [{"k": 0, "n_test": 2}, {"k": 14, "n_test": 2}]}}}
        meta = {"GBPUSD": {"entry_time": np.array(pd.date_range("2020-01-06", periods=4, freq="h")), "exit_ts": np.array(pd.date_range("2020-01-06 04:00", periods=4, freq="h")),
                           "entry_open": np.ones(4), "exit_close": np.ones(4), "size": np.ones(4), "y": np.array([1, 0, 1, 0])}}
        f = tmp_path / "p.pkl"
        pickle.dump({"res": res, "meta": meta}, open(f, "wb"))
        fr = m.load_frame(str(f), check_hash=False)
        assert fr.k.tolist() == [0, 0, 14, 14]
        assert fr.p_med.tolist() == pytest.approx([0.7, 0.25, 0.5, 0.52])
        assert fr.conf.tolist() == pytest.approx([0.2, 0.25, 0.0, 0.02]) and fr.direction.tolist() == [1.0, -1.0, 0.0, 1.0]

    def test_hash_mismatch_refused(self, tmp_path):
        f = tmp_path / "x.pkl"
        f.write_bytes(b"not the pinned file")
        with pytest.raises(SystemExit):
            m.load_frame(str(f))


class TestMath:
    def test_break_even_by_hand(self):
        assert m.break_even(0.6, 6.0) == pytest.approx(0.55)
        assert m.break_even(0.0, 5.0) == 0.5

    def test_price_cost_accounting_by_hand(self, monkeypatch):
        import study18_cnn_raw as s18
        monkeypatch.setattr(s18, "price_trades", lambda tr, c, k: pd.DataFrame({"gross_pips": [10.0], "cost_pips": [0.7], "fin": [-1e-5], "size": [1.0], "entry_open": [1.25]}))
        sl = pd.DataFrame({"direction": [1.0], "entry_time": [pd.Timestamp("2024-01-02")], "exit_ts": [pd.Timestamp("2024-01-02 04:00")], "entry_open": [1.25], "exit_close": [1.2510], "size": [1.0]})
        pr = m.price(sl, None, None)
        # fin_pips = -1e-5 / 1 * 1.25 / 1e-4 = -0.125 ; net = 10 - 0.7 - 0.125 ; cost_c = 0.7 + 0.125 ; move = 0.0010 / 1e-4 = 10
        assert pr.net[0] == pytest.approx(9.175) and pr.cost_c[0] == pytest.approx(0.825) and pr.move[0] == pytest.approx(10.0) and pr.gross[0] == 10.0

    def test_iso_week_blocks(self):
        b = m.week_blocks(pd.Series(pd.to_datetime(["2024-12-29", "2024-12-30", "2025-01-05", "2025-01-06"])))
        assert b.tolist() == [202452, 202501, 202501, 202502]

    def test_bootstrap_extremes(self):
        blocks = np.repeat(np.arange(30), 3)
        r = m.week_bootstrap(np.ones(90), blocks, 0.5, draws=2000)
        assert r["T"] == 0.5 and r["p"] == 0.0 and r["se"] == 0.0
        rng = np.random.default_rng(1)
        v = rng.integers(0, 2, 600).astype(float)
        r2 = m.week_bootstrap(v, np.repeat(np.arange(200), 3), 0.5, draws=4000)
        assert 0.05 < r2["p"] < 0.95

    def test_block_se_exceeds_naive_when_clustered(self):
        week_effect = np.repeat(np.random.default_rng(2).integers(0, 2, 60).astype(float), 5)
        r = m.week_bootstrap(week_effect, np.repeat(np.arange(60), 5), 0.5, draws=4000)
        naive = np.sqrt(week_effect.mean() * (1 - week_effect.mean()) / len(week_effect))
        assert r["se"] > 1.5 * naive

    def test_bootstrap_reproducible(self):
        v = np.random.default_rng(3).integers(0, 2, 300).astype(float)
        b = np.repeat(np.arange(100), 3)
        assert m.week_bootstrap(v, b, 0.5, draws=500) == m.week_bootstrap(v, b, 0.5, draws=500)


class TestEvaluateAndGates:
    def _patch(self, monkeypatch, net, cost=0.8, move=10.0):
        monkeypatch.setattr(m, "price", lambda sl, c, k: pd.DataFrame({"gross": np.full(len(sl), net + cost), "cost_c": np.full(len(sl), cost), "net": np.full(len(sl), net), "move": np.full(len(sl), move)}))

    def test_only_confirmation_windows_above_threshold_traded(self, monkeypatch):
        self._patch(monkeypatch, 1.0)
        fr = _frame(n_sel=100, n_conf=300)
        fr["y"] = 1  # direction +1 -> all correct
        r = m.evaluate(fr, m.CONFIRMATION_WINDOWS, None, None, threshold=0.2)
        assert r["trades"] == int(((fr.k == 20) & (fr.conf >= 0.2)).sum()) and r["acc"] == 1.0 and r["p_be"] == pytest.approx(0.5 + 0.8 / 20)

    def test_both_pass(self, monkeypatch):
        self._patch(monkeypatch, 1.0)
        fr = _frame(n_conf=400)
        fr["y"] = 1
        r = m.evaluate(fr, m.CONFIRMATION_WINDOWS, None, None, threshold=0.0)
        g = m.gates(r)
        assert g["A"][0] and g["B"][0] and m.verdict(r, g) == "CONFIRMED"

    def test_accuracy_passes_but_net_negative_is_not_confirmed(self, monkeypatch):
        self._patch(monkeypatch, -0.1)
        fr = _frame(n_conf=400)
        fr["y"] = 1
        r = m.evaluate(fr, m.CONFIRMATION_WINDOWS, None, None, threshold=0.0)
        g = m.gates(r)
        assert g["A"][0] and not g["B"][0] and m.verdict(r, g) == "NOT CONFIRMED"

    def test_chance_accuracy_is_killed(self, monkeypatch):
        self._patch(monkeypatch, 0.5)
        fr = _frame(n_conf=600, seed=5)
        r = m.evaluate(fr, m.CONFIRMATION_WINDOWS, None, None, threshold=0.0)
        g = m.gates(r)
        assert not g["A"][0] and m.verdict(r, g) == "KILLED"

    def test_not_evaluable_below_min_trades(self, monkeypatch):
        self._patch(monkeypatch, 5.0)
        fr = _frame(n_conf=60)
        fr["y"] = 1
        r = m.evaluate(fr, m.CONFIRMATION_WINDOWS, None, None, threshold=0.34)
        assert 0 < r["trades"] < m.MIN_TRADES
        g = m.gates(r)
        assert not g["A"][0] and not g["B"][0] and "NOT EVALUABLE" in g["A"][1] and m.verdict(r, g) == "NOT EVALUABLE"


class TestGuard:
    def test_second_run_refused(self, tmp_path, monkeypatch):
        monkeypatch.setattr(m, "REPO", str(tmp_path))
        (tmp_path / "results" / "study34").mkdir(parents=True)
        (tmp_path / "results" / "study34" / "confirmation_gates.csv").write_text("x")
        with pytest.raises(SystemExit, match="already been opened"):
            m.run_confirmation("nonexistent.pkl")

    def test_requires_flag(self):
        r = subprocess.run([sys.executable, os.path.join(REPO, "src", "study34_selective_confirm.py")], capture_output=True, text=True, cwd=REPO)
        assert r.returncode != 0 and "--confirm" in (r.stderr + r.stdout)
