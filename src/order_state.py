"""Order-outcome reconciliation after an MT5 order_send that did not return DONE (Bug #28).

A retcode of 10012 (request timeout) or a None result does NOT mean the order failed: the terminal may fill it later.  Any caller
that treats a timeout as 'not placed' can leave untracked positions.  After a non-DONE result, poll positions and deal history by
magic number for a window before declaring anything, and treat a still-unknown order as possibly filled."""
import time

RETCODE_TIMEOUT = 10012


def _mine(items, magic, symbol):
    return [x for x in (items or []) if getattr(x, "magic", None) == magic and (symbol is None or getattr(x, "symbol", None) == symbol)]


def reconcile_order(mt5, symbol, magic, known_tickets, deals_fn=None, window_s=60.0, interval_s=2.0, sleep=None, clock=None,
                    known_orders=None):
    """Poll for a position (or an entry deal) with this magic that is not in known_tickets.

    Returns {"state": "filled", "tickets": [...]} as soon as one appears, else {"state": "unknown_possibly_filled", "tickets": []}.
    With known_orders (a set of pending-order tickets) a new pending order with our magic is reported as {"state": "pending", ...}.
    It never returns a 'failed' state: an order whose outcome could not be observed inside the window may still fill."""
    sleep, clock = sleep or time.sleep, clock or time.monotonic    # resolved at call time so tests can patch time.sleep
    known = set(known_tickets)
    t0 = clock()
    while True:
        new = [p.ticket for p in _mine(mt5.positions_get(symbol=symbol), magic, symbol) if p.ticket not in known]
        if not new:                                    # a fill that was already closed shows only in history
            deals = _mine(deals_fn(), magic, symbol) if deals_fn else []   # caller supplies the range with the server clock (Bug #22)
            new = sorted({d.position_id for d in deals if getattr(d, "entry", None) == mt5.DEAL_ENTRY_IN and d.position_id not in known})
        if new:
            return {"state": "filled", "tickets": list(new)}
        if known_orders is not None:
            po = [o.ticket for o in _mine(mt5.orders_get(symbol=symbol), magic, symbol) if o.ticket not in set(known_orders)]
            if po:
                return {"state": "pending", "tickets": po}
        if clock() - t0 >= window_s:
            return {"state": "unknown_possibly_filled", "tickets": []}
        sleep(interval_s)


def position_ticket_of(mt5, result, symbol, magic, known_tickets):
    """The position opened by a DONE deal: from the result's deal id (history), else the one new position with our magic."""
    if getattr(result, "deal", 0):
        ds = mt5.history_deals_get(ticket=result.deal) or []
        if ds and ds[0].position_id:
            return ds[0].position_id
    new = [p.ticket for p in _mine(mt5.positions_get(symbol=symbol), magic, symbol) if p.ticket not in set(known_tickets)]
    return new[0] if len(new) == 1 else None


def reconcile_close(mt5, symbol, ticket, window_s=30.0, interval_s=2.0, sleep=None, clock=None):
    """After a non-DONE close request: poll until the position is gone ("closed") or the window ends ("still_open_unknown").
    A close that was reported as a timeout may still execute, so 'still_open_unknown' is not 'the close failed'."""
    sleep, clock = sleep or time.sleep, clock or time.monotonic
    t0 = clock()
    while True:
        if not [p for p in (mt5.positions_get(symbol=symbol) or []) if p.ticket == ticket]:
            return {"state": "closed", "tickets": [ticket]}
        if clock() - t0 >= window_s:
            return {"state": "still_open_unknown", "tickets": []}
        sleep(interval_s)


# Retcodes that state the broker REFUSED the request: nothing was executed, so there is nothing to wait for.
DEFINITE_REJECTIONS = frozenset({10004,   # requote
                                 10006,   # request rejected
                                 10013,   # invalid request
                                 10014,   # invalid volume
                                 10015,   # invalid price
                                 10016,   # invalid stops
                                 10019})  # no money
# Retcodes that state the market is CLOSED or has no quotes: nothing was executed and the same request can succeed later (holiday exit deferral).
MARKET_CLOSED_RETCODES = frozenset({10018,   # market closed
                                    10021})  # no quotes to process the request
RETCODE_PARTIAL = 10010
SUCCESS_RETCODES = frozenset({10009})   # done (10008 'placed' on a market order is unexpected, so it is looked up)


def is_market_closed(result) -> bool:
    return result is not None and getattr(result, "retcode", None) in MARKET_CLOSED_RETCODES


def is_definite_rejection(result) -> bool:
    return result is not None and getattr(result, "retcode", None) in DEFINITE_REJECTIONS


def is_ambiguous(result) -> bool:
    """True when the outcome must be looked up: no result (None), 10012 timeout, 10031 no connection, or ANY code not known to be a
    definite rejection or a success (an unrecognised code is treated as ambiguous)."""
    if result is None:
        return True
    rc = getattr(result, "retcode", None)
    return rc not in DEFINITE_REJECTIONS and rc not in SUCCESS_RETCODES and rc != RETCODE_PARTIAL   # 10010 is handled explicitly, not polled


is_indeterminate = is_ambiguous   # earlier name


def is_partial(result) -> bool:
    return result is not None and getattr(result, "retcode", None) == RETCODE_PARTIAL


def fill_from_deals(mt5, result, entry) -> dict | None:
    """What a DONE / PARTIAL request actually executed, from deal history (never from the requested volume).

    Returns {"position_id", "volume", "price" (volume-weighted), "commission", "deals": [...]} summed over the deals of the result's position
    with the given entry type (mt5.DEAL_ENTRY_IN / DEAL_ENTRY_OUT), or None when the deals cannot be found."""
    pid = None
    if getattr(result, "deal", 0):
        first = mt5.history_deals_get(ticket=result.deal) or []
        pid = first[0].position_id if first else None
    if pid is None and getattr(result, "order", 0):
        pid = result.order
    if not pid:
        return None
    deals = [d for d in (mt5.history_deals_get(position=pid) or []) if d.entry == entry and d.volume > 0]
    if not deals:
        return None
    vol = float(sum(d.volume for d in deals))
    return {"position_id": pid, "volume": vol, "price": float(sum(d.price * d.volume for d in deals) / vol),
            "commission": float(sum(d.commission for d in deals)), "deals": deals}


def shortfall_message(symbol, requested, filled) -> str:
    return f"[{symbol}] PARTIAL FILL (10010): requested {requested}, filled {filled}, shortfall {round(requested - filled, 8)}; remainder NOT resubmitted"
