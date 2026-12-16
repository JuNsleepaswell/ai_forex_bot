"""Startup guard for every order-placing script in src/: explicit flag, account type + server printed first (never the login), non-demo accounts need the
stacking audit (MAX_POSITIONS_PER_SYMBOL enforced), and the position limit itself."""
import glob
import os
import subprocess
import sys
from types import SimpleNamespace as NS

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")
sys.path.insert(0, SRC)
sys.path.insert(0, os.path.join(REPO, "tests"))
import live_guard as g  # noqa: E402

OLD_TRADERS = sorted(os.path.basename(p) for p in glob.glob(os.path.join(SRC, "10_live_trader*.py")))
AUDITED = ("live_audusd_xgb.py", "execution_live_study.py")


def acct(mode, server="Some-Server", login=123456789):
    return NS(account_info=lambda: NS(trade_mode=mode, server=server, login=login))


class TestFlag:
    def test_consume_removes_the_flag(self):
        argv = ["x.py", "--a", g.FLAG, "--b"]
        assert g.consume_flag(argv) is True and argv == ["x.py", "--a", "--b"]
        assert g.consume_flag(argv) is False

    def test_require_flag_refuses_without_it(self):
        with pytest.raises(SystemExit) as e:
            g.require_flag("src/some_trader.py", ["some_trader.py"])
        assert g.FLAG in str(e.value)
        g.require_flag("src/some_trader.py", ["some_trader.py", g.FLAG])        # no exception


class TestAccountAndAudit:
    def test_kind_and_server_never_the_login(self, capsys):
        for mode, name in ((0, "DEMO"), (1, "CONTEST"), (2, "REAL")):
            assert g.account_kind(acct(mode, "Srv-A")) == (name, "Srv-A")
        g.startup_guard(acct(0, "Srv-A", login=987654321), "x/trader.py")
        out = capsys.readouterr().out
        assert "DEMO" in out and "Srv-A" in out and "987654321" not in out

    def test_account_type_is_printed_before_any_refusal(self, tmp_path, capsys):
        script = tmp_path / "old.py"
        script.write_text("print('no limit here')\n")
        with pytest.raises(SystemExit):
            g.startup_guard(acct(2, "Live-Srv"), str(script))
        out = capsys.readouterr().out
        assert "account type REAL" in out and "Live-Srv" in out                 # printed first, then the refusal

    def test_non_demo_without_audit_is_refused_and_with_audit_allowed(self, tmp_path):
        bad = tmp_path / "bad.py"
        bad.write_text("MAX_POSITIONS_PER_SYMBOL = 1\n")                         # constant but never enforced
        good = tmp_path / "good.py"
        good.write_text("import live_guard\nMAX_POSITIONS_PER_SYMBOL = live_guard.MAX_POSITIONS_PER_SYMBOL\n"
                        "def f(m):\n    return live_guard.position_slot_free(m, 'EURUSD', 1)\n")
        ok, why = g.stacking_audit(str(bad))
        assert not ok and any("position_slot_free" in w for w in why)
        assert g.stacking_audit(str(good))[0] is True
        with pytest.raises(SystemExit):
            g.startup_guard(acct(2), str(bad))
        assert g.startup_guard(acct(2), str(good)) == "REAL"
        assert g.startup_guard(acct(1), str(good)) == "CONTEST"

    def test_demo_runs_without_the_audit(self, tmp_path):
        old = tmp_path / "old.py"
        old.write_text("x = 1\n")
        assert g.startup_guard(acct(0), str(old)) == "DEMO"

    def test_unknown_account_is_not_demo(self, tmp_path):
        old = tmp_path / "old.py"
        old.write_text("x = 1\n")
        with pytest.raises(SystemExit):
            g.startup_guard(NS(account_info=lambda: None), str(old))

    def test_repo_scripts_audit_results(self):
        for name in AUDITED:
            assert g.stacking_audit(os.path.join(SRC, name))[0], name
        for name in OLD_TRADERS:
            assert not g.stacking_audit(os.path.join(SRC, name))[0], name        # they predate the position-limit rules


class TestEveryOrderPlacingScriptIsGuarded:
    def test_any_script_calling_order_send_uses_live_guard(self):
        missing = []
        for p in glob.glob(os.path.join(SRC, "*.py")):
            name = os.path.basename(p)
            text = open(p, encoding="utf-8", errors="replace").read()
            if "mt5.order_send(" in text and name != "order_state.py" and "live_guard" not in text:
                missing.append(name)
        assert missing == []

    @pytest.mark.parametrize("name", OLD_TRADERS + ["live_audusd_xgb.py", "execution_live_study.py"])
    def test_script_refuses_to_start_without_the_flag(self, name):
        r = subprocess.run([sys.executable, os.path.join(SRC, name)], capture_output=True, text=True, timeout=180, cwd=REPO)
        assert r.returncode != 0 and g.FLAG in (r.stderr + r.stdout)
        assert "Connected to Account" not in r.stdout                            # no MT5 connection was attempted


class TestPositionLimit:
    def test_slot_free_counts_positions_and_pending_orders_of_our_magic(self):
        m = NS(positions_get=lambda symbol=None: [NS(magic=7), NS(magic=8)], orders_get=lambda symbol=None: [])
        assert g.position_slot_free(m, "X", 7) is False and g.position_slot_free(m, "X", 9) is True
        m2 = NS(positions_get=lambda symbol=None: [], orders_get=lambda symbol=None: [NS(magic=7)])
        assert g.position_slot_free(m2, "X", 7) is False
        assert g.position_slot_free(m, "X", 7, limit=2) is True

    def test_live_audusd_refuses_a_second_position(self, capsys):
        import live_audusd_xgb as la
        from test_execution_live import FakeMT5
        m = FakeMT5()
        FakeMT5.order_send(m, {"action": 1, "type": 0, "symbol": la.SYMBOL, "volume": 0.01, "magic": la.MAGIC, "comment": "t"})
        n = len(m.sent)
        assert la.open_position(m, 1, sl_price=0.6, lot_size=0.01) is False
        assert len(m.sent) == n and "REFUSED" in capsys.readouterr().out         # no order was sent

    def test_execution_study_blocks_a_second_entry(self, tmp_path):
        import execution_live_study as els
        from test_execution_live import FakeMT5, _ctx
        m = FakeMT5()
        ctx, st, _ = _ctx(tmp_path, mt5=m)
        FakeMT5.order_send(m, {"action": 1, "type": 0, "symbol": "EURUSD", "volume": 0.01, "magic": els.MAGIC, "comment": "e"})
        n = len(m.sent)
        q = {"bid": m.bid, "ask": m.ask, "mid": 1.10001, "point": 1e-5, "tick_value": 1.0, "tick_size": 1e-5, "time": els._now()}
        row = els.send_market(ctx, st, "g1", "M", "entry", 1, 0.01, {"bar_utc": els._now(), "bar_close": 1.1}, q)
        assert row["status"] == "BLOCKED_POSITION_LIMIT" and len(m.sent) == n
