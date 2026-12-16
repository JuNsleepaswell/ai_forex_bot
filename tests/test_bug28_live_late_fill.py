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
        assert m.polls_total <= 2 and la.ORDER_STATE_UNKNOWN is False         # position-limit check + pre-send snapshot only, no waiting
        m2 = CountingFake(10019)
        ctx, st, _ = _ctx(tmp_path, mt5=m2)
        q = {"bid": 1.1, "ask": 1.10002, "mid": 1.10001, "point": 1e-5, "tick_value": 1.0, "tick_size": 1e-5, "time": els._now()}
        row = els.send_market(ctx, st, "d1", "M", "entry", 1, 0.01, {"bar_utc": els._now(), "bar_close": 1.1}, q)
        assert row["status"] == "REJECTED" and m2.polls_total <= 2 and st.unknown_order is False

    def test_unrecognised_code_polls_and_is_treated_as_unknown(self, tmp_path):
        m = CountingFake(12345)
        assert la.open_position(m, 1, sl_price=1.0990, lot_size=0.01) is False
        assert m.polls_total > 3 and la.ORDER_STATE_UNKNOWN is True
        m2 = CountingFake(12345)
        ctx, st, _ = _ctx(tmp_path, mt5=m2)
        q = {"bid": 1.1, "ask": 1.10002, "mid": 1.10001, "point": 1e-5, "tick_value": 1.0, "tick_size": 1e-5, "time": els._now()}
        row = els.send_market(ctx, st, "d2", "M", "entry", 1, 0.01, {"bar_utc": els._now(), "bar_close": 1.1}, q)
        assert row["status"] == "UNKNOWN_POSSIBLY_FILLED" and m2.polls_total > 3 and st.unknown_order is True


# ------------------------------------------------------------------------------ 10010 partial fill
class PartialFake(FakeMT5):
    """Fills `frac` of the requested volume (in two deals when two=True) and answers 10010."""
    def __init__(self, frac=0.4, two=False, **kw):
        super().__init__(**kw)
        self.frac, self.two, self.requests = frac, two, []

    def order_send(self, req):
        if req["action"] != self.TRADE_ACTION_DEAL:
            return super().order_send(req)
        self.requests.append(req)                              # what the trader asked for (the fake's own slices are not requests)
        want = req["volume"]
        got = round(want * self.frac, 2)
        parts = [round(got / 2, 2), round(got - round(got / 2, 2), 2)] if self.two else [got]
        res = None
        for v in parts:
            r = dict(req, volume=v)
            if "position" in req:
                pos = next(p for p in self.positions if p.ticket == req["position"])
                self._deal(r, self.bid, self.DEAL_ENTRY_OUT, pos.ticket, 0.0)
                pos.volume = round(pos.volume - v, 2)
                if pos.volume <= 0:
                    self.positions.remove(pos)
                res = NS(retcode=10010, deal=self.deals[-1].ticket, order=self.deals[-1].ticket, comment="partial", volume=v)
            elif res is None:
                res = FakeMT5.order_send(self, r)
                res.retcode = 10010
            else:                                              # second slice joins the same position
                d = self._deal(r, self.ask, self.DEAL_ENTRY_IN, self.positions[-1].ticket, self.entry_commission)
                self.positions[-1].volume = round(self.positions[-1].volume + v, 2)
        return res


class TestPartialFill10010:
    def test_live_audusd_open_partial_is_a_real_position_with_logged_shortfall(self, capsys):
        la.ORDER_STATE_UNKNOWN = False
        m = PartialFake(frac=0.4)
        assert la.open_position(m, 1, sl_price=1.0990, lot_size=0.10) is True
        out = capsys.readouterr().out
        assert "PARTIAL FILL (10010)" in out and "requested 0.1, filled 0.04" in out and "NOT resubmitted" in out
        assert len(m.requests) == 1                                            # exactly one order: the remainder is not resubmitted
        assert [p.volume for p in m.positions] == [0.04] and la.ORDER_STATE_UNKNOWN is False

    def test_live_audusd_partial_close_leaves_the_remainder_and_reports_not_closed(self, capsys):
        m = PartialFake(frac=1.0)
        FakeMT5.order_send(m, {"action": 1, "type": 0, "symbol": "AUDUSD", "volume": 0.10, "magic": la.MAGIC, "comment": "t"})
        m.frac = 0.3
        pos = m.positions[0]
        n = len(m.requests)
        assert la.close_position(m, pos) is False
        assert len(m.requests) - n == 1 and [p.volume for p in m.positions] == [0.07]
        assert "remainder stays open" in capsys.readouterr().out

    def test_execution_entry_partial_uses_the_deal_volume_not_the_requested_one(self, tmp_path):
        m = PartialFake(frac=0.5, two=True)
        ctx, st, _ = _ctx(tmp_path, mt5=m)
        ctx.mt5 = m
        q = {"bid": m.bid, "ask": m.ask, "mid": 1.10001, "point": 1e-5, "tick_value": 1.0, "tick_size": 1e-5, "time": els._now()}
        row = els.send_market(ctx, st, "p1", "M", "entry", 1, 0.10, {"bar_utc": els._now(), "bar_close": 1.1}, q)
        assert row["status"] == "FILLED" and float(row["filled_volume"]) == 0.05          # two deals summed
        assert "PARTIAL: requested 0.1, filled 0.05, shortfall 0.05" in row["retcode_comment"]
        assert len(m.requests) == 1                                                       # not resubmitted
        els._on_entry_filled(ctx, st, row, {"bar_utc": els._now()}, q)
        assert st.open_pos["volume"] == 0.05 and st.unknown_order is False

    def test_execution_exit_partial_keeps_the_position_open_with_the_remainder(self, tmp_path):
        m = PartialFake(frac=1.0)
        ctx, st, _ = _ctx(tmp_path, mt5=m)
        FakeMT5.order_send(m, {"action": 1, "type": 0, "symbol": "EURUSD", "volume": 0.10, "magic": els.MAGIC, "comment": "e"})
        pos = m.positions[0]
        st.open_pos = {"position_id": pos.ticket, "side": 1, "volume": 0.10}
        m.frac = 0.4
        q = {"bid": m.bid, "ask": m.ask, "mid": 1.10001, "point": 1e-5, "tick_value": 1.0, "tick_size": 1e-5, "time": els._now()}
        row = els.send_market(ctx, st, "p2", "M", "exit", -1, 0.10, {"bar_utc": els._now(), "bar_close": 1.1}, q, position_ticket=pos.ticket)
        assert row["status"] == "PARTIAL_EXIT" and float(row["filled_volume"]) == 0.04
        assert st.open_pos["volume"] == 0.10 and st.open_pos["remaining_volume"] == 0.06   # entered size kept for the round-trip maths
        assert [p.volume for p in m.positions] == [0.06]

    def test_partial_with_unreadable_deals_is_unknown_not_guessed(self, tmp_path):
        m = PartialFake(frac=0.5)
        m.history_deals_get = lambda *a, **k: []
        ctx, st, _ = _ctx(tmp_path, mt5=m)
        q = {"bid": m.bid, "ask": m.ask, "mid": 1.10001, "point": 1e-5, "tick_value": 1.0, "tick_size": 1e-5, "time": els._now()}
        row = els.send_market(ctx, st, "p3", "M", "entry", 1, 0.10, {"bar_utc": els._now(), "bar_close": 1.1}, q)
        assert row["status"] == "UNKNOWN_POSSIBLY_FILLED" and st.unknown_order is True
