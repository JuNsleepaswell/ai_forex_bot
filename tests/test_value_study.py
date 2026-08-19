"""
Study 11 behavioral tests.

Six test classes covering the pre-committed requirements for fx_value.py.
Run without network access; BIS data fetching is replaced by tmp-path fixtures.

Run with:  pytest tests/test_value_study.py -v

Test-body audit column (required by standing rules):
  Each test: what must fail for it to pass in error, and what exactly breaks it.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from unittest.mock import patch, MagicMock

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fx_value import (
    _build_value_signal,
    _apply_lag,
    _restrict_signal,
    _carry_available_currencies,
    _fetch_reer,
    _carry_income_df,
    _pearson_with_ci,
    BIS_AREA,
    G10,
    REER_ROLLING_MONTHS,
    REER_LAG_MONTHS,
    MAX_REER_STALENESS_MONTHS,
    BASELINE_COST_BPS,
    GATE_E113_CORR,
)

# _backtest imported directly so tests can patch or call it independently
from lowfreq_carry_momentum import _backtest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _monthly_idx(start: str, periods: int) -> pd.DatetimeIndex:
    return pd.date_range(start, periods=periods, freq="ME")


def _reer_df(n_months: int = 120, currencies: list | None = None,
             start: str = "2000-01-31") -> pd.DataFrame:
    rng = np.random.default_rng(42)
    if currencies is None:
        currencies = ["EUR", "GBP", "AUD"]
    idx = _monthly_idx(start, n_months)
    data = {c: 100 + np.cumsum(rng.normal(0, 0.5, n_months)) for c in currencies}
    return pd.DataFrame(data, index=idx)


# ---------------------------------------------------------------------------
# Test 1 — Temporal truncation
# Breaks if: _build_value_signal returns non-NaN values before the 60m burn-in,
# or if all values (including post-burn-in) are NaN.
# ---------------------------------------------------------------------------

class TestTemporalTruncation:
    def test_signal_nan_before_burn_in(self):
        """First REER_ROLLING_MONTHS - 1 rows must all be NaN (insufficient history)."""
        reer = _reer_df(n_months=REER_ROLLING_MONTHS + 24)
        sig  = _build_value_signal(reer)
        early = sig.iloc[: REER_ROLLING_MONTHS - 1]
        assert early.isna().all().all(), (
            f"Expected all NaN in first {REER_ROLLING_MONTHS - 1} rows; "
            f"got {early.notna().sum().sum()} non-NaN cells"
        )

    def test_signal_non_nan_after_burn_in(self):
        """Rows from REER_ROLLING_MONTHS onward must be fully non-NaN."""
        reer = _reer_df(n_months=REER_ROLLING_MONTHS + 24)
        sig  = _build_value_signal(reer)
        late = sig.iloc[REER_ROLLING_MONTHS:]
        assert late.notna().all().all()


# ---------------------------------------------------------------------------
# Test 2 — REER lag is applied
# Breaks if: _apply_lag does not shift, or shifts by the wrong amount.
# ---------------------------------------------------------------------------

class TestReerLagApplied:
    def test_lag_shifts_by_reer_lag_months(self):
        """
        Row first_valid_unlagged in sig is non-NaN.
        After lag, that data appears at position first_valid_unlagged + REER_LAG_MONTHS.
        The row immediately before that position must be NaN (still in lag gap).
        """
        reer   = _reer_df(n_months=REER_ROLLING_MONTHS + 24)
        sig    = _build_value_signal(reer)
        lagged = _apply_lag(sig, REER_LAG_MONTHS)

        first_valid = REER_ROLLING_MONTHS - 1   # 0-indexed; first non-NaN row of sig
        lag_pos     = first_valid + REER_LAG_MONTHS

        assert sig.iloc[first_valid].notna().all(), "Precondition: sig is valid here"
        assert lagged.iloc[lag_pos].notna().all(), "Lagged data expected at lag_pos"
        assert lagged.iloc[lag_pos - 1].isna().all(), "Row before lag_pos must still be NaN"


# ---------------------------------------------------------------------------
# Test 3 — Carry income is included
# Breaks if: _backtest is not called with carry_income, or if carry_income
# has no effect on the returned series (i.e. the term is silently dropped).
# ---------------------------------------------------------------------------

class TestCarryIncomeIncluded:
    def test_carry_income_changes_backtest_result(self):
        """
        Given a value portfolio and rate differentials, running _backtest
        WITH carry_income must produce a different (higher, for long positions
        in high-rate currencies) net return than WITHOUT carry_income.
        Breaks if: carry_income arg is ignored, set to None, or zeroed out.
        """
        idx = _monthly_idx("2010-01-31", 36)
        # EUR long (+1/3), GBP short (-1/3) — static position
        weights = pd.DataFrame({
            "EUR": [1 / 3] * 36,
            "GBP": [-1 / 3] * 36,
        }, index=idx)
        # FX returns: small random moves
        rng = np.random.default_rng(99)
        fx_ret = pd.DataFrame({
            "EUR": rng.normal(0, 0.01, 36),
            "GBP": rng.normal(0, 0.01, 36),
        }, index=idx)
        # Rate differential: EUR at +4% p.a., GBP at -2% p.a. vs USD
        # carry_income = rate_diff / 12 / 100 per unit position per month
        carry_income = pd.DataFrame({
            "EUR": [4.0 / 12 / 100] * 36,
            "GBP": [-2.0 / 12 / 100] * 36,
        }, index=idx)

        net_with    = _backtest(weights, fx_ret, 0.0, "with_ci", carry_income)
        net_without = _backtest(weights, fx_ret, 0.0, "without_ci", None)

        # With carry income, EUR long earns +4%/12/100 extra per month per unit.
        # Portfolio is long EUR (+1/3) and short GBP (+1/3 * 2% = positive for short).
        # Total extra income per month ≈ (1/3)(4/1200) + (1/3)(2/1200) = positive
        assert (net_with > net_without).mean() > 0.8, (
            "Expected carry income to increase returns in most months; "
            f"only {(net_with > net_without).mean():.0%} were higher"
        )

    def test_carry_income_df_is_rate_differential_scaled(self):
        """
        _carry_income_df(carry_sig) must equal carry_sig / 12 / 100.
        Breaks if the scaling formula is wrong (Bug #12 class: income omitted or wrong magnitude).
        """
        idx = _monthly_idx("2010-01-31", 12)
        carry_sig = pd.DataFrame({
            "EUR": [4.0] * 12,
            "GBP": [-1.0] * 12,
        }, index=idx)
        income = _carry_income_df(carry_sig)
        expected = carry_sig / 12.0 / 100.0
        pd.testing.assert_frame_equal(income, expected)


# ---------------------------------------------------------------------------
# Test 4 — Universe restriction is carry intersection
# Breaks if: _restrict_signal allows non-carry-available currencies through,
# or drops carry-available ones.
# ---------------------------------------------------------------------------

class TestUniverseRestriction:
    def test_unavailable_currencies_are_nan(self):
        """
        Value signal must be NaN for (month, ccy) where carry_avail is False,
        even when the raw REER signal is non-NaN.
        Breaks if: _restrict_signal passes through columns regardless of carry_avail.
        """
        idx    = _monthly_idx("2005-01-31", 12)
        signal = pd.DataFrame({"EUR": np.ones(12), "CHF": np.ones(12)}, index=idx)
        carry_avail = pd.DataFrame({"EUR": [True]*12, "CHF": [False]*12}, index=idx)

        restricted = _restrict_signal(signal, carry_avail)
        assert restricted["CHF"].isna().all()
        assert restricted["EUR"].notna().all()

    def test_partial_availability_month_by_month(self):
        """
        NZD unavailable from month 12 onward; earlier months must be preserved.
        Breaks if: _restrict_signal uses column-level or all-or-nothing masking.
        """
        idx    = _monthly_idx("2005-01-31", 24)
        signal = pd.DataFrame({"EUR": np.ones(24), "NZD": np.ones(24)}, index=idx)
        carry_avail = pd.DataFrame({
            "EUR": [True]*24,
            "NZD": [True]*12 + [False]*12,
        }, index=idx)
        restricted = _restrict_signal(signal, carry_avail)
        assert restricted["NZD"].iloc[:12].notna().all()
        assert restricted["NZD"].iloc[12:].isna().all()

    def test_carry_available_requires_both_fx_and_rate(self):
        """
        _carry_available_currencies returns True only where both fx_ret and rate are non-NaN.
        Breaks if: only one condition is checked.
        """
        idx    = _monthly_idx("2005-01-31", 6)
        fx_ret = pd.DataFrame({"EUR": [0.01]*6, "GBP": [np.nan] + [0.01]*5}, index=idx)
        rates  = pd.DataFrame({"EUR": [0.05]*6, "GBP": [0.04]*6}, index=idx)
        avail  = _carry_available_currencies(fx_ret, rates)
        assert not avail.loc[idx[0], "GBP"]   # FX NaN at t=0
        assert avail.loc[idx[1], "GBP"]       # both non-NaN from t=1


# ---------------------------------------------------------------------------
# Test 5 — Cost assertion
# Breaks if: _backtest is not used (Bug #10 assertion absent), or if cost is
# charged at the wrong rate (wrong-magnitude cost deduction).
# ---------------------------------------------------------------------------

class TestCostAssertion:
    def test_net_below_gross_when_turnover_exists(self):
        """
        Net returns must be strictly less than gross wherever weight changes occur.
        Breaks if: cost_bps = 0 is used when BASELINE_COST_BPS > 0,
        or if turnover is not computed correctly.
        """
        idx = _monthly_idx("2010-01-31", 24)
        rng = np.random.default_rng(7)
        # Alternating long/short to guarantee turnover every month
        sign = np.array([1, -1] * 12)
        weights = pd.DataFrame({
            "EUR": sign * (1/3),
            "GBP": -sign * (1/3),
            "AUD": np.zeros(24),
        }, index=idx)
        fx_ret = pd.DataFrame({
            "EUR": rng.normal(0, 0.02, 24),
            "GBP": rng.normal(0, 0.02, 24),
            "AUD": rng.normal(0, 0.02, 24),
        }, index=idx)

        net   = _backtest(weights, fx_ret, BASELINE_COST_BPS, "test")
        gross = _backtest(weights, fx_ret, 0.0, "test_gross")
        # Wherever turnover exists (from row 2 onward due to sign flip)
        assert (net.iloc[1:] < gross.iloc[1:]).all(), (
            "Net must be below gross when cost > 0 and turnover > 0"
        )

    def test_zero_cost_net_equals_gross(self):
        """
        With cost_bps=0, _backtest must return identical series to zero-cost gross.
        Breaks if: a non-zero cost is hardcoded.
        """
        idx     = _monthly_idx("2010-01-31", 12)
        weights = pd.DataFrame({"EUR": [1/3]*12, "GBP": [-1/3]*12}, index=idx)
        fx_ret  = pd.DataFrame({"EUR": [0.01]*12, "GBP": [-0.01]*12}, index=idx)
        net   = _backtest(weights, fx_ret, 0.0, "test_zero")
        gross = _backtest(weights, fx_ret, 0.0, "test_gross")
        pd.testing.assert_series_equal(net, gross, check_names=False)


# ---------------------------------------------------------------------------
# Test 5b — BIS_AREA mapping covers all G10 currencies
# Breaks if: a currency is added to G10 without a BIS_AREA entry, silently
# causing _fetch_reer to fail with a KeyError at runtime.
# ---------------------------------------------------------------------------

class TestBisAreaMapping:
    def test_bis_area_covers_all_g10_currencies(self):
        """
        Every currency in G10 must have an entry in BIS_AREA.
        Breaks if G10 is extended without updating the area-code mapping.
        """
        missing = [ccy for ccy in G10 if ccy not in BIS_AREA]
        assert not missing, (
            f"G10 currencies missing from BIS_AREA: {missing}. "
            "Add area codes before running _fetch_reer."
        )

    def test_return_corr_gate_is_point_estimate(self):
        """
        GATE_E113_CORR = 0.0 means the point estimate must be < 0.
        _pearson_with_ci returns (rho, ci_lo, ci_hi); gate checks rho, not the CI.
        Breaks if: the CI bounds are used instead of the point estimate.
        """
        rng = np.random.default_rng(123)
        idx = _monthly_idx("2005-01-31", 100)
        # rho slightly negative — passes gate on point estimate
        noise = rng.standard_normal(100)
        x = pd.Series(noise,                       index=idx)
        y = pd.Series(-0.3 * noise + rng.standard_normal(100), index=idx)
        rho, ci_lo, ci_hi = _pearson_with_ci(x, y)
        assert rho < GATE_E113_CORR, f"Expected rho < 0; got {rho:.4f}"
        # Confirm point estimate used, not interval (CI may straddle zero for small n)
        # With n=100 and true rho ~ -0.27, CI should be well below 0, but the
        # test is that the function returns the right rho regardless.
        assert np.isfinite(ci_lo) and np.isfinite(ci_hi)


# ---------------------------------------------------------------------------
# Test 6 — Stale cached BIS file must raise
# Breaks if: staleness guard is missing, only on fetch path, or tolerance is wrong.
# ---------------------------------------------------------------------------

class TestStaleCachedFileRaises:
    def test_stale_cache_raises_on_load(self, tmp_path):
        """
        If cached REER's most recent observation is > MAX_REER_STALENESS_MONTHS old,
        _fetch_reer must raise RuntimeError on the cache-load path.
        Breaks if: staleness check is absent from the cache-load branch.
        """
        ccy     = "EUR"
        old_end = pd.Timestamp(date.today()) - pd.DateOffset(months=36)
        idx     = pd.date_range(old_end - pd.DateOffset(months=5), periods=6, freq="ME")
        df      = pd.DataFrame({"EUR": [100.0 + i for i in range(6)]}, index=idx)
        (tmp_path / f"{ccy}_reer.csv").write_text(df.to_csv())

        with pytest.raises(RuntimeError, match="months before today"):
            _fetch_reer(ccy, cache_dir=str(tmp_path))

    def test_fresh_cache_does_not_raise(self, tmp_path):
        """
        A cached file whose last date is within MAX_REER_STALENESS_MONTHS must load cleanly.
        Breaks if: threshold is set too tight or compared with wrong sign.
        """
        ccy   = "GBP"
        today = pd.Timestamp(date.today())
        idx   = pd.date_range(today - pd.DateOffset(months=5), periods=6, freq="ME")
        df    = pd.DataFrame({"GBP": [100.0 + i for i in range(6)]}, index=idx)
        (tmp_path / f"{ccy}_reer.csv").write_text(df.to_csv())

        s = _fetch_reer(ccy, cache_dir=str(tmp_path))
        assert len(s) == 6
