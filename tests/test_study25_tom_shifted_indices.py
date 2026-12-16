"""Study 25 (shifted ToM window on DAX / FTSE 100 / Nikkei 225): freeze test, constants, pass rule, planted-effect and no-effect worlds, correlations, report on committed data."""
import json
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study24_turn_of_month as s24  # noqa: E402
import study25_tom_shifted_indices as s25  # noqa: E402

GATES_COMMIT = "b36251e"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


def synth(seed, n=5200, start="2010-01-01", plant=0.0):
    d = pd.bdate_range(start, periods=n)
    ret = np.random.default_rng(seed).normal(0.0002, 0.008, n)
    if plant:
        for e, x, _ in s24.tom_windows(d, s25.WINDOW_ENTRY_DAY, s25.WINDOW_EXIT_DAY):
            ret[e + 1:x + 1] += plant
    return pd.Series(100 * np.exp(np.cumsum(ret)), index=d)


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study25_tom_shifted_indices.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study25_tom_shifted_indices.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        block = new[new.index(KEY):new.index(IMPL_MARK)]
        assert n(old[old.index(KEY):]) == n(block)

    def test_rule_constants(self):
        assert (s25.WINDOW_ENTRY_DAY, s25.WINDOW_EXIT_DAY, s25.WINDOW_RETURNS) == (-5, 1, 5)
        assert s25.PASS_RULE_GATES == ("T1", "T4", "T5") and s25.MIN_INDICES_PASS == 2 and s25.GATES_COUNTED_IN_TALLY == 15
        assert [i[0] for i in s25.INDICES] == ["DAX", "FTSE100", "NIKKEI225"] and s25.NULL_DRAWS == 1000 and s25.NULL_SEED == 25
        assert s25.SUBPERIODS == s24.SUBPERIODS and s25.GATE_T1_MIN_T == s24.GATE_T1_MIN_T and s25.GATE_T2_NET_SHARPE == s24.GATE_T2_NET_SHARPE

    def test_registry_row(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 25')]
        assert len(r) == 1 and ",15," in r[0]


class TestMechanics:
    def test_window_is_five_returns_ending_one_day_after_the_turn(self):
        d = pd.bdate_range("2020-01-01", periods=120)
        e, x, _ = s24.tom_windows(d, s25.WINDOW_ENTRY_DAY, s25.WINDOW_EXIT_DAY)[0]
        L = s24.month_last_idx(d)[0]
        assert e == L - 4 and x == L + 1 and x - e == 5

    def test_planted_effect_in_all_indices_confirms(self):
        idx = {lab: synth(i, plant=0.006) for i, (lab, *_) in enumerate(s25.INDICES)}
        res = s25.run_all(idx, synth(9, plant=0.006))
        assert res["confirmed"] and len(res["passed"]) == 3
        assert all(v["corr"] is not None for v in res["correlations"].values())

    def test_effect_in_only_one_index_does_not_confirm(self):
        idx = {"DAX": synth(1, plant=0.006), "FTSE100": synth(2), "NIKKEI225": synth(3)}
        res = s25.run_all(idx)
        assert res["indices"]["DAX"]["passes_rule"] and not res["confirmed"]

    def test_effect_in_two_indices_confirms(self):
        idx = {"DAX": synth(1, plant=0.006), "FTSE100": synth(2, plant=0.006), "NIKKEI225": synth(3)}
        assert s25.run_all(idx)["confirmed"]

    def test_short_index_is_not_evaluable_and_never_passes(self):
        idx = {"DAX": synth(1, n=1000, plant=0.01), "FTSE100": synth(2, plant=0.006), "NIKKEI225": synth(3, plant=0.006)}
        res = s25.run_all(idx)
        assert res["indices"]["DAX"]["evaluable"] is False and res["n_evaluable"] == 2 and "DAX" not in res["passed"]

    def test_correlation_detects_shared_returns(self):
        a = synth(4, plant=0.006)
        res = s25.run_all({"DAX": a, "FTSE100": a.copy(), "NIKKEI225": synth(5)}, a.copy())
        assert res["correlations"]["DAX vs FTSE100"]["corr"] == pytest.approx(1.0, abs=1e-9)
        assert res["correlations"]["DAX vs US500"]["corr"] == pytest.approx(1.0, abs=1e-9)


class TestReport:
    def test_results_match_a_rerun_and_findings_match_render(self):
        p = os.path.join(REPO, "results", "study25", "results.json")
        if not os.path.exists(p):
            pytest.skip("not run yet")
        saved = json.load(open(p, encoding="utf-8"))
        res = s25.run_all({lab: s25.load_index(lab) for lab, *_ in s25.INDICES}, s24.load_prices())
        assert res["passed"] == saved["passed"] and res["confirmed"] == saved["confirmed"]
        text = open(os.path.join(REPO, "results", "study25", "FINDINGS.md"), encoding="utf-8").read()
        assert text == s25.render(res).replace("\r\n", "\n")

    def test_data_files_are_clean(self):
        for lab, *_ in s25.INDICES:
            p = s25.load_index(lab)
            assert p.index.is_monotonic_increasing and not p.index.duplicated().any() and (p > 0).all() and len(p) > 8000
