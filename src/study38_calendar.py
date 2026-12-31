#!/usr/bin/env python3
"""
study38_calendar.py -- Study 38 business-day calendars (pure functions, no price data).  Japan from `holidays` (pinned in requirements.txt: holidays==0.111) plus the Tokyo bank closures 31 Dec and 2-3 Jan
(1 Jan is a national holiday); the UK (England) bank holidays for London business days.  Gotobi days: 5, 10, 15, 20, 25, 30 of the month, each moved BACK to the preceding Tokyo business day if it is not one,
plus the last Tokyo business day of the month; duplicates merged.
"""
import datetime as dt

import holidays

_JP, _UK = {}, {}


def _jp(year: int):
    if year not in _JP:
        _JP[year] = holidays.country_holidays("JP", years=[year - 1, year, year + 1])
    return _JP[year]


def _uk(year: int):
    if year not in _UK:
        _UK[year] = holidays.country_holidays("GB", subdiv="ENG", years=[year - 1, year, year + 1])
    return _UK[year]


def is_tokyo_business_day(d: dt.date) -> bool:
    if d.weekday() >= 5 or d in _jp(d.year):
        return False
    return not ((d.month == 12 and d.day == 31) or (d.month == 1 and d.day in (1, 2, 3)))


def is_london_business_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in _uk(d.year)


def prev_tokyo_business_day(d: dt.date) -> dt.date:
    while not is_tokyo_business_day(d):
        d -= dt.timedelta(days=1)
    return d


def last_business_day_of_month(year: int, month: int, is_bd) -> dt.date:
    d = dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)
    while not is_bd(d):
        d -= dt.timedelta(days=1)
    return d


def gotobi_days(year: int, month: int) -> set:
    """Effective gotobi days attached to this calendar month."""
    out = set()
    for day in (5, 10, 15, 20, 25, 30):
        try:
            d = dt.date(year, month, day)
        except ValueError:                                    # no 30 February
            continue
        out.add(prev_tokyo_business_day(d))
    out.add(last_business_day_of_month(year, month, is_tokyo_business_day))
    return out


def tokyo_business_days(first: dt.date, last: dt.date) -> list:
    d, out = first, []
    while d <= last:
        if is_tokyo_business_day(d):
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def gotobi_and_placebo(first: dt.date, last: dt.date) -> tuple:
    """(gotobi days, placebo days) within [first, last]: placebo = every other Tokyo business day."""
    g = set()
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        g |= gotobi_days(y, m)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    g = {d for d in g if first <= d <= last}
    bd = tokyo_business_days(first, last)
    return sorted(g), [d for d in bd if d not in g]


def london_month_end_days(first: dt.date, last: dt.date) -> set:
    """The last London business day of every calendar month (every quarter-end is one of them)."""
    out, (y, m) = set(), (first.year, first.month)
    while (y, m) <= (last.year, last.month):
        out.add(last_business_day_of_month(y, m, is_london_business_day))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def in_year_end_skip(d: dt.date) -> bool:
    """24 Dec .. 2 Jan inclusive (Study 38 B)."""
    return (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day <= 2)
