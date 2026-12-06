from datetime import date

import pytest
from helpers import ITEMS, LOCS, PARS, POLICY, ds, item, par, rules_of, tx, with_policy

from supply_par.loader import InputError, latest_date, load, load_text, parse_items
from supply_par.model import ITEM_COLUMNS, LOCATION_COLUMNS, PAR_COLUMNS, TXN_COLUMNS


def test_clean_rows_have_no_findings():
    rows = [tx("receipt", 5), tx("issue", 2, "2026-03-02 11:00")]
    d, as_of = ds(rows)
    assert d.issues == [] and len(d.txns) == 2 and as_of == date(2026, 3, 2)


@pytest.mark.parametrize("over,msg", [
    ({"item_id": ""}, "blank item_id"), ({"description": ""}, "blank description"),
    ({"category": "IV Therapy"}, "category"), ({"uom": "GAL"}, "uom"),
    ({"unit_cost": "$2"}, "dollar amount"), ({"pack_qty": "0"}, "pack_qty"),
    ({"pack_qty": "x"}, "pack_qty"), ({"shelf_life_days": "0"}, "shelf_life_days"),
    ({"critical": "yes"}, "critical")])
def test_bad_item_row_stops_the_run(over, msg):
    with pytest.raises(InputError, match=msg):
        ds([], items=[item("A", **over)])


def test_duplicate_item():
    with pytest.raises(InputError, match="listed twice"):
        ds([], items=[ITEMS[0], ITEMS[0]])


def test_item_fields_parse():
    it = parse_items(ITEMS)
    assert it["B"].dated and it["B"].shelf_life_days == 60 and it["B"].pack_qty == 10
    assert not it["A"].dated and it["C"].critical and it["G"].unit_cost == 620


@pytest.mark.parametrize("locs,msg", [
    ([{"location_id": "", "name": "x", "unit_type": ""}], "blank location_id"),
    ([{"location_id": "U1", "name": "", "unit_type": ""}], "blank name"),
    ([LOCS[0], LOCS[0]], "listed twice")])
def test_bad_location_rows(locs, msg):
    with pytest.raises(InputError, match=msg):
        ds([], locs=locs, pars=[])


@pytest.mark.parametrize("row,msg", [
    (par("ZZ"), "not in locations"), (par("U1", "ZZ"), "not in items"),
    (par(level="-1"), "par_level"), (par(level="ten"), "par_level"),
    (par(level="5", rop="6"), "above par_level"), (par(review="0"), "review_days")])
def test_bad_par_rows(row, msg):
    with pytest.raises(InputError, match=msg):
        ds([], pars=[row])


def test_duplicate_par_row():
    with pytest.raises(InputError, match="two par rows"):
        ds([], pars=[par(), par()])


def test_blank_review_days_uses_policy_default():
    d, _ = ds([], pars=[par(review="")], policy=with_policy(default_review_days=3))
    assert d.pars[("U1", "A")].review_days == 3


def test_missing_column():
    heads = [",".join(c) + "\n" for c in (ITEM_COLUMNS, LOCATION_COLUMNS, PAR_COLUMNS)]
    with pytest.raises(InputError, match="missing column 'qty'"):
        load_text(*heads, ",".join(c for c in TXN_COLUMNS if c != "qty") + "\n", POLICY)


def test_missing_file(tmp_path):
    with pytest.raises(InputError, match="cannot read"):
        load(tmp_path / "a", tmp_path / "b", tmp_path / "c", tmp_path / "d", POLICY)


def test_non_utf8_file(tmp_path):
    f = tmp_path / "items.csv"
    f.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(InputError, match="UTF-8"):
        load(f, f, f, f, POLICY)


def test_bom_and_padded_headers_are_read(tmp_path):
    files = {}
    for name, cols, rows in (("i", ITEM_COLUMNS, ITEMS), ("l", LOCATION_COLUMNS, LOCS),
                             ("p", PAR_COLUMNS, PARS)):
        lines = [", ".join(cols)] + [",".join(f'"{r[c]}"' for c in cols) for r in rows]
        files[name] = tmp_path / name
        files[name].write_text("﻿" + "\n".join(lines) + "\n", encoding="utf-8")
    t = tmp_path / "t"
    t.write_text(",".join(TXN_COLUMNS) + "\nT1,2026-03-01 10:00,U1,A,receipt,4,EA,,\n",
                 encoding="utf-8")
    d, _ = load(files["i"], files["l"], files["p"], t, POLICY)
    assert len(d.txns) == 1 and d.items["A"].description == "IV start kit"


# one test per static rule ------------------------------------------------------------------

@pytest.mark.parametrize("row,field", [
    (tx(at="2026-02-30 09:15"), "timestamp"), (tx(qty="two"), "qty"), (tx(qty="0"), "qty"),
    (tx(qty="-1"), "qty"), (tx(qty="1.5"), "qty"), (tx(typ="transfer"), "type"),
    (dict(tx(), txn_id=""), "txn_id"), (tx(loc=""), "location_id"), (tx(iid=""), "item_id"),
    (dict(tx(), uom=""), "uom"),
    (tx("receipt", expiry="2026-13-01", iid="B", lot="L1"), "expiry")])
def test_pl009_unreadable(row, field):
    d, _ = ds([row])
    assert [(i.rule, i.field) for i in d.issues] == [("PL009", field)] and d.txns == []


def test_count_of_zero_is_readable():
    assert rules_of([tx("receipt", 3), tx("count", 0, "2026-03-02 11:00")]) == []


def test_pl006_duplicate_id_keeps_the_first():
    a = tx("receipt", 5, tid="T1")
    d, _ = ds([a, dict(a), tx("issue", 1, "2026-03-03 10:00")])
    assert [(i.rule, i.line) for i in d.issues] == [("PL006", 3)] and len(d.txns) == 2


def test_pl006_after_an_unreadable_first_copy():
    d, _ = ds([tx(qty="x", tid="T9"), tx("receipt", 2, tid="T9")])
    assert [i.rule for i in d.issues] == ["PL009", "PL006"]


def test_pl008_needs_an_as_of():
    row = tx("receipt", 5, "2026-07-01 08:00")
    assert rules_of([row]) == []
    assert rules_of([row], with_policy(as_of=date(2026, 6, 30))) == ["PL008"]


def test_pl008_same_day_is_not_future():
    assert rules_of([tx("receipt", 5, "2026-06-30 23:59")],
                    with_policy(as_of=date(2026, 6, 30))) == []


def test_pl002_unknown_item():
    d, _ = ds([tx(iid="NOPE")])
    assert [i.rule for i in d.issues] == ["PL002"] and d.txns == []


def test_pl003_unknown_location():
    assert rules_of([tx(loc="NOPE")]) == ["PL003"]


def test_pl010_unit_mismatch():
    d, _ = ds([tx("receipt", 5, uom="CS")])
    assert [i.rule for i in d.issues] == ["PL010"] and d.txns == []
    assert "stocked in EA" in d.issues[0].text


def test_pl007_expiry_on_or_before_receipt():
    for exp in ("2026-03-02", "2026-02-01"):
        d, _ = ds([tx("receipt", 10, iid="B", lot="L1", expiry=exp)])
        assert [i.rule for i in d.issues] == ["PL007"] and d.txns == []


def test_pl007_only_applies_to_receipts():
    rows = [tx("receipt", 10, "2026-03-01 06:00", iid="B", lot="L1", expiry="2026-04-01"),
            tx("return", 1, iid="B", lot="L1", expiry="2026-03-01")]
    assert rules_of(rows) == []


@pytest.mark.parametrize("lot,exp,field", [("", "2026-04-01", "lot"), ("L1", "", "expiry"),
                                           ("", "", "lot")])
def test_pl011_dated_item_without_lot_or_expiry_is_applied(lot, exp, field):
    d, _ = ds([tx("receipt", 10, iid="B", lot=lot, expiry=exp)])
    assert [(i.rule, i.field, i.severity) for i in d.issues] == [("PL011", field, "warning")]
    assert len(d.txns) == 1


def test_pl011_not_for_undated_items():
    assert rules_of([tx("receipt", 10, iid="A")]) == []


def test_pl004_receipt_without_par_row_is_applied():
    d, _ = ds([tx("receipt", 4, loc="U2", iid="C")])
    assert [i.rule for i in d.issues] == ["PL004"] and len(d.txns) == 1


def test_pl004_only_receipts():
    rows = [tx("receipt", 4, "2026-03-01 08:00", loc="U2", iid="C"),
            tx("issue", 1, loc="U2", iid="C")]
    assert rules_of(rows) == ["PL004"]


def test_first_matching_rule_wins():
    assert rules_of([tx(loc="NOPE", iid="NOPE")]) == ["PL002"]
    assert rules_of([tx("receipt", 1, "2026-07-02 08:00", loc="NOPE")],
                    with_policy(as_of=date(2026, 6, 30))) == ["PL008"]


def test_issue_lines_are_file_lines():
    d, _ = ds([tx("receipt", 5), tx(iid="NOPE"), tx(loc="NOPE")])
    assert [i.line for i in d.issues] == [3, 4]


def test_latest_date_skips_unreadable():
    assert latest_date([{"timestamp": "bad"}, {"timestamp": "2026-05-01 10:00"},
                        {"timestamp": "2026-04-01 10:00"}]) == date(2026, 5, 1)
    assert latest_date([{"timestamp": "bad"}]) is None


def test_rows_count_every_row():
    d, _ = ds([tx("receipt", 5), tx(qty="x"), tx(iid="NOPE")])
    assert d.rows == 3
