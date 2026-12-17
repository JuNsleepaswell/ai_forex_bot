"""Study 30 data loader: timestamp units, checksum verification, ordering/duplicates, OHLC sanity, gap logging and the holdout hard-fail.  No network."""
import hashlib
import io
import os
import sys
import zipfile

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import study30_data as d  # noqa: E402

DAY = d.MS_PER_DAY


def make_zip(rows, name="X-1d-2024-01.csv", header=False):
    lines = ([",".join(d.COLS)] if header else []) + [",".join(str(x) for x in r) for r in rows]
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(name, "\n".join(lines))
    return b.getvalue()


def row(day_ms, o=100, h=105, l=95, c=102, v=10):
    return [day_ms, o, h, l, c, v, day_ms + DAY - 1, 1000, 5, 1, 1, 0]


T0 = int(pd.Timestamp("2024-01-01").value // 1_000_000)


class TestUnits:
    def test_ms_and_us_normalise_to_same_dates(self):
        a = d.parse_zip(make_zip([row(T0 + i * DAY) for i in range(3)]))
        b = d.parse_zip(make_zip([row((T0 + i * DAY) * 1000) for i in range(3)]))
        assert list(a.index) == list(b.index) == list(pd.date_range("2024-01-01", periods=3))

    def test_mixed_units_in_one_file_fail_loudly(self):
        with pytest.raises(d.DataError, match="mixed"):
            d.parse_zip(make_zip([row(T0), row((T0 + DAY) * 1000)]))

    def test_unknown_magnitude_fails(self):
        with pytest.raises(d.DataError):
            d.to_ms(np.array([12345]))

    def test_misaligned_open_time_fails(self):
        with pytest.raises(d.DataError, match="aligned"):
            d.parse_zip(make_zip([row(T0 + 3600_000)]))

    def test_header_row_accepted(self):
        out = d.parse_zip(make_zip([row(T0)], header=True))
        assert len(out) == 1 and out["close"].iloc[0] == 102.0


class TestChecksum:
    def test_valid_and_invalid(self):
        z = make_zip([row(T0)])
        good = f"{hashlib.sha256(z).hexdigest()}  X-1d-2024-01.zip\n"
        d.verify_zip(z, good, "X-1d-2024-01.zip")
        with pytest.raises(d.DataError, match="MISMATCH"):
            d.verify_zip(z + b"x", good, "X-1d-2024-01.zip")
        with pytest.raises(d.DataError):
            d.verify_zip(z, good, "other.zip")
        with pytest.raises(d.DataError, match="malformed"):
            d.parse_checksum("nonsense", "a.zip")

    def test_download_month_reverifies_files_on_disk(self, tmp_path):
        z = make_zip([row(T0)])
        sub = tmp_path / "BTCUSDT"
        sub.mkdir()
        (sub / "BTCUSDT-1d-2024-01.zip").write_bytes(z)
        (sub / "BTCUSDT-1d-2024-01.zip.CHECKSUM").write_text(f"{hashlib.sha256(z).hexdigest()}  BTCUSDT-1d-2024-01.zip")
        assert d.download_month("BTCUSDT", "2024-01", str(tmp_path)).endswith(".zip")
        (sub / "BTCUSDT-1d-2024-01.zip").write_bytes(z + b"corrupt")
        with pytest.raises(d.DataError, match="MISMATCH"):
            d.download_month("BTCUSDT", "2024-01", str(tmp_path))


def frame(n=10, start="2024-01-01"):
    idx = pd.date_range(start, periods=n)
    return pd.DataFrame({"open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "volume": 10.0}, index=idx)


class TestChecks:
    def test_clean_frame_passes(self):
        d.check_bars(frame())

    def test_duplicates_and_order(self):
        f = frame()
        with pytest.raises(d.DataError, match="duplicate"):
            d.check_bars(pd.concat([f, f.iloc[[0]]]))
        with pytest.raises(d.DataError, match="increasing"):
            d.check_bars(f.iloc[::-1])

    @pytest.mark.parametrize("col,val", [("low", 103.0), ("high", 99.0), ("volume", 0.0), ("open", -1.0), ("close", 120.0)])
    def test_ohlc_sanity(self, col, val):
        f = frame()
        f.iloc[3, f.columns.get_loc(col)] = val
        with pytest.raises(d.DataError):
            d.check_bars(f)

    def test_nan_fails(self):
        f = frame()
        f.iloc[2, 0] = np.nan
        with pytest.raises(d.DataError, match="NaN"):
            d.check_bars(f)


class TestGaps:
    def test_gaps_logged_not_filled(self):
        f = frame(20).drop(pd.to_datetime(["2024-01-05", "2024-01-06", "2024-01-12"]))
        g = d.find_gaps(f)
        assert g["n_missing"].tolist() == [2, 1] and len(f) == 17
        assert d.find_gaps(frame()).empty

    def test_holdout_hard_fail_only_above_three_days(self):
        ok = d.find_gaps(frame(30).drop(pd.date_range("2024-01-10", periods=3)))
        d.check_holdout_gaps(ok, "2024-01-01", "2024-01-30")                         # 3 missing days: allowed
        bad = d.find_gaps(frame(30).drop(pd.date_range("2024-01-10", periods=4)))
        with pytest.raises(d.DataError, match="holdout"):
            d.check_holdout_gaps(bad, "2024-01-01", "2024-01-30")
        d.check_holdout_gaps(bad, "2024-02-01", "2024-03-01")                        # the same gap outside the holdout is only logged

    def test_months(self):
        assert d.months("2017-08", "2017-10") == ["2017-08", "2017-09", "2017-10"]
