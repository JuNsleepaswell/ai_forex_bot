"""Study 26 (top-of-book imbalance on CME 6E / M6E): freeze test, constants, spending guard, the estimate stage with a fake Databento client (no network, no key)."""
import os
import subprocess
import sys
from types import SimpleNamespace as NS

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study26_futures_imbalance as s26  # noqa: E402

GATES_COMMIT = "8942069"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study26_futures_imbalance.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study26_futures_imbalance.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        block = new[new.index(KEY):new.index(IMPL_MARK)]
        assert n(old[old.index(KEY):]) == n(block)

    def test_rule_constants(self):
        assert (s26.DATASET, s26.SCHEMA, s26.STYPE_IN) == ("GLBX.MDP3", "mbp-1", "continuous")
        assert [(a, b) for a, b, *_ in s26.SYMBOLS] == [("6E", "6E.v.0"), ("M6E", "M6E.v.0")]
        assert dict((a, d) for a, _, c, d in s26.SYMBOLS) == {"6E": 2.50, "M6E": 1.50}
        assert (s26.DELAY_MS, s26.HORIZONS_S, s26.IMB_WINDOW_S, s26.IMB_THRESHOLD) == (500, (10, 60, 300), 10.0, 0.3)
        assert s26.GATES == ("O1", "O2", "O3", "O4") and s26.GATES_THAT_KILL == ("O1", "O3") and s26.GATES_COUNTED_IN_TALLY == 24
        assert s26.MAX_SPEND_USD == 25.0 and s26.GATE_O2_NET_SHARPE == 0.5 and s26.GATE_O3_PERCENTILE == 95 and s26.NULL_DRAWS == 1000

    def test_registry_row_and_gitignore(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 26')]
        assert len(r) == 1 and ",N/A," in r[0] and "NOT RUN" in r[0]      # closed 2026-12-17: the 24 gates are N/A, not counted
        ig = open(os.path.join(REPO, ".gitignore"), encoding="utf-8").read()
        assert "results/study26/cache/" in ig


class FakeClient:
    def __init__(self, costs):
        self.costs, self.calls, self.downloaded = costs, [], []
        self.metadata = NS(get_cost=self._cost, get_record_count=lambda **k: 1000, get_billable_size=lambda **k: 5000)
        self.timeseries = NS(get_range=lambda path=None, **k: self.downloaded.append(path))

    def _cost(self, **k):
        self.calls.append(k)
        return self.costs[k["symbols"][0]]


class TestSpendingGuard:
    def test_cap_is_the_lower_of_25_and_free_credits(self):
        assert s26.budget_cap(100.0) == 25.0 and s26.budget_cap(7.5) == 7.5 and s26.budget_cap(0.0) == 0.0

    def test_missing_credits_variable_refuses(self, monkeypatch):
        monkeypatch.delenv(s26.FREE_CREDITS_ENV, raising=False)
        with pytest.raises(s26.SpendRefused):
            s26.budget_cap()

    def test_total_over_cap_is_refused(self):
        with pytest.raises(s26.SpendRefused):
            s26.check_budget(25.01, 100.0)
        with pytest.raises(s26.SpendRefused):
            s26.check_budget(8.0, 7.5)
        assert s26.check_budget(25.0, 100.0) == 25.0 and s26.check_budget(7.5, 7.5) == 7.5

    def test_estimate_asks_for_exactly_the_download_requests_and_downloads_nothing(self):
        c = FakeClient({"6E.v.0": 3.0, "M6E.v.0": 1.5})
        est = s26.estimate(c)
        assert est["total_usd"] == 4.5 and {k["symbols"][0] for k in c.calls} == {"6E.v.0", "M6E.v.0"}
        assert all(k["schema"] == "mbp-1" and k["dataset"] == "GLBX.MDP3" and k["stype_in"] == "continuous"
                   and k["start"] == "2026-09-17" and k["end"] == "2026-12-17" for k in c.calls)
        assert c.downloaded == []

    def test_download_needs_approval_and_a_passing_estimate(self):
        c = FakeClient({"6E.v.0": 3.0, "M6E.v.0": 1.5})
        with pytest.raises(s26.SpendRefused, match="reported to the owner"):
            s26.download(c, free_credits=100.0, approved=False)
        assert c.downloaded == []
        big = FakeClient({"6E.v.0": 30.0, "M6E.v.0": 1.5})
        with pytest.raises(s26.SpendRefused, match="exceeds the cap"):
            s26.download(big, free_credits=100.0, approved=True)
        assert big.downloaded == []                                              # estimate over the cap: nothing downloaded even with approval

    def test_approved_download_within_cap_fetches_both_files(self, tmp_path, monkeypatch):
        monkeypatch.setattr(s26, "REPO", str(tmp_path))
        c = FakeClient({"6E.v.0": 3.0, "M6E.v.0": 1.5})
        paths = s26.download(c, free_credits=100.0, approved=True)
        assert len(paths) == 2 and len(c.downloaded) == 2 and all(p.endswith(".dbn.zst") and "cache" in p for p in paths)


class TestKeyIsNeverExposed:
    def test_scrub_removes_the_key(self, monkeypatch):
        monkeypatch.setenv(s26.API_KEY_ENV, "db-SECRETKEY123")
        assert "SECRETKEY123" not in s26.scrub("auth failed for key db-SECRETKEY123 at host")

    def test_missing_key_refuses_without_printing_anything_sensitive(self, monkeypatch):
        monkeypatch.delenv(s26.API_KEY_ENV, raising=False)
        with pytest.raises(s26.SpendRefused):
            s26._client()

    def test_source_never_prints_or_writes_the_key(self):
        src = open(os.path.join(REPO, "src", "study26_futures_imbalance.py"), encoding="utf-8").read()
        assert src.count("os.environ.get(API_KEY_ENV") == 2                       # the client and scrub(); no other read of the key
        assert "print(key" not in src and "f\"{key" not in src

    def test_main_refuses_cleanly_without_a_key(self):
        env = {k: v for k, v in os.environ.items() if k not in (s26.API_KEY_ENV, s26.FREE_CREDITS_ENV)}
        r = subprocess.run([sys.executable, os.path.join(REPO, "src", "study26_futures_imbalance.py"), "estimate"], capture_output=True, text=True, env=env, cwd=REPO, timeout=120)
        assert r.returncode == 2 and "REFUSED" in r.stdout
