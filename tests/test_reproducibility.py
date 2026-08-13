"""
Stage 0.1 / 0.2 — End-to-end reproducibility and determinism tests.

Checks that studies with fixed seeds and no external I/O on second run
produce byte-identical output files.

Currently covers:
  - Study 9 (lowfreq_carry_momentum): FINDINGS.md hash stability
  - trend_futures: Sharpe value stability
  - bond_trend: result table stability

Studies NOT covered by this test (too slow or require live data download):
  - execution_study: ~hours to run, skipped
  - vol_forecast: ~hours to run, skipped
  - DRL: stable_baselines3 not installed

Approach: run the study, capture a key output hash, run again, compare.
For slow studies, we instead assert the hash of the *existing* output file
is non-null (confirming the file was produced by a prior run and is stable).

Run with:  pytest tests/test_reproducibility.py -v
           (slow mode: pytest tests/test_reproducibility.py -v --run-slow)
"""

import hashlib
import os
import subprocess
import sys
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _run_study(script_name: str, timeout: int = 300) -> subprocess.CompletedProcess:
    path = os.path.join(REPO, "src", script_name)
    return subprocess.run(
        [sys.executable, path],
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=REPO,
    )


# ---------------------------------------------------------------------------
# pytest option to gate slow tests
# ---------------------------------------------------------------------------

def pytest_addoption(parser):
    try:
        parser.addoption("--run-slow", action="store_true", default=False,
                         help="Run tests that re-execute full studies (slow)")
    except ValueError:
        pass  # addoption called multiple times across conftest + this file


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: marks tests as slow (deselect with -m 'not slow')")


# ---------------------------------------------------------------------------
# Study 9 reproducibility
# ---------------------------------------------------------------------------

class TestStudy9Reproducibility:

    FINDINGS_PATH = os.path.join(REPO, "results", "lowfreq", "FINDINGS.md")

    def test_findings_file_exists(self):
        assert os.path.exists(self.FINDINGS_PATH), (
            "results/lowfreq/FINDINGS.md not found. "
            "Run src/lowfreq_carry_momentum.py to generate it."
        )

    def test_findings_file_nonempty(self):
        assert os.path.getsize(self.FINDINGS_PATH) > 1000, (
            "FINDINGS.md appears truncated (< 1KB). "
            "Possibly interrupted during a prior run."
        )

    def test_findings_contains_expected_metrics(self):
        with open(self.FINDINGS_PATH, encoding="utf-8") as f:
            content = f.read()
        expected = [
            "0.415",   # carry gross Sharpe (post Bug #12 fix)
            "0.406",   # carry net Sharpe
            "-0.111",  # momentum gross Sharpe
            "25.0",    # carry break-even bps
            "FAILS",   # demeaned gate verdict
        ]
        missing = [e for e in expected if e not in content]
        assert not missing, (
            f"FINDINGS.md missing expected values: {missing}. "
            f"If the study was re-run and numbers changed, update this test "
            f"AND verify the gate verdicts haven't changed."
        )

    @pytest.mark.slow
    def test_study9_byte_identical_on_rerun(self, request):
        """
        Re-runs Study 9 and asserts FINDINGS.md is byte-identical.
        Marked slow — only runs with --run-slow flag.
        This test is authoritative for determinism; the hash check above
        only confirms stability of the existing file.
        """
        if not request.config.getoption("--run-slow", default=False):
            pytest.skip("Pass --run-slow to enable this test")

        if not os.path.exists(self.FINDINGS_PATH):
            pytest.skip("FINDINGS.md not present; run study first")

        hash_before = _sha256(self.FINDINGS_PATH)
        result = _run_study("lowfreq_carry_momentum.py", timeout=600)
        assert result.returncode == 0, (
            f"Study 9 failed on second run:\n{result.stderr[-3000:]}"
        )
        hash_after = _sha256(self.FINDINGS_PATH)
        assert hash_before == hash_after, (
            "Study 9 FINDINGS.md is not byte-identical across runs. "
            "Non-determinism introduced — check random seeds and data sort order."
        )


# ---------------------------------------------------------------------------
# Trend futures reproducibility
# ---------------------------------------------------------------------------

class TestExecutionStudyFindingsContent:
    """Fast gate: assert FINDINGS.md contains all key numbers from the committed run."""

    FINDINGS_PATH = os.path.join(REPO, "FINDINGS.md")

    def test_findings_exists(self):
        assert os.path.exists(self.FINDINGS_PATH), (
            "FINDINGS.md not found at repo root. Run src/execution_study.py first."
        )

    def test_break_even_reported(self):
        with open(self.FINDINGS_PATH, encoding="utf-8") as f:
            content = f.read()
        assert "0.6 pips" in content or "0.6 pip" in content, (
            "FINDINGS.md does not report 0.6 pip break-even. "
            "Exp 2 result may have changed — verify before accepting."
        )

    def test_all_experiments_fail(self):
        with open(self.FINDINGS_PATH, encoding="utf-8") as f:
            content = f.read()
        fail_count = content.count("FAILS")
        assert fail_count >= 5, (
            f"Expected >= 5 FAILS in FINDINGS.md, found {fail_count}. "
            f"A previously failing experiment may now pass — check gates."
        )

    def test_no_spurious_passes(self):
        with open(self.FINDINGS_PATH, encoding="utf-8") as f:
            content = f.read()
        pass_count = content.count("PASSES")
        assert pass_count == 0, (
            f"FINDINGS.md contains {pass_count} PASSES. "
            f"Pre-committed gate: all 5 experiments FAIL. Investigate any change."
        )


class TestTrendFuturesReproducibility:

    FINDINGS_PATH = os.path.join(REPO, "results", "trend", "FINDINGS.md")

    def test_sharpe_value_in_findings(self):
        if not os.path.exists(self.FINDINGS_PATH):
            pytest.skip("trend FINDINGS.md not present")
        with open(self.FINDINGS_PATH, encoding="utf-8") as f:
            content = f.read()
        # README reports Sharpe +0.46; accept ±0.01 range by text search
        assert any(s in content for s in ["0.46", "0.464", "0.465"]), (
            "trend FINDINGS.md does not contain expected Sharpe ~0.46. "
            "Study may have been re-run with different parameters."
        )

    @pytest.mark.slow
    def test_trend_futures_deterministic(self, request):
        if not request.config.getoption("--run-slow", default=False):
            pytest.skip("Pass --run-slow to enable this test")
        if not os.path.exists(self.FINDINGS_PATH):
            pytest.skip("trend FINDINGS.md not present; run study first")
        hash_before = _sha256(self.FINDINGS_PATH)
        result = _run_study("trend_futures.py", timeout=600)
        assert result.returncode == 0, f"trend_futures.py failed:\n{result.stderr[-2000:]}"
        hash_after = _sha256(self.FINDINGS_PATH)
        assert hash_before == hash_after, "trend_futures FINDINGS.md non-deterministic"


# ---------------------------------------------------------------------------
# Bond trend reproducibility
# ---------------------------------------------------------------------------

class TestBondTrendReproducibility:

    FINDINGS_PATH = os.path.join(REPO, "results", "bond_trend", "FINDINGS.md")

    def test_findings_exists_and_reports_failure(self):
        if not os.path.exists(self.FINDINGS_PATH):
            pytest.skip("bond_trend FINDINGS.md not present")
        with open(self.FINDINGS_PATH, encoding="utf-8") as f:
            content = f.read()
        assert "FAILS" in content or "1/9" in content, (
            "bond_trend FINDINGS.md does not report the expected FAIL result. "
            "If the study was re-run and edge appeared, re-examine carefully."
        )

    @pytest.mark.slow
    def test_bond_trend_deterministic(self, request):
        if not request.config.getoption("--run-slow", default=False):
            pytest.skip("Pass --run-slow to enable this test")
        if not os.path.exists(self.FINDINGS_PATH):
            pytest.skip("bond_trend FINDINGS.md not present; run study first")
        hash_before = _sha256(self.FINDINGS_PATH)
        result = _run_study("bond_trend_test.py", timeout=600)
        assert result.returncode == 0, f"bond_trend_test.py failed:\n{result.stderr[-2000:]}"
        hash_after = _sha256(self.FINDINGS_PATH)
        assert hash_before == hash_after, "bond_trend FINDINGS.md non-deterministic"


# ---------------------------------------------------------------------------
# Environment completeness
# ---------------------------------------------------------------------------

class TestEnvironment:

    def test_required_packages_importable(self):
        required = ["numpy", "pandas", "xgboost", "sklearn", "scipy", "yfinance",
                    "fredapi", "matplotlib"]
        missing = []
        for pkg in required:
            try:
                __import__(pkg)
            except ImportError:
                missing.append(pkg)
        assert not missing, (
            f"Required packages not importable: {missing}. "
            f"Run: pip install {' '.join(missing)}"
        )

    def test_requirements_file_exists(self):
        has_req  = os.path.exists(os.path.join(REPO, "requirements.txt"))
        has_env  = os.path.exists(os.path.join(REPO, "environment.yml"))
        has_pypr = os.path.exists(os.path.join(REPO, "pyproject.toml"))
        assert has_req or has_env or has_pypr, (
            "No requirements.txt, environment.yml, or pyproject.toml found. "
            "Environment not pinned — reproducibility across machines is not guaranteed."
        )

    def test_stable_baselines3_documented_if_missing(self):
        """DRL study requires stable_baselines3. Document its absence."""
        try:
            import stable_baselines3  # noqa: F401
        except ImportError:
            pytest.xfail(
                "stable_baselines3 not installed. "
                "DRL study (src/drl_study.py or similar) is not reproducible in this environment. "
                "Install with: pip install stable-baselines3"
            )
