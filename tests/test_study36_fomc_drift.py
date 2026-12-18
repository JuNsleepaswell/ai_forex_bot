"""Freeze and sanity tests for Study 36.  No price is read by any test here."""
import csv
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study36_fomc_drift as m  # noqa: E402

GATES_COMMIT = "9dd5d4f"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


def events():
    return [r for r in csv.DictReader(open(os.path.join(REPO, "results", "study36", "events.csv"), encoding="utf-8")) if m.SCORE_FROM <= r["date"] <= m.SCORE_TO]


class TestFreeze:
    def test_constants_block_unchanged_since_gate_commit(self):
        if GATES_COMMIT == "PENDING":
            pytest.skip("gates commit not yet pinned")
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study36_fomc_drift.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study36_fomc_drift.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_requested_values(self):
        assert (m.MIN_TRADES, m.MIN_HALF_TRADES, m.ALPHA, m.BOOT_SEED, m.NULL_SEED, m.NULL_SHUFFLES, m.BOOT_DRAWS, m.HORIZONS) == (100, 40, 0.05, 36, 36, 1000, 10_000, (1, 5))
        assert m.GATES == ("G1", "G2", "G3", "G4", "G5") and m.SURPRISE_COL == "ME" and (m.SCORE_FROM, m.SCORE_TO) == ("2010-01-01", "2026-11-30")
        assert m.PAIR_SIGN == {"EURUSD": -1, "USDJPY": +1}                    # hawkish: short EURUSD, long USDJPY

    def test_event_counts_match_the_event_file(self):
        ev = events()
        assert len(ev) == m.EXPECTED_EVENTS == 142
        halves = [sum(1 for r in ev if lo <= r["date"] <= hi) for lo, hi in m.HALVES]
        assert tuple(halves) == m.EXPECTED_HALF_EVENTS == (82, 60)
        assert sum(1 for r in ev if r["unscheduled"] == "1") == 8
        assert all(float(r["ME"]) != 0 for r in ev)                            # a zero surprise would be 'no trade'; none occurs

    def test_ten_registry_rows_and_tally(self):
        raw = open(os.path.join(REPO, "results", "gate_registry.csv"), "rb").read().decode("utf-8")
        rows = [ln for ln in raw.split("\r\n") if ln.startswith('"Study 36')]
        assert len(rows) == 10 == m.GATES_COUNTED_IN_TALLY and len(m.GATES) * len(m.HORIZONS) == 10
        for h in m.HORIZONS:
            for g in m.GATES:
                assert sum(1 for r in rows if f" {g} at {h}-day hold" in r) == 1

    def test_source_files_recorded(self):
        idx = list(csv.DictReader(open(os.path.join(REPO, "results", "study36", "source_index.csv"), encoding="utf-8")))
        assert {r["file"] for r in idx} == {"USMPD.xlsx", "monetary-policy-surprises.zip"} and all(len(r["sha256"]) == 64 for r in idx)
