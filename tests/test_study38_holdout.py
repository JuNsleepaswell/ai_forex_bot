"""Freeze and sanity tests for the Study 38 holdout.  No holdout-window bar is read by the tests except through the pinned line hash."""
import hashlib
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study38_flow as F  # noqa: E402
import study38_holdout as H  # noqa: E402

GATES_COMMIT = "7719c1a"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestFreeze:
    def test_constants_block_unchanged_since_gate_commit(self):
        if GATES_COMMIT == "PENDING":
            pytest.skip("gates commit not yet pinned")
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study38_holdout.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study38_holdout.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_rules_equal_study38_rules(self):
        assert H.SPREAD_POINTS_EURUSD == F.SPREAD_POINTS["EURUSD"] and H.STOP_PIPS * F.PIP_SIZE["EURUSD"] == pytest.approx(F.STOP["B_short"]) == pytest.approx(F.STOP["B_long"])
        assert (H.ALPHA, H.BOOT_DRAWS, H.BOOT_SEED, H.MIN_TRADES, H.STRESS_MULT) == (F.ALPHA, F.BOOT_DRAWS, F.BOOT_SEED, F.MIN_TRADES, F.STRESS_MULT)
        assert H.HYPOTHESES == ("B_short", "B_long") and H.GATES == ("G1", "G4") and H.GATES_COUNTED_IN_TALLY == 4
        assert (H.HOLDOUT_FIRST, H.HOLDOUT_LAST) == ("2026-01-23", "2026-09-23") and H.HOLDOUT_FIRST > "2026-01-22"

    def test_four_registry_rows(self):
        raw = open(os.path.join(REPO, "results", "gate_registry.csv"), "rb").read().decode("utf-8")
        rows = [ln for ln in raw.split("\r\n") if ln.startswith('"Study 38 holdout')]
        assert len(rows) == 4 == H.GATES_COUNTED_IN_TALLY
        for h in H.HYPOTHESES:
            for g in H.GATES:
                assert sum(1 for r in rows if f" {h} {g} (" in r) == 1, (h, g)

    def test_window_pin_if_present(self):
        p = os.path.join(REPO, H.SOURCE_REL)
        if not os.path.exists(p):
            pytest.skip("demo file not present")
        lines = [ln.rstrip("\r\n") for ln in open(p, encoding="utf-8")][1:]
        w = [ln for ln in lines if "2026-01-23 00:00:00" <= ln[:19] <= "2026-09-23 23:00:00"]
        assert len(w) == H.WINDOW_ROWS and hashlib.sha256("\n".join(w).encode()).hexdigest() == H.WINDOW_SHA256
