"""Fake MetaTrader5 module and synthetic bars for the F1 tests."""
import types
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd


def make_bars(end: str, n: int = 140, start_price: float = 1.10, drift: float = 0.001, rng_seed: int = 1, scale: float = 1.0) -> pd.DataFrame:
    """Weekday D1 bars ending on `end` (server midnight index), steadily rising by `drift` per day plus noise."""
    idx = pd.bdate_range(end=end, periods=n)
    rng = np.random.default_rng(rng_seed)
    c = start_price * scale * np.cumprod(1 + drift + rng.normal(0, 0.003, n))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + 0.004)
    l = np.minimum(o, c) * (1 - 0.004)
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c}, index=idx)


class FakeMT5:
    TRADE_ACTION_DEAL = 1
    ORDER_TYPE_BUY, ORDER_TYPE_SELL = 0, 1
    ORDER_TIME_GTC = 0
    ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = 0, 1, 2
    TIMEFRAME_D1 = 16408
    TIMEFRAME_H1, TIMEFRAME_M1 = 16385, 1
    COPY_TICKS_ALL = -1
    POSITION_TYPE_BUY, POSITION_TYPE_SELL = 0, 1
    DEAL_ENTRY_IN, DEAL_ENTRY_OUT = 0, 1

    def __init__(self, bars: dict, trade_mode=0, server="FusionMarkets-Demo", send_mode="done", quote=None):
        self.bars, self.trade_mode, self.server, self.send_mode = bars, trade_mode, server, send_mode
        self.quote = quote or {}
        self.positions, self.deals, self.sent, self.checked = [], [], [], []
        self.next_ticket = 5000
        self.on_send = None            # callback(req) run at order_send time
        self.pnl_per_close = -0.5      # USD profit booked at close
        self.LOGIN = 987654321
        self.tick_time = None          # None (age unknown), an int epoch, or a callable returning one
        self.closed_retcode = False    # order_send answers 10018 (market closed)
        self.ticks = None              # None: three ordinary ticks; a callable (symbol, from, to) -> structured array / None; the string 'absent' removes copy_ticks_range
        self.tick_calls = []
        self.symbol_spread = 6         # the broker-reported symbol spread
        self.intraday = {}             # (symbol, "H1"/"M1") -> DataFrame (open, high, low, close) indexed by the bar open (server naive); absent = no bars
        self.swaps = {}                # pair -> (swap_long, swap_short, swap_mode); a pair without an entry reports no swap fields

    # account / symbols
    def account_info(self):
        return NS(trade_mode=self.trade_mode, server=self.server, login=self.LOGIN)

    def initialize(self, *a, **k):
        return True

    def shutdown(self):
        pass

    def symbol_info(self, symbol):
        sw = self.swaps.get(symbol)
        extra = dict(swap_long=sw[0], swap_short=sw[1], swap_mode=sw[2], swap_rollover3days=3) if sw else {}
        return NS(filling_mode=1, point=1e-5, digits=5, volume_min=0.01, trade_contract_size=100000.0, spread=self.symbol_spread, **extra)

    def symbol_info_tick(self, symbol):
        px = self.quote.get(symbol) or float(self.bars[symbol]["close"].iloc[-1])
        t = self.tick_time() if callable(self.tick_time) else self.tick_time
        return NS(ask=px + 0.00005, bid=px - 0.00005, time=t)

    def copy_ticks_range(self, symbol, a, b, flags):
        if self.ticks == "absent":
            raise AttributeError("copy_ticks_range")
        self.tick_calls.append((symbol, a, b))
        if callable(self.ticks):
            return self.ticks(symbol, a, b)
        px = self.quote.get(symbol) or float(self.bars[symbol]["close"].iloc[-1])
        rec = np.zeros(3, dtype=[("time", "i8"), ("bid", "f8"), ("ask", "f8"), ("flags", "u4")])
        rec["bid"], rec["ask"] = px - 0.00005, px + 0.00005
        return rec

    def copy_rates_range(self, symbol, tf, a, b):
        df = self.intraday.get((symbol, "H1" if tf == self.TIMEFRAME_H1 else "M1"))
        if df is None:
            return None
        a, b = pd.Timestamp(a).tz_localize(None), pd.Timestamp(b).tz_localize(None)
        df = df[(df.index >= a) & (df.index <= b)]
        rec = np.zeros(len(df), dtype=[("time", "i8"), ("open", "f8"), ("high", "f8"), ("low", "f8"), ("close", "f8")])
        rec["time"] = (df.index.astype("int64") // 10**9).to_numpy()
        for c in ("open", "high", "low", "close"):
            rec[c] = df[c].to_numpy()
        return rec

    def copy_rates_from_pos(self, symbol, tf, pos, n):
        df = self.bars[symbol].tail(n)
        rec = np.zeros(len(df), dtype=[("time", "i8"), ("open", "f8"), ("high", "f8"), ("low", "f8"), ("close", "f8")])
        rec["time"] = (df.index.astype("int64") // 10**9).to_numpy()
        for c in ("open", "high", "low", "close"):
            rec[c] = df[c].to_numpy()
        return rec

    # positions / orders
    def positions_get(self, symbol=None, **k):
        return [p for p in self.positions if symbol is None or p.symbol == symbol]

    def orders_get(self, symbol=None, **k):
        return []

    def order_check(self, req):
        self.checked.append(req)
        return NS(retcode=0, comment="Done")

    def history_deals_get(self, ticket=None, position=None, **k):
        if ticket is not None:
            return [d for d in self.deals if d.ticket == ticket]
        if position is not None:
            return [d for d in self.deals if d.position_id == position]
        return list(self.deals)

    def _deal(self, req, entry, position_id, price, profit=0.0, vol=None):
        self.next_ticket += 1
        d = NS(ticket=self.next_ticket, position_id=position_id, entry=entry, symbol=req["symbol"], magic=req["magic"], volume=vol if vol is not None else req["volume"], price=price,
               profit=profit, commission=-0.04, swap=0.0, fee=0.0)
        self.deals.append(d)
        return d

    def order_send(self, req):
        self.sent.append(req)
        if self.on_send:
            self.on_send(req)
        if self.closed_retcode:
            return NS(retcode=10018, comment="Market closed", deal=0, order=0)
        if self.send_mode == "reject":
            return NS(retcode=10006, comment="rejected", deal=0, order=0)
        if self.send_mode == "timeout":
            return NS(retcode=10012, comment="timeout", deal=0, order=0)
        if "position" in req:                                   # close
            pos = [p for p in self.positions if p.ticket == req["position"]][0]
            d = self._deal(req, self.DEAL_ENTRY_OUT, pos.ticket, req["price"], profit=self.pnl_per_close, vol=pos.volume)
            self.positions.remove(pos)
            return NS(retcode=10009, comment="Done", deal=d.ticket, order=d.ticket, price=req["price"], volume=pos.volume)
        vol = req["volume"] * (0.5 if self.send_mode == "partial" else 1.0)
        self.next_ticket += 1
        tk = self.next_ticket
        pos = NS(ticket=tk, symbol=req["symbol"], magic=req["magic"], volume=vol, type=self.POSITION_TYPE_BUY if req["type"] == 0 else self.POSITION_TYPE_SELL)
        self.positions.append(pos)
        d = self._deal(req, self.DEAL_ENTRY_IN, tk, req["price"], vol=vol)
        return NS(retcode=10010 if self.send_mode == "partial" else 10009, comment="Done", deal=d.ticket, order=d.ticket, price=req["price"], volume=vol)


def all_bars(end="2027-01-04", **kw):
    """Bars for the five pairs ending on `end` (the FORMING bar for a job run on that server date)."""
    lv = {"EURUSD": 1.10, "GBPUSD": 1.30, "USDJPY": 150.0, "AUDUSD": 0.65, "USDCAD": 1.35}
    return {p: make_bars(end, start_price=v, rng_seed=i + 1, **kw) for i, (p, v) in enumerate(lv.items())}
