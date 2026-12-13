"""Bug #25: a demeaned Sharpe computed on the strategy's OWN returns is 0 by construction.

These tests fail if any demeaned test returns exactly 0.000 for a strategy with a non-zero mean
return, and pin the corrected (instrument-level) definition.
"""
import os
import re
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import lowfreq_carry_momentum as L  # noqa: E402


def _toy(seed=3, n=240):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2000-01-31", periods=n, freq="ME")
    cols = list("ABCD")
    drift = np.array([0.004, -0.002, 0.001, 0.003])
    ret = pd.DataFrame(drift + rng.normal(0, 0.02, (n, 4)), index=idx, columns=cols)
    ci = pd.DataFrame(0.002, index=idx, columns=cols)
    # positions that genuinely time the (noisy) returns: sign of the realised shock plus noise
    shock = ret - drift
    w = pd.DataFrame(np.sign(shock.values + rng.normal(0, 0.02, (n, 4))) * 0.3, index=idx, columns=cols)
    return w, ret, ci, idx


def test_self_demeaning_is_zero_by_construction():
    """Documents the bug: the old method returns 0 for ANY strategy."""
    w, ret, ci, idx = _toy()
    net = L._backtest(w, ret, 2.0, "t", carry_income=ci).dropna()
    assert abs(float(net.mean())) > 1e-4                      # non-zero mean strategy
    assert abs(L._sharpe((net - net.mean()).values)) < 1e-9   # ...yet old demeaned Sharpe == 0


def test_instrument_level_demeaning_is_not_vacuous():
    w, ret, ci, idx = _toy()
    net = L._backtest(w, ret, 2.0, "t", carry_income=ci).dropna()
    assert abs(float(net.mean())) > 1e-4
    out = L.demeaned_instrument_sharpes(w, ret, ci, net.index, 2.0)
    for k in ("primary", "secondary"):
        assert np.isfinite(out[k]) and round(out[k], 3) != 0.0, f"{k} demeaned Sharpe is vacuous"


def test_buy_and_hold_instruments_have_zero_primary_demeaned_sharpe():
    """A constant-exposure strategy has no selection skill: primary demeaned return is ~0 (no cost)."""
    _, ret, ci, idx = _toy()
    w = pd.DataFrame(0.25, index=idx, columns=ret.columns)
    out = L.demeaned_instrument_sharpes(w, ret, ci, idx, 0.0)
    assert abs(out["primary"]) < 1e-6


def test_primary_removes_carry_income_secondary_keeps_it():
    """Pure carry-income strategy (spot zero): secondary stays strongly positive, primary ~0."""
    _, ret, ci, idx = _toy()
    ret = ret * 0.0
    ci = ci * (1 + 0.1 * np.sin(np.arange(len(idx)))[:, None])
    w = pd.DataFrame(0.25, index=idx, columns=ret.columns)
    out = L.demeaned_instrument_sharpes(w, ret, ci, idx, 0.0)
    assert out["secondary"] > 1.0 and abs(out["primary"]) < 1e-6


def test_gate_threshold_unchanged():
    assert L.GATE_E91_DEMEAN == 0.2


def test_no_self_demeaning_left_in_sources():
    pat = re.compile(r"_sharpe\(\s*\(?\s*(valid\w*|fvalid)\s*-\s*(float\()?\s*\1\.mean\(\)")
    for f in ("lowfreq_carry_momentum.py", "carry_crash_filter.py"):
        src = open(os.path.join(REPO, "src", f), encoding="utf-8").read()
        assert not pat.search(src), f"{f} still demeans the strategy's own series"
        assert "demeaned      = valid - mean_ret" not in src


def _published_demeaned_values():
    vals = []
    p = os.path.join(REPO, "results", "carry_filter", "FINDINGS.md")
    if not os.path.exists(p):
        pytest.skip("carry_filter FINDINGS missing")
    for ln in open(p, encoding="utf-8"):
        if ln.startswith("|") and "FAILS" in ln or ln.startswith("|") and "PASSES" in ln:
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            sharpe, dm = float(cells[1]), cells[6]
            vals.append((cells[0], sharpe, dm))
    return vals


def test_published_demeaned_sharpes_are_not_exactly_zero():
    rows = _published_demeaned_values()
    assert rows
    for name, sharpe, dm in rows:
        if abs(sharpe) > 0.05:
            assert dm.lstrip("+-") != "0.000", f"{name}: demeaned Sharpe {dm} with net Sharpe {sharpe}"
    lf = open(os.path.join(REPO, "results", "lowfreq", "FINDINGS.md"), encoding="utf-8").read()
    m = re.search(r"Demeaned Sharpe ([+-]\d\.\d+)", lf)
    assert m and m.group(1).lstrip("+-") != "0.000"
