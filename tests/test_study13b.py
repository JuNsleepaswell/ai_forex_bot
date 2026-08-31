"""
tests/test_study13b.py -- Behavioural tests for Study 13b constants and helpers.

All tests are unit-level (no OOS data, no model training).  They verify that
the pre-committed constants and cost-conversion helpers are internally consistent
and correctly wired to Study 13a inputs.
"""

import sys
import os
import numpy as np
import pytest

# Allow imports from src/
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from study13b import (
    COST_SWEEP_MULTS,
    GATE_B2_COST_MULT,
    GATE_B3_SHARPE,
    GATE_B3_SHARPE_P99,
    GATE_B3_MIN_TRADES,
    INSTR_COSTS,
    LEAKAGE_TRIPWIRE,
    LEAKAGE_TRIPWIRE_MULT,
    REPRO_H8_HI,
    REPRO_H8_LO,
    REPRO_H8_REF,
    STUDY2_FX_ATR_NORM_MEDIAN,
    TARGET_TICKERS,
    _assert_cost_13b,
    _b2_gate,
    _rt_pips,
    _spread_log_13b,
)
from execution_study import _pip_size


class TestConstantSanity:
    """Pre-committed gate values are within expected design bounds."""

    def test_repro_range_contains_ref(self):
        """The expected range for the reproduction check must contain the Study 2 reference."""
        assert REPRO_H8_LO <= REPRO_H8_REF <= REPRO_H8_HI, (
            f"Study 2 reference {REPRO_H8_REF} pips not in [{REPRO_H8_LO}, {REPRO_H8_HI}]"
        )

    def test_leakage_tripwire_is_5x_median(self):
        """Leakage tripwire must be exactly LEAKAGE_TRIPWIRE_MULT × STUDY2_FX_ATR_NORM_MEDIAN."""
        expected = LEAKAGE_TRIPWIRE_MULT * STUDY2_FX_ATR_NORM_MEDIAN
        assert abs(LEAKAGE_TRIPWIRE - expected) < 1e-9, (
            f"LEAKAGE_TRIPWIRE {LEAKAGE_TRIPWIRE} != {LEAKAGE_TRIPWIRE_MULT} * "
            f"{STUDY2_FX_ATR_NORM_MEDIAN} = {expected}"
        )

    def test_b2_gate_at_1x(self):
        """B2 break-even gate is exactly 1.0 (break-even must equal actual cost, not exceed it)."""
        assert GATE_B2_COST_MULT == 1.0

    def test_b3_gates_equal_both_scenarios(self):
        """Median and p99 Sharpe gates are equal (0.4); same bar regardless of cost scenario."""
        assert GATE_B3_SHARPE == GATE_B3_SHARPE_P99 == 0.4

    def test_target_tickers_are_study13a_robust(self):
        """TARGET_TICKERS must be exactly the three instruments robust below EURUSD at both cost levels."""
        assert set(TARGET_TICKERS) == {"USDJPY", "NDX100", "DJI30"}

    def test_all_instruments_have_cost_entries(self):
        """Every TARGET_TICKER must have a complete INSTR_COSTS entry."""
        required_keys = {"point", "rt_med_pts", "rt_p99_pts", "atr_active_pts", "comm_pts"}
        for tkr in TARGET_TICKERS:
            assert tkr in INSTR_COSTS, f"Missing INSTR_COSTS entry for {tkr}"
            missing = required_keys - set(INSTR_COSTS[tkr].keys())
            assert not missing, f"INSTR_COSTS[{tkr}] missing keys: {missing}"


class TestCostConversion:
    """_rt_pips and _spread_log_13b return physically correct values."""

    @pytest.mark.parametrize("ticker, scenario, expected_pips", [
        # USDJPY: rt_med_pts=9.29, point=0.001, pip_sz=0.01 -> 9.29*0.001/0.01 = 0.929
        ("USDJPY", "med", 0.929),
        # USDJPY: rt_p99_pts=21.97 -> 21.97*0.001/0.01 = 2.197
        ("USDJPY", "p99", 2.197),
        # NDX100: rt_med_pts=160, point=0.01, pip_sz=0.01 -> 160*0.01/0.01 = 160.0
        ("NDX100", "med", 160.0),
        # DJI30: rt_med_pts=100, point=0.01, pip_sz=0.01 -> 100.0
        ("DJI30", "med", 100.0),
        # DJI30: rt_p99_pts=580 -> 580.0
        ("DJI30", "p99", 580.0),
    ])
    def test_rt_pips_hand_computed(self, ticker, scenario, expected_pips):
        """Verify _rt_pips against hand-computed values from Study 13a FINDINGS.md."""
        result = _rt_pips(ticker, scenario)
        assert abs(result - expected_pips) < 1e-6, (
            f"_rt_pips({ticker}, {scenario}) = {result}, expected {expected_pips}"
        )

    @pytest.mark.parametrize("ticker, avg_close", [
        ("USDJPY", 145.0),
        ("USDJPY", 110.0),
        ("NDX100", 18000.0),
        ("DJI30",  38000.0),
    ])
    def test_spread_log_round_trips_to_pips(self, ticker, avg_close):
        """spread_log → pips/side must recover _rt_pips(ticker, 'med') / 2 within 1%."""
        for scenario in ["med", "p99"]:
            sl     = _spread_log_13b(ticker, avg_close, scenario)
            pip_sz = _pip_size(avg_close)
            implied_per_side = sl * avg_close / pip_sz
            expected_per_side = _rt_pips(ticker, scenario) / 2.0
            rel_err = abs(implied_per_side - expected_per_side) / expected_per_side
            assert rel_err < 0.01, (
                f"[{ticker}@{scenario} avg_close={avg_close}] "
                f"implied {implied_per_side:.4f} pips/side, "
                f"expected {expected_per_side:.4f} (rel_err={rel_err:.6f})"
            )

    @pytest.mark.parametrize("ticker, avg_close", [
        ("USDJPY", 145.0),
        ("NDX100", 18000.0),
        ("DJI30",  38000.0),
    ])
    def test_assert_cost_13b_passes_on_correct_spread_log(self, ticker, avg_close):
        """_assert_cost_13b must not raise when spread_log is built from _spread_log_13b."""
        for scenario in ["med", "p99"]:
            sl = _spread_log_13b(ticker, avg_close, scenario)
            _assert_cost_13b(sl, avg_close, ticker, scenario)  # must not raise

    def test_assert_cost_13b_fails_on_wrong_spread_log(self):
        """_assert_cost_13b must raise AssertionError when spread_log is off by 10x."""
        sl = _spread_log_13b("USDJPY", 145.0, "med")
        with pytest.raises(AssertionError):
            _assert_cost_13b(sl * 10.0, 145.0, "USDJPY", "med")

    def test_usdjpy_costs_below_eurusd_baseline(self):
        """USDJPY median RT must be below EURUSD baseline (1.8 pips) at Study 2 cost."""
        # Study 2 baseline: 1.8 pips RT. USDJPY: 0.929 pips RT.
        usdjpy_rt = _rt_pips("USDJPY", "med")
        eurusd_baseline = 1.8
        assert usdjpy_rt < eurusd_baseline, (
            f"USDJPY RT@med {usdjpy_rt:.3f} pips is not below EURUSD baseline {eurusd_baseline}"
        )

    def test_ndx100_dji30_pip_size_is_point(self):
        """For indices (avg_close >> 10), pip_sz = 0.01 = point size."""
        for ticker, avg_close in [("NDX100", 18000.0), ("DJI30", 38000.0)]:
            ps = _pip_size(avg_close)
            pt = INSTR_COSTS[ticker]["point"]
            assert abs(ps - pt) < 1e-9, f"{ticker}: pip_sz {ps} != point {pt}"


class TestB2Gate:
    """_b2_gate correctly identifies first-crossing and prevents the false-pass pattern.

    The false-pass pattern (Bug #4/Bug #11 shape): a strategy that crosses the gate
    at a low cost multiplier but fails at the actual 1.0x cost must produce FAIL.
    _b2_gate is extracted from exp_b2_cost_sweep for unit-testability.
    """

    def _make_sharpe_by_mult(self, sharpe_map: dict) -> dict:
        """Build sharpe_by_mult from {mult: sharpe} mapping over COST_SWEEP_MULTS.

        Wraps each scalar in a list as _b2_gate expects per-seed samples.
        Any mult not in sharpe_map gets 0.0.
        """
        result = {}
        for m in COST_SWEEP_MULTS:
            result[m] = [sharpe_map.get(m, 0.0)]
        return result

    def test_false_pass_is_fail(self):
        """Sharpe 0.5 at 0.1x then drops below 0.4 from 0.5x onward -> FAIL.

        Reproduces the Bug #4/Bug #11 scenario: first crossing at 0.1x but actual
        cost (1.0x) Sharpe is 0.2. Gate must not pass on the early crossing.
        """
        sharpe_map = {0.1: 0.5}  # all other mults default to 0.0 < gate
        sxm = self._make_sharpe_by_mult(sharpe_map)
        passed, be_mult = _b2_gate(sxm)
        assert not passed, (
            f"Expected FAIL: first crossing 0.1x but actual-cost Sharpe is 0.0 "
            f"(got passed={passed}, breakeven_mult={be_mult})"
        )
        assert be_mult == pytest.approx(0.1), (
            f"Expected breakeven_mult=0.1 (diagnostic), got {be_mult}"
        )

    def test_clean_pass_is_pass(self):
        """Sharpe >= gate from 0.5x through 1.0x -> PASS."""
        sharpe_map = {m: 0.6 for m in [0.5, 0.6, 0.8, 1.0, 1.2, 1.5, 2.0, 2.5, 3.0]}
        sxm = self._make_sharpe_by_mult(sharpe_map)
        passed, be_mult = _b2_gate(sxm)
        assert passed, f"Expected PASS (got passed={passed}, breakeven_mult={be_mult})"
        assert be_mult == pytest.approx(0.5)

    def test_no_crossing_is_fail(self):
        """No mult achieves gate Sharpe -> FAIL with None break-even."""
        sxm = self._make_sharpe_by_mult({})  # all 0.0
        passed, be_mult = _b2_gate(sxm)
        assert not passed
        assert be_mult is None

    def test_first_crossing_beyond_actual_cost_is_fail(self):
        """First crossing at 1.2x (> 1.0x gate) -> FAIL even if it passes at 1.2x."""
        sharpe_map = {m: 0.6 for m in [1.2, 1.5, 2.0, 2.5, 3.0]}
        sxm = self._make_sharpe_by_mult(sharpe_map)
        passed, be_mult = _b2_gate(sxm)
        assert not passed, (
            f"First crossing at {be_mult}x > GATE_B2_COST_MULT=1.0, must FAIL"
        )

    def test_exact_1x_crossing_is_pass(self):
        """First crossing exactly at 1.0x actual cost -> PASS (marginal break-even)."""
        sharpe_map = {1.0: GATE_B3_SHARPE + 0.01, 1.2: 0.6, 1.5: 0.6}
        sxm = self._make_sharpe_by_mult(sharpe_map)
        passed, be_mult = _b2_gate(sxm)
        assert passed, f"Crossing at exactly 1.0x should PASS (got passed={passed})"
        assert be_mult == pytest.approx(1.0)
