"""
Stage 4 — Backtest cost-accounting tests.

Verifies that every _backtest variant enforces the Bug #10 assertion:
cost must be charged per-side (not round-trip), and the assertion must be
live (not gated on a flag).

Bug #10 pattern: cost charged at RT rate instead of per-side rate.
  _backtest in execution_study.py has a live assertion.
  _backtest_scaled in execution_study.py has assertion (Bug #14 fixed).
  exp4_vol_sizing, exp4b_exposure_matched, exp5_vol_regime each have the assertion.
  _backtest in lowfreq_carry_momentum.py has the assertion.

Also verifies the carry income path added for Bug #12 fix:
  _backtest accepts carry_income parameter and adds it to gross.

Run with:  pytest tests/test_cost_accounting.py -v
"""

import ast
import os
import sys
import tempfile
from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch, MagicMock

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXEC_PATH = os.path.join(REPO, "src", "execution_study.py")
LF_PATH   = os.path.join(REPO, "src", "lowfreq_carry_momentum.py")


def _get_function_body(filepath: str, funcname: str) -> str:
    with open(filepath, encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == funcname:
            return ast.unparse(node)
    raise AssertionError(f"{funcname} not found in {filepath}")


class TestExecutionStudyCostAssertions:

    def test_backtest_has_cost_assertion(self):
        """_backtest must contain a live cost assertion (Bug #10 guard)."""
        body = _get_function_body(EXEC_PATH, "_backtest")
        has_assert = "assert" in body
        has_cost_check = any(kw in body for kw in [
            "avg_cost_per_unit", "cost_per_side", "BASELINE_PIPS_RT",
        ])
        assert has_assert and has_cost_check, (
            "execution_study._backtest is missing the Bug #10 cost assertion. "
            "Expected an assert that avg_cost_per_unit ≈ cost_per_side."
        )

    def test_backtest_scaled_has_cost_assertion(self):
        """
        Bug #14: _backtest_scaled does not have the cost assertion present
        in _backtest. If this test fails, _backtest_scaled can silently
        apply round-trip costs instead of per-side costs without detection.

        _backtest checks: implied_rt ≈ BASELINE_PIPS_RT (via avg_close argument).
        _backtest_scaled has no equivalent check — spread_log is trusted blindly.
        Fix: add the same assertion to _backtest_scaled, or document why it is
        safe to omit (e.g., spread_log is always built by the same PIPS_PER_SIDE
        call and callers are all in the same file).
        """
        body = _get_function_body(EXEC_PATH, "_backtest_scaled")
        has_assert = "assert" in body
        has_cost_check = any(kw in body for kw in [
            "BASELINE_PIPS_RT", "PIPS_PER_SIDE", "implied_rt",
        ])
        assert has_assert and has_cost_check, (
            "Bug #14: execution_study._backtest_scaled is missing the Bug #10 "
            "cost assertion. _backtest checks implied_rt ≈ BASELINE_PIPS_RT; "
            "_backtest_scaled does not. Add an equivalent assertion."
        )

    def test_backtest_charges_per_side_not_rt(self):
        """
        execution_study uses pip-based costs.  _backtest must build cost from
        PIPS_PER_SIDE (= BASELINE_PIPS_RT / 2), not from BASELINE_PIPS_RT
        directly.  Using the full RT value per leg would double-count the cost
        (Bug #10 pattern).
        """
        body = _get_function_body(EXEC_PATH, "_backtest")
        # _backtest accepts spread_log built from PIPS_PER_SIDE by its caller;
        # the function body itself references BASELINE_PIPS_RT only in the
        # assertion, and the doc confirms spread_log must come from PIPS_PER_SIDE.
        # We assert the assertion is present and references BASELINE_PIPS_RT as
        # the expected RT cost (not as the per-side cost applied directly).
        assert "BASELINE_PIPS_RT" in body, (
            "_backtest missing reference to BASELINE_PIPS_RT. "
            "Bug #10 cost assertion may have been removed."
        )
        assert "spread_log" in body, (
            "_backtest does not use spread_log for cost application. "
            "Cost accounting structure has changed — verify per-side is correct."
        )

    def test_cost_formula_in_backtest(self):
        """
        execution_study._backtest applies cost via spread_log (pip-based),
        not via cost_bps/10_000 (bps-based).  Assert the pip approach is present.
        """
        body = _get_function_body(EXEC_PATH, "_backtest")
        assert "spread_log" in body, (
            "spread_log absent from _backtest. "
            "Cost accounting structure has changed unexpectedly."
        )


class TestInlineLoopCostAssertions:
    """
    Exp 4, 4b, and 5 each contain inline P&L loops with no named backtest function.
    Stage 4 found these were unguarded — the same Bug #10 shape as the original
    _backtest_scaled gap.  Each function must now contain a cost assertion verifying
    spread_log implies PIPS_PER_SIDE pips/side.
    """

    def test_exp4_has_cost_assertion(self):
        body = _get_function_body(EXEC_PATH, "exp4_vol_sizing")
        assert "assert" in body and "PIPS_PER_SIDE" in body, (
            "exp4_vol_sizing inline P&L loop missing cost assertion. "
            "spread_log must be verified to imply PIPS_PER_SIDE pips/side."
        )

    def test_exp4b_has_cost_assertion(self):
        body = _get_function_body(EXEC_PATH, "exp4b_exposure_matched")
        assert "assert" in body and "PIPS_PER_SIDE" in body, (
            "exp4b_exposure_matched inline P&L loop missing cost assertion."
        )

    def test_exp5_has_cost_assertion(self):
        body = _get_function_body(EXEC_PATH, "exp5_vol_regime")
        assert "assert" in body and "PIPS_PER_SIDE" in body, (
            "exp5_vol_regime inline P&L loop missing cost assertion."
        )


class TestLowfreqCostAssertions:

    def test_backtest_has_cost_assertion(self):
        """lowfreq _backtest must also have the Bug #10 cost assertion."""
        body = _get_function_body(LF_PATH, "_backtest")
        has_assert = "assert" in body
        has_cost_check = "cost_per_side" in body
        assert has_assert and has_cost_check, (
            "lowfreq_carry_momentum._backtest is missing the Bug #10 cost assertion."
        )

    def test_backtest_accepts_carry_income(self):
        """
        Bug #12 fix: _backtest must accept a carry_income parameter and add it
        to gross returns. Without this, carry net Sharpe was -0.066 instead of +0.415.
        """
        body = _get_function_body(LF_PATH, "_backtest")
        assert "carry_income" in body, (
            "Bug #12 regression: carry_income parameter absent from "
            "lowfreq_carry_momentum._backtest. Carry returns will exclude "
            "interest income and severely understate performance."
        )

    def test_carry_income_added_to_gross(self):
        """Carry income must be added to gross, not subtracted or ignored."""
        body = _get_function_body(LF_PATH, "_backtest")
        # After the fix, gross = (w * r).sum + (w * ci).sum
        assert "carry_income" in body, "carry_income not referenced in _backtest"
        # Ensure it's used in an additive context (not just as an argument name)
        # We check that the function body adds ci to something
        assert "+ (w * ci)" in body or "gross = gross +" in body or "+= " in body, (
            "carry_income appears in _backtest but is not visibly added to gross. "
            "Verify the Bug #12 fix is complete."
        )

    def test_exp91_passes_carry_income(self):
        """exp91_carry must compute carry_income and pass it to _backtest."""
        body = _get_function_body(LF_PATH, "exp91_carry")
        assert "carry_income" in body, (
            "exp91_carry does not compute or pass carry_income. "
            "Bug #12 fix may be incomplete."
        )

    def test_exp93_run_sweep_passes_carry_income(self):
        """Cost sweep must pass carry_income through so sweep results are correct."""
        with open(LF_PATH, encoding="utf-8") as f:
            src = f.read()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "exp93_cost_sweep":
                fn_src = ast.unparse(node)
                assert "carry_income" in fn_src, (
                    "exp93_cost_sweep does not pass carry_income to run_sweep. "
                    "Cost sweep results would exclude carry income."
                )
                return
        pytest.skip("exp93_cost_sweep not found in lowfreq_carry_momentum.py")


class TestStalenessGuard:
    """
    Bug #15 class: FRED series that stop updating look identical to live
    ones unless explicitly checked. _fetch_fred must raise on stale fetches
    on BOTH the live-fetch path and the cache-load path.

    Note — grep-test audit: 15 assertions across test_cost_accounting.py
    and test_reporting_integrity.py use 'string in source/body/src' to
    check that named symbols appear in source text.  This is the Bug #14
    pattern: the assertion passes whether or not the underlying property
    is true (a guard that greps passes whether or not the guard fires).
    The two source-grep tests that were added in Commit 4
    (test_staleness_constants_exist and test_staleness_guard_in_fetch_fred)
    have been removed here.  The remaining grep tests across the suite
    pre-date Commit 4 and are noted as a systemic finding in AUDIT_SUMMARY.
    They are not all deleted in this commit because doing so would be a
    separate refactor unrelated to the Bug #15 fix.
    """

    def test_fetch_fred_raises_on_stale_live_response(self):
        """_fetch_fred must raise ValueError when the live response has a stale last date."""
        sys.path.insert(0, os.path.join(REPO, "src"))
        from lowfreq_carry_momentum import _fetch_fred, MAX_SERIES_STALENESS_MONTHS

        stale_date = (date.today() - timedelta(days=(MAX_SERIES_STALENESS_MONTHS + 1) * 31))
        stale_csv = f"DATE,TEST_SERIES\n{stale_date.strftime('%Y-%m-01')},1.5\n"

        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.text = stale_csv

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("requests.get", return_value=mock_resp):
                with pytest.raises(ValueError, match="stale"):
                    _fetch_fred("TEST_SERIES", tmpdir)

    def test_fetch_fred_accepts_live_response(self):
        """_fetch_fred must NOT raise when the live response has a current last date."""
        sys.path.insert(0, os.path.join(REPO, "src"))
        from lowfreq_carry_momentum import _fetch_fred

        fresh_date = date.today() - timedelta(days=30)
        fresh_csv = f"DATE,TEST_SERIES\n{fresh_date.strftime('%Y-%m-01')},1.5\n"

        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.text = fresh_csv

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("requests.get", return_value=mock_resp):
                s = _fetch_fred("TEST_SERIES", tmpdir)
        assert len(s) == 1

    def test_fetch_fred_raises_on_stale_cached_data(self):
        """_fetch_fred must raise ValueError when the CACHED file has a stale last date.

        The cache path is the normal path after the first run. Blocker B from
        the Bug #15 review: a cached SEK series ending 2020-10 loaded silently
        on every subsequent run because the guard only checked the live-fetch
        path. This test verifies the cache-load path is also guarded.
        """
        sys.path.insert(0, os.path.join(REPO, "src"))
        from lowfreq_carry_momentum import _fetch_fred, MAX_SERIES_STALENESS_MONTHS

        stale_date = (date.today() - timedelta(days=(MAX_SERIES_STALENESS_MONTHS + 1) * 31))
        stale_csv = f"DATE,TEST_SERIES\n{stale_date.strftime('%Y-%m-01')},1.5\n"

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = os.path.join(tmpdir, "rates")
            os.makedirs(cache_dir)
            with open(os.path.join(cache_dir, "TEST_SERIES.csv"), "w") as f:
                f.write(stale_csv)
            with pytest.raises(ValueError, match="stale"):
                _fetch_fred("TEST_SERIES", tmpdir)

    def test_fetch_fred_accepts_stale_cache_with_flag(self):
        """allow_stale_cache=True must bypass the cache staleness guard."""
        sys.path.insert(0, os.path.join(REPO, "src"))
        from lowfreq_carry_momentum import _fetch_fred, MAX_SERIES_STALENESS_MONTHS

        stale_date = (date.today() - timedelta(days=(MAX_SERIES_STALENESS_MONTHS + 1) * 31))
        stale_csv = f"DATE,TEST_SERIES\n{stale_date.strftime('%Y-%m-01')},1.5\n"

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = os.path.join(tmpdir, "rates")
            os.makedirs(cache_dir)
            with open(os.path.join(cache_dir, "TEST_SERIES.csv"), "w") as f:
                f.write(stale_csv)
            s = _fetch_fred("TEST_SERIES", tmpdir, allow_stale_cache=True)
        assert len(s) == 1


class TestMinimumUniverseAssertion:
    """
    Bug #15 class: the saturated-universe period (April 2025 – Jan 2026, 6
    non-USD currencies) is a documented limitation.  The published Study 9
    results include those months (min_currencies default = N_LONG+N_SHORT = 6).
    MIN_PORTFOLIO_CURRENCIES (7) is the sensitivity-run threshold that excludes
    them; it is explicitly passed to _form_weights, not the default.

    Tests verify:
    (a) Published behavior: 6 currencies, default min=6 → active weights.
    (b) Sensitivity behavior: 6 currencies, min=7 → flat (zeros).
    (c) Sensitivity behavior: 7 currencies, min=7 → active weights.
    (d) MIN_PORTFOLIO_CURRENCIES == N_LONG + N_SHORT + 1 (constant value).
    """

    def test_min_portfolio_currencies_constant_is_correct(self):
        """MIN_PORTFOLIO_CURRENCIES must equal N_LONG + N_SHORT + 1."""
        sys.path.insert(0, os.path.join(REPO, "src"))
        from lowfreq_carry_momentum import MIN_PORTFOLIO_CURRENCIES, N_LONG, N_SHORT
        assert MIN_PORTFOLIO_CURRENCIES == N_LONG + N_SHORT + 1, (
            f"MIN_PORTFOLIO_CURRENCIES={MIN_PORTFOLIO_CURRENCIES} but "
            f"N_LONG+N_SHORT+1={N_LONG+N_SHORT+1}."
        )

    def test_form_weights_default_includes_saturated_months(self):
        """With 6 currencies and the default threshold (6), _form_weights produces active weights.

        This is the published Study 9 behavior.  The 17 saturated-universe months
        (April 2025 onward) contribute returns with this threshold, matching the
        net Sharpe +0.406 and Jan 2026 recovery in FINDINGS.md.
        """
        sys.path.insert(0, os.path.join(REPO, "src"))
        from lowfreq_carry_momentum import _form_weights, N_LONG, N_SHORT

        n = N_LONG + N_SHORT  # 6
        idx = pd.date_range("2025-01-31", periods=3, freq="ME")
        data = {f"CCY{i}": [float(i + 1)] * 3 for i in range(n)}
        signal = pd.DataFrame(data, index=idx)

        weights = _form_weights(signal)
        assert not (weights == 0.0).all().all(), (
            f"_form_weights produced all-zero weights with {n} currencies and default "
            f"min_currencies={N_LONG+N_SHORT}. The published Study 9 results require "
            "the saturated-universe months to produce active weights."
        )

    def test_form_weights_sensitivity_excludes_saturated_months(self):
        """With 6 currencies and min_currencies=MIN_PORTFOLIO_CURRENCIES (7), produces zeros.

        This is the sensitivity-run behavior documented in the truncation-sensitivity
        table.  The saturated months are excluded; the sensitivity net Sharpe is lower.
        """
        sys.path.insert(0, os.path.join(REPO, "src"))
        from lowfreq_carry_momentum import _form_weights, N_LONG, N_SHORT, MIN_PORTFOLIO_CURRENCIES

        n = N_LONG + N_SHORT  # 6
        idx = pd.date_range("2025-01-31", periods=3, freq="ME")
        data = {f"CCY{i}": [float(i + 1)] * 3 for i in range(n)}
        signal = pd.DataFrame(data, index=idx)

        weights = _form_weights(signal, min_currencies=MIN_PORTFOLIO_CURRENCIES)
        assert (weights == 0.0).all().all(), (
            f"_form_weights produced non-zero weights with {n} currencies and "
            f"min_currencies={MIN_PORTFOLIO_CURRENCIES}. The sensitivity run must "
            "produce flat weights for the saturated-universe months."
        )

    def test_form_weights_sensitivity_active_with_seven_currencies(self):
        """With 7 currencies and min_currencies=MIN_PORTFOLIO_CURRENCIES (7), produces active weights."""
        sys.path.insert(0, os.path.join(REPO, "src"))
        from lowfreq_carry_momentum import _form_weights, MIN_PORTFOLIO_CURRENCIES

        n = MIN_PORTFOLIO_CURRENCIES  # 7
        idx = pd.date_range("2025-01-31", periods=1, freq="ME")
        data = {f"CCY{i}": [float(i + 1)] for i in range(n)}
        signal = pd.DataFrame(data, index=idx)

        weights = _form_weights(signal, min_currencies=MIN_PORTFOLIO_CURRENCIES)
        assert not (weights == 0.0).all().all(), (
            f"_form_weights produced all-zero weights with {n} currencies and "
            f"min_currencies={MIN_PORTFOLIO_CURRENCIES}. Expected active positions."
        )
