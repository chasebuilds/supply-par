from datetime import date, datetime

import pytest

from supply_par.dates import (
    WEEKDAYS,
    ParseError,
    days,
    fmt_stamp,
    is_weekend,
    month_key,
    parse_date,
    parse_stamp,
)


@pytest.mark.parametrize("text,want", [("2026-01-31", date(2026, 1, 31)),
                                       (" 2026-02-28 ", date(2026, 2, 28)),
                                       ("2028-02-29", date(2028, 2, 29))])
def test_parse_date_ok(text, want):
    assert parse_date(text) == want


@pytest.mark.parametrize("text", ["2026-02-29", "2026-13-01", "26-01-01", "2026/01/01",
                                  "", "2026-01-01 10:00", "01/02/2026"])
def test_parse_date_rejects(text):
    with pytest.raises(ParseError):
        parse_date(text)


@pytest.mark.parametrize("text,want", [("2026-03-02 07:05", datetime(2026, 3, 2, 7, 5)),
                                       ("2026-03-02T23:59", datetime(2026, 3, 2, 23, 59))])
def test_parse_stamp_ok(text, want):
    assert parse_stamp(text) == want


@pytest.mark.parametrize("text", ["2026-02-30 09:15", "2026-03-02", "2026-03-02 24:00",
                                  "2026-03-02 10:60", "2026-03-02 10:00:00", "10:00",
                                  "2026-03-02 10:00Z"])
def test_parse_stamp_rejects(text):
    with pytest.raises(ParseError):
        parse_stamp(text)


def test_fmt_stamp_round_trips():
    t = datetime(2026, 6, 30, 5, 45)
    assert parse_stamp(fmt_stamp(t)) == t and fmt_stamp(t) == "2026-06-30 05:45"


def test_days_inclusive_and_empty():
    assert days(date(2026, 1, 30), date(2026, 2, 2)) == [
        date(2026, 1, 30), date(2026, 1, 31), date(2026, 2, 1), date(2026, 2, 2)]
    assert days(date(2026, 2, 2), date(2026, 2, 1)) == []


def test_month_key_and_weekend():
    assert month_key(date(2026, 3, 9)) == "2026-03"
    assert is_weekend(date(2026, 6, 27)) and is_weekend(date(2026, 6, 28))
    assert not is_weekend(date(2026, 6, 29))
    assert WEEKDAYS[date(2026, 6, 27).weekday()] == "Sat"
