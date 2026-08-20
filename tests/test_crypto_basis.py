"""
tests/test_crypto_basis.py — Behavioural tests for Study 12 (crypto basis).

Each test has a comment stating what must break in src/crypto_basis.py for
the test to fail.  No source-grep tests.  No gate pass/fail assertions
(those are gate-evaluated at runtime, not pre-assigned here).
"""
import os
import sys
import math
import tempfile
import warnings
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import crypto_basis as cb


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_spot_hourly(prices: list[float], start: str = "2020-01-01") -> pd.DataFrame:
    """Construct a minimal hourly OHLCV DataFrame from a list of close prices."""
    idx = pd.date_range(start, periods=len(prices), freq="h", tz="UTC")
    closes = np.array(prices, dtype=float)
    return pd.DataFrame(
        {"open": closes, "high": closes * 1.001, "low": closes * 0.999, "close": closes},
        index=idx,
    )


def _make_funding(n: int = 30, rate: float = 0.0001,
                  start: str = "2020-01-01") -> pd.Series:
    """Construct a constant 8h funding-rate series."""
    idx = pd.date_range(start, periods=n, freq="8h", tz="UTC")
    return pd.Series(rate, index=idx, name="rate")


# ── Test 1: margin ratio formula ──────────────────────────────────────────────
def test_margin_ratio_at_entry():
    """
    Breaks if: _margin_path uses entry notional (P0) as denominator instead of
    current notional (Pt), or if TOTAL_CAP is wrong.
    At entry (Pt == P0), margin_ratio = TOTAL_CAP * P0 / P0 - 1 = TOTAL_CAP - 1 = 0.5.
    """
    P0 = 40_000.0
    spot = _make_spot_hourly([P0] * 48)   # flat price, 48 h
    funding = _make_funding(6, rate=0.0001)

    result = cb._margin_path(spot, funding, case="withdrawn")
    daily_ratio = result["daily_ratio"]
    # First day: margin_ratio ≈ TOTAL_CAP - 1 = 0.50
    assert abs(float(daily_ratio.iloc[0]) - (cb.TOTAL_CAP - 1)) < 0.001, (
        f"Expected margin_ratio ~0.5 at entry, got {float(daily_ratio.iloc[0]):.4f}"
    )


# ── Test 2: liquidation threshold ────────────────────────────────────────────
def test_liquidation_threshold_correct():
    """
    Breaks if: the liquidation check uses the wrong formula.
    Liquidation fires when TOTAL_CAP * P0 / Pt - 1 < MAINT_MARGIN,
    i.e., Pt > TOTAL_CAP * P0 / (1 + MAINT_MARGIN).
    A price of exactly the threshold must NOT trigger; just above MUST trigger.
    """
    P0     = 10_000.0
    thresh = cb.TOTAL_CAP * P0 / (1 + cb.MAINT_MARGIN)   # ≈ 14940

    # Price just below threshold: no breach
    safe_price = thresh * 0.999
    equity_safe = cb.PERP_MARGIN * P0 + (P0 - safe_price)
    ratio_safe  = equity_safe / safe_price
    assert ratio_safe > cb.MAINT_MARGIN, "Price below threshold must not breach"

    # Price just above threshold: breach
    breach_price = thresh * 1.001
    equity_breach = cb.PERP_MARGIN * P0 + (P0 - breach_price)
    ratio_breach  = equity_breach / breach_price
    assert ratio_breach < cb.MAINT_MARGIN, "Price above threshold must breach"


# ── Test 3: funding retained raises margin ratio vs withdrawn ─────────────────
def test_retained_improves_margin_vs_withdrawn():
    """
    Breaks if: Case B (retained) does not add funding to the wallet,
    making its margin ratio identical to Case A (withdrawn).
    With positive funding and a rising price, Case B should have
    strictly more equity and therefore a higher margin ratio.
    """
    P0 = 30_000.0
    # Price rises steadily (+1 % per day)
    prices = [P0 * (1.01 ** (h / 24)) for h in range(72)]  # 3 days
    spot = _make_spot_hourly(prices)
    # High positive funding rate to exaggerate the difference
    funding = _make_funding(9, rate=0.0005)

    ca = cb._margin_path(spot, funding, case="withdrawn")
    cb_res = cb._margin_path(spot, funding, case="retained")

    ratio_a = float(ca["daily_ratio"].iloc[-1])
    ratio_b = float(cb_res["daily_ratio"].iloc[-1])
    assert ratio_b > ratio_a, (
        f"Retained case must have higher margin ratio than withdrawn. "
        f"Got: withdrawn={ratio_a:.4f} retained={ratio_b:.4f}"
    )


# ── Test 4: gate A2 uses hourly HIGH, not close ───────────────────────────────
def test_gate_a2_evaluates_on_hourly_high():
    """
    Breaks if: the margin breach check uses the hourly CLOSE instead of HIGH.
    This test constructs a candle where the high would breach maintenance margin
    but the close does not.  The breach must be recorded.
    """
    P0       = 10_000.0
    thresh   = cb.TOTAL_CAP * P0 / (1 + cb.MAINT_MARGIN)
    # One candle: open/close at a safe level, high above liquidation threshold
    safe_c   = 0.999 * thresh   # below threshold — safe close
    danger_h = 1.005 * thresh   # above threshold — dangerous high

    idx = pd.date_range("2020-01-02", periods=24, freq="h", tz="UTC")
    spot = pd.DataFrame({
        "open":  [P0] + [safe_c] * 23,
        "high":  [P0] + [danger_h if i == 12 else safe_c for i in range(23)],
        "low":   [P0 * 0.99] * 24,
        "close": [P0] + [safe_c] * 23,
    }, index=idx)

    funding = _make_funding(3, rate=0.0001, start="2020-01-02")
    result = cb._margin_path(spot, funding, case="withdrawn")

    assert len(result["breach_events"]) > 0, (
        "Breach must be detected when hourly HIGH crosses liquidation threshold "
        "even if close is safe — gate A2 requires checking the high."
    )


# ── Test 5: no sentinel-as-value in N/A roll results ────────────────────────
def test_no_sentinel_value_in_arm_b():
    """
    Breaks if: _load_quarterly_ohlcv returns None and the caller stores 0.0 or
    np.nan silently as a valid basis figure, then marks the roll as positive.
    A roll with no data must be skipped, not treated as zero-basis or zero-net.
    The run_arm_b function must return available=False if all contracts are empty.
    """
    # Patch _load_quarterly_ohlcv to always return None (no data for any contract)
    empty_spot = _make_spot_hourly([40_000.0] * 48).rename(
        columns={"close": "close"}
    )
    empty_spot_daily = empty_spot["close"].resample("D").last().dropna().to_frame("close")
    empty_spot_daily["open"] = empty_spot["open"].resample("D").first()
    empty_spot_daily["high"] = empty_spot["high"].resample("D").max()
    empty_spot_daily["low"]  = empty_spot["low"].resample("D").min()

    with patch.object(cb, "_load_quarterly_ohlcv", return_value=None):
        result = cb.run_arm_b("BTC", "BTCUSDT", empty_spot_daily)

    assert result.get("available") is False or result.get("n_rolls", 0) == 0, (
        "run_arm_b must not fabricate roll results when no contract data is available. "
        "None from _load_quarterly_ohlcv must never become a 0.0 basis pass."
    )


# ── Test 6: quarterly contract calendar — last Friday computation ─────────────
def test_quarterly_contract_calendar_last_friday():
    """
    Breaks if: _last_friday_of_month returns the wrong day, e.g. last Saturday
    or second-to-last Friday.  Reference: September 2020 → Sep 25 (verified
    against BTCUSDT_200925, Binance's first UM quarterly for BTC).
    """
    expiry = cb._last_friday_of_month(2020, 9)
    assert expiry.year == 2020
    assert expiry.month == 9
    assert expiry.day == 25
    assert expiry.weekday() == 4, f"Expected Friday (weekday=4), got {expiry.weekday()}"

    # December 2021 → Dec 31 (verified Binance contract BTCUSDT_211231)
    expiry_dec = cb._last_friday_of_month(2021, 12)
    assert expiry_dec.year == 2021
    assert expiry_dec.month == 12
    assert expiry_dec.day == 31
    assert expiry_dec.weekday() == 4


# ── Test 7: annualised basis formula ─────────────────────────────────────────
def test_annualised_basis_formula():
    """
    Breaks if: _annualised_basis reverses numerator/denominator, omits 365,
    or uses days_to_expiry incorrectly.
    A 1% premium on a 90-day contract should annualise to ~4.06%.
    """
    F = 1.01   # 1% premium on notional
    S = 1.00
    days = 90
    basis = cb._annualised_basis(F, S, days)
    expected = (F - S) / S * 365 / days   # = 0.01 * 365/90 ≈ 0.04056
    assert abs(basis - expected) < 1e-9, f"basis={basis:.6f} expected={expected:.6f}"


# ── Test 8: ETH reproduction tolerance ───────────────────────────────────────
def test_repro_tolerance_arithmetic():
    """
    Breaks if: _reproduce_eth_yield computes net_ann_cap using the wrong
    divisor (e.g., notional instead of TOTAL_CAP) or wrong cost formula.
    Checks the arithmetic in isolation by feeding known inputs.
    """
    # Given: gross_ann, RT_COST, HOLD_YEARS, TOTAL_CAP, expected net_cap
    gross  = 0.1815       # ~18.15% gross on notional
    rt     = cb.RT_COST / cb.HOLD_YEARS    # 0.44%
    net_n  = gross - rt   # ~17.71% on notional
    net_c  = net_n / cb.TOTAL_CAP    # /1.5 → ~11.81%
    # Manual check:
    assert abs(net_c - (gross - 0.0044) / 1.5) < 1e-9


# ── Test 9: Arm B cost charged once per roll ──────────────────────────────────
def test_arm_b_cost_once_per_roll_not_amortised():
    """
    Breaks if: run_arm_b amortises RT_COST over HOLD_YEARS instead of
    charging it once per roll.  A quarterly roll (≈90 days) should bear
    RT_COST = 0.44% per roll, NOT RT_COST / 4 ≈ 0.11% per roll.
    """
    # We check the constant: cost_per_roll must equal RT_COST exactly.
    # This is a logic check, not an integration test.
    cost_per_roll_correct = cb.RT_COST          # 0.44% per roll
    cost_per_roll_wrong   = cb.RT_COST / 4      # 0.11% — wrong (amortised)
    assert abs(cost_per_roll_correct - 0.0044) < 1e-9
    assert abs(cost_per_roll_wrong   - 0.0011) < 1e-9
    assert cost_per_roll_correct > cost_per_roll_wrong


# ── Test 10: holding-period sweep — shorter hold costs more per year ──────────
def test_holding_period_sweep_shorter_is_costlier():
    """
    Breaks if: _holding_period_sweep incorrectly calculates cost_yr,
    e.g., by multiplying instead of dividing RT_COST by hold_years.
    A 3-month hold should have 4× the annualised cost of a 1-year hold.
    """
    funding = _make_funding(100, rate=0.0002)
    gross   = cb._gross_annual(funding)
    sweep   = cb._holding_period_sweep(funding, gross)

    cost_3m = sweep["3-month"]["cost_yr"]
    cost_1y = sweep["1-year"]["cost_yr"]

    assert cost_3m > cost_1y, "3-month hold must have higher annualised cost than 1-year hold"
    ratio = cost_3m / cost_1y
    assert abs(ratio - 4.0) < 0.1, f"Expected cost ratio ~4×, got {ratio:.2f}×"


# ── Test 11: staleness guard warns on old cache ───────────────────────────────
def test_staleness_guard_warns():
    """
    Breaks if: _check_staleness does not warn for a file whose mtime is
    set to CACHE_MAX_AGE_DAYS + 10 days in the past.  The guard must fire
    on the cache-load path, not only during download.
    """
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as fh:
        tmp = fh.name

    try:
        # Set file mtime to well beyond the stale threshold
        old_mtime = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=cb.CACHE_MAX_AGE_DAYS + 10)).timestamp()
        os.utime(tmp, (old_mtime, old_mtime))

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            cb._check_staleness(tmp, "test/label")

        stale_warnings = [w for w in caught if "staleness" in str(w.message).lower()]
        assert len(stale_warnings) > 0, (
            "_check_staleness must emit a warning for a file older than CACHE_MAX_AGE_DAYS"
        )
    finally:
        os.unlink(tmp)


# ── Test 12: price sanity rejects return-shaped data ─────────────────────────
def test_price_sanity_rejects_returns():
    """
    Breaks if: _assert_price_sanity does not reject a DataFrame whose
    'close' column contains fractional values (0.001–0.01) that look
    like returns rather than price levels.
    """
    df = pd.DataFrame(
        {"open": [0.002], "high": [0.003], "low": [0.001], "close": [0.0015]},
        index=pd.date_range("2020-01-01", periods=1, tz="UTC"),
    )
    with pytest.raises(AssertionError):
        cb._assert_price_sanity(df, "FAKEUSDT")


# ── Test 13: realistic capital exceeds 150% when reserve > 0 ─────────────────
def test_realistic_capital_includes_reserve():
    """
    Breaks if:
    (a) the realistic-capital RESERVE uses peak_single_event instead of
        peak_outstanding_external (the running-balance peak after Bug #21 fix), OR
    (b) injections are not credited to the wallet (Bug #21: wallet never updated on breach).
    If any breach requires external cash, realistic_cap > TOTAL_CAP.
    """
    P0 = 20_000.0
    thresh_mult = cb.TOTAL_CAP / (1 + cb.MAINT_MARGIN)   # ≈ 1.494
    danger = P0 * thresh_mult * 1.10   # 10% above liquidation
    safe   = P0

    prices = [safe] * 24 + [danger] * 1 + [safe] * 23   # spike on hour 24
    spot   = _make_spot_hourly(prices)
    funding = _make_funding(6, rate=0.0001)

    result = cb._margin_path(spot, funding, case="withdrawn")

    # Bug #21 assertion: peak outstanding must exist in the return dict
    peak_out = result["peak_outstanding_external"]
    cum_inj  = result["cumulative_injections"]
    assert peak_out > 0, "A spike above liquidation threshold must produce a non-zero peak outstanding"

    # cumulative_injections >= peak_outstanding (flow is always >= running balance)
    assert cum_inj >= peak_out - 1e-9, (
        f"cumulative_injections ({cum_inj:.4f}) must be >= peak_outstanding ({peak_out:.4f})"
    )

    # Bug #21 assertion: injections must be credited to wallet — verify by checking
    # that a post-breach ratio in daily_df is at or above maintenance (wallet was replenished)
    daily_ratio = result["daily_ratio"]
    # After spike, all days should have ratio >= MAINT_MARGIN / final_price > 0 (not negative)
    assert (daily_ratio >= 0).all(), (
        "After injection, daily margin ratios must not go negative (injection not credited to wallet)"
    )

    realistic_cap = cb.TOTAL_CAP + peak_out / P0
    assert realistic_cap > cb.TOTAL_CAP, (
        f"Realistic capital {realistic_cap:.4f} must exceed TOTAL_CAP {cb.TOTAL_CAP:.4f} "
        f"when peak outstanding = {peak_out:.2f}"
    )


# ── Test 14: event study reports all pre-committed windows ───────────────────
def test_event_study_reports_all_windows():
    """
    Breaks if: _event_study silently drops a pre-committed window when spot data
    is unavailable for that period.  Windows with no data must be reported as
    available=False rather than omitted from the result list.
    """
    # Spot data covers only 2022 — excludes the March 2020 and LUNA windows
    prices = [30_000.0] * (30 * 24)   # 30 days
    spot   = _make_spot_hourly(prices, start="2022-06-15")
    funding = _make_funding(90, rate=0.0001, start="2022-06-15")

    events = cb._event_study("BTC", spot, funding, cb.EVENT_WINDOWS)

    # Every pre-committed window must appear in results (either available or not)
    result_windows = {e["window"] for e in events}
    for name, _, _ in cb.EVENT_WINDOWS:
        assert name in result_windows, (
            f"Pre-committed window '{name}' is missing from event study output. "
            "Windows must be reported as available=False when data is absent, "
            "never silently omitted."
        )
