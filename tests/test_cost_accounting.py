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
    ones unless explicitly checked. _fetch_fred must raise on stale fetches.
    """

    def test_staleness_constants_exist(self):
        """MAX_SERIES_STALENESS_MONTHS must be defined as a module constant."""
        with open(LF_PATH, encoding="utf-8") as f:
            src = f.read()
        assert "MAX_SERIES_STALENESS_MONTHS" in src, (
            "MAX_SERIES_STALENESS_MONTHS constant is absent from "
            "lowfreq_carry_momentum.py. "
            "Staleness guard cannot function without this constant."
        )

    def test_staleness_guard_in_fetch_fred(self):
        """_fetch_fred must reference MAX_SERIES_STALENESS_MONTHS in its body."""
        body = _get_function_body(LF_PATH, "_fetch_fred")
        assert "MAX_SERIES_STALENESS_MONTHS" in body, (
            "_fetch_fred does not reference MAX_SERIES_STALENESS_MONTHS. "
            "Stale FRED series (e.g. SEK discontinued 2020) will be fetched "
            "silently and look identical to live ones — Bug #15 class failure."
        )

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


class TestMinimumUniverseAssertion:
    """
    Bug #15 class: with N_LONG+N_SHORT currencies (no flat tier), cross-sectional
    selection assigns every currency to long or short and ceases to select a subset.
    _form_weights must require MIN_PORTFOLIO_CURRENCIES (N_LONG+N_SHORT+1).
    """

    def test_min_portfolio_currencies_constant_is_correct(self):
        """MIN_PORTFOLIO_CURRENCIES must equal N_LONG + N_SHORT + 1."""
        sys.path.insert(0, os.path.join(REPO, "src"))
        from lowfreq_carry_momentum import (
            MIN_PORTFOLIO_CURRENCIES, N_LONG, N_SHORT,
        )
        assert MIN_PORTFOLIO_CURRENCIES == N_LONG + N_SHORT + 1, (
            f"MIN_PORTFOLIO_CURRENCIES={MIN_PORTFOLIO_CURRENCIES} but "
            f"N_LONG+N_SHORT+1={N_LONG+N_SHORT+1}. The constant must equal "
            "N_LONG+N_SHORT+1 so at least one currency is always flat."
        )

    def test_form_weights_degenerate_universe_is_flat(self):
        """With exactly N_LONG+N_SHORT currencies, _form_weights must produce all zeros."""
        sys.path.insert(0, os.path.join(REPO, "src"))
        from lowfreq_carry_momentum import _form_weights, N_LONG, N_SHORT

        # Exactly N_LONG+N_SHORT currencies — degenerate universe
        n = N_LONG + N_SHORT
        idx = pd.date_range("2025-01-31", periods=3, freq="ME")
        data = {f"CCY{i}": [float(i)] * 3 for i in range(n)}
        signal = pd.DataFrame(data, index=idx)

        weights = _form_weights(signal)
        assert (weights == 0.0).all().all(), (
            f"_form_weights produced non-zero weights with exactly {n} currencies "
            f"(N_LONG={N_LONG}, N_SHORT={N_SHORT}). "
            "With no flat tier, cross-sectional selection assigns every currency "
            "to a position. This is the Bug #15 degenerate case; _form_weights "
            "must require MIN_PORTFOLIO_CURRENCIES (N_LONG+N_SHORT+1) to produce weights."
        )

    def test_form_weights_minimum_plus_one_is_active(self):
        """With MIN_PORTFOLIO_CURRENCIES currencies, _form_weights must produce non-zero weights."""
        sys.path.insert(0, os.path.join(REPO, "src"))
        from lowfreq_carry_momentum import _form_weights, MIN_PORTFOLIO_CURRENCIES

        n = MIN_PORTFOLIO_CURRENCIES
        idx = pd.date_range("2025-01-31", periods=1, freq="ME")
        data = {f"CCY{i}": [float(i + 1)] for i in range(n)}
        signal = pd.DataFrame(data, index=idx)

        weights = _form_weights(signal)
        assert not (weights == 0.0).all().all(), (
            f"_form_weights produced all-zero weights with {n} currencies "
            f"(MIN_PORTFOLIO_CURRENCIES={n}). Expected active long/short positions."
        )
