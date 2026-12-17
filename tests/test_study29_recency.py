"""Study 29 (does recency help): freeze test, constants shared with Study 18, window grid, segment logic and bootstrap on synthetic rows, and consistency of the committed results."""
import json
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study18_cnn_raw as s18  # noqa: E402
import study29_recency as m  # noqa: E402

GATES_COMMIT = "d163706"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study29_recency.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study29_recency.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_shared_constants_equal_study18(self):
        assert (m.INSTRUMENTS, m.SEEDS, m.P_FLAT_LOW, m.P_FLAT_HIGH, m.PURGE_BARS, m.HOLD_BARS) == (s18.INSTRUMENTS, s18.SEEDS, s18.P_FLAT_LOW, s18.P_FLAT_HIGH, s18.PURGE_BARS, s18.HOLD_BARS)
        assert (m.GATE_R1_MIN_INSTRUMENTS, m.GATE_R1_MIN_TRADES, m.PERM_RUNS, m.GATE_R2_PERCENTILE) == (s18.GATE_S1_MIN_INSTRUMENTS, s18.GATE_S1_MIN_TRADES, s18.PERM_RUNS, s18.GATE_S4_PERCENTILE)

    def test_grid_and_gates(self):
        assert m.TRAIN_MONTHS_GRID == (3, 6, 12, 24) and m.GATES == ("W3", "W6", "W12", "W24") and m.GATES_COUNTED_IN_TALLY == 4
        assert (m.RETRAIN_MONTHS, m.TEST_MONTHS_P2, m.OOS_START, m.OOS_END, m.MIN_TRAIN_SAMPLES_P2) == (1, 1, "2020-01-01", "2026-10-01", 1000)
        assert (m.SEG_DAYS, m.BOOT_DRAWS, m.BOOT_SEED, m.PERM_SEED, m.REPRO_TOL) == (14, 5000, 29, 29, 1e-6)

    def test_registry_row(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 29')]
        assert len(r) == 1 and ",4," in r[0]


class TestGrid:
    @pytest.mark.parametrize("L", [3, 6, 12, 24])
    def test_windows(self, L):
        w = m.p2_windows(L)
        assert len(w) == 81
        j, ts, te, xe = w[0]
        assert te == pd.Timestamp("2020-01-01") and xe == pd.Timestamp("2020-02-01") and ts == te - pd.DateOffset(months=L)
        assert w[-1][3] == pd.Timestamp("2026-10-01")
        assert all(w[i][2] == w[i - 1][3] for i in range(1, len(w)))             # monthly retraining, contiguous test months

    def test_split_purges_and_never_looks_ahead(self):
        times = pd.date_range("2019-01-01", "2020-03-01", freq="h")
        ok = np.ones(len(times), bool)
        ts, te, xe = pd.Timestamp("2019-07-01"), pd.Timestamp("2020-01-01"), pd.Timestamp("2020-02-01")
        tr, test = m.p2_split(times, ok, ts, te, xe)
        assert times[tr].max() < te - pd.Timedelta(hours=m.PURGE_BARS - 1) and times[tr].min() >= ts
        assert times[test].min() >= te and times[test].max() < xe
        assert len(np.intersect1d(tr, test)) == 0
        ok[tr[:100]] = False
        tr2, _ = m.p2_split(times, ok, ts, te, xe)
        assert len(tr2) == len(tr) - 100                                          # samples with non-finite features are dropped


class TestPart1:
    def test_segments(self):
        te, xe = pd.Timestamp("2020-01-01"), pd.Timestamp("2020-04-01")
        times = pd.DatetimeIndex(["2019-12-31", "2020-01-01", "2020-01-14 23:00", "2020-01-15", "2020-03-17 23:00", "2020-03-18", "2020-03-31 23:00", "2020-04-01"])
        k, seg = m._window_cluster(times, [(0, te - pd.DateOffset(months=24), te, xe)])
        assert list(k) == [-1, 0, 0, 0, 0, 0, 0, -1]
        assert list(seg[1:7]) == [0, 0, 1, 1, 2, 2]

    def _rows(self, acc_f, acc_l, edge_f, edge_l, n_win=40, seed=0):
        rng = np.random.default_rng(seed)
        recs = []
        for k in range(n_win):
            for sg, a, e in ((0, acc_f, edge_f), (2, acc_l, edge_l)):
                n = 400
                trades = 150
                recs.append(("EURUSD", k, sg, n, float(rng.binomial(n, a)), float(trades), float(rng.normal(e, 1.0, trades).sum())))
        return pd.DataFrame(recs, columns=["ticker", "k", "seg", "n", "correct", "trades", "edge_sum"])

    def test_no_difference_has_ci_including_zero(self):
        st = m.part1_stats(self._rows(0.5, 0.5, 0.0, 0.0))
        p = st["pooled"]
        assert p["acc_ci"][0] < 0 < p["acc_ci"][1] and p["edge_ci"][0] < 0 < p["edge_ci"][1]
        assert m.part1_verdict(st).startswith("NO CLEAR")

    def test_clear_difference_is_detected(self):
        st = m.part1_stats(self._rows(0.56, 0.50, 0.5, 0.0))
        p = st["pooled"]
        assert p["acc_ci"][0] > 0 and p["edge_ci"][0] > 0 and abs(p["acc_diff_pp"] - 6.0) < 1.5
        assert "CLEARLY BETTER" in m.part1_verdict(st)

    def test_reversed_difference_reads_worse(self):
        assert "WORSE" in m.part1_verdict(m.part1_stats(self._rows(0.45, 0.52, -0.5, 0.0)))

    def test_bootstrap_is_reproducible(self):
        a = m.part1_stats(self._rows(0.52, 0.5, 0.1, 0.0))["pooled"]
        b = m.part1_stats(self._rows(0.52, 0.5, 0.1, 0.0))["pooled"]
        assert a["acc_ci"] == b["acc_ci"] and a["edge_ci"] == b["edge_ci"]

    def test_mixed_reading(self):
        assert m.part1_verdict({"pooled": {"acc_ci": [0.5, 3.0], "edge_ci": [-0.1, 0.4]}}).startswith("MIXED")


class TestCommittedResults:
    @pytest.fixture(scope="class")
    def res(self):
        p = os.path.join(REPO, m.OUT_DIR, "results.json")
        if not os.path.exists(p):
            pytest.skip("results not generated yet")
        return json.load(open(p, encoding="utf-8"))

    def test_gate_logic(self, res):
        for g in m.GATES:
            w = res["part2"]["windows"][g]
            assert w["pass"] == (w["R1"]["pass"] and w["R2"]["pass"])
            assert w["R1"]["pass"] == (w["R1"]["value"] >= m.GATE_R1_MIN_INSTRUMENTS)
            assert w["R2"]["pass"] == (w["R2"]["value"] > w["R2"]["null_p95"])
        assert res["part2"]["any_pass"] == any(res["part2"]["windows"][g]["pass"] for g in m.GATES)

    def test_every_window_covers_the_same_months(self, res):
        for g in m.GATES:
            w = res["part2"]["windows"][g]
            assert all(w["cells"][t] + w["skipped"][t] == 81 for t in m.INSTRUMENTS)

    def test_findings_regenerate_identically(self, res):
        txt = open(os.path.join(REPO, m.OUT_DIR, "FINDINGS.md"), encoding="utf-8").read()
        assert txt.replace("\r\n", "\n") == m.render(res["part1"], res["part2"]).replace("\r\n", "\n")

    def test_part1_reproduction_is_reported(self, res):
        assert set(res["part1"]["repro"]) == {"xgb", "cnn"} and all("reproduced" in v for v in res["part1"]["repro"].values())
