"""Strict date and timestamp parsing: YYYY-MM-DD and YYYY-MM-DD HH:MM, no time zones."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_STAMP = re.compile(r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class ParseError(ValueError):
    """The text is not a date or timestamp this tool reads."""


def parse_date(text: str) -> date:
    m = _DATE.fullmatch(text.strip())
    if not m:
        raise ParseError(f"{text!r} is not YYYY-MM-DD")
    y, mo, d = (int(g) for g in m.groups())
    try:
        return date(y, mo, d)
    except ValueError as e:
        raise ParseError(f"{text!r} is not a real date") from e


def parse_stamp(text: str) -> datetime:
    m = _STAMP.fullmatch(text.strip())
    if not m:
        raise ParseError(f"{text!r} is not YYYY-MM-DD HH:MM")
    y, mo, d, hh, mm = (int(g) for g in m.groups())
    try:
        return datetime(y, mo, d, hh, mm)
    except ValueError as e:
        raise ParseError(f"{text!r} is not a real date and time") from e


def fmt_stamp(t: datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M")


def days(first: date, last: date) -> list[date]:
    """Every day from first to last inclusive; empty when last is before first."""
    return [first + timedelta(n) for n in range((last - first).days + 1)]


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def is_weekend(d: date) -> bool:
    return d.weekday() >= 5
