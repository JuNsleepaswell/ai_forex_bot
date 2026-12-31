"""Study 38 calendar tests against known years (no price data)."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import study38_calendar as C  # noqa: E402

D = dt.date


def test_pinned_holidays_version():
    import holidays
    assert holidays.__version__ == "0.111"
    assert "holidays==0.111" in open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "requirements.txt")).read()


def test_known_japanese_holidays_and_bank_closures():
    for d in (D(2018, 4, 30), D(2019, 5, 1), D(2019, 10, 22), D(2020, 7, 23), D(2020, 7, 24), D(2021, 7, 22), D(2021, 8, 9), D(2024, 9, 16), D(2024, 9, 23), D(2025, 1, 13), D(2023, 3, 21)):
        assert not C.is_tokyo_business_day(d), d
    for d in (D(2018, 12, 31), D(2019, 1, 2), D(2019, 1, 3), D(2025, 1, 1)):                 # bank closures (31 Dec, 2-3 Jan) and 1 Jan
        assert not C.is_tokyo_business_day(d), d
    for d in (D(2024, 9, 13), D(2024, 9, 17), D(2019, 1, 4), D(2018, 12, 28)):
        assert C.is_tokyo_business_day(d), d


def test_gotobi_september_2024():
    # 5 Thu, 10 Tue, 15 Sun -> Fri 13th (Mon 16 is a holiday), 20 Fri, 25 Wed, 30 Mon (= last business day)
    assert C.gotobi_days(2024, 9) == {D(2024, 9, 5), D(2024, 9, 10), D(2024, 9, 13), D(2024, 9, 20), D(2024, 9, 25), D(2024, 9, 30)}


def test_gotobi_february_and_december_and_weekend_end():
    f = C.gotobi_days(2024, 2)                                  # no 30th; 23 Feb is a holiday, last business day = Thu 29
    assert D(2024, 2, 29) in f and D(2024, 2, 5) in f and not any(d.day == 30 for d in f if d.month == 2)
    dec = C.gotobi_days(2018, 12)                               # 30 Dec Sunday -> Fri 28 Dec; 31 Dec closed -> last business day is Fri 28
    assert D(2018, 12, 28) in dec and D(2018, 12, 30) not in dec and D(2018, 12, 31) not in dec
    jan = C.gotobi_days(2021, 1)                                # 5 Jan 2021 Tue; 30 Sat -> Fri 29; last business day Fri 29 (31 Sun): merged
    assert D(2021, 1, 29) in jan and len([d for d in jan if d.month == 1]) == len(jan)


def test_gotobi_never_on_non_business_days_and_placebo_disjoint():
    g, p = C.gotobi_and_placebo(D(2018, 1, 1), D(2026, 1, 5))
    assert all(C.is_tokyo_business_day(d) for d in g + p) and not set(g) & set(p)
    assert 600 < len(g) < 620 and 1300 < len(p) < 1400 and 1900 < len(g) + len(p) < 2000


def test_london_calendar():
    assert not C.is_london_business_day(D(2024, 12, 25)) and not C.is_london_business_day(D(2024, 8, 26)) and not C.is_london_business_day(D(2022, 9, 19))
    assert C.is_london_business_day(D(2024, 8, 27))
    me = C.london_month_end_days(D(2024, 3, 1), D(2024, 5, 31))
    assert D(2024, 3, 28) in me and D(2024, 4, 30) in me and D(2024, 5, 31) in me          # 29 Mar Good Friday, 31 Mar Sun
    assert C.in_year_end_skip(D(2024, 12, 24)) and C.in_year_end_skip(D(2025, 1, 2)) and not C.in_year_end_skip(D(2025, 1, 3)) and not C.in_year_end_skip(D(2024, 12, 23))
