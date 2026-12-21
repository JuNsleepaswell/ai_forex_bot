"""Order path for forward test F1: demo-only guard, signal-before-order check, single-shot orders, reconciliation, broker-cost capture.  The MetaTrader5 module is passed in (tests pass a fake).

Nothing here reads or prints the login number.  There is no bypass flag and no environment override."""
import live_guard as LG
import order_state as OS
import f1_rules as R

MAX_POSITIONS_PER_SYMBOL = LG.MAX_POSITIONS_PER_SYMBOL   # one position per symbol per magic number (live_guard rule)


class StopAndReport(RuntimeError):
    """An order outcome is unknown after reconciliation: the job must stop and report, never resend."""


def require_demo(mt5, script: str = "f1", out=print) -> str:
    """Refuse anything that is not the FusionMarkets-Demo DEMO account.  Prints account type and server (never the login number)."""
    info = mt5.account_info()
    kind, server = LG.account_kind(mt5)
    out(f"[F1 GUARD] account type {kind}, server {server}")
    if info is None or kind != R.ACCOUNT_KIND_REQUIRED:
        LG.refuse(script, f"the account is {kind}; F1 trades the DEMO account only")
    if server != R.SERVER:
        LG.refuse(script, f"the server is {server!r}; F1 trades {R.SERVER!r} only")
    return kind


def filling_type(mt5, symbol: str):
    info = mt5.symbol_info(symbol)
    flags = getattr(info, "filling_mode", 0) if info else 0
    if flags & 1:
        return mt5.ORDER_FILLING_FOK
    if flags & 2:
        return mt5.ORDER_FILLING_IOC
    return mt5.ORDER_FILLING_RETURN


class Engine:
    """signals: ChainLog (committed file); private: ChainLog (gitignored).  orders_enabled is False unless the signal log holds a START record AND the job was given orders=True."""

    def __init__(self, mt5, signals, private, orders: bool = False, out=print, sleep=None):
        self.mt5, self.sig, self.priv, self.out, self.sleep = mt5, signals, private, out, sleep
        self.orders = bool(orders) and any(r["kind"] == "START" for r in signals.records())
        self.reconcile_window = 60.0

    # ------------------------------------------------------------------------------------------------------------------ helpers
    def _known(self, symbol, magic):
        return {p.ticket for p in (self.mt5.positions_get(symbol=symbol) or []) if getattr(p, "magic", None) == magic}

    def _request(self, strategy, symbol, side, volume, price, sl=None, tp=None, position=None):
        m = self.mt5
        req = {"action": m.TRADE_ACTION_DEAL, "symbol": symbol, "volume": float(volume), "type": m.ORDER_TYPE_BUY if side > 0 else m.ORDER_TYPE_SELL, "price": float(price),
               "deviation": R.DEVIATION_POINTS, "magic": R.MAGIC[strategy], "comment": f"F1{strategy}", "type_time": m.ORDER_TIME_GTC, "type_filling": filling_type(m, symbol)}
        if sl is not None:
            req["sl"] = float(sl)
        if tp is not None:
            req["tp"] = float(tp)
        if position is not None:
            req["position"] = int(position)
        return req

    def signal_logged(self, key: str) -> bool:
        return any(r["kind"] in ("SIGNAL", "SHADOW_SIGNAL") for r in self.sig.find(key))

    # ------------------------------------------------------------------------------------------------------------------ open
    def open_position(self, strategy, symbol, side, key, sl_fn=None, volume=R.LOTS, extra=None) -> dict:
        """side +1 buy / -1 sell.  sl_fn(entry_quote) -> (sl, tp) for S1.  Returns {"state": ...}.  Requires the SIGNAL line for `key` to exist already."""
        m, magic = self.mt5, R.MAGIC[strategy]
        if not any(r["kind"] == "SIGNAL" for r in self.sig.find(key)):
            raise StopAndReport(f"no pre-committed SIGNAL line for {key}: order refused")
        if not LG.position_slot_free(m, symbol, magic):
            self.priv.append("REJECTED", {"key": key, "reason": "position_slot_taken", "symbol": symbol})
            return {"state": "rejected", "why": "position_slot_taken"}
        tick = m.symbol_info_tick(symbol)
        if tick is None:
            self.priv.append("REJECTED", {"key": key, "reason": "no_tick", "symbol": symbol})
            return {"state": "rejected", "why": "no_tick"}
        price = tick.ask if side > 0 else tick.bid
        sl, tp = sl_fn(price) if sl_fn else (None, None)
        req = self._request(strategy, symbol, side, volume, price, sl, tp)
        spread = float(tick.ask - tick.bid)
        chk = m.order_check(req)
        pt = getattr(m.symbol_info(symbol), "point", None)
        base = {"key": key, "symbol": symbol, "side": side, "volume": volume, "quote": float(price), "spread": spread, "spread_points": (round(spread / pt, 1) if pt else None),
                "tick_time": getattr(tick, "time", None), "sl": sl, "tp": tp, "check_retcode": getattr(chk, "retcode", None)}
        if not self.orders:
            self.priv.append("DRYRUN_CHECK", {**base, "check_comment": getattr(chk, "comment", None), **(extra or {})})
            return {"state": "dryrun", "check_retcode": base["check_retcode"]}
        known = self._known(symbol, magic)
        res = m.order_send(req)                                   # sent ONCE, never resent
        if OS.is_definite_rejection(res):
            self.priv.append("REJECTED", {**base, "retcode": res.retcode, "comment": getattr(res, "comment", None)})
            return {"state": "rejected", "why": f"retcode {res.retcode}"}
        if OS.is_ambiguous(res):
            rec = OS.reconcile_order(m, symbol, magic, known, deals_fn=None, window_s=self.reconcile_window, interval_s=2.0, sleep=self.sleep)
            self.priv.append("AMBIGUOUS", {**base, "retcode": getattr(res, "retcode", None), "reconcile": rec})
            if rec["state"] != "filled":
                raise StopAndReport(f"{symbol} {key}: order outcome unknown after reconciliation ({rec['state']}); STOPPED, not resent")
            ticket = rec["tickets"][0]
            fill = {"position_id": ticket, "price": None, "volume": None, "commission": None}
        else:
            f = OS.fill_from_deals(m, res, m.DEAL_ENTRY_IN) or {}
            ticket = f.get("position_id") or OS.position_ticket_of(m, res, symbol, magic, known)
            fill = {"position_id": ticket, "price": f.get("price", getattr(res, "price", None)), "volume": f.get("volume", getattr(res, "volume", None)),
                    "commission": f.get("commission")}
            if OS.is_partial(res):
                self.out(OS.shortfall_message(symbol, volume, fill["volume"]))
        self.priv.append("FILL", {**base, **fill, "retcode": getattr(res, "retcode", None), "partial": OS.is_partial(res), **(extra or {})})
        return {"state": "filled", "ticket": ticket, "price": fill["price"], "volume": fill["volume"]}

    # ------------------------------------------------------------------------------------------------------------------ close
    def close_position(self, strategy, symbol, ticket, key, reason: str, late: bool = False) -> dict:
        m, magic = self.mt5, R.MAGIC[strategy]
        pos = [p for p in (m.positions_get(symbol=symbol) or []) if p.ticket == ticket and getattr(p, "magic", None) == magic]
        if not pos:
            self.priv.append("CLOSE_SKIPPED", {"key": key, "ticket": ticket, "reason": "position_not_found"})
            return {"state": "gone"}
        p = pos[0]
        tick = m.symbol_info_tick(symbol)
        side = -1 if p.type == m.POSITION_TYPE_BUY else 1
        price = tick.bid if side < 0 else tick.ask
        req = self._request(strategy, symbol, side, p.volume, price, position=ticket)
        if not self.orders:
            chk = m.order_check(req)
            pt = getattr(m.symbol_info(symbol), "point", None)
            self.priv.append("DRYRUN_CHECK", {"key": key, "symbol": symbol, "close": True, "check_retcode": getattr(chk, "retcode", None),
                                              "spread_points": (round(float(tick.ask - tick.bid) / pt, 1) if pt else None), "tick_time": getattr(tick, "time", None)})
            return {"state": "dryrun"}
        res = m.order_send(req)
        if OS.is_definite_rejection(res):
            self.priv.append("CLOSE_REJECTED", {"key": key, "ticket": ticket, "retcode": res.retcode})
            raise StopAndReport(f"close of {symbol} {ticket} rejected ({res.retcode}); position still open, STOPPED")
        if OS.is_ambiguous(res):
            rc = OS.reconcile_close(m, symbol, ticket, window_s=self.reconcile_window / 2, sleep=self.sleep)
            if rc["state"] != "closed":
                self.priv.append("AMBIGUOUS", {"key": key, "ticket": ticket, "close": True, "reconcile": rc})
                raise StopAndReport(f"close of {symbol} {ticket}: outcome unknown ({rc['state']}); STOPPED")
        deals = m.history_deals_get(position=ticket) or []
        net = float(sum(d.profit + d.commission + d.swap + getattr(d, "fee", 0.0) for d in deals))
        outs = [d for d in deals if d.entry == m.DEAL_ENTRY_OUT]
        ins = [d for d in deals if d.entry == m.DEAL_ENTRY_IN]
        rec = {"key": key, "strategy": strategy, "symbol": symbol, "ticket": ticket, "reason": reason, "late": late, "flag": "LATE_EXIT" if late else "", "net_usd": net,
               "profit": float(sum(d.profit for d in deals)), "commission": float(sum(d.commission for d in deals)), "swap": float(sum(d.swap for d in deals)),
               "entry_price": float(ins[0].price) if ins else None, "exit_price": float(outs[-1].price) if outs else None, "volume": float(p.volume),
               "side": 1 if p.type == m.POSITION_TYPE_BUY else -1}
        self.priv.append("CLOSED", rec)
        return {"state": "closed", **rec}
