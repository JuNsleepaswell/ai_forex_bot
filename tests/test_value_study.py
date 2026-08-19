"""
Study 11 behavioral tests.

Six tests covering the pre-committed requirements for fx_value.py.
These run without network access (BIS fetch is mocked or overridden)
and without the full Study 9 data on disk.

Run with:  pytest tests/test_value_study.py -v
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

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
    _check_reer_staleness,
    _net_returns,
    _spearman_signal_corr,
    REER_ROLLING_MONTHS,
    REER_LAG_MONTHS,
    MAX_REER_STALENESS_MONTHS,
    BASELINE_COST_BPS,
    GATE_E111_SHARPE,
    GATE_E113_MAX_CORR,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _monthly_idx(start: str, periods: int) -> pd.DatetimeIndex:
    return pd.date_range(start, periods=periods, freq="ME")


def _reer_df(n_months: int = 120, currencies: list[str] | None = None,
             start: str = "2000-01-31") -> pd.DataFrame:
    """Synthetic REER DataFrame: mild trend + noise."""
    rng = np.random.default_rng(42)
    if currencies is None:
        currencies = ["EUR", "GBP", "AUD"]
    idx = _monthly_idx(start, n_months)
    data = {c: 100 + np.cumsum(rng.normal(0, 0.5, n_months)) for c in currencies}
    return pd.DataFrame(data, index=idx)


# ---------------------------------------------------------------------------
# Test 1 — Temporal truncation: signal NaN for first REER_ROLLING_MONTHS rows
# ---------------------------------------------------------------------------

class TestTemporalTruncation:
    def test_signal_nan_before_burn_in(self):
        """
        Value signal requires >= REER_ROLLING_MONTHS observations.
        Rows before that threshold must all be NaN.
        """
        reer = _reer_df(n_months=REER_ROLLING_MONTHS + 24)
        sig  = _build_value_signal(reer)

        # First REER_ROLLING_MONTHS - 1 rows must be entirely NaN
        early = sig.iloc[: REER_ROLLING_MONTHS - 1]
        assert early.isna().all().all(), (
            f"Expected all NaN in first {REER_ROLLING_MONTHS - 1} rows; "
            f"got non-NaN in {early.notna().sum().sum()} cells"
        )

    def test_signal_non_nan_after_burn_in(self):
        """Rows after the burn-in must have valid values."""
        reer = _reer_df(n_months=REER_ROLLING_MONTHS + 24)
        sig  = _build_value_signal(reer)
        late = sig.iloc[REER_ROLLING_MONTHS:]
        assert late.notna().all().all()


# ---------------------------------------------------------------------------
# Test 2 — REER lag is applied
# ---------------------------------------------------------------------------

class TestReerLagApplied:
    def test_lag_shifts_index_by_reer_lag_months(self):
        """
        After _apply_lag the value at position t originates from
        the signal at position t - REER_LAG_MONTHS.
        """
        reer = _reer_df(n_months=REER_ROLLING_MONTHS + 24)
        sig  = _build_value_signal(reer)
        lagged = _apply_lag(sig, REER_LAG_MONTHS)

        # First REER_LAG_MONTHS rows of the lagged series must be NaN
        # (the unlagged series itself is already NaN for burn-in; we check
        # that a row which is non-NaN in sig becomes NaN after lag)
        first_valid_unlagged = REER_ROLLING_MONTHS - 1   # 0-indexed
        lagged_index = first_valid_unlagged + REER_LAG_MONTHS
        # The row at first_valid_unlagged in sig is non-NaN
        assert sig.iloc[first_valid_unlagged].notna().all()
        # That row appears at lagged_index in lagged
        assert lagged.iloc[lagged_index].notna().all()
        # And rows before lagged_index are NaN (due to lag)
        assert lagged.iloc[lagged_index - 1].isna().all()


# ---------------------------------------------------------------------------
# Test 3 — Carry income is included (universe-restriction preserves carry cols)
# ---------------------------------------------------------------------------

class TestCarryIncomeIncluded:
    def test_universe_intersection_keeps_carry_columns(self):
        """
        _restrict_signal must preserve all columns that are True in carry_avail
        and NaN out columns that are False.
        """
        idx = _monthly_idx("2005-01-31", 24)
        signal = pd.DataFrame({
            "EUR": np.ones(24),
            "GBP": np.ones(24),
            "NZD": np.ones(24),
        }, index=idx)

        # NZD not available in carry from month 12 onward
        carry_avail = pd.DataFrame({
            "EUR": [True] * 24,
            "GBP": [True] * 24,
            "NZD": [True] * 12 + [False] * 12,
        }, index=idx)

        restricted = _restrict_signal(signal, carry_avail)

        # EUR and GBP always present
        assert restricted["EUR"].notna().all()
        assert restricted["GBP"].notna().all()
        # NZD NaN-d out from month 12
        assert restricted["NZD"].iloc[:12].notna().all()
        assert restricted["NZD"].iloc[12:].isna().all()


# ---------------------------------------------------------------------------
# Test 4 — Universe restriction is carry intersection
# ---------------------------------------------------------------------------

class TestUniverseRestrictionIsCarryIntersection:
    def test_restricted_signal_uses_carry_available(self):
        """
        Value signal for a currency is NaN whenever carry_available is False,
        even if the raw REER signal is non-NaN.
        """
        idx = _monthly_idx("2005-01-31", 12)
        signal = pd.DataFrame({
            "EUR": np.ones(12),
            "CHF": np.ones(12),
        }, index=idx)

        # CHF not available in carry (discontinued series)
        carry_avail = pd.DataFrame({
            "EUR": [True] * 12,
            "CHF": [False] * 12,
        }, index=idx)

        restricted = _restrict_signal(signal, carry_avail)
        assert restricted["CHF"].isna().all(), (
            "CHF should be NaN-d out when not in carry universe"
        )
        assert restricted["EUR"].notna().all()

    def test_carry_available_reflects_rate_and_fx_joint_availability(self):
        """
        _carry_available_currencies returns True only where both FX and rate exist.
        """
        idx = _monthly_idx("2005-01-31", 6)
        fx_ret = pd.DataFrame({"EUR": [0.01] * 6, "GBP": [np.nan] + [0.01] * 5}, index=idx)
        rates  = pd.DataFrame({"EUR": [0.05] * 6, "GBP": [0.04] * 6}, index=idx)

        avail = _carry_available_currencies(fx_ret, rates)
        # GBP month 0: FX NaN → not available
        assert not avail.loc[idx[0], "GBP"]
        assert avail.loc[idx[1], "GBP"]
        assert avail.loc[idx[0], "EUR"]


# ---------------------------------------------------------------------------
# Test 5 — Cost assertion
# ---------------------------------------------------------------------------

class TestCostAssertion:
    def test_net_returns_deducts_turnover_cost(self):
        """
        Net return must be strictly less than gross return whenever there is
        non-zero weight change (turnover > 0).
        """
        idx = _monthly_idx("2010-01-31", 24)
        rng = np.random.default_rng(7)
        weights = pd.DataFrame({
            "EUR": rng.choice([-1/3, 0, 1/3], size=24),
            "GBP": rng.choice([-1/3, 0, 1/3], size=24),
            "AUD": rng.choice([-1/3, 0, 1/3], size=24),
        }, index=idx)
        fx_ret = pd.DataFrame({c: rng.normal(0, 0.02, 24) for c in ["EUR", "GBP", "AUD"]},
                               index=idx)

        net   = _net_returns(weights, fx_ret, cost_bps=BASELINE_COST_BPS)
        gross = (weights.shift(1) * fx_ret).sum(axis=1)

        # Wherever turnover > 0 (i.e. weight changes), net < gross
        turnover = (weights - weights.shift(1).fillna(0)).abs().sum(axis=1)
        has_turnover = turnover > 0
        assert has_turnover.any(), "Synthetic weights must have some turnover"
        assert (net[has_turnover] < gross[has_turnover]).all(), (
            "Net returns must be below gross wherever turnover > 0"
        )

    def test_zero_cost_net_equals_gross(self):
        idx = _monthly_idx("2010-01-31", 12)
        weights = pd.DataFrame({"EUR": [1/3] * 12, "GBP": [-1/3] * 12}, index=idx)
        fx_ret  = pd.DataFrame({"EUR": [0.01] * 12, "GBP": [-0.01] * 12}, index=idx)
        net   = _net_returns(weights, fx_ret, cost_bps=0.0)
        gross = (weights.shift(1) * fx_ret).sum(axis=1)
        pd.testing.assert_series_equal(net, gross, check_names=False)


# ---------------------------------------------------------------------------
# Test 6 — Stale cached BIS file must raise
# ---------------------------------------------------------------------------

class TestStaleCachedFileRaises:
    def test_stale_cache_raises_on_load(self, tmp_path):
        """
        If the cached REER file's most recent observation is more than
        MAX_REER_STALENESS_MONTHS old, _fetch_reer must raise RuntimeError.
        """
        # Write a CSV whose last date is 3 years ago
        ccy = "EUR"
        old_date = pd.Timestamp(date.today()) - pd.DateOffset(months=36)
        idx = pd.date_range(old_date - pd.DateOffset(months=5), periods=6, freq="ME")
        df = pd.DataFrame({"EUR": [100.0 + i for i in range(6)]}, index=idx)
        cache_file = tmp_path / f"{ccy}_reer.csv"
        df.to_csv(cache_file)

        with pytest.raises(RuntimeError, match="months before today"):
            _fetch_reer(ccy, cache_dir=str(tmp_path))

    def test_fresh_cache_does_not_raise(self, tmp_path):
        """A recent cached file loads without error."""
        ccy = "GBP"
        # Last date = last month (fresh)
        today = pd.Timestamp(date.today())
        idx = pd.date_range(today - pd.DateOffset(months=5), periods=6, freq="ME")
        df = pd.DataFrame({"GBP": [100.0 + i for i in range(6)]}, index=idx)
        cache_file = tmp_path / f"{ccy}_reer.csv"
        df.to_csv(cache_file)

        # Should not raise
        s = _fetch_reer(ccy, cache_dir=str(tmp_path))
        assert len(s) == 6
