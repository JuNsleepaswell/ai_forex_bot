"""Pure signal / clock / cost functions for forward test F1 (no terminal, no network).  Bars are DataFrames indexed by the SERVER bar-open time with columns open, high, low, close."""
import datetime as dt

import numpy as np
import pandas as pd

import f1_rules as R
import study37_month_end_fix as S37


# ---------------------------------------------------------------------------------------------------------------------------------- clock
def server_to_london(t):
    """London wall clock = server wall clock minus 2 hours, always (Study 27 'always_eu')."""
    return pd.Timestamp(t) + pd.Timedelta(hours=R.LONDON_MINUS_SERVER_H)


def london_to_server(t):
    return pd.Timestamp(t) - pd.Timedelta(hours=R.LONDON_MINUS_SERVER_H)


def _last_sunday(year: int, month: int):
    d = pd.Timestamp(year=year, month=month, day=1) + pd.offsets.MonthEnd(0)
    return d - pd.Timedelta(days=(d.weekday() + 1) % 7)


def uk_bst(utc) -> bool:
    """UK summer time: from the last Sunday of March 01:00 UTC to the last Sunday of October 01:00 UTC."""
    u = pd.Timestamp(utc)
    a = _last_sunday(u.year, 3) + pd.Timedelta(hours=1)
    b = _last_sunday(u.year, 10) + pd.Timedelta(hours=1)
    return a <= u < b


def server_from_utc(utc) -> pd.Timestamp:
    """Server wall clock = London + 2 hours, always (Study 27 'always_eu') = UTC + 2 (winter) / + 3 (BST)."""
    u = pd.Timestamp(utc)
    return u + pd.Timedelta(hours=2 + (1 if uk_bst(u) else 0))


def utc_from_server(server) -> pd.Timestamp:
    """Inverse of server_from_utc (the two hours around the clock changes are never traded)."""
    s = pd.Timestamp(server)
    u3 = s - pd.Timedelta(hours=3)
    return u3 if uk_bst(u3) else s - pd.Timedelta(hours=2)


def london_to_utc(london) -> pd.Timestamp:
    return utc_from_server(london_to_server(london))


def split_forming(bars: pd.DataFrame, server_now) -> tuple:
    """(completed, forming): the bar dated the server's current date is still forming (or absent)."""
    today = pd.Timestamp(server_now).normalize()
    done = bars[bars.index.normalize() < today]
    form = bars[bars.index.normalize() == today]
    return done, form


# ---------------------------------------------------------------------------------------------------------------------------------- S1
def atr(done: pd.DataFrame, n: int = R.ATR_BARS):
    if len(done) < n + 1:
        return None
    h, l, c = done["high"].to_numpy(float), done["low"].to_numpy(float), done["close"].to_numpy(float)
    tr = np.maximum.reduce([h[1:] - l[1:], np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])])
    return float(tr[-n:].mean())


def week_end_positions(done: pd.DataFrame) -> list:
    """Positions (into done) of the last bar of every ISO week present in done."""
    iso = [tuple(x)[:2] for x in done.index.isocalendar()[["year", "week"]].to_numpy()]
    return [i for i in range(len(iso)) if i == len(iso) - 1 or iso[i] != iso[i + 1]]


def s1_signal(done: pd.DataFrame, forming_date):
    """C3 signal at the last COMPLETED bar if it is a week-end bar relative to the forming bar's date.  Returns (dict | None, reason)."""
    if len(done) == 0:
        return None, "no_bars"
    last = done.index[-1]
    if tuple(last.isocalendar())[:2] == tuple(pd.Timestamp(forming_date).isocalendar())[:2]:
        return None, "not_week_end"
    we = week_end_positions(done)
    if len(we) < R.MOMENTUM_WEEKS + 1:
        return None, "insufficient_history"
    a = atr(done)
    if a is None or a <= 0:
        return None, "no_atr"
    c_t, c_ref = float(done["close"].iloc[we[-1]]), float(done["close"].iloc[we[-1 - R.MOMENTUM_WEEKS]])
    ret = c_t / c_ref - 1.0
    if ret == 0:
        return None, "zero_return"
    return {"direction": 1 if ret > 0 else -1, "bar": str(last), "close": c_t, "ref_close": c_ref, "ret": ret, "atr": a, "sd": R.SL_ATR_MULT * a}, "ok"


def cost_price(pair: str, entry: float) -> tuple:
    """(spread_price, commission_price) in price units, the Study 33 / 27 convention."""
    spread = R.RT_COST_POINTS[pair] * R.POINT_SIZE[pair]
    comm = R.COMMISSION_USD_PER_LOT_RT / R.LOT_UNITS
    if pair in R.QUOTE_NOT_USD:
        comm *= entry
    return spread, comm


def s1_cost_ok(pair: str, sd: float, entry: float) -> bool:
    s, c = cost_price(pair, entry)
    return (s + c) <= R.COST_BUDGET_FRAC * sd


def sl_tp(direction: int, entry: float, sd: float) -> tuple:
    return entry - direction * sd, entry + direction * R.TP_R_MULT * sd


def bars_since(bars: pd.DataFrame, entry_bar_time) -> int:
    """Number of D1 bars (forming one included) with open time >= the entry bar; the entry bar counts as the 1st."""
    return int((bars.index >= pd.Timestamp(entry_bar_time)).sum())


def s1_time_exit_due(bars: pd.DataFrame, entry_bar_time) -> int:
    """0 = not yet, 1 = due (this is the MAX_HOLD_BARS-th bar), 2 = overdue."""
    n = bars_since(bars, entry_bar_time)
    return 0 if n < R.MAX_HOLD_BARS else (1 if n == R.MAX_HOLD_BARS else 2)


# ---------------------------------------------------------------------------------------------------------------------------------- S2
def last_trading_day(year: int, month: int) -> dt.date:
    d = (pd.Timestamp(year=year, month=month, day=1) + pd.offsets.MonthEnd(0)).date()
    while d.weekday() >= 5 or d.isoformat() in R.NYSE_CLOSED_MONTH_END:
        d -= dt.timedelta(days=1)
    return d


def is_s2_event_day(d) -> bool:
    d = pd.Timestamp(d).date()
    return d == last_trading_day(d.year, d.month)


def s2_signal(pair: str, t, spy: pd.Series, etf: pd.Series, fx_close: pd.Series) -> tuple:
    """Study 37 signal for one pair on event day t.  spy/etf: Tiingo adjusted closes indexed by date (data up to tm1 is enough).  fx_close: completed broker D1 closes indexed by server bar date.
    Returns (dict | None, reason)."""
    t = pd.Timestamp(t)
    idx = pd.DatetimeIndex(spy.index).sort_values()
    before = idx[idx < t]
    if len(before) == 0:
        return None, "no_spy_before_t"
    tm1 = before[-1]
    prev_month = idx[idx.to_period("M") == (t.to_period("M") - 1)]
    if len(prev_month) == 0:
        return None, "no_prev_month"
    p = prev_month[-1]
    if tm1 <= p or (t - tm1).days > 4:
        return None, "spy_dates_inconsistent"
    if tm1 not in etf.index or p not in etf.index:
        return None, "no_etf_close"
    r_us = S37.etf_return(spy, p, tm1)
    r_etf = S37.etf_return(etf, p, tm1)
    r_fx = S37.fx_return(pair, fx_close, p, tm1)
    if r_fx is None:
        return None, "no_d1_close"
    r_local = S37.local_return(r_etf, r_fx)
    x = S37.signal_x(r_local, r_us)
    if x == 0:
        return None, "zero_signal"
    side = 1 if x < 0 else -1                       # +1 long the foreign currency
    return {"x": float(x), "side": side, "direction": side * R.S2_PAIR_SIGN[pair], "p": str(p.date()), "tm1": str(tm1.date()), "r_us": r_us, "r_etf": r_etf, "r_fx": r_fx, "r_local": r_local}, "ok"


# ---------------------------------------------------------------------------------------------------------------------------------- S3
def s3_due_decisions(last_done_date, forming_date, dates=R.FOMC_DECISION_DATES) -> list:
    """Decision dates D whose FIRST bar strictly after D is the forming bar: last completed bar date <= D < forming bar date."""
    a, b = pd.Timestamp(last_done_date).normalize(), pd.Timestamp(forming_date).normalize()
    return [d for d in dates if a <= pd.Timestamp(d) < b]


def s3_exit_due(bars: pd.DataFrame, entry_bar_time) -> int:
    """Bars strictly after the entry bar (forming included) >= S3_HOLD_BARS: 0 not yet, 1 due (exactly), 2 overdue."""
    n = int((bars.index > pd.Timestamp(entry_bar_time)).sum())
    return 0 if n < R.S3_HOLD_BARS else (1 if n == R.S3_HOLD_BARS else 2)


# ---------------------------------------------------------------------------------------------------------------------------------- accounting
def notional_usd(pair: str, volume: float, price: float) -> float:
    units = volume * R.LOT_UNITS
    return units * price if pair in ("EURUSD", "GBPUSD", "AUDUSD") else units


def net_bp(pair: str, volume: float, entry_price: float, net_usd: float) -> float:
    return 1e4 * net_usd / notional_usd(pair, volume, entry_price)


def net_price_from_usd(pair: str, net_usd: float, volume: float, ref_price: float) -> float:
    """Net result in PRICE units: USD-quoted pairs net_usd / units; USDJPY / USDCAD (profit settled from the quote currency at about ref_price) net_usd x ref_price / units."""
    units = volume * R.LOT_UNITS
    return net_usd / units if pair not in R.QUOTE_NOT_USD else net_usd * ref_price / units


def net_r(pair: str, net_usd: float, volume: float, exit_price: float, sd: float) -> float:
    return net_price_from_usd(pair, net_usd, volume, exit_price) / sd
