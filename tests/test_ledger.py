from datetime import date, datetime

import pytest

from supply_par.ledger import Book
from supply_par.model import Txn

_N = [0]


def t(typ, qty, at="2026-03-02 10:00", lot="", expiry=None):
    _N[0] += 1
    return Txn(_N[0], f"T{_N[0]}", datetime.fromisoformat(at), "U1", "A", typ, qty, "EA", lot,
               date.fromisoformat(expiry) if expiry else None)


def play(*rows):
    b = Book()
    return b, [b.apply(r, 3, 20) for r in rows]


def test_receipt_issue_return():
    b, out = play(t("receipt", 10), t("issue", 4), t("return", 1))
    assert b.on_hand == 7 and out == [None, None, None]
    assert b.issued[date(2026, 3, 2)] == 4 and b.returned[date(2026, 3, 2)] == 1


def test_pl001_issue_over_on_hand_is_not_applied():
    b, out = play(t("receipt", 3), t("issue", 5), t("issue", 3))
    assert out == [None, "PL001", None] and b.on_hand == 0
    assert b.issued[date(2026, 3, 2)] == 3


def test_pl001_waste_over_on_hand():
    _, out = play(t("receipt", 2, lot="L1", expiry="2026-04-01"),
                  t("waste", 3, lot="L1"))
    assert out == [None, "PL001"]


def test_pl001_on_an_empty_book_does_not_open_it():
    b, out = play(t("issue", 1), t("count", 9, "2026-03-03 03:00"))
    assert out == ["PL001", None] and b.count_adjust == [] and b.on_hand == 9


def test_fefo_draws_earliest_expiry_first():
    b, _ = play(t("receipt", 5, lot="LATE", expiry="2026-09-01"),
                t("receipt", 5, lot="SOON", expiry="2026-05-01"), t("issue", 6))
    assert [(x.lot, x.qty) for x in b.lots_on_hand()] == [("LATE", 4)]


def test_undated_stock_is_drawn_last():
    b, _ = play(t("receipt", 3), t("receipt", 3, lot="L1", expiry="2026-05-01"),
                t("issue", 3))
    assert [(x.lot, x.qty) for x in b.lots_on_hand()] == [("", 3)]


def test_same_lot_merges():
    b, _ = play(t("receipt", 3, lot="L1", expiry="2026-05-01"),
                t("receipt", 2, lot="L1", expiry="2026-05-01"))
    assert len(b.lots) == 1 and b.on_hand == 5 and b.receipts == 2 and b.received == 5


def test_pl012_issue_from_an_expired_lot():
    b, out = play(t("receipt", 5, "2026-03-01 06:00", "L1", "2026-03-01"),
                  t("issue", 1, "2026-03-02 09:00"))
    assert out == [None, "PL012"] and b.expired_draws == 1 and b.on_hand == 4


def test_issue_on_the_expiry_day_is_fine():
    _, out = play(t("receipt", 5, "2026-02-01 06:00", "L1", "2026-03-02"),
                  t("issue", 1, "2026-03-02 23:00"))
    assert out == [None, None]


def test_waste_takes_the_named_lot_first():
    b, _ = play(t("receipt", 5, lot="SOON", expiry="2026-03-01"),
                t("receipt", 5, lot="OLD", expiry="2026-02-01"),
                t("waste", 5, "2026-03-05 05:45", lot="SOON"))
    assert [x.lot for x in b.lots] == ["OLD"]
    assert b.wasted[0].lot == "SOON" and b.wasted[0].qty == 5


def test_return_goes_back_to_the_last_lot_drawn():
    b, _ = play(t("receipt", 2, lot="A1", expiry="2026-05-01"),
                t("receipt", 2, lot="B1", expiry="2026-06-01"), t("issue", 3), t("return", 1))
    assert {x.lot: x.qty for x in b.lots} == {"B1": 2}


def test_return_with_lot_goes_to_that_lot():
    b, _ = play(t("receipt", 2, lot="A1", expiry="2026-05-01"),
                t("return", 1, lot="Z9", expiry="2026-07-01"))
    assert {x.lot: x.qty for x in b.lots} == {"A1": 2, "Z9": 1}


def test_return_on_an_untouched_book_is_undated():
    b, _ = play(t("return", 2))
    assert [(x.lot, x.expiry, x.qty) for x in b.lots] == [("", None, 2)]


def test_opening_count_is_not_judged():
    b, out = play(t("count", 40, "2026-01-01 00:00"))
    assert out == [None] and b.on_hand == 40 and b.count_adjust == []


@pytest.mark.parametrize("book,count,rule", [
    (20, 17, None), (20, 16, None), (20, 15, "PL005"), (20, 25, "PL005"), (100, 85, None),
    (100, 79, "PL005"),
    (2, 6, "PL005"), (2, 5, None), (0, 4, "PL005"), (0, 3, None), (10, 0, "PL005")])
def test_pl005_needs_both_units_and_percent(book, count, rule):
    rows = [t("receipt", book, "2026-03-01 06:00")] if book else [
        t("receipt", 1, "2026-03-01 06:00"), t("issue", 1, "2026-03-01 07:00")]
    _, out = play(*rows, t("count", count, "2026-03-02 03:00"))
    assert out[-1] == rule


def test_count_shrink_and_found_stock():
    b, _ = play(t("receipt", 10, lot="L1", expiry="2026-05-01"), t("count", 8),
                t("count", 9, "2026-03-03 03:00"))
    assert b.count_adjust == [(datetime(2026, 3, 2, 10), -2), (datetime(2026, 3, 3, 3), 1)]
    assert [(x.lot, x.qty) for x in b.lots] == [("L1", 9)]


def test_stockout_opens_at_zero_and_closes_on_receipt():
    b, _ = play(t("receipt", 2, "2026-03-02 06:00"), t("issue", 2, "2026-03-02 10:00"),
                t("receipt", 5, "2026-03-03 06:00"))
    assert len(b.stockouts) == 1
    so = b.stockouts[0]
    assert so.start == datetime(2026, 3, 2, 10) and so.end == datetime(2026, 3, 3, 6)
    assert so.hours(datetime(2026, 4, 1)) == 20


def test_open_stockout_runs_to_until():
    b, _ = play(t("receipt", 1, "2026-03-02 06:00"), t("issue", 1, "2026-03-02 12:00"))
    assert b.stockouts[0].end is None
    assert b.stockouts[0].hours(datetime(2026, 3, 3, 0)) == 12


def test_empty_book_before_first_stock_is_not_a_stockout():
    b, _ = play(t("count", 0, "2026-01-01 00:00"), t("receipt", 3), t("issue", 3))
    assert len(b.stockouts) == 1


def test_waste_to_zero_and_count_to_zero_are_stockouts():
    b, _ = play(t("receipt", 2, "2026-03-01 06:00", "L1", "2026-03-01"),
                t("waste", 2, "2026-03-02 05:45", "L1"), t("receipt", 3, "2026-03-03 06:00"),
                t("count", 0, "2026-03-04 03:00"))
    assert len(b.stockouts) == 2


def test_trace_records_changes_only():
    b, _ = play(t("receipt", 3, "2026-03-02 06:00"), t("count", 3, "2026-03-02 07:00"),
                t("issue", 1, "2026-03-02 08:00"))
    assert [q for _, q in b.trace] == [0, 3, 2]


def test_last_issue():
    b, _ = play(t("receipt", 5, "2026-03-01 06:00"), t("issue", 1, "2026-03-04 09:00"),
                t("return", 1, "2026-03-05 09:00"))
    assert b.last_issue == date(2026, 3, 4)
