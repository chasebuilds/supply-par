from decimal import Decimal

import pytest

from supply_par.money import MoneyError, fmt, fmt_whole, parse_cents, pct_of


@pytest.mark.parametrize("text,cents", [("0", 0), ("12", 1200), ("12.3", 1230),
                                        ("12.34", 1234), ("0.02", 2), (" 9.50 ", 950),
                                        ("1234567.89", 123456789)])
def test_parse_cents(text, cents):
    assert parse_cents(text) == cents


@pytest.mark.parametrize("text", ["", "-1.00", "$1.00", "1,000.00", "1.234", "abc", "1.",
                                  ".5", "12345678.00"])
def test_parse_cents_rejects(text):
    with pytest.raises(MoneyError):
        parse_cents(text)


@pytest.mark.parametrize("cents,sign,want", [(0, False, "$0.00"), (5, False, "$0.05"),
                                             (123456789, False, "$1,234,567.89"),
                                             (-1250, False, "-$12.50"), (1250, True, "+$12.50"),
                                             (-1250, True, "-$12.50"), (0, True, "$0.00")])
def test_fmt(cents, sign, want):
    assert fmt(cents, sign) == want


@pytest.mark.parametrize("cents,sign,want", [(1234567, False, "$12,346"), (149, False, "$1"),
                                             (150, False, "$2"), (-150, True, "-$2"),
                                             (40, True, "$0"), (-40, True, "$0"),
                                             (366301, True, "+$3,663")])
def test_fmt_whole(cents, sign, want):
    assert fmt_whole(cents, sign) == want


@pytest.mark.parametrize("cents,pct,want", [(10000, 25, 2500), (1, 25, 0), (2, 25, 1),
                                            (-2, 25, -1), (-366301, Decimal("25"), -91575),
                                            (999, "12.5", 125), (0, 25, 0)])
def test_pct_of_rounds_half_away_from_zero(cents, pct, want):
    assert pct_of(cents, pct) == want


def test_pct_of_never_uses_binary_float_error():
    assert pct_of(1005, 10) == 101 and pct_of(-1005, 10) == -101
