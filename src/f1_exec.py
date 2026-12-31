"""Order path for forward test F1: demo-only guard, signal-before-order check, single-shot orders, reconciliation, broker-cost capture.  The MetaTrader5 module is passed in (tests pass a fake).

Nothing here reads or prints the login number.  There is no bypass flag and no environment override."""
import datetime as dt

import numpy as np
import pandas as pd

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


TICK_FRESH_S = 600.0         # a last tick older than this (server clock) means the market is closed / no fresh quote


def tick_age_s(tick, now):
    """Age in seconds of a tick on the SERVER clock (tick.time is server wall time as an epoch).  None = unknown (no clock given or tick without a time); inf = no tick at all or a zero time."""
    if tick is None:
        return float("inf")
    t = getattr(tick, "time", None)
    if now is None or t is None:
        return None
    if not t:
        return float("inf")
    return (pd.Timestamp(now) - pd.Timestamp(int(t), unit="s")).total_seconds()


SPREAD_WINDOW_S = 60                    # the spread measure of a sample: the ticks of the 60 seconds ending at the sample time


def tick_window_stats(mt5, pair: str, now, pt) -> dict:
    """LOGGING ONLY.  The ticks of the SPREAD_WINDOW_S seconds ending at `now` (server clock; copy_ticks_range reads a datetime as server time, which is how MT5 stamps ticks).
    CORRECTION 2026-12-31: on a raw-spread account ask == bid (spread 0) is a REAL zero spread (the cost is the commission), so it is VALID.  Only ask < bid (or bid <= 0) ticks are bad and are left out (win_n_bad).
    Over the good ticks: win_n (count), win_mean_all (the expected cost of a market order), win_median_all, win_p90_all, win_share_pos (share of ticks with spread > 0) and, REPORT-ONLY for comparison,
    win_median_pos (median over the ticks with spread > 0).  No ticks (or no data) leaves the fields None: the sample has no window measure."""
    out = {"win_s": SPREAD_WINDOW_S, "win_n": None, "win_n_bad": None, "win_n_pos": None, "win_mean_all": None, "win_median_all": None, "win_p90_all": None, "win_share_pos": None, "win_median_pos": None}
    try:
        end = pd.Timestamp(now).to_pydatetime().replace(tzinfo=dt.timezone.utc)
        ticks = mt5.copy_ticks_range(pair, end - dt.timedelta(seconds=SPREAD_WINDOW_S), end, mt5.COPY_TICKS_ALL)
    except Exception:
        return out
    if ticks is None or not pt:
        return out
    bid, ask = np.asarray(ticks["bid"], dtype=float), np.asarray(ticks["ask"], dtype=float)
    good = (ask >= bid) & (bid > 0)
    sp = ((ask - bid) / pt)[good]
    out["win_n"], out["win_n_bad"], out["win_n_pos"] = int(len(sp)), int((~good).sum()), int((sp > 0).sum())
    if len(sp):
        out["win_mean_all"], out["win_median_all"] = round(float(np.mean(sp)), 3), round(float(np.median(sp)), 3)
        out["win_p90_all"], out["win_share_pos"] = round(float(np.percentile(sp, 90)), 3), round(float((sp > 0).mean()), 4)
    if (sp > 0).any():
        out["win_median_pos"] = round(float(np.median(sp[sp > 0])), 3)
    return out


def swap_info(mt5, pair: str) -> dict:
    """The broker's swap settings of a pair as the terminal reports them (symbol_info): swap_long, swap_short (in the units of swap_mode; mode 1 = points) and the triple-swap day.  Market data, no account data."""
    info = mt5.symbol_info(pair)
    return {"swap_long": getattr(info, "swap_long", None), "swap_short": getattr(info, "swap_short", None), "swap_mode": getattr(info, "swap_mode", None),
            "swap_rollover3days": getattr(info, "swap_rollover3days", None)}


def entry_snapshot(mt5, symbol: str, now) -> dict:
    """What a dry-run or shadow entry stores about the moment it is taken (market data only): the server time, the symbol's point, the 60 s window of ticks ending now and the broker swaps."""
    pt = getattr(mt5.symbol_info(symbol), "point", None)
    return {"entry_server": str(pd.Timestamp(now)), "point": pt, **tick_window_stats(mt5, symbol, now, pt), **swap_info(mt5, symbol)}


def spread_sample_pair(mt5, priv, now, label: str, pair: str) -> dict:
    """LOGGING ONLY: one SPREAD_SAMPLE (private log) of one pair at this moment: bid, ask, tick age and market_closed (the last tick older than TICK_FRESH_S), the broker symbol spread and the 60 s window of ticks."""
    tick, info = mt5.symbol_info_tick(pair), mt5.symbol_info(pair)
    pt = getattr(info, "point", None)
    ok = tick is not None and pt
    age = tick_age_s(tick, now)
    closed = age is not None and age > TICK_FRESH_S
    bid, ask = (float(tick.bid), float(tick.ask)) if tick is not None else (None, None)
    pl = {"key": f"SPREAD-{label}-{pair}-{pd.Timestamp(now).strftime('%Y%m%dT%H%M')}", "label": label, "symbol": pair, "server_time": str(now),
          "spread_points": round(float(tick.ask - tick.bid) / pt, 1) if ok else None, "tick_time": getattr(tick, "time", None) if tick is not None else None,
          "tick_age_s": (None if age is None or age == float("inf") else round(age, 1)), "market_closed": bool(closed),
          "bid": bid, "ask": ask, "tick_flags": getattr(tick, "flags", None) if tick is not None else None, "tick_time_msc": getattr(tick, "time_msc", None) if tick is not None else None,
          "symbol_spread_points": getattr(info, "spread", None), "tick_valid": (ask >= bid and bid > 0) if ok else None}
    pl.update(tick_window_stats(mt5, pair, now, pt))
    priv.append("SPREAD_SAMPLE", pl)
    return pl


class Engine:
    """signals: ChainLog (committed file); private: ChainLog (gitignored).  orders_enabled is False unless the signal log holds a START record AND the job was given orders=True."""

    def __init__(self, mt5, signals, private, orders: bool = False, out=print, sleep=None, now_fn=None):
        self.mt5, self.sig, self.priv, self.out, self.sleep = mt5, signals, private, out, sleep
        self.now_fn = now_fn                      # server clock, for the tick-freshness check of closes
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
            snap = entry_snapshot(m, symbol, self.now_fn()) if self.now_fn else {}          # the 60 s window of ticks at the check, logged directly (2026-12-31)
            self.priv.append("DRYRUN_CHECK", {**base, "check_comment": getattr(chk, "comment", None), **snap, **(extra or {})})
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
    def _was_deferred(self, key) -> bool:
        return any(r["kind"] == "CLOSE_DEFERRED" for r in self.priv.find(key))

    def _defer_close(self, symbol, ticket, key, why, age, retcode) -> dict:
        self.priv.append("CLOSE_DEFERRED", {"key": key, "ticket": ticket, "symbol": symbol, "reason": why, "tick_age_s": (None if age is None or age == float("inf") else round(age, 1)), "retcode": retcode})
        self.out(f"close of {symbol} {ticket} deferred ({why}); position stays open until a run with a fresh tick (then flagged LATE_EXIT)")
        return {"state": "deferred", "why": why}

    def close_position(self, strategy, symbol, ticket, key, reason: str, late: bool = False) -> dict:
        m, magic = self.mt5, R.MAGIC[strategy]
        pos = [p for p in (m.positions_get(symbol=symbol) or []) if p.ticket == ticket and getattr(p, "magic", None) == magic]
        if not pos:
            self.priv.append("CLOSE_SKIPPED", {"key": key, "ticket": ticket, "reason": "position_not_found"})
            return {"state": "gone"}
        p = pos[0]
        tick = m.symbol_info_tick(symbol)
        age = tick_age_s(tick, self.now_fn() if self.now_fn else None)
        if age is not None and age > TICK_FRESH_S:            # market closed / no fresh quote: do NOT stop, defer to the next run with a fresh tick
            return self._defer_close(symbol, ticket, key, "no_fresh_tick", age, None)
        late = late or self._was_deferred(key)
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
        if OS.is_market_closed(res):                         # the broker says the market is closed: nothing executed, the position is still open, try again at the next run
            return self._defer_close(symbol, ticket, key, "market_closed_retcode", age, res.retcode)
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
