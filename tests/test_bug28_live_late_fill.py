"""Bug #28 for the live traders: a non-DONE order result (10012 timeout / None) must not be treated as a failed order.
A fake broker returns a timeout and fills the order LATE (visible only after N position polls)."""
import os
import sys
from types import SimpleNamespace as NS

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
sys.path.insert(0, os.path.join(REPO, "tests"))

import execution_live_study as els  # noqa: E402
import live_audusd_xgb as la  # noqa: E402
import order_state  # noqa: E402
from test_execution_live import FakeMT5, _ctx  # noqa: E402


class TimeoutFake(FakeMT5):
    """Market orders return 10012.  With late=True the order executes anyway, but only after `fill_after` positions_get polls
    (opens) or `fill_after` polls (closes); with late=False it never executes."""
    def __init__(self, late=True, fill_after=3, result=None, **kw):
        super().__init__(**kw)
        self.late, self.fill_after, self.polls, self.queued, self.timeout_result = late, fill_after, 0, None, result

    def order_send(self, req):
        if req["action"] == self.TRADE_ACTION_DEAL:
            self.queued, self.polls = dict(req), 0
            return None if self.timeout_result == "none" else NS(retcode=10012, deal=0, order=0, comment="Request timeout")
        return super().order_send(req)

    def positions_get(self, symbol=None, **kw):
        self.polls += 1
        if self.queued is not None and self.late and self.polls >= self.fill_after:
            req, self.queued = self.queued, None
            FakeMT5.order_send(self, req)
        return super().positions_get(symbol=symbol)

    def symbol_info_tick(self, s):
        t = super().symbol_info_tick(s)
        t.time = t.time_msc // 1000
        return t


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(order_state.time, "sleep", lambda s: None)
    monkeypatch.setattr(els.time, "sleep", lambda s: None)
    monkeypatch.setattr(la.time, "sleep", lambda s: None)
    monkeypatch.setattr(els, "RECONCILE_WINDOW_S", 6.0)
    monkeypatch.setattr(la, "RECONCILE_WINDOW_S", 6.0)
    ticks = iter(range(0, 100000))
    monkeypatch.setattr(order_state.time, "monotonic", lambda: next(ticks))
    la.ORDER_STATE_UNKNOWN = False


# ------------------------------------------------------------------------------ live_audusd_xgb
class TestLiveAudusd:
    def test_open_that_times_out_but_fills_late_is_reported_as_filled(self):
        m = TimeoutFake(late=True)
        assert la.open_position(m, 1, sl_price=1.0990, lot_size=0.01) is True
        assert [p for p in m.positions if p.magic == la.MAGIC]               # the position exists and is the one reported

    def test_open_with_unobserved_outcome_is_possibly_filled_and_blocks_entries(self):
        m = TimeoutFake(late=False)
        assert la.open_position(m, 1, sl_price=1.0990, lot_size=0.01) is False
        assert la.ORDER_STATE_UNKNOWN is True                                 # treated as possibly filled

    def test_definite_rejection_does_not_set_the_unknown_flag(self):
        m = TimeoutFake(late=False)
        m.order_send = lambda req: NS(retcode=10016, deal=0, order=0, comment="invalid stops")
        assert la.open_position(m, 1, sl_price=1.0990, lot_size=0.01) is False
        assert la.ORDER_STATE_UNKNOWN is False

    def test_close_that_times_out_but_executes_late_is_reported_as_closed(self):
        m = FakeMT5()
        FakeMT5.order_send(m, {"action": 1, "type": 0, "symbol": "AUDUSD", "volume": 0.01, "magic": la.MAGIC, "comment": "t"})
        pos = m.positions[0]
        m2 = TimeoutFake(late=True)
        m2.positions, m2.deals = m.positions, m.deals
        assert la.close_position(m2, pos) is True
        assert m2.positions == []

    def test_close_that_never_executes_is_not_reported_as_closed(self):
        m = TimeoutFake(late=False)
        FakeMT5.order_send(m, {"action": 1, "type": 0, "symbol": "AUDUSD", "volume": 0.01, "magic": la.MAGIC, "comment": "t"})
        assert la.close_position(m, m.positions[0]) is False


# ------------------------------------------------------------------------------ execution_live_study
def _setup(tmp_path, **kw):
    m = TimeoutFake(**kw)
    ctx, st, _ = _ctx(tmp_path, mt5=m)
    q = {"bid": m.bid, "ask": m.ask, "mid": (m.bid + m.ask) / 2, "point": 1e-5, "tick_value": 1.0, "tick_size": 1e-5,
         "time": els._now()}
    sig = {"bar_utc": els._now(), "bar_close": 1.1}
    return m, ctx, st, q, sig


class TestExecutionLiveStudy:
    def test_market_entry_timeout_with_late_fill_is_recorded_as_a_fill(self, tmp_path):
        m, ctx, st, q, sig = _setup(tmp_path, late=True)
        row = els.send_market(ctx, st, "u1", "M", "entry", 1, 0.01, sig, q)
        assert row["status"] == "FILLED"
        assert st.unknown_order is False
        assert len([p for p in m.positions if p.magic == els.MAGIC]) == 1     # exactly one position, and it is tracked

    def test_market_entry_timeout_never_observed_is_unknown_possibly_filled(self, tmp_path):
        m, ctx, st, q, sig = _setup(tmp_path, late=False)
        row = els.send_market(ctx, st, "u2", "M", "entry", 1, 0.01, sig, q)
        assert row["status"] == "UNKNOWN_POSSIBLY_FILLED" and st.unknown_order is True

    def test_none_result_is_also_indeterminate(self, tmp_path):
        m, ctx, st, q, sig = _setup(tmp_path, late=False, result="none")
        row = els.send_market(ctx, st, "u3", "M", "entry", 1, 0.01, sig, q)
        assert row["status"] == "UNKNOWN_POSSIBLY_FILLED"

    def test_definite_rejection_stays_rejected(self, tmp_path):
        m, ctx, st, q, sig = _setup(tmp_path, late=False)
        m.order_send = lambda req: NS(retcode=10016, deal=0, order=0, comment="invalid stops")
        row = els.send_market(ctx, st, "u4", "M", "entry", 1, 0.01, sig, q)
        assert row["status"] == "REJECTED" and st.unknown_order is False

    def test_market_exit_timeout_with_late_execution_is_recorded_as_filled(self, tmp_path):
        m, ctx, st, q, sig = _setup(tmp_path, late=False)
        FakeMT5.order_send(m, {"action": 1, "type": 0, "symbol": "EURUSD", "volume": 0.01, "magic": els.MAGIC, "comment": "e"})
        ticket = m.positions[0].ticket
        m.late = True
        row = els.send_market(ctx, st, "u5", "M", "exit", -1, 0.01, sig, q, position_ticket=ticket)
        assert row["status"] == "FILLED" and m.positions == []

    def test_limit_order_found_pending_after_a_timeout_is_serviced_not_dropped(self, tmp_path):
        m, ctx, st, q, sig = _setup(tmp_path)
        real = FakeMT5.order_send
        state = {"n": 0}

        def send(req):
            if req["action"] == m.TRADE_ACTION_PENDING and state["n"] == 0:
                state["n"] = 1
                real(m, req)                                                  # the broker did place it ...
                return NS(retcode=10012, deal=0, order=0, comment="Request timeout")   # ... but the call timed out
            return real(m, req)
        m.order_send = send
        pend = els.send_limit(ctx, st, "u6", 1, 0.01, sig, q)
        assert pend is not None and pend["ticket"] in m.pending

    def test_unknown_order_blocks_new_entries(self, tmp_path):
        import inspect
        assert "not st.unknown_order" in inspect.getsource(els)


# ------------------------------------------------------------------------------ definite rejections do not wait
class CountingFake(TimeoutFake):
    def __init__(self, retcode, **kw):
        super().__init__(late=False, **kw)
        self.rc, self.polls_total = retcode, 0

    def order_send(self, req):
        return NS(retcode=self.rc, deal=0, order=0, comment="x")

    def positions_get(self, symbol=None, **kw):
        self.polls_total += 1
        return super().positions_get(symbol=symbol)


class TestAmbiguityClassification:
    @pytest.mark.parametrize("rc", [10004, 10006, 10013, 10014, 10015, 10016, 10019])
    def test_definite_codes(self, rc):
        assert order_state.is_definite_rejection(NS(retcode=rc)) and not order_state.is_ambiguous(NS(retcode=rc))

    @pytest.mark.parametrize("res", [None, NS(retcode=10012), NS(retcode=10031), NS(retcode=12345)])
    def test_ambiguous_codes(self, res):
        assert order_state.is_ambiguous(res)

    def test_definite_rejection_makes_no_extra_polls_in_either_trader(self, tmp_path):
        m = CountingFake(10016)
        assert la.open_position(m, 1, sl_price=1.0990, lot_size=0.01) is False
        assert m.polls_total == 1 and la.ORDER_STATE_UNKNOWN is False         # only the pre-send snapshot, no waiting
        m2 = CountingFake(10019)
        ctx, st, _ = _ctx(tmp_path, mt5=m2)
        q = {"bid": 1.1, "ask": 1.10002, "mid": 1.10001, "point": 1e-5, "tick_value": 1.0, "tick_size": 1e-5, "time": els._now()}
        row = els.send_market(ctx, st, "d1", "M", "entry", 1, 0.01, {"bar_utc": els._now(), "bar_close": 1.1}, q)
        assert row["status"] == "REJECTED" and m2.polls_total == 1 and st.unknown_order is False

    def test_unrecognised_code_polls_and_is_treated_as_unknown(self, tmp_path):
        m = CountingFake(12345)
        assert la.open_position(m, 1, sl_price=1.0990, lot_size=0.01) is False
        assert m.polls_total > 2 and la.ORDER_STATE_UNKNOWN is True
        m2 = CountingFake(12345)
        ctx, st, _ = _ctx(tmp_path, mt5=m2)
        q = {"bid": 1.1, "ask": 1.10002, "mid": 1.10001, "point": 1e-5, "tick_value": 1.0, "tick_size": 1e-5, "time": els._now()}
        row = els.send_market(ctx, st, "d2", "M", "entry", 1, 0.01, {"bar_utc": els._now(), "bar_close": 1.1}, q)
        assert row["status"] == "UNKNOWN_POSSIBLY_FILLED" and m2.polls_total > 2 and st.unknown_order is True
