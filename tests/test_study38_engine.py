"""Study 38 engine tests on SYNTHETIC bars only (no real price is read)."""
import datetime as dt
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import study38_flow as F  # noqa: E402

T = pd.Timestamp


def bars(rows, start="2024-03-04 09:00", freq="h"):
    idx = pd.date_range(start, periods=len(rows), freq=freq)
    df = pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"], index=idx)
    return F.bars_from(df)


def test_utc_to_server_and_london():
    assert F.utc_to_server("2024-01-10 23:00") == T("2024-01-11 01:00")            # winter UTC+2
    assert F.utc_to_server("2024-07-10 23:00") == T("2024-07-11 02:00")            # summer UTC+3
    assert F.london_to_server("2024-07-10 07:00") == T("2024-07-10 09:00")
    assert F.utc_to_server("2024-03-31 00:30") == T("2024-03-31 02:30") and F.utc_to_server("2024-03-31 01:30") == T("2024-03-31 04:30")     # switch at 01:00 UTC


def test_commission_pips_uses_entry_price():
    assert F.commission_pips("EURUSD", 1.1) == pytest.approx(0.4) and F.commission_pips("GBPUSD", 1.3) == pytest.approx(0.4)
    assert F.commission_pips("USDJPY", 150.0) == pytest.approx(0.6) and F.commission_pips("USDJPY", 100.0) == pytest.approx(0.4)


def test_simulate_long_target_free_exit_and_costs():
    b = bars([[1.1000, 1.1010, 1.0995, 1.1005], [1.1005, 1.1020, 1.1000, 1.1015], [1.1015, 1.1030, 1.1010, 1.1020]])
    r, why = F.simulate(b, T("2024-03-04 09:00"), T("2024-03-04 11:00"), +1, 0.0060, "EURUSD", 1.0)
    assert why is None and r["gross"] == pytest.approx(15.0) and r["cost"] == pytest.approx(0.1 + 0.4) and r["reason"] == "time"


def test_simulate_stop_fill_worse_of_stop_and_open_and_short():
    b = bars([[1.1000, 1.1005, 1.0990, 1.1000], [1.0930, 1.0940, 1.0920, 1.0930], [1.0930, 1.0940, 1.0920, 1.0930]])
    r, _ = F.simulate(b, T("2024-03-04 09:00"), T("2024-03-04 11:00"), +1, 0.0060, "EURUSD", 1.0)       # bar 2 gaps through the stop 1.0940 -> fill at the open 1.0930
    assert r["reason"] == "stop" and r["exit"] == pytest.approx(1.0930) and r["gross"] == pytest.approx(-70.0)
    s, _ = F.simulate(b, T("2024-03-04 09:00"), T("2024-03-04 11:00"), -1, None, "EURUSD", 1.0)
    assert s["reason"] == "time" and s["gross"] == pytest.approx(70.0)


def test_simulate_drops_missing_bar_and_midnight_crossing():
    b = bars([[1.1, 1.1, 1.1, 1.1]] * 3)
    assert F.simulate(b, T("2024-03-04 09:00"), T("2024-03-04 12:00"), 1, None, "EURUSD", 1.0)[1] == "missing_bar"
    assert F.simulate(b, T("2024-03-04 23:00"), T("2024-03-05 00:00"), 1, None, "EURUSD", 1.0)[1] == "crosses_server_midnight"


def test_shift_grid_excludes_zero_and_midnight_crossings():
    ev = lambda a, z: [{"t0": T(f"2024-03-04 {a}"), "t1": T(f"2024-03-04 {z}")}]  # noqa: E731
    g = F.shift_grid(ev("09:00", "15:00"), 60)
    assert 0 not in g and min(g) == -9 * 60 and max(g) == 8 * 60 and len(g) == 17
    g = F.shift_grid(ev("15:00", "23:00"), 60)
    assert len(g) == 15 and max(g) == -60
    g = F.shift_grid(ev("17:00", "19:30"), 15)
    assert len(g) == 85 and min(g) == -17 * 60 and max(g) == 17 * 15


def test_holm_and_bootstrap():
    h = F.holm({"a": 0.01, "b": 0.02, "c": 0.04, "d": 0.5, "e": 1.0})
    assert h["a"] == pytest.approx(0.05) and h["b"] == pytest.approx(0.08) and h["c"] == pytest.approx(0.12) and h["e"] == 1.0
    rng = np.random.default_rng(1)
    x = rng.normal(0.5, 1.0, 600)
    wk = np.repeat(np.arange(120), 5)
    r = F.boot_mean(x, wk, draws=2000)
    assert r["mean"] == pytest.approx(x.mean()) and r["p"] < 0.01
    z = F.boot_mean(rng.normal(0, 1.0, 600), wk, draws=2000)
    assert z["p"] > 0.05


def test_events_a_windows_and_c_legs():
    ev = F.events_a("A1", [dt.date(2024, 1, 11)])[0]
    assert ev["t0"] == T("2024-01-11 01:00") and ev["t1"] == T("2024-01-11 03:00") and ev["d"] == 1
    ev = F.events_a("A2", [dt.date(2024, 7, 11)])[0]
    assert ev["t0"] == T("2024-07-11 04:00") and ev["t1"] == T("2024-07-11 04:30") and ev["d"] == -1
    c = F.events_c([dt.date(2024, 1, 10)])
    assert len(c) == 4 and c[0]["d"] == -1 and c[1]["d"] == +1 and c[1]["t1"] == T("2024-01-10 19:30") and F.events_c([dt.date(2024, 1, 10)], True)[1]["t1"] == T("2024-01-10 19:00")


def test_pinned_data_loads_and_is_corrected_if_present():
    if not os.path.exists(os.path.join(F.sharing_dir(), "EURUSD_H1.csv")):
        pytest.skip("sharing folder not present")
    b = F.load_bars("EURUSD_H1.csv")
    assert b.df.index[0] < pd.Timestamp("2010-02-01") and len(b.ix) > 90_000
