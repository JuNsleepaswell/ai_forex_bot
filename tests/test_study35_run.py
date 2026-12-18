"""Study 35 gate statistics and trade construction on SYNTHETIC data only (no real price is read)."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import study35_cb_llm as C  # noqa: E402
import study35_run as R  # noqa: E402


def mk(bank, correct, net, alt, base_correct=None, direction=1):
    return {"bank": bank, "pair": C.PAIR[bank], "correct": correct, "net_bp": net, "net_alt_bp": alt, "base_correct": base_correct, "direction": direction, "carry_missing": False, "p_hawkish": 0.6,
            "label": "hawkish", "gross": 0.001, "net": 0.0009}


def test_acc_p_extremes():
    assert R.stats_acc([1.0] * 80)["p"] < 0.001
    assert R.stats_acc([1.0, 0.0] * 40)["p"] > 0.4
    assert R.stats_acc([0.0] * 80)["p"] > 0.99


def test_holm_two_horizons():
    r = R.holm2({1: 0.02, 5: 0.04})
    assert r[1]["pass"] and r[5]["pass"]
    r = R.holm2({1: 0.03, 5: 0.04})
    assert not r[1]["pass"] and not r[5]["pass"]          # smallest p 0.03 >= 0.025 fails and stops the sequence
    r = R.holm2({1: 0.01, 5: 0.06})
    assert r[1]["pass"] and not r[5]["pass"]


def test_null_keeps_class_counts_and_constant_returns():
    banks = ["A"] * 30 + ["B"] * 30
    d = np.array([1] * 20 + [-1] * 10 + [1] * 5 + [-1] * 25)
    net = np.full(60, 3.0)
    m, a = R.label_null(banks, d, np.ones(60), net, net, draws=50)
    assert np.allclose(m, 3.0)                              # same return either way -> permutation changes nothing
    m, a = R.label_null(banks, d, np.ones(60), np.full(60, 5.0), np.full(60, -5.0), draws=200)
    assert m.min() >= -5 and m.max() <= 5 and abs(a.mean() - 0.5) < 0.2
    # all labels identical inside a bank -> the permutation is the identity -> null equals the observed value
    d2 = np.ones(60, int)
    m2, a2 = R.label_null(banks, d2, np.ones(60), np.full(60, 5.0), np.full(60, -5.0), draws=20)
    assert np.allclose(m2, 5.0) and np.allclose(a2, 1.0)


def _planted(n=130, skill=True, base_wrong=True):
    rng = np.random.default_rng(1)
    banks = list(C.BANKS)
    tr = []
    for i in range(n):
        b = banks[i % 6]
        ok = True if skill else bool(rng.random() < 0.5)
        net = (20.0 if ok else -20.0) + (0 if skill else rng.normal(0, 5))
        bc = (not ok) if (base_wrong and i % 2 == 0) else None
        tr.append(mk(b, ok, net, -net, bc, direction=1 if rng.random() < 0.5 else -1))
    return tr


def test_verdict_confirmed_not_confirmed_killed_not_evaluable():
    perfect = _planted()
    # G4: with a perfect, direction-balanced labeller the null mean is about 0 while the observed is +20 -> pass
    res = R.evaluate_set({1: perfect, 5: perfect})
    assert res["verdict"] == "CONFIRMED" and set(res["all_four_at"]) == {1, 5}
    # same accuracy but the baseline is never wrong -> G2 NOT EVALUABLE or fail -> NOT CONFIRMED
    nob = _planted(base_wrong=False)
    res = R.evaluate_set({1: nob, 5: nob})
    assert res["verdict"] == "NOT CONFIRMED" and not res["per_horizon"][1]["G2"]["pass"]
    noskill = [mk(t["bank"], t["correct"], -5.0, 5.0, None, t["direction"]) for t in _planted(skill=False)]
    for t, c in zip(noskill, np.random.default_rng(2).random(len(noskill)) < 0.3):
        t["correct"] = bool(c)
    assert R.evaluate_set({1: noskill, 5: noskill})["verdict"] == "KILLED"
    few = perfect[:C.MIN_TRADES - 1]
    res = R.evaluate_set({1: few, 5: few})
    assert res["verdict"] == "KILLED" and not res["per_horizon"][1]["evaluable"] and res["per_horizon"][1]["G1"]["p"] == 1.0


def test_g2_needs_25_common_events():
    tr = _planted(base_wrong=False)
    for i, t in enumerate(tr):
        t["base_correct"] = False if i < 24 else None        # 24 common events -> G2 not evaluable
    g2 = R.evaluate_horizon(tr)["G2"]
    assert g2["evaluable"] is False and g2["pass"] is False
    for i, t in enumerate(tr):
        t["base_correct"] = False if i < 25 else None
    assert R.evaluate_horizon(tr)["G2"]["evaluable"] is True


def test_build_trades_toy():
    dates = np.arange(np.datetime64("2025-01-01"), np.datetime64("2025-02-15"), dtype="datetime64[D]")
    opens = 1.0 + 0.001 * np.arange(len(dates))                # rises 0.001 per bar
    frames = {p: (dates, opens) for p in set(C.PAIR.values())}

    def carry_fn(pair, date): return (0.0, False)
    carry_fn.markup = 0.0
    cost_fn = lambda pair, entry: (0.0003, 0.0001, 0.0002)     # noqa: E731
    ev = [{"bank": "ECB", "date": "2025-01-10", "binary": "hawkish", "binary_p_hawkish": "0.7"}, {"bank": "Fed", "date": "2025-01-10", "binary": "hawkish", "binary_p_hawkish": "0.7"}]
    tr = R.build_trades(ev, {("ECB", "2025-01-10"): "hold", ("Fed", "2025-01-10"): "hike"}, frames, carry_fn, cost_fn)
    e, f = tr[1]
    assert e["direction"] == 1 and abs(e["gross"] - 0.001) < 1e-12 and abs(e["net"] - (0.001 - 0.0003)) < 1e-12
    assert abs(e["net_alt_bp"] - 1e4 * (-0.001 - 0.0003) / e["entry"]) < 1e-9          # opposite direction: loses the move and still pays the cost
    assert e["base_correct"] is None and e["entry_date"] == "2025-01-11"
    assert f["direction"] == -1 and f["correct"] is False and f["base_correct"] is False   # Fed hawkish is a SELL of EURUSD, price rose; hike baseline is the same trade
    assert tr[5][0]["days_held"] == 6


def test_run_refuses_second_open(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "RES", str(tmp_path))
    (tmp_path / "gates.json").write_text("{}")
    with pytest.raises(SystemExit):
        R.run()
