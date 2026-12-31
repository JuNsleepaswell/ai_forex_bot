"""Pure-function tests for the S1 bias audit and the (not yet run) swap sensitivity.  No data files."""
import json
import os
import sys

import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import s1_bias_audit as A  # noqa: E402
import s1_swap_sensitivity as W  # noqa: E402


def day(o, h, l):
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": o})


def test_classify_long_target_first_then_stop():
    d = day([1.0, 1.0], [1.05, 1.0], [0.999, 0.90])          # bar 0 reaches the target 1.04 only; bar 1 reaches the stop 0.95
    assert A.classify_day(d, 1, 0.95, 1.04)[0] == "tp_first"


def test_classify_long_stop_first_and_same_bar_and_short():
    assert A.classify_day(day([1.0, 1.0], [1.0, 1.05], [0.90, 0.999]), 1, 0.95, 1.04)[0] == "sl_first"
    assert A.classify_day(day([1.0], [1.05], [0.90]), 1, 0.95, 1.04)[0] == "same_h1_bar"
    assert A.classify_day(day([1.0, 1.0], [1.0, 1.06], [0.95, 0.99]), -1, 1.05, 0.96)[0] == "tp_first"
    assert A.classify_day(day([1.0], [1.0], [0.99]), 1, 0.95, 1.04)[0] == "no_touch"
    assert A.classify_day(day([], [], []), 1, 0.95, 1.04)[0] == "no_h1"


def test_flip_fill_is_better_of_target_and_open():
    assert A.flip_fill(1, 1.04, 1.06) == 1.06 and A.flip_fill(1, 1.04, 1.02) == 1.04
    assert A.flip_fill(-1, 0.96, 0.94) == 0.94 and A.flip_fill(-1, 0.96, 0.98) == 0.96


def test_d1_boundary_shift_moves_bars():
    idx = pd.date_range("2020-01-06 00:00", periods=24 * 5, freq="h")           # Mon-Fri
    h1 = pd.DataFrame({"Open": range(len(idx)), "High": range(len(idx)), "Low": range(len(idx)), "Close": range(len(idx))}, index=idx, dtype=float)
    a, b = A.d1_from_h1(h1, 0), A.d1_from_h1(h1, 1)
    assert a["Open"].iloc[0] == 24.0 and b["Open"].iloc[0] == 25.0              # shifted days run label 01:00 .. next 00:00


def test_nights_weekend_and_wednesday():
    assert W.nights("2027-01-04", "2027-01-05") == 1                            # Mon -> Tue: one night
    assert W.nights("2027-01-06", "2027-01-07") == 3                            # Wed night counts triple
    assert W.nights("2027-01-08", "2027-01-11") == 1                            # Fri -> Mon: Fri night 1, Sat / Sun 0
    assert W.nights("2027-01-04", "2027-01-04") == 0


def _samples(n_days, mode=1, pairs=("EURUSD",)):
    rows = [{"symbol": p, "server_time": str(d), "swap_long": -5.0, "swap_short": 1.0, "swap_mode": mode, "swap_rollover3days": 3} for p in pairs for d in pd.date_range("2027-01-04", periods=n_days)]
    return pd.DataFrame(rows).assign(date=lambda x: pd.to_datetime(x["server_time"].str[:10]))


def test_refuses_until_three_months_and_enough_samples():
    assert W.check_enough(_samples(30), ["EURUSD"])                             # 29-day span
    assert W.check_enough(_samples(120), ["EURUSD", "GBPUSD"])                  # GBPUSD has no samples
    assert W.check_enough(_samples(120, mode=2), ["EURUSD"])                    # unsupported units
    assert W.check_enough(_samples(120), ["EURUSD"]) == []
    assert W.check_enough(pd.DataFrame(), ["EURUSD"])


def test_read_swap_samples_and_median(tmp_path):
    p = tmp_path / "l.jsonl"
    recs = [{"kind": "SWAP_SAMPLE", "payload": {"symbol": "EURUSD", "server_time": f"2027-01-0{i} 01:00:20", "swap_long": float(i), "swap_short": -1.0, "swap_mode": 1, "swap_rollover3days": 3}} for i in (4, 5, 6)]
    recs.append({"kind": "SIGNAL", "payload": {}})
    p.write_text("\n".join(json.dumps(r) for r in recs))
    df = W.read_swap_samples([str(p)])
    assert len(df) == 3 and W.broker_swap(df)["EURUSD"]["long"] == 5.0


def test_rebook_uses_directional_swap_and_nights():
    tr = pd.DataFrame({"ticker": ["EURUSD", "EURUSD"], "d": [1, -1], "entry_date": pd.to_datetime(["2027-01-04"] * 2), "exit_date": pd.to_datetime(["2027-01-05"] * 2),
                       "gross": [0.0, 0.0], "sc": [0.0, 0.0], "sd": [0.01, 0.01]})
    r = W.rebook(tr, {"EURUSD": {"long": -10.0, "short": 4.0}}, {"EURUSD": 1e-5})
    assert r.tolist() == pytest.approx([-10.0 * 1e-5 / 0.01, 4.0 * 1e-5 / 0.01])
