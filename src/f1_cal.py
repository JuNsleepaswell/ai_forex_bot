"""Business-day calendars for the F1 shadow strategies X2 (Tokyo) and X3 (London).  Ported unchanged from src/study38_calendar.py of the study38 branch (Study 38 frozen block, gates commit cce1836): Japan from the
pinned `holidays` package (requirements.txt: holidays==0.111) plus the Tokyo bank closures 31 Dec and 1-3 Jan; England bank holidays for London.  Gotobi days: 5, 10, 15, 20, 25, 30 of the month, each moved BACK to the
preceding Tokyo business day if it is not one, plus the last Tokyo business day of the month; duplicates merged.  Pure functions, no price data; `holidays` is imported when first needed."""
import datetime as dt

_JP, _UK = {}, {}


def _holidays():
    import holidays                                  # noqa: PLC0415  (only the X shadow job needs it)
    return holidays


def _jp(year: int):
    if year not in _JP:
        _JP[year] = _holidays().country_holidays("JP", years=[year - 1, year, year + 1])
    return _JP[year]


def _uk(year: int):
    if year not in _UK:
        _UK[year] = _holidays().country_holidays("GB", subdiv="ENG", years=[year - 1, year, year + 1])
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


def is_gotobi(d: dt.date) -> bool:
    """d is an effective gotobi day (the sets of its own and of the next month are joined: a 5th moved back can land in the previous month)."""
    y2, m2 = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return d in gotobi_days(d.year, d.month) or d in gotobi_days(y2, m2)


def in_year_end_skip(d: dt.date) -> bool:
    """24 Dec .. 2 Jan inclusive (Study 38 B)."""
    return (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day <= 2)
