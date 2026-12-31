"""Pure-function tests for the F1 trade-inspection helpers (no data files, no network)."""
import os
import sys

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import trade_inspection as TI  # noqa: E402


def row(**kw):
    base = {"time": pd.Timestamp("2026-01-05"), "symbol": "EURUSD", "direction": "long", "entry": 1.1, "sl": 1.09, "tp": 1.12, "exit": 1.12, "exit_time": pd.Timestamp("2026-01-07"),
            "strategy": "S1", "id": 1, "net_pips": 12.345, "reason": "TP"}
    base.update(kw)
    return base


def test_mt5_csv_columns_time_format_and_digits(tmp_path):
    df = TI.mt5_frame([row(), row(symbol="USDJPY", entry=150.1234, sl=0.0, tp=0.0, exit=151.5, strategy="S3", id=2, net_pips=-3.0, reason="time")])
    p = tmp_path / "t.csv"
    TI.write_mt5_csv(df, str(p))
    lines = p.read_text().splitlines()
    assert lines[0] == "time,symbol,direction,entry,sl,tp,exit,exit_time,strategy,id,net_pips,reason"
    assert lines[1] == "2026.01.05 00:00,EURUSD,long,1.10000,1.09000,1.12000,1.12000,2026.01.07 00:00,S1,1,12.35,TP"
    assert lines[2] == "2026.01.05 00:00,USDJPY,long,150.123,0.000,0.000,151.500,2026.01.07 00:00,S3,2,-3.00,time"


def test_checks_count_mismatches_and_report():
    c = TI.Checks("t")
    assert c.eq("a", 1.0, 1.0) and not c.eq("b", 1.0, 1.1)
    txt = c.text()
    assert "MISMATCH" in txt and "1 of 2 checks match" in txt and c.bad == 1


def test_plain_text_unit_and_bp_frame():
    df = pd.DataFrame({"gross_bp": [10.0, -5.0, -6.0], "cost_bp": [1.0] * 3, "financing_bp": [0.0] * 3, "net_bp": [9.0, -6.0, -7.0], "symbol": ["EURUSD"] * 3,
                       "open_time_server": pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03"]), "open_sort": pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03"]),
                       "close_sort": pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03"])})
    s = TI.plain_stats(TI.bp_frame(df, "gross_bp", "cost_bp", "financing_bp", "net_bp"))
    assert s["n"] == 3 and s["longest_losing_streak"] == 2 and abs(s["win_rate"] - 1 / 3) < 1e-12
    txt = TI.plain_text("x", s, False, unit="bp")
    assert "bp" in txt and "pips" not in txt
