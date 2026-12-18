"""Freeze and sanity tests for Study 35 (constants and gates only at this stage).  No label and no price is read by any test."""
import csv
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study35_cb_llm as m  # noqa: E402

GATES_COMMIT = "e5b7ff8"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestFreeze:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study35_cb_llm.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study35_cb_llm.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_requested_values(self):
        assert (m.MIN_TRADES, m.ALPHA, m.BOOT_SEED, m.NULL_SHUFFLES, m.HORIZONS, m.TEMPERATURE, m.RUNS_PER_EVENT) == (60, 0.05, 35, 1000, (1, 5), 0.0, 1)
        assert m.SCORE_FROM == "2024-04-01" and m.LABELS_PRIMARY == ("hawkish", "dovish") and m.LABELS_REPORT == ("hawkish", "neutral", "dovish")
        assert m.MODEL_SHA256.startswith("6c1a2b41") and m.GATES == ("G1", "G2", "G3", "G4")

    def test_six_banks_all_meet_the_event_minimum(self):
        assert set(m.BANKS) == set(m.PAIR) == set(m.SIGN) == set(m.EXPECTED_SCORED_EVENTS) and "RBNZ" not in m.BANKS
        assert all(v >= m.MIN_BANK_EVENTS for v in m.EXPECTED_SCORED_EVENTS.values()) and sum(m.EXPECTED_SCORED_EVENTS.values()) == 126

    def test_event_counts_match_the_indices(self):
        ev = list(csv.DictReader(open(os.path.join(REPO, "results", "study35", "events_index.csv"), encoding="utf-8")))
        man = [r for r in csv.DictReader(open(os.path.join(REPO, "results", "study35", "manual_index.csv"), encoding="utf-8")) if r["status"] == "ok"]
        for b, n in m.EXPECTED_SCORED_EVENTS.items():
            rows = [r for r in ev + man if r["bank"] == b and m.SCORE_FROM <= r["date"] <= m.SCORE_TO]
            assert len(rows) == n, b

    def test_leak_buffer_after_cutoff(self):
        assert m.SCORE_FROM > m.MODEL_CUTOFF and m.SCORE_FROM == "2024-04-01"

    def test_eight_registry_rows_and_tally(self):
        raw = open(os.path.join(REPO, "results", "gate_registry.csv"), "rb").read().decode("utf-8")
        rows = [ln for ln in raw.split("\r\n") if ln.startswith('"Study 35')]
        assert len(rows) == 8 == m.GATES_COUNTED_IN_TALLY and len(m.GATES) * len(m.HORIZONS) == 8
        for h in m.HORIZONS:
            for g in m.GATES:
                assert sum(1 for r in rows if f" {g} at {h}-day hold" in r) == 1

    def test_signs_follow_the_pair_convention(self):
        assert m.SIGN["Fed"] == -1 and m.SIGN["BoJ"] == -1 and m.SIGN["BoC"] == -1 and m.SIGN["ECB"] == m.SIGN["BoE"] == m.SIGN["RBA"] == 1
