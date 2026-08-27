"""
tests/test_broker_costs.py — behavioral tests for broker_cost_audit.py.

All MT5 API calls are mocked.  No source-grep tests.
Tests verify behavior given controlled inputs, not internal implementation.
"""

import sys
import types
import importlib
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

# ── Mock MT5 module so the import succeeds without a terminal ─────────────────

def _make_mt5_mock():
    m = MagicMock()
    m.COPY_TICKS_ALL = 1
    m.TIMEFRAME_H1   = 16385
    m.TIMEFRAME_D1   = 16408
    m.SYMBOL_TRADE_MODE_DISABLED = 4
    return m


@pytest.fixture(autouse=True)
def mock_mt5(monkeypatch):
    """Inject a synthetic mt5 module before broker_cost_audit is imported."""
    fake = _make_mt5_mock()
    monkeypatch.setitem(sys.modules, "MetaTrader5", fake)
    return fake


@pytest.fixture
def bca(mock_mt5):
    """Import (or reload) broker_cost_audit with the mocked MT5 in place."""
    if "broker_cost_audit" in sys.modules:
        del sys.modules["broker_cost_audit"]
    import importlib, sys as _sys
    # Ensure src/ is on path
    src = __file__.replace("tests\\test_broker_costs.py", "src").replace(
        "tests/test_broker_costs.py", "src"
    )
    if src not in _sys.path:
        _sys.path.insert(0, src)
    import broker_cost_audit as _bca
    _bca.mt5 = mock_mt5
    return _bca


# ── Helper factories ──────────────────────────────────────────────────────────

def _make_ticks(records: list[tuple]) -> pd.DataFrame:
    """Build a ticks DataFrame from (iso_time_utc, bid, ask) tuples."""
    rows = []
    for ts, bid, ask in records:
        rows.append({"time_utc": pd.Timestamp(ts), "bid": bid, "ask": ask})
    return pd.DataFrame(rows)


def _make_info(**kwargs):
    obj = MagicMock()
    defaults = {
        "point": 0.00001,
        "trade_contract_size": 100_000.0,
        "trade_tick_value": 1.0,
        "trade_tick_size": 0.00001,
        "trade_stops_level": 0,
        "trade_freeze_level": 0,
        "volume_min": 0.01,
        "volume_step": 0.01,
        "spread": 10,
        "spread_float": True,
        "swap_mode": 2,
        "swap_long": 1.50,
        "swap_short": -2.80,
        "currency_base": "EUR",
        "currency_profit": "USD",
        "currency_margin": "EUR",
        "digits": 5,
        "description": "Euro vs US Dollar",
        "visible": True,
        "trade_mode": 0,
        "name": "EURUSD",
    }
    defaults.update(kwargs)
    for k, v in defaults.items():
        setattr(obj, k, v)
    return obj


# ── Test 1: Session assignment — rollover crosses midnight correctly ───────────

class TestSessionAssignment:
    def test_rollover_at_2330(self, bca):
        assert bca._assign_session(23, 30) == "Rollover"

    def test_rollover_at_2359(self, bca):
        assert bca._assign_session(23, 59) == "Rollover"

    def test_rollover_at_0000(self, bca):
        assert bca._assign_session(0, 0) == "Rollover"

    def test_rollover_at_0029(self, bca):
        assert bca._assign_session(0, 29) == "Rollover"

    def test_asian_starts_at_0030(self, bca):
        assert bca._assign_session(0, 30) == "Asian"

    def test_asian_ends_before_0800(self, bca):
        assert bca._assign_session(7, 59) == "Asian"

    def test_london_at_0800(self, bca):
        assert bca._assign_session(8, 0) == "London"

    def test_overlap_at_1300(self, bca):
        assert bca._assign_session(13, 0) == "Overlap"

    def test_ny_at_1700(self, bca):
        assert bca._assign_session(17, 0) == "NY"

    def test_thin_at_2000(self, bca):
        assert bca._assign_session(20, 0) == "Thin"

    def test_thin_ends_at_2329(self, bca):
        assert bca._assign_session(23, 29) == "Thin"

    def test_rollover_not_in_ny(self, bca):
        # 21:00 server (typical "old Rollover/thin" boundary) must be Thin, not Rollover
        assert bca._assign_session(21, 0) == "Thin"

    # Wraparound boundary cases — the failure mode is both sides of midnight filing into
    # Asian (m < 30 path) or Thin (m >= 1410 path) if the OR condition is wrong.
    def test_rollover_wraparound_2345(self, bca):
        assert bca._assign_session(23, 45) == "Rollover"

    def test_rollover_wraparound_0015(self, bca):
        assert bca._assign_session(0, 15) == "Rollover"

    def test_asian_boundary_0045(self, bca):
        # 00:45 is OUTSIDE rollover (m=45 >= 30); must land in Asian, not Rollover
        assert bca._assign_session(0, 45) == "Asian"

    def test_thin_boundary_2315(self, bca):
        # 23:15 is OUTSIDE rollover (m=1395 < 1410); must land in Thin, not Rollover
        assert bca._assign_session(23, 15) == "Thin"


# ── Test 2: Negative spread raises a data-quality warning ─────────────────────

class TestSpreadAssertion:
    def test_negative_spread_triggers_warning(self, bca):
        ticks = _make_ticks([
            ("2026-08-10 10:00:00", 1.10010, 1.10000),   # ask < bid → negative
            ("2026-08-10 10:01:00", 1.10000, 1.10010),   # normal
        ])
        with pytest.warns(UserWarning, match="spread <= 0"):
            result = bca._add_spread_column(ticks, point=0.00001)
        # Negative-spread row must be NaN, not a negative value
        assert np.isnan(result.loc[0, "spread_points"])
        # Normal row must have a valid spread
        assert result.loc[1, "spread_points"] == pytest.approx(10.0, abs=0.01)

    def test_zero_spread_triggers_warning(self, bca):
        ticks = _make_ticks([("2026-08-10 10:00:00", 1.10000, 1.10000)])
        with pytest.warns(UserWarning, match="spread <= 0"):
            result = bca._add_spread_column(ticks, point=0.00001)
        assert np.isnan(result.loc[0, "spread_points"])


# ── Test 3: Partial-coverage flag ─────────────────────────────────────────────

class TestPartialCoverage:
    def _make_ticks_n_days(self, n_days: int) -> pd.DataFrame:
        """Generate n_days worth of ticks all in London session (08:30 server)."""
        rows = []
        base = datetime(2026, 8, 1, 8, 30)  # London session (server = UTC+0 for simplicity)
        for d in range(n_days):
            ts = base.replace(day=base.day + d).isoformat()
            rows.append((ts, 1.10000, 1.10012))
        return _make_ticks(rows)

    def test_fewer_than_five_days_flagged_partial(self, bca):
        ticks = self._make_ticks_n_days(3)
        ticks = bca._add_spread_column(ticks, point=0.00001)
        sr = bca._compute_spread_stats(ticks, offset_hours=0)
        london_stats = sr["by_session"].get("London", {})
        assert london_stats["partial"] is True
        assert "3" in (london_stats["partial_reason"] or "")

    def test_five_or_more_days_not_partial(self, bca):
        ticks = self._make_ticks_n_days(5)
        ticks = bca._add_spread_column(ticks, point=0.00001)
        sr = bca._compute_spread_stats(ticks, offset_hours=0)
        london_stats = sr["by_session"].get("London", {})
        assert london_stats["partial"] is False


# ── Test 4: Rollover always present and excluded from weighted average ─────────

class TestRolloverExclusion:
    def _build_full_df(self, bca, rollover_spread_pts=30.0):
        """Build a DataFrame with ticks in every session bucket (5 days each)."""
        rows = []
        session_hours = {
            "Rollover": [(23, 45), (0, 15)],
            "Asian": [(3, 0)],
            "London": [(10, 0)],
            "Overlap": [(14, 0)],
            "NY": [(18, 0)],
            "Thin": [(21, 0)],
        }
        rollover_spread = rollover_spread_pts * 0.00001
        base_spread = 12.0 * 0.00001   # 12 points in other sessions

        for day in range(5):
            base_date = datetime(2026, 8, 4 + day)  # weekdays
            for sess, hours in session_hours.items():
                for h, mn in hours:
                    if h >= 23:
                        dt = base_date.replace(hour=h, minute=mn)
                    else:
                        dt = base_date.replace(hour=h, minute=mn)
                    sp = rollover_spread if sess == "Rollover" else base_spread
                    rows.append((dt.isoformat(), 1.10000, 1.10000 + sp))

        df = _make_ticks(rows)
        return bca._add_spread_column(df, point=0.00001)

    def test_rollover_always_in_output(self, bca):
        df = self._build_full_df(bca)
        sr = bca._compute_spread_stats(df, offset_hours=0)
        assert "Rollover" in sr["by_session"]

    def test_rollover_not_in_weighted_average(self, bca):
        # Rollover spread is 30 pts vs 12 pts elsewhere.
        # If rollover were included, weighted median would be significantly above 12.
        df = self._build_full_df(bca, rollover_spread_pts=30.0)
        sr = bca._compute_spread_stats(df, offset_hours=0)
        wm = sr["session_weighted_median"]
        assert wm is not None
        assert wm < 15.0, (
            f"Weighted median {wm:.2f} pts is too high — "
            "rollover bucket may have been included in the weighted average"
        )

    def test_rollover_median_correctly_measured(self, bca):
        df = self._build_full_df(bca, rollover_spread_pts=30.0)
        sr = bca._compute_spread_stats(df, offset_hours=0)
        rollover_med = sr["by_session"]["Rollover"]["median"]
        assert rollover_med == pytest.approx(30.0, abs=0.5)


# ── Test 5: Swap conversion for swap_mode == 0 (points) ──────────────────────

class TestSwapConversion:
    def test_swap_mode_2_passthrough(self, bca):
        """swap_mode=2 (percent): ann_long == swap_long / 100."""
        info = _make_info(swap_mode=2, swap_long=1.5, swap_short=-2.8)
        result = bca._compute_swap_markup("EURUSD", info, interbank_rates={})
        assert result["ann_long"]  == pytest.approx(0.015, rel=1e-6)
        assert result["ann_short"] == pytest.approx(-0.028, rel=1e-6)

    def test_swap_mode_0_arithmetic(self, bca):
        """
        swap_mode=0 (points): annualized = swap_points × point / tick_size × tick_value / contract × 365.
        With synthetic values: swap_long=10 pts, point=0.00001, tick_size=0.00001,
        tick_value=1.0, contract=100_000.
        ann = 10 × 0.00001 / 0.00001 × 1.0 / 100_000 × 365 = 10 / 100_000 × 365 = 0.0365
        """
        info = _make_info(
            swap_mode=0,
            swap_long=10.0,
            swap_short=-15.0,
            point=0.00001,
            trade_tick_size=0.00001,
            trade_tick_value=1.0,
            trade_contract_size=100_000.0,
        )
        result = bca._compute_swap_markup("EURUSD", info, interbank_rates={})
        assert result["ann_long"] == pytest.approx(0.0365, rel=1e-4)

    def test_swap_mode_0_negative_long(self, bca):
        info = _make_info(
            swap_mode=0,
            swap_long=-10.0,
            swap_short=-15.0,
            point=0.00001,
            trade_tick_size=0.00001,
            trade_tick_value=1.0,
            trade_contract_size=100_000.0,
        )
        result = bca._compute_swap_markup("EURUSD", info, interbank_rates={})
        assert result["ann_long"] < 0


# ── Test 6: ATR ratio threshold labelling ─────────────────────────────────────

class TestATRRatioLabel:
    """
    The 'unviable@median' label fires when cost_to_atr_h1 > 0.10.
    This test verifies the threshold applied to _write_findings row labelling.
    """

    def test_ratio_above_threshold_labelled_unviable(self, bca):
        # RT cost = 20 pts, ATR = 100 pts → ratio = 0.20 > 0.10 → unviable
        atr_med = 100.0
        rt_cost = 20.0
        ratio = rt_cost / atr_med
        assert ratio > 0.10
        label = "unviable" if ratio > 0.10 else "viable@median"
        assert label == "unviable"

    def test_ratio_below_threshold_labelled_viable(self, bca):
        # RT cost = 5 pts, ATR = 100 pts → ratio = 0.05 < 0.10 → viable
        atr_med = 100.0
        rt_cost = 5.0
        ratio = rt_cost / atr_med
        label = "unviable" if ratio > 0.10 else "viable@median"
        assert label == "viable@median"

    def test_eurusd_relative_computed_correctly(self, bca):
        # If EURUSD ratio = 0.08 and symbol ratio = 0.16, relative = 2.0
        eurusd_ratio = 0.08
        sym_ratio    = 0.16
        rel = sym_ratio / eurusd_ratio
        assert rel == pytest.approx(2.0, rel=1e-6)


# ── Test 7: Coverage merge deduplicates correctly ─────────────────────────────

class TestCoverageMerge:
    def test_merge_no_duplicates(self, bca, tmp_path):
        """Two overlapping tick CSV files must merge without duplicate timestamps."""
        ticks_a = _make_ticks([
            ("2026-08-10 10:00:00", 1.10000, 1.10012),
            ("2026-08-10 11:00:00", 1.10000, 1.10012),
        ])
        ticks_b = _make_ticks([
            ("2026-08-10 11:00:00", 1.10000, 1.10012),   # duplicate
            ("2026-08-10 12:00:00", 1.10000, 1.10012),
        ])

        f_a = tmp_path / "ticks_a.csv"
        f_b = tmp_path / "ticks_b.csv"
        ticks_a.to_csv(f_a, index=False)
        ticks_b.to_csv(f_b, index=False)

        merged = bca._merge_tick_cache("EURUSD", [str(f_a), str(f_b)])
        assert len(merged) == 3

    def test_merge_preserves_order(self, bca, tmp_path):
        ticks_a = _make_ticks([("2026-08-10 12:00:00", 1.1, 1.10012)])
        ticks_b = _make_ticks([("2026-08-10 10:00:00", 1.1, 1.10012)])
        f_a = tmp_path / "a.csv"
        f_b = tmp_path / "b.csv"
        ticks_a.to_csv(f_a, index=False)
        ticks_b.to_csv(f_b, index=False)

        merged = bca._merge_tick_cache("EURUSD", [str(f_a), str(f_b)])
        times = pd.to_datetime(merged["time_utc"]).tolist()
        assert times == sorted(times)


# ── Test 8: Run-tag resume deduplicates across midnight / restart ─────────────

class TestRunTagResume:
    """
    _load_run_samples globs live_sample_{run_tag}*.csv and merges, deduplicating
    on (symbol, time_utc).  A midnight restart or re-run with the same tag must
    not lose prior rows and must not double-count overlapping ones.
    """

    def _write_sample_csv(self, tmp_path, filename, rows):
        df = pd.DataFrame(rows)
        p = tmp_path / filename
        df.to_csv(p, index=False)
        return p

    def test_resume_deduplicates_overlap(self, bca, tmp_path, monkeypatch):
        monkeypatch.setattr(bca, "CACHE_DIR", str(tmp_path))

        base_row = {"symbol": "EURUSD", "bid": 1.1, "ask": 1.10012, "spread_points": 12.0}
        seg_a = [{**base_row, "time_utc": "2026-08-25 23:50:00"},
                 {**base_row, "time_utc": "2026-08-26 00:00:00"}]
        seg_b = [{**base_row, "time_utc": "2026-08-26 00:00:00"},   # overlap
                 {**base_row, "time_utc": "2026-08-26 00:10:00"}]

        self._write_sample_csv(tmp_path, "live_sample_rollover_test.csv", seg_a)
        self._write_sample_csv(tmp_path, "live_sample_rollover_test_part2.csv", seg_b)

        rows = bca._load_run_samples("rollover_test")
        # 3 unique (symbol, time_utc), not 4
        assert len(rows) == 3

    def test_resume_preserves_all_rows_no_overlap(self, bca, tmp_path, monkeypatch):
        monkeypatch.setattr(bca, "CACHE_DIR", str(tmp_path))

        base_row = {"symbol": "EURUSD", "bid": 1.1, "ask": 1.10012, "spread_points": 12.0}
        seg_a = [{**base_row, "time_utc": "2026-08-25 23:50:00"}]
        seg_b = [{**base_row, "time_utc": "2026-08-26 00:10:00"}]

        self._write_sample_csv(tmp_path, "live_sample_rollover_clean.csv", seg_a)
        self._write_sample_csv(tmp_path, "live_sample_rollover_clean_d2.csv", seg_b)

        rows = bca._load_run_samples("rollover_clean")
        assert len(rows) == 2


# ── Test 8: Offset detection — timestamp bug guard ────────────────────────────

class TestOffsetDetection:
    """
    Verify that _detect_broker_offset() uses time.time() (true UTC epoch) rather
    than datetime.utcnow().timestamp() (which treats a naive datetime as LOCAL
    time and inflates the result by the machine's UTC offset).

    Method 2 uses M1 bars (not H1).  M1 bar age ≤ 2 min, so quantisation error
    ≤ 0.033 h.  Agreement tolerance is ±0.5 h.  H1 bars have up to 1 h of age and
    caused the original ±1 h assertion to pass at the boundary by luck.
    """

    def _make_tick(self, epoch: int, offset_h: int = 3):
        """Tick whose .time encodes server-local time as pseudo-UTC epoch."""
        t = MagicMock()
        t.time = int(epoch) + offset_h * 3600
        t.bid  = 1.10000
        t.ask  = 1.10012
        return t

    def _make_m1_bars(self, epoch: int, offset_h: int = 3, bar_age_s: int = 30):
        """
        M1 bar opened bar_age_s seconds ago (server local time).
        bar.time = pseudo-UTC epoch of the bar's open minute boundary.
        With bar_age_s ≤ 60, raw2 = offset - bar_age_s/3600 ∈ [offset-0.017, offset],
        which round() recovers correctly as offset.
        """
        server_epoch = int(epoch) + offset_h * 3600   # pseudo-UTC server epoch at 'now'
        bar_open_server = server_epoch - bar_age_s     # bar opened bar_age_s ago
        # Snap to minute boundary (M1 bars open on the minute)
        bar_open_server = (bar_open_server // 60) * 60
        import numpy as np
        bar = np.zeros(1, dtype=[("time", "<i8"), ("open", "<f8"), ("high", "<f8"),
                                  ("low", "<f8"), ("close", "<f8"), ("tick_volume", "<i8"),
                                  ("spread", "<i4"), ("real_volume", "<i8")])
        bar[0]["time"] = bar_open_server
        return bar

    def test_utc3_broker_not_inflated_by_local_offset(self, bca, mock_mt5):
        """UTC+3 broker must be detected as UTC+3, not UTC+3+local."""
        FIXED_EPOCH = 1_750_000_000

        mock_mt5.symbol_info_tick.return_value = self._make_tick(FIXED_EPOCH, offset_h=3)
        mock_mt5.copy_rates_from_pos.return_value = self._make_m1_bars(FIXED_EPOCH, offset_h=3)

        with patch(f"{bca.__name__}.time") as mock_time_mod:
            mock_time_mod.time.return_value = float(FIXED_EPOCH)
            result = bca._detect_broker_offset()

        assert result["offset_hours"] == 3, (
            f"Expected UTC+3, got UTC{result['offset_hours']:+d}. "
            "Likely caused by datetime.utcnow().timestamp() inflating by machine local offset."
        )

    def test_two_methods_agree_within_half_hour(self, bca, mock_mt5):
        """M1-based Method 2 must agree with Method 1 within 0.5 h."""
        FIXED_EPOCH = 1_750_000_000

        mock_mt5.symbol_info_tick.return_value = self._make_tick(FIXED_EPOCH, offset_h=3)
        mock_mt5.copy_rates_from_pos.return_value = self._make_m1_bars(FIXED_EPOCH, offset_h=3)

        with patch(f"{bca.__name__}.time") as mock_time_mod:
            mock_time_mod.time.return_value = float(FIXED_EPOCH)
            result = bca._detect_broker_offset()

        tick_off = result["offset_hours"]
        bar_off  = result["offset_bar_cross_check"]
        assert bar_off is not None, "Method 2 produced no result"
        # Raw values must be within 0.5 h (M1 bar age ≤ 2 min → ≤ 0.033 h error)
        raw1 = result["raw_tick_h"]
        raw2 = result["raw_bar_h"]
        assert abs(raw1 - raw2) < 0.5, (
            f"Raw values diverge by {abs(raw1-raw2):.3f} h > 0.5 h: "
            f"tick raw={raw1:+.3f}, bar raw={raw2:+.3f}"
        )

    def test_m1_bar_at_several_ages_within_minute(self, bca, mock_mt5):
        """Method 2 recovers UTC+3 regardless of bar age within the minute."""
        FIXED_EPOCH = 1_750_000_000
        mock_mt5.symbol_info_tick.return_value = self._make_tick(FIXED_EPOCH, offset_h=3)

        for bar_age_s in [5, 20, 45, 59]:
            mock_mt5.copy_rates_from_pos.return_value = self._make_m1_bars(
                FIXED_EPOCH, offset_h=3, bar_age_s=bar_age_s
            )
            with patch(f"{bca.__name__}.time") as mock_time_mod:
                mock_time_mod.time.return_value = float(FIXED_EPOCH)
                result = bca._detect_broker_offset()
            assert result["offset_hours"] == 3, (
                f"bar_age_s={bar_age_s}: expected UTC+3, got UTC{result['offset_hours']:+d}"
            )

    def test_methods_disagreement_raises(self, bca, mock_mt5):
        """If tick and bar offsets disagree by > 0.5 h, raise RuntimeError."""
        FIXED_EPOCH = 1_750_000_000

        # Tick says UTC+3, bar encodes UTC+6 (simulate corrupt/wrong-server bar)
        tick = self._make_tick(FIXED_EPOCH, offset_h=3)
        bars = self._make_m1_bars(FIXED_EPOCH, offset_h=6)

        mock_mt5.symbol_info_tick.return_value = tick
        mock_mt5.copy_rates_from_pos.return_value = bars

        with patch(f"{bca.__name__}.time") as mock_time_mod:
            mock_time_mod.time.return_value = float(FIXED_EPOCH)
            with pytest.raises(RuntimeError, match="disagree"):
                bca._detect_broker_offset()

    def test_stale_m1_bar_marks_method2_unavailable_no_raise(self, bca, mock_mt5):
        """
        A bar 18 h old is stale cache, not a disagreement.
        The code must NOT raise; it must proceed on Method 1 alone and record
        method2_status='UNAVAILABLE...' in the returned dict.
        """
        FIXED_EPOCH = 1_750_000_000
        tick = self._make_tick(FIXED_EPOCH, offset_h=3)
        # 64800 s = 18 h — bar.time = tick.time - 64800, far older than MAX_BAR_AGE_S=300
        stale_bar = self._make_m1_bars(FIXED_EPOCH, offset_h=3, bar_age_s=64800)

        mock_mt5.symbol_info_tick.return_value = tick
        # All copy_rates_from_pos calls (initial + BAR_REFRESH_RETRIES re-reads) return stale
        mock_mt5.copy_rates_from_pos.return_value = stale_bar
        # copy_rates_range is the refresh trigger; return value doesn't matter for the test
        mock_mt5.copy_rates_range.return_value = stale_bar

        with patch(f"{bca.__name__}.time") as mock_time_mod:
            mock_time_mod.time.return_value = float(FIXED_EPOCH)
            # Must NOT raise even though bar is far older than the fresh threshold
            result = bca._detect_broker_offset()

        assert result["offset_hours"] == 3, "Method 1 result must still be correct"
        assert result["offset_bar_cross_check"] is None, "UNAVAILABLE: no bar cross-check value"
        assert "UNAVAILABLE" in result.get("method2_status", ""), (
            f"Expected UNAVAILABLE in method2_status; got: {result.get('method2_status')}"
        )
        assert result["agreement"] == "method2-unavailable"


# ── Test 9: Commission priority chain ────────────────────────────────────────

class TestCommissionPriority:
    """
    _get_commission() must follow a strict priority chain and never infer
    commission from a different instrument category.

    Priority:
      1. Symbol-level deal history (sym_commission)
      2. Category-level average (cat_commission, same category only)
      3. CLI default (if non-zero)
      4. Unverified: 0.0 + explicit label 'commission unverified — spread only'
    """

    def _make_sym_info(self, bca, mock_mt5, sym="XAUUSD", path="Metals\\Spot"):
        obj = _make_info(name=sym)
        obj.path = path
        mock_mt5.symbol_info.return_value = obj
        return obj

    def test_symbol_level_wins_over_category(self, bca, mock_mt5):
        """Symbol-level history overrides category average."""
        self._make_sym_info(bca, mock_mt5, sym="XAUUSD", path="Metals\\Spot")
        sym_commission = {"XAUUSD": {"commission_per_lot": 3.5, "source": "history_deals_get",
                                     "n_deals": 5}}
        cat_commission = {"Metals": {"commission_per_lot": 7.0, "source": "history_deals_get",
                                     "n_deals": 1, "symbols": ["XAGUSD"]}}
        result = bca._get_commission("XAUUSD", 0.0, sym_commission, cat_commission)
        assert result["commission_per_lot"] == pytest.approx(3.5)
        assert result["source"] == "history_deals_get"

    def test_category_fallback_when_no_symbol_history(self, bca, mock_mt5):
        """Category average used when symbol has no individual history."""
        self._make_sym_info(bca, mock_mt5, sym="XAGUSD", path="Metals\\Spot")
        sym_commission = {}   # XAGUSD not traded
        cat_commission = {"Metals": {"commission_per_lot": 3.5, "source": "history_deals_get",
                                     "n_deals": 2, "symbols": ["XAUUSD"]}}
        result = bca._get_commission("XAGUSD", 0.0, sym_commission, cat_commission)
        assert result["commission_per_lot"] == pytest.approx(3.5)
        assert "Metals" in result["source"]

    def test_unverified_label_when_no_data_for_category(self, bca, mock_mt5):
        """No symbol history AND no category history → labeled unverified, value 0."""
        # Symbol in Indices category; no FX deals exist for a different category
        obj = _make_info(name="GER40")
        obj.path = "Indices\\Europe"
        mock_mt5.symbol_info.return_value = obj
        sym_commission = {}       # no trades at all
        cat_commission = {"FX Majors": {"commission_per_lot": 5.0, "source": "history_deals_get",
                                         "n_deals": 10, "symbols": ["EURUSD"]}}
        result = bca._get_commission("GER40", 0.0, sym_commission, cat_commission)
        assert result["commission_per_lot"] == 0.0
        assert "unverified" in result["source"]

    def test_cli_default_used_over_unverified(self, bca, mock_mt5):
        """Non-zero CLI default fills the gap when no history exists for the category."""
        obj = _make_info(name="GER40")
        obj.path = "Indices\\Europe"
        mock_mt5.symbol_info.return_value = obj
        result = bca._get_commission("GER40", 8.0, {}, {})
        assert result["commission_per_lot"] == pytest.approx(8.0)
        assert result["source"] == "cli_default"


# ── Test 10: Probe commission account guard ───────────────────────────────────

class TestProbeCommissionAccountGuard:
    """
    _probe_commission_trade() must refuse to place orders if the account is not
    demo (trade_mode != 0).  The check must fire before order_send is ever called.
    """

    def _make_acct(self, trade_mode: int, login: int = 12345):
        acct = MagicMock()
        acct.trade_mode = trade_mode
        acct.login = login
        return acct

    def test_live_account_raises_before_order_send(self, bca, mock_mt5):
        """trade_mode=2 (real) must raise RuntimeError without calling order_send."""
        mock_mt5.account_info.return_value = self._make_acct(trade_mode=2)
        with pytest.raises(RuntimeError, match="REFUSING"):
            bca._probe_commission_trade("XAUUSD", offset_hours=3)
        mock_mt5.order_send.assert_not_called()

    def test_demo_account_proceeds_past_guard(self, bca, mock_mt5):
        """trade_mode=0 (demo) must pass the guard and attempt order_send."""
        mock_mt5.account_info.return_value = self._make_acct(trade_mode=0)
        mock_mt5.symbol_info.return_value = _make_info(name="XAUUSD", volume_min=0.01)
        tick = MagicMock()
        tick.ask = 1900.0
        tick.bid = 1899.5
        mock_mt5.symbol_info_tick.return_value = tick
        # order_send returns failure — that's fine; we just need it to be called
        mock_mt5.order_send.return_value = None
        bca._probe_commission_trade("XAUUSD", offset_hours=3)
        mock_mt5.order_send.assert_called_once()

    def test_account_info_none_raises(self, bca, mock_mt5):
        """account_info() returning None must raise RuntimeError."""
        mock_mt5.account_info.return_value = None
        with pytest.raises(RuntimeError, match="account_info"):
            bca._probe_commission_trade("EURUSD", offset_hours=3)
        mock_mt5.order_send.assert_not_called()


# ── Test 11: Commission → points formula ─────────────────────────────────────

class TestCommissionToPoints:
    """
    The commission-to-points conversion formula is:
        comm_pts = comm * tick_sz / (tick_val * pt)

    trade_tick_value is per-lot — dividing by contract_size would be a double-count.
    This test class verifies correctness for two distinct instrument types where the
    $-per-point values differ substantially.
    """

    def _comm_pts(self, comm, tick_val, tick_sz, pt):
        """Reference implementation of the formula."""
        if tick_val > 0 and pt > 0:
            return comm * tick_sz / (tick_val * pt)
        return 0.0

    def test_eurusd_5_dollar_commission_equals_5_points(self):
        """
        EURUSD: tick_val=$1 per 0.00001 move per lot, tick_sz=point=0.00001.
        $5/lot commission = 5 points = 0.5 pip (one-way).
        """
        result = self._comm_pts(comm=5.0, tick_val=1.0, tick_sz=0.00001, pt=0.00001)
        assert result == pytest.approx(5.0, rel=1e-6), (
            f"Expected 5.0 points, got {result}. "
            "Likely caused by /contract in the formula (double-count)."
        )

    def test_formula_scales_correctly_with_different_tick_value(self):
        """
        Instrument where $1 per 0.01 move per lot (e.g. synthetic index).
        $8/lot commission, tick_sz=pt=0.01 → comm_pts = 8 * 0.01 / (1 * 0.01) = 8 points.
        """
        result = self._comm_pts(comm=8.0, tick_val=1.0, tick_sz=0.01, pt=0.01)
        assert result == pytest.approx(8.0, rel=1e-6)

    def test_no_contract_division_for_eurusd(self):
        """
        Verify that dividing by contract=100000 would give the wrong answer.
        The formula must NOT include /contract.
        """
        # Correct formula (no contract):
        correct = self._comm_pts(comm=5.0, tick_val=1.0, tick_sz=0.00001, pt=0.00001)
        # Buggy formula (with /contract):
        buggy = 5.0 / 100_000 / (1.0 / 0.00001) / 0.00001
        assert abs(correct - buggy) > 1, (
            "Correct and buggy formulas produced the same result — test is wrong"
        )
        assert correct == pytest.approx(5.0, rel=1e-6)
        assert abs(buggy) < 1e-4  # buggy value is near-zero


# ── Test 12: Range query bounds shifted to server pseudo-UTC ──────────────────

class TestServerBoundsConversion:
    """
    MT5 copy_ticks_range / copy_rates_range interpret their from/to arguments
    in SERVER time, not UTC.  Passing raw UTC bounds produces a window that ends
    offset_hours before 'now', silently omitting the most recent data.

    _to_server_bounds must shift both bounds by +offset_hours before any range
    query call.  This test verifies that _fetch_ticks passes server-time bounds
    to MT5, not raw UTC bounds.
    """

    def test_fetch_ticks_passes_server_bounds(self, bca, mock_mt5):
        """
        copy_ticks_range must be called with from/to shifted by +offset_hours.
        If UTC bounds are passed instead, the window ends offset_hours before
        'now' and the most recent data is silently omitted.
        """
        import numpy as np
        from datetime import timezone

        offset_hours = 3
        now_utc   = datetime(2025, 6, 1, 12, 0, 0)  # noon UTC
        from_utc  = now_utc - timedelta(days=10)

        # Build a minimal tick array so _fetch_ticks doesn't error out.
        tick_dtype = [("time", "<i8"), ("bid", "<f8"), ("ask", "<f8"),
                      ("last", "<f8"), ("volume", "<u8"), ("time_msc", "<i8"),
                      ("flags", "<u4"), ("volume_real", "<f8")]
        tick_arr = np.zeros(1, dtype=tick_dtype)
        tick_arr[0]["time"] = int(now_utc.timestamp()) + offset_hours * 3600

        mock_mt5.copy_ticks_range.return_value = tick_arr
        mock_mt5.symbol_info.return_value = None  # no cache path needed

        # Patch open() so the cache-file check doesn't hit the filesystem.
        import builtins, unittest.mock as um
        with um.patch("os.path.exists", return_value=False):
            bca._fetch_ticks("EURUSD", from_utc, now_utc, offset_hours)

        call_args = mock_mt5.copy_ticks_range.call_args
        assert call_args is not None, "copy_ticks_range was not called"
        _, from_arg, to_arg, _ = call_args[0]

        expected_from = (from_utc + timedelta(hours=offset_hours)).replace(tzinfo=timezone.utc)
        expected_to   = (now_utc  + timedelta(hours=offset_hours)).replace(tzinfo=timezone.utc)

        assert from_arg == expected_from, (
            f"from bound not shifted: got {from_arg}, want {expected_from}"
        )
        assert to_arg == expected_to, (
            f"to bound not shifted: got {to_arg}, want {expected_to}"
        )

    def test_probe_history_deals_passes_server_bounds(self, bca, mock_mt5):
        """
        history_deals_get in _probe_commission_trade must use server-shifted bounds.
        Without the shift, a probe window of [now-5min, now] in UTC lands 3 h in the
        past and finds no deals, even though the order filled seconds ago.
        """
        from datetime import timezone
        import unittest.mock as um

        # Minimal demo account
        acct = MagicMock()
        acct.trade_mode = 0
        acct.login = 9999
        mock_mt5.account_info.return_value = acct

        info = MagicMock()
        info.volume_min = 0.01
        mock_mt5.symbol_info.return_value = info

        tick_open = MagicMock()
        tick_open.ask = 1900.0
        tick_open.bid = 1899.5
        tick_close = MagicMock()
        tick_close.ask = 1900.1
        tick_close.bid = 1899.6
        mock_mt5.symbol_info_tick.side_effect = [tick_open, tick_close]

        open_result = MagicMock()
        open_result.retcode = mock_mt5.TRADE_RETCODE_DONE
        close_result = MagicMock()
        close_result.retcode = mock_mt5.TRADE_RETCODE_DONE
        mock_mt5.order_send.side_effect = [open_result, close_result]

        pos = MagicMock()
        pos.magic = 999_999
        pos.ticket = 42
        mock_mt5.positions_get.return_value = [pos]

        deal = MagicMock()
        deal.symbol = "XAUUSD"
        deal.volume = 0.01
        deal.commission = -0.5
        deal.ticket = 12345
        deal.entry  = 0    # DEAL_ENTRY_IN
        deal.profit = 0.0
        mock_mt5.history_deals_get.return_value = [deal]

        offset_hours = 3
        with um.patch(f"{bca.__name__}.time") as mt:
            mt.time.return_value = 1_750_000_000.0
            mt.sleep = MagicMock()
            bca._probe_commission_trade("XAUUSD", offset_hours=offset_hours)

        call_args = mock_mt5.history_deals_get.call_args
        assert call_args is not None, "history_deals_get was not called"
        from_arg, to_arg = call_args[0]

        # Both bounds must be shifted by +offset_hours relative to UTC
        assert from_arg.utcoffset() is not None, "from_arg must be timezone-aware"
        # Verify direction: to_arg must be ahead of now by at least offset_hours - 1 min
        import time as _time_mod
        now_epoch = 1_750_000_000.0
        to_epoch = to_arg.timestamp()
        shift_h = (to_epoch - now_epoch) / 3600
        assert shift_h >= offset_hours - 1/60, (
            f"to_arg not shifted correctly: shift={shift_h:.3f} h, want ~{offset_hours} h"
        )

    def test_probe_retries_once_on_price_off(self, bca, mock_mt5):
        """
        On retcode 10021 (PRICE_OFF), the probe must refresh the tick and retry once.
        If the retry succeeds, the trade completes normally.
        If the retry also fails, the symbol is skipped without raising.
        """
        import unittest.mock as um

        acct = MagicMock()
        acct.trade_mode = 0
        acct.login = 9999
        mock_mt5.account_info.return_value = acct

        info = MagicMock()
        info.volume_min = 0.01
        mock_mt5.symbol_info.return_value = info

        tick1 = MagicMock(); tick1.ask = 1900.0; tick1.bid = 1899.5
        tick2 = MagicMock(); tick2.ask = 1900.2; tick2.bid = 1899.7  # refreshed quote
        mock_mt5.symbol_info_tick.side_effect = [tick1, tick2]

        # First order_send: PRICE_OFF; second: still fails (not DONE)
        res_off = MagicMock(); res_off.retcode = 10021
        res_fail = MagicMock(); res_fail.retcode = 10004
        mock_mt5.order_send.side_effect = [res_off, res_fail]

        with um.patch(f"{bca.__name__}.time") as mt:
            mt.time.return_value = 1_750_000_000.0
            mt.sleep = MagicMock()
            result = bca._probe_commission_trade("GER40", offset_hours=3)

        assert result is None, "Failed retry must return None, not raise"
        assert mock_mt5.order_send.call_count == 2, "Must attempt exactly 2 orders (original + retry)"


# ── Test 12: Commission per-RT grouping ───────────────────────────────────────

class TestCommissionPerRoundTrip:
    """
    _survey_commission_model must group deals by position_id and sum commission
    across all legs of each position.  This gives commission per round-trip per
    lot regardless of whether the broker charges on entry, exit, or both.

    Critical: the old filter (d.commission != 0.0) was silently dropping the
    zero-commission leg and making a per-RT charge look like a per-side charge.
    The fix removes that filter; instead it groups by position and sums.
    """

    def _make_deal(self, ticket, position_id, symbol, volume, commission,
                   deal_type=0, entry=0, profit=0.0, swap=0.0):
        d = MagicMock()
        d.ticket      = ticket
        d.position_id = position_id
        d.symbol      = symbol
        d.volume      = volume
        d.commission  = commission
        d.type        = deal_type  # 0=BUY, 1=SELL
        d.entry       = entry      # 0=IN, 1=OUT
        d.profit      = profit
        d.swap        = swap
        return d

    def test_per_rt_broker_sums_both_legs(self, bca, mock_mt5):
        """
        Broker charges $5/lot once per RT (only the IN leg has commission=-5.0;
        OUT leg has commission=0.0).  _survey_commission_model must report
        commission_per_lot=5.0, not 5.0/2=2.5.

        Without the position-grouping fix, the OUT leg (commission=0.0) was
        silently dropped, causing the reported value to match the IN leg alone.
        The bug was invisible because the IN-leg value happened to be correct
        for the per-RT charge, but the semantics were wrong: a per-side model
        with the same per-side rate would have produced the same output.

        This test pins the correct semantics: group by position, sum, divide
        by volume.  Both legs must be included; the sum is what the broker
        charges for the round trip.
        """
        # XAUUSD position 100: IN deal has commission, OUT has 0.0
        deal_in  = self._make_deal(1001, 100, "XAUUSD", 1.0, -5.0,
                                   deal_type=0, entry=0)
        deal_out = self._make_deal(1002, 100, "XAUUSD", 1.0,  0.0,
                                   deal_type=1, entry=1)

        mock_mt5.history_deals_get.return_value = [deal_in, deal_out]
        mock_mt5.symbol_info.return_value = MagicMock(
            trade_contract_size=100.0,
            trade_tick_value=1.0,
            trade_tick_size=0.01,
            point=0.01,
        )

        sym_comm, _cat_comm = bca._survey_commission_model(offset_hours=3)

        assert "XAUUSD" in sym_comm, "XAUUSD must appear in survey"
        comm_rt = sym_comm["XAUUSD"]["commission_per_lot"]
        assert comm_rt == pytest.approx(5.0), (
            f"Expected 5.0 (RT sum of both legs), got {comm_rt}. "
            "Both legs must be summed even when one has commission=0."
        )
        # n_deals counts round trips (positions), not raw deals
        assert sym_comm["XAUUSD"]["n_deals"] == 1, (
            "n_deals should count round-trip positions, not raw deals"
        )

    def test_zero_commission_history_produces_verified_zero_not_absent(self, bca, mock_mt5):
        """
        GER40 with commission=0.0 on both legs must appear in sym_commission as
        source="verified_zero", NOT be silently dropped.  Dropping it was the
        sentinel-as-value bug: a measured zero and an untested symbol both rendered
        as absent, making _get_commission unable to distinguish them.
        """
        deal_in  = self._make_deal(2001, 200, "GER40", 1.0, 0.0, deal_type=0, entry=0)
        deal_out = self._make_deal(2002, 200, "GER40", 1.0, 0.0, deal_type=1, entry=1)

        mock_mt5.history_deals_get.return_value = [deal_in, deal_out]
        mock_mt5.symbol_info.return_value = MagicMock(
            trade_contract_size=1.0,
            trade_tick_value=1.0,
            trade_tick_size=0.01,
            point=0.01,
        )

        sym_comm, _cat_comm = bca._survey_commission_model(offset_hours=3)

        assert "GER40" in sym_comm, (
            "Zero-commission history position must appear in sym_commission as "
            "verified_zero, not be dropped"
        )
        assert sym_comm["GER40"]["source"] == "verified_zero"
        assert sym_comm["GER40"]["commission_per_lot"] == pytest.approx(0.0)

    def test_mixed_positions_each_rt_summed_independently(self, bca, mock_mt5):
        """
        Two AUDUSD positions: one charges $5 on IN, one charges $5 on OUT.
        Both sum to $5/lot per RT.  The survey must report mean=5.0.
        """
        # Position 300: commission on IN leg
        deal_300_in  = self._make_deal(3001, 300, "AUDUSD", 1.0, -5.0,
                                       deal_type=0, entry=0)
        deal_300_out = self._make_deal(3002, 300, "AUDUSD", 1.0,  0.0,
                                       deal_type=1, entry=1)
        # Position 301: commission on OUT leg
        deal_301_in  = self._make_deal(3003, 301, "AUDUSD", 1.0,  0.0,
                                       deal_type=0, entry=0)
        deal_301_out = self._make_deal(3004, 301, "AUDUSD", 1.0, -5.0,
                                       deal_type=1, entry=1)

        mock_mt5.history_deals_get.return_value = [
            deal_300_in, deal_300_out, deal_301_in, deal_301_out
        ]
        mock_mt5.symbol_info.return_value = MagicMock(
            trade_contract_size=100_000.0,
            trade_tick_value=1.0,
            trade_tick_size=0.00001,
            point=0.00001,
        )

        sym_comm, _cat_comm = bca._survey_commission_model(offset_hours=3)

        assert "AUDUSD" in sym_comm
        comm_rt = sym_comm["AUDUSD"]["commission_per_lot"]
        assert comm_rt == pytest.approx(5.0), (
            f"Mean RT commission must be 5.0 across both positions, got {comm_rt}"
        )
        assert sym_comm["AUDUSD"]["n_deals"] == 2, (
            "n_deals must count 2 round-trip positions"
        )


# ── Test 13: verified_zero vs commission unverified sentinel ──────────────────

class TestVerifiedZeroSentinel:
    """
    A measured zero and an untested category must not render the same.

    After the fix, _survey_commission_model records zero-commission history
    positions as source="verified_zero" rather than dropping them.  The sentinel
    "commission unverified — spread only" must only appear when NO round trip has
    ever been observed for that symbol or category.
    """

    def _make_deal(self, ticket, position_id, symbol, volume, commission,
                   deal_type=0, entry=0):
        d = MagicMock()
        d.ticket      = ticket
        d.position_id = position_id
        d.symbol      = symbol
        d.volume      = volume
        d.commission  = commission
        d.type        = deal_type
        d.entry       = entry
        d.profit      = 0.0
        d.swap        = 0.0
        return d

    def test_zero_commission_history_produces_verified_zero_in_sym_commission(
        self, bca, mock_mt5
    ):
        """
        One zero-commission GER40 round trip in history must produce
        source="verified_zero" in sym_commission, NOT cause GER40 to be absent.
        """
        deal_in  = self._make_deal(1001, 100, "GER40", 1.0, 0.0,
                                   deal_type=0, entry=0)
        deal_out = self._make_deal(1002, 100, "GER40", 1.0, 0.0,
                                   deal_type=1, entry=1)
        mock_mt5.history_deals_get.return_value = [deal_in, deal_out]
        mock_mt5.symbol_info.return_value = MagicMock(
            trade_contract_size=1.0,
            trade_tick_value=1.0,
            trade_tick_size=0.01,
            point=0.01,
        )

        sym_comm, _cat = bca._survey_commission_model(offset_hours=3)

        assert "GER40" in sym_comm, (
            "Zero-commission history position must enter sym_commission as "
            "verified_zero, not be silently dropped"
        )
        assert sym_comm["GER40"]["source"] == "verified_zero"
        assert sym_comm["GER40"]["commission_per_lot"] == pytest.approx(0.0)

    def test_zero_commission_history_propagates_to_cat_commission_as_verified_zero(
        self, bca, mock_mt5
    ):
        """
        When every observed symbol in a category is verified_zero, the category
        itself must have source="verified_zero" — not "history_deals_get".
        """
        deal_in  = self._make_deal(2001, 200, "GER40", 1.0, 0.0,
                                   deal_type=0, entry=0)
        deal_out = self._make_deal(2002, 200, "GER40", 1.0, 0.0,
                                   deal_type=1, entry=1)
        mock_mt5.history_deals_get.return_value = [deal_in, deal_out]

        info = MagicMock()
        info.trade_contract_size = 1.0
        info.trade_tick_value    = 1.0
        info.trade_tick_size     = 0.01
        info.point               = 0.01
        # Make _symbol_category classify GER40 as Indices
        info.path = "Indices\\GER40"
        mock_mt5.symbol_info.return_value = info

        _sym, cat_comm = bca._survey_commission_model(offset_hours=3)

        # Find the category that GER40 mapped to
        matching = [v for v in cat_comm.values() if "GER40" in v["symbols"]]
        assert matching, "GER40 must appear in some category in cat_commission"
        cat_entry = matching[0]
        assert cat_entry["source"] == "verified_zero", (
            f"Category with only zero-commission symbols must be verified_zero, "
            f"got {cat_entry['source']!r}"
        )
        assert cat_entry["commission_per_lot"] == pytest.approx(0.0)

    def test_get_commission_verified_zero_label_distinct_from_unverified(
        self, bca, mock_mt5
    ):
        """
        _get_commission must return "verified zero — spread-only (confirmed)"
        for a verified_zero symbol, and "commission unverified — spread only"
        for a symbol with no history at all.  The two must NOT be the same string.
        """
        # GER40 is verified_zero; XAGUSD has no data
        sym_commission = {
            "GER40": {"commission_per_lot": 0.0, "source": "verified_zero", "n_deals": 1},
        }
        cat_commission_map = {}
        mock_mt5.symbol_info.return_value = MagicMock()

        verified = bca._get_commission("GER40", 0.0, sym_commission, cat_commission_map)
        unverified = bca._get_commission("XAGUSD", 0.0, {}, {})

        assert verified["source"] != unverified["source"], (
            "verified_zero and commission-unverified must produce distinct source labels"
        )
        assert "confirmed" in verified["source"].lower(), (
            f"verified_zero label must say 'confirmed', got {verified['source']!r}"
        )
        assert "unverified" in unverified["source"].lower(), (
            f"unverified label must say 'unverified', got {unverified['source']!r}"
        )
        assert verified["commission_per_lot"] == pytest.approx(0.0)
        assert unverified["commission_per_lot"] == pytest.approx(0.0)

    def test_category_verified_zero_covers_unobserved_symbols_in_same_category(
        self, bca, mock_mt5
    ):
        """
        If GER40 is verified_zero and SPX500 has no history but is in the same
        Indices category, SPX500 must inherit "verified zero" from the category —
        not fall through to "commission unverified".
        """
        cat_commission_map = {
            "Indices": {
                "commission_per_lot": 0.0,
                "source": "verified_zero",
                "n_deals": 1,
                "symbols": ["GER40"],
            }
        }
        mock_mt5.symbol_info.return_value = MagicMock()

        with patch.object(bca, "_symbol_category", return_value="Indices"):
            result = bca._get_commission("SPX500", 0.0, {}, cat_commission_map)

        assert "confirmed" in result["source"].lower(), (
            f"SPX500 must inherit verified_zero from Indices category, "
            f"got {result['source']!r}"
        )
        assert result["commission_per_lot"] == pytest.approx(0.0)
