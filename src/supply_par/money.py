"""Money as integer cents: parse, format, and scale by a percent without floats."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

_RX = re.compile(r"(\d{1,7})(?:\.(\d{1,2}))?")


class MoneyError(ValueError):
    """The text is not a plain dollar amount."""


def parse_cents(text: str) -> int:
    """'12.3' -> 1230. Only plain non-negative amounts: no sign, symbol or thousands commas."""
    m = _RX.fullmatch(text.strip())
    if not m:
        raise MoneyError(f"{text!r} is not a dollar amount like 12.34")
    whole, frac = m.group(1), (m.group(2) or "").ljust(2, "0")
    return int(whole) * 100 + int(frac)


def fmt(cents: int, sign: bool = False) -> str:
    """1234567 -> '$12,345.67'; with sign, a leading + or - (and '$0.00' for zero)."""
    s = "-" if cents < 0 else ("+" if sign and cents > 0 else "")
    c = abs(cents)
    return f"{s}${c // 100:,}.{c % 100:02d}"


def fmt_whole(cents: int, sign: bool = False) -> str:
    """Rounded to whole dollars: 1234567 -> '$12,346'."""
    d = int((Decimal(abs(cents)) / 100).quantize(Decimal(1), ROUND_HALF_UP))
    s = "-" if cents < 0 and d else ("+" if sign and cents > 0 and d else "")
    return f"{s}${d:,}"


def pct_of(cents: int, pct: Decimal | int | float | str) -> int:
    """cents x pct / 100, rounded half up to a whole cent (away from zero for negatives)."""
    v = Decimal(cents) * Decimal(str(pct)) / 100
    q = v.copy_abs().quantize(Decimal(1), ROUND_HALF_UP)
    return int(q) if v >= 0 else -int(q)
