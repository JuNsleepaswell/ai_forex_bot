"""Study 36 engine and gate statistics on SYNTHETIC data only (no real price is read)."""
import os
import sys

import json

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import study36_fomc_drift as C  # noqa: E402
import study36_run as R  # noqa: E402


def test_direction_hawkish_is_long_usd():
    assert C.direction("EURUSD", 1) == -1 and C.direction("USDJPY", 1) == +1
    assert C.direction("EURUSD", -1) == +1 and C.direction("USDJPY", -1) == -1
    with pytest.raises(ValueError):
        C.direction("EURUSD", 0)


DATES = np.arange(np.datetime64("2025-01-01"), np.datetime64("2025-03-01"), dtype="datetime64[D]")


def frames(slope_eur=0.001, slope_jpy=0.1):
    return {"EURUSD": (DATES, 1.0 + slope_eur * np.arange(len(DATES))), "USDJPY": (DATES, 150.0 + slope_jpy * np.arange(len(DATES)))}


def carry(pair, date): return (0.0, False)


carry.markup = 0.0


def cost(pair, entry): return (0.0003 if pair == "EURUSD" else 0.03, 0.0001 if pair == "EURUSD" else 0.01, 0.0002 if pair == "EURUSD" else 0.02)


def test_trade_toy_hand_computed():
    f = frames()
    d, o = f["EURUSD"]
    t = C.trade("EURUSD", 1, "2025-01-10", 1, d, o, 0.0001, 0.0002, 0.0, 0.0)          # hawkish: SHORT EURUSD while price rises
    assert t["entry_date"] == "2025-01-11" and t["exit_date"] == "2025-01-12" and t["direction"] == -1
    assert abs(t["gross"] + 0.001) < 1e-12 and t["correct"] is False and abs(t["net"] - (-0.001 - 0.0003)) < 1e-12
    d, o = f["USDJPY"]
    t = C.trade("USDJPY", 1, "2025-01-10", 1, d, o, 0.01, 0.02, 0.0, 0.0)               # hawkish: LONG USDJPY while price rises
    assert t["direction"] == 1 and abs(t["gross"] - 0.1) < 1e-9 and t["correct"] is True and abs(t["net_bp"] - 1e4 * (0.1 - 0.03) / t["entry"]) < 1e-9


def test_weekend_fall_through_data_end_and_swap():
    d = np.array(["2025-01-09", "2025-01-10", "2025-01-13", "2025-01-14", "2025-01-15", "2025-01-16", "2025-01-17", "2025-01-20"], dtype="datetime64[D]")
    o = np.array([1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7])
    t = C.trade("EURUSD", -1, "2025-01-10", 1, d, o, 0.0, 0.0, 0.0, 0.0)                # decision on Friday -> entry Monday 13th
    assert t["entry_date"] == "2025-01-13" and t["exit_date"] == "2025-01-14" and t["days_held"] == 2
    assert C.trade("EURUSD", 1, "2025-01-17", 1, d, o, 0, 0, 0, 0) is None             # data end
    t = C.trade("USDJPY", 1, "2025-01-10", 1, d, o, 0.0, 0.0, 3.65, 0.0)                # long USDJPY, carry +3.65 % pa, 2 days: credit
    assert abs(t["fin"] - 3.65 / 100 * 2 / 365 * 1.2) < 1e-12 and t["fin"] > 0
    t = C.trade("EURUSD", 1, "2025-01-10", 1, d, o, 0.0, 0.0, 3.65, 0.5)                # short EURUSD pays: -(3.65 + 0.5) % pa
    assert t["fin"] < 0 and abs(t["fin"] - (-3.65 - 0.5) / 100 * 2 / 365 * 1.2) < 1e-12


def test_build_trades_clusters_exclusions_placebo():
    ev = [{"date": "2025-01-10", "ME": "0.05", "STMT": "0.0", "unscheduled": "0"}, {"date": "2025-01-20", "ME": "-0.04", "STMT": "-0.01", "unscheduled": "1"},
          {"date": "2025-01-25", "ME": "0", "STMT": "0", "unscheduled": "0"}, {"date": "2025-02-26", "ME": "0.03", "STMT": "0.03", "unscheduled": "0"}]   # last one has no 5-day hold
    tr, used, excl = R.build_trades(ev, frames(), carry, cost)
    assert used == 2 and excl == 1 and len(tr[1]) == 4 and len(tr[5]) == 4          # two events x two pairs
    assert len({t["event"] for t in tr[1]}) == 2
    hk = [t for t in tr[1] if t["decision_date"] == "2025-01-10" and t["pair"] == "EURUSD"][0]
    dv = [t for t in tr[1] if t["decision_date"] == "2025-01-20" and t["pair"] == "EURUSD"][0]
    assert hk["direction"] == -1 and dv["direction"] == +1                          # hawkish short, dovish long EURUSD
    assert abs(hk["placebo_bp"] - hk["net_bp"]) < 1e-9                              # on a hawkish event the strategy equals the placebo
    assert abs(dv["placebo_bp"] - dv["net_alt_bp"]) < 1e-9 and dv["placebo_bp"] != dv["net_bp"]
    tr2, u2, _ = R.build_trades(ev, frames(), carry, cost, col="STMT")              # STMT: the zero events drop out
    assert u2 == 1


def trades(n_events, ok_fn, net_fn, half_fn=lambda i: i % 2, sign_fn=lambda i: 1 if i % 2 == 0 else -1):
    out = []
    for i in range(n_events):
        for p in R.PAIRS:
            ok = ok_fn(i)
            net = net_fn(i, ok)
            out.append({"event": i, "pair": p, "correct": ok, "net_bp": net, "net_alt_bp": -net, "placebo_bp": net if sign_fn(i) == 1 else -net, "placebo_gross": 0.001, "entry": 1.0, "sign": sign_fn(i),
                        "half": half_fn(i), "decision_date": "d%d" % i, "unscheduled": "0", "gross": 0.001, "net": 0.0001})
    return out


def test_evaluable_threshold_and_event_cluster():
    few = trades(49, lambda i: True, lambda i, ok: 5.0)                             # 98 trades < 100
    assert R.evaluate_set({1: few, 5: few})["verdict"] == "KILLED" and not R.evaluate_horizon(few)["evaluable"]
    enough = trades(50, lambda i: True, lambda i, ok: 5.0)
    assert R.evaluate_horizon(enough)["evaluable"]
    g1 = R.evaluate_horizon(enough)["G1"]
    assert g1["n_events"] == 50 and g1["n_trades"] == 100                           # 100 trades but 50 clusters


def test_verdicts_confirmed_not_confirmed_killed():
    perfect = trades(90, lambda i: True, lambda i, ok: 20.0)
    res = R.evaluate_set({1: perfect, 5: perfect})
    assert res["verdict"] == "CONFIRMED" and set(res["all_five_at"]) == {1, 5}
    # accuracy fine but one half loses -> G5 fails -> NOT CONFIRMED
    split = trades(90, lambda i: True, lambda i, ok: 20.0 if i % 2 == 0 else 19.0)
    split = [dict(t, net_bp=(t["net_bp"] if t["half"] == 0 else -1.0), net_alt_bp=-(t["net_bp"] if t["half"] == 0 else -1.0)) for t in split]
    r = R.evaluate_set({1: split, 5: split})
    assert not r["per_horizon"][1]["G5"]["pass"] and r["verdict"] == "NOT CONFIRMED"
    rng = np.random.default_rng(3)
    bad = trades(90, lambda i: bool(rng.random() < 0.3), lambda i, ok: -5.0)
    assert R.evaluate_set({1: bad, 5: bad})["verdict"] == "KILLED"


def test_g5_needs_both_halves_with_enough_trades():
    t = trades(60, lambda i: True, lambda i, ok: 5.0, half_fn=lambda i: 0 if i < 55 else 1)    # second half: 5 events = 10 trades < 40
    assert R.evaluate_horizon(t)["G5"]["pass"] is False


def test_g2_pairs_by_event_and_fails_when_equal_to_placebo():
    always = trades(90, lambda i: True, lambda i, ok: 10.0, sign_fn=lambda i: 1)    # all hawkish: strategy == placebo
    g2 = R.stats_paired(always)
    assert abs(g2["diff"]) < 1e-12 and g2["n_events"] == 90
    assert R.evaluate_horizon(always)["G2"]["pass"] is False


def test_sign_null_keeps_counts_and_is_constant_when_all_signs_equal():
    t = trades(40, lambda i: True, lambda i, ok: 3.0, sign_fn=lambda i: 1)
    m, a = R.sign_null(t, draws=30)
    assert np.allclose(m, 3.0) and np.allclose(a, 1.0)                              # identical signs: permutation changes nothing
    t = trades(40, lambda i: True, lambda i, ok: 3.0)
    m, a = R.sign_null(t, draws=300)
    assert -3.0 <= m.min() and m.max() <= 3.0 and abs(m.mean()) < 1.0 and abs(a.mean() - 0.5) < 0.1


def test_holm_and_reaction_table():
    r = R.holm2({1: 0.02, 5: 0.04}); assert r[1]["pass"] and r[5]["pass"]
    r = R.holm2({1: 0.03, 5: 0.04}); assert not r[1]["pass"] and not r[5]["pass"]
    tr = {1: trades(4, lambda i: True, lambda i, ok: 1.0, sign_fn=lambda i: 1)}
    fx = {"d0": (-0.2, 0.3), "d1": (0.2, -0.3), "d2": (0.1, 0.1), "d3": (-0.1, 0.05)}     # USD reaction = -EURUSD + USDJPY: d0 +0.5, d1 -0.5, d2 0, d3 +0.15
    out = R.reaction_table(tr, fx)[1]
    assert out["events_with_reaction"] == 4 and out["me_sign_agrees_with_usd_reaction"] == 2              # d0 and d3 (hawkish sign, USD up)
    assert out["events_scored_for_continuation"] == 3 and out["drift_continues_reaction"] == 2             # placebo drift is positive everywhere: continues d0 and d3, not d1 (USD fell)


def test_report_renders_and_registry_updates_on_synthetic_results(tmp_path, monkeypatch):
    import study36_report as P
    rng = np.random.default_rng(5)
    tr = {h: trades(90, lambda i: bool(rng.random() < 0.55), lambda i, ok: 4.0 if ok else -3.0, half_fn=lambda i: 0 if i < 50 else 1) for h in C.HORIZONS}
    for h in C.HORIZONS:
        for t in tr[h]:
            t.update(pair=t["pair"], entry=1.0, gross=0.001 if t["correct"] else -0.001)
    res = R.evaluate_set(tr)
    res.update({"events_in_set": 90, "events_used": 90, "events_excluded_no_5d_hold": 0, "col": "ME", "carry_missing": {1: 0, 5: 0}})
    for k in ("pair", "half", "unscheduled"):
        res["by_" + k] = {h: R.breakdown(tr[h], k) for h in C.HORIZONS}
    res["reaction"] = R.reaction_table(tr, {})
    o = json.loads(json.dumps({"commit": "abc", "events_sha256": "0" * 64, "source_index_sha256": "1" * 64, "sets": {"primary_ME": res, "stmt_report_only": res, "abs_me_ge_1bp_report_only": res}}, default=lambda x: x.item() if hasattr(x, "item") else str(x)))
    md = P.render(o)
    assert "Verdict" in md and md.count("| G5 |") == 6 and "SF Fed Working Paper 2025-30" in md and "n/a" not in md.split("## Report-only")[0]
    reg = tmp_path / "results"; reg.mkdir()
    src = open(os.path.join(R.REPO, "results", "gate_registry.csv"), "rb").read()
    (reg / "gate_registry.csv").write_bytes(src)
    monkeypatch.setattr(P, "REPO", str(tmp_path))
    P.update_registry(o)
    rows = [ln for ln in (reg / "gate_registry.csv").read_bytes().decode().split("\r\n") if ln.startswith('"Study 36')]
    assert len(rows) == 10 and all("; RESULT " in r for r in rows)


def test_run_refuses_second_open(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "RES", str(tmp_path))
    (tmp_path / "gates.json").write_text("{}")
    with pytest.raises(SystemExit):
        R.run()
