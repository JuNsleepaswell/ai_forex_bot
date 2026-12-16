"""Order-outcome reconciliation after an MT5 order_send that did not return DONE (Bug #28).

A retcode of 10012 (request timeout) or a None result does NOT mean the order failed: the terminal may fill it later.  Any caller
that treats a timeout as 'not placed' can leave untracked positions.  After a non-DONE result, poll positions and deal history by
magic number for a window before declaring anything, and treat a still-unknown order as possibly filled."""
import time

RETCODE_TIMEOUT = 10012


def _mine(items, magic, symbol):
    return [x for x in (items or []) if getattr(x, "magic", None) == magic and (symbol is None or getattr(x, "symbol", None) == symbol)]


def reconcile_order(mt5, symbol, magic, known_tickets, deals_fn=None, window_s=60.0, interval_s=2.0, sleep=time.sleep, clock=time.monotonic):
    """Poll for a position (or an entry deal) with this magic that is not in known_tickets.

    Returns {"state": "filled", "tickets": [...]} as soon as one appears, else {"state": "unknown_possibly_filled", "tickets": []}.
    It never returns a 'failed' state: an order whose outcome could not be observed inside the window may still fill."""
    known = set(known_tickets)
    t0 = clock()
    while True:
        new = [p.ticket for p in _mine(mt5.positions_get(symbol=symbol), magic, symbol) if p.ticket not in known]
        if not new:                                    # a fill that was already closed shows only in history
            deals = _mine(deals_fn(), magic, symbol) if deals_fn else []   # caller supplies the range with the server clock (Bug #22)
            new = sorted({d.position_id for d in deals if getattr(d, "entry", None) == mt5.DEAL_ENTRY_IN and d.position_id not in known})
        if new:
            return {"state": "filled", "tickets": list(new)}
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
