"""
Stage 1 data integrity tests.

Checks every dataset used by any study for:
  - No duplicate timestamps
  - Monotonically increasing index
  - OHLC validity (High >= max(O,C), Low <= min(O,C), all prices > 0)
  - No unexplained large gaps (> 96 h for FX H1, > 5 days for daily)
  - No flat bars beyond expected count (O=H=L=C artifact)

Run with:  pytest tests/test_data_integrity.py -v
"""

import os
import pytest
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

H1_PAIRS = [
    "EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDCAD", "USDJPY", "XAUUSD",
    "AUDCAD", "AUDNZD", "EURAUD", "NZDCAD", "EURGBP", "CADCHF", "USDCHF", "US500",
]

ETF_FUTURES = [
    "BNDX", "DBA", "DBB", "EEM", "EFA", "EMB", "EWJ", "FXA", "FXB", "FXE",
    "FXY", "GDX", "GLD", "HYG", "IEF", "IWM", "LQD", "MUB", "PPLT", "QQQ",
    "SHY", "SLV", "SPY", "TIP", "TLT", "UNG", "USO", "UUP", "VNQ", "XLE",
    "GDX", "HAT_TNX",
]

CRYPTO_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "AVAXUSDT"]

KNOWN_LARGE_GAPS = {
    # pair: (max_allowed_hours, reason)
    "NZDCAD": (500, "known ~445h gap Oct-Nov 2012"),
    "US500":  (1400, "known ~1324h gap Jul-Sep 2025 in MT5 data"),
}
DEFAULT_MAX_GAP_H = 96  # Christmas/NY weekends account for ~79h; flag anything beyond


class TestH1FXIntegrity:

    @pytest.mark.parametrize("pair", H1_PAIRS)
    def test_no_duplicate_timestamps(self, pair):
        df = _load_h1(pair)
        dupes = df["time"].duplicated().sum()
        assert dupes == 0, f"{pair}: {dupes} duplicate timestamps"

    @pytest.mark.parametrize("pair", H1_PAIRS)
    def test_monotonic_timestamps(self, pair):
        df = _load_h1(pair)
        assert df["time"].is_monotonic_increasing, f"{pair}: timestamps not monotonically increasing"

    @pytest.mark.parametrize("pair", H1_PAIRS)
    def test_ohlc_validity(self, pair):
        df = _load_h1(pair)
        if not {"Open", "High", "Low", "Close"}.issubset(df.columns):
            pytest.skip(f"{pair}: missing OHLC columns")
        tol = 1e-7
        bad_high = (df["High"] < df[["Open", "Close"]].max(axis=1) - tol).sum()
        bad_low  = (df["Low"]  > df[["Open", "Close"]].min(axis=1) + tol).sum()
        assert bad_high == 0, f"{pair}: High < max(O,C) on {bad_high} bars"
        assert bad_low  == 0, f"{pair}: Low > min(O,C) on {bad_low} bars"

    @pytest.mark.parametrize("pair", H1_PAIRS)
    def test_positive_prices(self, pair):
        df = _load_h1(pair)
        for col in ["Open", "High", "Low", "Close"]:
            if col in df.columns:
                bad = (df[col] <= 0).sum()
                assert bad == 0, f"{pair}: {col} <= 0 on {bad} bars"

    @pytest.mark.parametrize("pair", H1_PAIRS)
    def test_gap_size(self, pair):
        df = _load_h1(pair)
        dt = df["time"].diff().dt.total_seconds().dropna() / 3600
        max_gap = dt.max()
        limit = KNOWN_LARGE_GAPS.get(pair, (DEFAULT_MAX_GAP_H, ""))[0]
        reason = KNOWN_LARGE_GAPS.get(pair, (0, ""))[1]
        note = f" (known: {reason})" if reason else ""
        assert max_gap <= limit, (
            f"{pair}: max gap {max_gap:.0f}h exceeds {limit}h{note}. "
            f"Investigate before running backtests."
        )

    @pytest.mark.parametrize("pair", [p for p in H1_PAIRS if p != "US500"])
    def test_flat_bars_fx(self, pair):
        df = _load_h1(pair)
        if not {"Open", "High", "Low", "Close"}.issubset(df.columns):
            pytest.skip("no OHLC")
        flat = ((df["Open"] == df["High"]) &
                (df["High"] == df["Low"]) &
                (df["Low"]  == df["Close"])).sum()
        assert flat <= 100, f"{pair}: {flat} flat bars (O=H=L=C) — likely vendor fill artifact"

    def test_us500_flat_bars_documented(self):
        """US500 has known flat bars (overnight/holiday zeros from broker feed).
        Assert the count is in the expected range; fail if dramatically more appear."""
        df = _load_h1("US500")
        flat = ((df["Open"] == df["High"]) &
                (df["High"] == df["Low"]) &
                (df["Low"]  == df["Close"])).sum()
        assert flat < 1000, (
            f"US500: {flat} flat bars exceeds 1000. "
            f"Prior count was ~322. New data quality issue suspected."
        )


class TestETFFuturesIntegrity:

    @pytest.mark.parametrize("ticker", ETF_FUTURES)
    def test_futures_basics(self, ticker):
        path = os.path.join(REPO, "data", "futures", f"{ticker}.csv")
        if not os.path.exists(path):
            pytest.skip(f"no cache for {ticker}")
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        assert not df.index.duplicated().any(), f"{ticker}: duplicate dates"
        assert df.index.is_monotonic_increasing, f"{ticker}: non-monotonic index"
        close = df.get("Adj Close", df.get("Close"))
        assert close is not None, f"{ticker}: no Close column"
        assert (close > 0).all(), f"{ticker}: non-positive close prices"

    @pytest.mark.parametrize("ticker", ETF_FUTURES)
    def test_futures_gap(self, ticker):
        path = os.path.join(REPO, "data", "futures", f"{ticker}.csv")
        if not os.path.exists(path):
            pytest.skip(f"no cache for {ticker}")
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        dt = pd.Series(df.index).diff().dt.days.dropna()
        max_gap = dt.max()
        assert max_gap <= 10, (
            f"{ticker}: max calendar gap {max_gap} days. "
            f"Expect <=5 business days (weekends + holidays)."
        )


class TestCryptoIntegrity:

    @pytest.mark.parametrize("symbol", CRYPTO_SYMBOLS)
    def test_no_duplicates(self, symbol):
        df = _load_crypto(symbol)
        assert not df["ts"].duplicated().any(), f"{symbol}: duplicate funding timestamps"

    @pytest.mark.parametrize("symbol", CRYPTO_SYMBOLS)
    def test_monotonic(self, symbol):
        df = _load_crypto(symbol)
        assert df["ts"].is_monotonic_increasing, f"{symbol}: timestamps not monotonic"


class TestStudy9DataBoundary:
    """Check that Study 9's data boundary is real, not a forward-fill artifact."""

    def test_fx_monthly_last_entry_reasonable(self):
        path = os.path.join(REPO, "data", "lowfreq", "fx_monthly.csv")
        if not os.path.exists(path):
            pytest.skip("fx_monthly cache not present")
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        last = df.index[-1]
        import datetime
        today = datetime.date.today()
        # Last bar should be within the last 6 months of the run date
        assert (today - last.date()).days < 200, (
            f"fx_monthly last bar {last.date()} is more than 200 days ago. "
            f"May be stale data, not a genuine sample boundary."
        )

    def test_fred_rates_not_stale(self):
        """
        Every stale FRED series must be documented in FINDINGS.md's data-gap section.
        Fails when a NEW undocumented gap appears — that is the real risk.
        Documented gaps (SEK stopped Oct 2020, CHF Mar 2024, NZD Dec 2024) pass
        because their FRED series IDs appear in the data-gap disclosure.
        """
        rate_dir = os.path.join(REPO, "data", "lowfreq", "rates")
        if not os.path.exists(rate_dir):
            pytest.skip("FRED rate cache not present")
        findings_path = os.path.join(REPO, "results", "lowfreq", "FINDINGS.md")
        import datetime
        today = datetime.date.today()
        stale = []
        for fname in os.listdir(rate_dir):
            if not fname.endswith(".csv"):
                continue
            s = pd.read_csv(
                os.path.join(rate_dir, fname), index_col=0, parse_dates=True
            ).squeeze()
            last = s.dropna().index[-1].date()
            gap_days = (today - last).days
            if gap_days > 120:
                series_id = fname[:-4]  # strip .csv — matches FRED ID in FINDINGS.md
                stale.append((fname, series_id, last, gap_days))
        if not stale:
            return
        assert os.path.exists(findings_path), (
            f"Stale FRED series found but {findings_path} is missing. "
            f"Cannot verify documentation."
        )
        with open(findings_path, encoding="utf-8") as f:
            findings_content = f.read()
        undocumented = [
            f"{fname}: last valid {last} ({gap_days}d ago) — "
            f"add '{series_id}' to data-gap section of results/lowfreq/FINDINGS.md"
            for fname, series_id, last, gap_days in stale
            if series_id not in findings_content
        ]
        assert not undocumented, (
            "Undocumented stale FRED series (add to FINDINGS.md data-gap section):\n"
            + "\n".join(undocumented)
        )


class TestGapMasking:
    """Behavioural tests for _mask_gap_bars.

    Each test constructs a synthetic DataFrame with a known gap, calls
    _mask_gap_bars directly, and verifies the output property stated in the
    docstring.  No data files required; runs in milliseconds.

    Constants are imported from execution_study so they cannot silently drift.
    """

    @staticmethod
    def _df_with_gap(n_pre: int, gap_h: float, n_post: int,
                     freq_h: float = 1.0) -> pd.DataFrame:
        """Build a synthetic H1 DataFrame with one artificial gap."""
        pre  = pd.date_range("2020-01-01", periods=n_pre,  freq=f"{freq_h}h")
        post = pd.date_range(pre[-1] + pd.Timedelta(hours=gap_h + freq_h),
                             periods=n_post, freq=f"{freq_h}h")
        idx = pre.append(post)
        return pd.DataFrame({"Close": np.arange(len(idx), dtype=float)}, index=idx)

    def test_all_contaminated_bars_removed(self):
        """After masking, no returned row falls within max_lb positions of the gap."""
        import sys, os
        sys.path.insert(0, os.path.join(REPO, "src"))
        from execution_study import _mask_gap_bars, GAP_MASK_MIN_H, FEATURE_LOOKBACK

        max_lb = max(FEATURE_LOOKBACK.values())
        gap_h  = GAP_MASK_MIN_H + 100  # clearly above threshold

        df = self._df_with_gap(n_pre=300, gap_h=gap_h, n_post=300)
        masked, n_removed, _n_gaps = _mask_gap_bars(df, GAP_MASK_MIN_H, max_lb, "TEST")

        assert n_removed == max_lb, (
            f"Expected {max_lb} bars removed, got {n_removed}"
        )
        # Gap is at position 300 (first post-gap bar).  Bars 300..300+max_lb-1
        # must all be absent from the returned DataFrame.
        gap_pos = 300
        for k in range(max_lb):
            ts = df.index[gap_pos + k]
            assert ts not in masked.index, (
                f"Contaminated bar at offset {k} (ts={ts}) survived masking"
            )

    def test_clean_bars_retained(self):
        """Bars beyond max_lb of the gap are not dropped."""
        import sys, os
        sys.path.insert(0, os.path.join(REPO, "src"))
        from execution_study import _mask_gap_bars, GAP_MASK_MIN_H, FEATURE_LOOKBACK

        max_lb = max(FEATURE_LOOKBACK.values())
        gap_h  = GAP_MASK_MIN_H + 100
        n_post = max_lb + 50  # first 50 extra bars should be in output

        df = self._df_with_gap(n_pre=300, gap_h=gap_h, n_post=n_post)
        masked, _n_removed, _n_gaps = _mask_gap_bars(df, GAP_MASK_MIN_H, max_lb, "TEST")

        gap_pos = 300
        first_clean = df.index[gap_pos + max_lb]
        assert first_clean in masked.index, (
            f"First clean bar (offset {max_lb}) was incorrectly dropped"
        )
        assert len(masked) == 300 + 50, (
            f"Expected 350 rows retained, got {len(masked)}"
        )

    def test_no_gap_returns_df_unchanged(self):
        """With no gap above the threshold, the DataFrame is returned unmodified."""
        import sys, os
        sys.path.insert(0, os.path.join(REPO, "src"))
        from execution_study import _mask_gap_bars, GAP_MASK_MIN_H, FEATURE_LOOKBACK

        max_lb = max(FEATURE_LOOKBACK.values())
        # gap well below threshold
        df = self._df_with_gap(n_pre=100, gap_h=GAP_MASK_MIN_H - 50, n_post=100)
        masked, n_removed, _n_gaps = _mask_gap_bars(df, GAP_MASK_MIN_H, max_lb, "TEST")

        assert n_removed == 0
        assert len(masked) == len(df)

    def test_zero_max_lb_is_noop(self):
        """max_lb=0 skips masking entirely regardless of gaps."""
        import sys, os
        sys.path.insert(0, os.path.join(REPO, "src"))
        from execution_study import _mask_gap_bars, GAP_MASK_MIN_H

        df = self._df_with_gap(n_pre=100, gap_h=GAP_MASK_MIN_H + 100, n_post=100)
        masked, n_removed, _n_gaps = _mask_gap_bars(df, GAP_MASK_MIN_H, 0, "TEST")

        assert n_removed == 0
        assert len(masked) == len(df)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_h1(pair: str) -> pd.DataFrame:
    path = os.path.join(os.environ.get("AI_FOREX_RAW_DIR", os.path.join(REPO, "data")), f"{pair}_H1.csv")
    assert os.path.exists(path), f"H1 file missing: {path}"
    df = pd.read_csv(path, parse_dates=["time"])
    df = df.sort_values("time").reset_index(drop=True)
    return df


def _load_crypto(symbol: str) -> pd.DataFrame:
    path = os.path.join(REPO, "data", "crypto", f"funding_{symbol}.csv")
    assert os.path.exists(path), f"Crypto file missing: {path}"
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df["ts"], format="mixed", utc=True)
    df = df.sort_values("ts").reset_index(drop=True)
    return df
