"""The generator: deterministic, plants each rule exactly, and tells the planted story."""

from collections import Counter
from datetime import date

import pytest
from demo_data import AN, COUNTS, INPUTS, ITEMS, PARS, POLICY, RECS, TXNS, T

from supply_par.analysis import analyze
from supply_par.catalog import CATALOG
from supply_par.demo import (
    AS_OF,
    DEAD,
    FIRST,
    LOCATIONS,
    NON_PAR,
    PLANTED,
    SEED,
    STORY_EXP,
    STORY_OUT,
    demo_inputs,
)
from supply_par.loader import load_text
from supply_par.model import ITEM_COLUMNS, LOCATION_COLUMNS, PAR_COLUMNS, TXN_COLUMNS
from supply_par.rules import RULES

IDS = {r["description"]: r["item_id"] for r in ITEMS.values()}


@pytest.mark.parametrize("rid", list(RULES))
def test_every_rule_fires_exactly_its_planted_count(rid):
    assert COUNTS[rid] == PLANTED[rid] > 0


def test_nothing_else_fires():
    assert set(COUNTS) == set(PLANTED) == set(RULES)
    assert sum(COUNTS.values()) == sum(PLANTED.values()) == len(AN.issues) == 37


def test_each_flagged_row_has_one_finding():
    assert T["flagged_rows"] == T["issues"]


def test_generator_is_deterministic():
    assert demo_inputs(SEED) == INPUTS


def test_a_different_seed_differs_but_still_plants_exactly():
    other = demo_inputs(7)
    assert other[3] != INPUTS[3]
    an = analyze(*load_text(*other, POLICY), POLICY)
    assert dict(Counter(i.rule for i in an.issues)) == PLANTED


def test_seed_and_dates_are_fixed():
    assert isinstance(SEED, int) and AS_OF == POLICY.as_of == date(2026, 6, 30)
    assert FIRST == date(2026, 1, 1) and T["first_day"] == "2026-01-01"


@pytest.mark.parametrize("text,cols", [(0, ITEM_COLUMNS), (1, LOCATION_COLUMNS),
                                       (2, PAR_COLUMNS), (3, TXN_COLUMNS)])
def test_headers(text, cols):
    assert INPUTS[text].splitlines()[0] == ",".join(cols)


def test_scale():
    assert T["items"] == len(CATALOG) == 152 and T["locations"] == len(LOCATIONS) == 3
    assert T["location_items"] > 300 and len(PARS) == T["on_par"]
    assert 40000 < T["rows"] < 80000


def test_timestamps_are_sorted_except_planted_bad_ones():
    stamps = [r["timestamp"] for r in TXNS if r["timestamp"] != "2026-02-30 09:15"]
    assert stamps == sorted(stamps)


def test_item_ids_are_unique_and_sequential():
    assert list(ITEMS) == [f"IT{1001 + n}" for n in range(len(CATALOG))]


def test_story_stockout_item():
    so = AN.story["stockout"]
    assert (so["location"], so["description"]) == STORY_OUT
    assert so["stockouts"] >= 30 and so["weekend"] * 2 > so["stockouts"]
    assert so["weekends_hit"] >= 20 and so["weekends"] == 26
    assert so["suggested"] > so["par"] and so["risk_after"] < 100 - so["service_level"]
    assert so["risk_now"] > 10


def test_story_stockout_weekend_demand_is_higher():
    wd = AN.story["stockout"]["weekday_mean"]
    assert min(wd[5:]) > max(wd[:5]) * 1.2


def test_story_expiry_item():
    ex = AN.story["expiry"]
    assert (ex["location"], ex["description"]) == STORY_EXP
    assert ex["wasted_lots"] >= 3 and ex["days_per_pack"] > 2 * ex["shelf_life_days"]
    assert ex["wasted_value"] == max(x["wasted_value"] for x in AN.recs)


def test_planted_dead_stock():
    dead = {(x["location"], x["description"]) for x in AN.recs if x["dead"]}
    assert {d for d in DEAD if (d[0], d[1]) in dead} == set(DEAD) - {
        d for d in DEAD if RECS[(d[0], IDS[d[1]])]["on_hand"] == 0}
    assert len(dead) >= 6


def test_non_par_stock_gets_the_right_actions():
    acts = {RECS[(loc, IDS[d])]["action"] for loc, d in NON_PAR}
    assert acts == {"add to par", "return to stores"}


def test_some_expired_lots_are_on_the_shelf():
    assert T["expired_lots"] >= 1 and T["expiring_lots"] >= 1


def test_every_action_kind_appears():
    assert all(T["actions"][a] for a in ("raise", "lower", "keep", "review", "add to par",
                                         "remove from par", "return to stores"))


def test_dated_receipts_carry_lot_and_expiry_except_planted():
    dated = {i for i, r in ITEMS.items() if r["shelf_life_days"]}
    bare = [r for r in TXNS if r["type"] == "receipt" and r["item_id"] in dated
            and not (r["lot"] and r["expiry"])]
    assert len(bare) == PLANTED["PL011"]


def test_undated_items_never_carry_lots():
    undated = {i for i, r in ITEMS.items() if not r["shelf_life_days"]}
    assert not any(r["lot"] for r in TXNS if r["item_id"] in undated)


def test_returns_only_on_undated_items():
    dated = {i for i, r in ITEMS.items() if r["shelf_life_days"]}
    assert not any(r["type"] == "return" and r["item_id"] in dated for r in TXNS)


def test_waste_rows_name_a_lot_and_come_after_expiry():
    waste = [r for r in TXNS if r["type"] == "waste"]
    assert waste and all(r["lot"] and r["expiry"] < r["timestamp"][:10] for r in waste)


def test_counts_run_on_the_fifteenth():
    assert {r["timestamp"][8:16] for r in TXNS if r["type"] == "count"} == {"15 03:00"}


def test_catalog_descriptions_are_unique():
    assert len({c[0] for c in CATALOG}) == len(CATALOG)


@pytest.mark.parametrize("entry", CATALOG, ids=lambda c: c[0])
def test_catalog_entry_is_well_formed(entry):
    desc, cat, uom, pack, cost, shelf, crit, cls, where = entry
    assert cat in POLICY.lead_times and uom in ("EA", "BX", "PK", "CS", "RL", "BT")
    assert pack >= 1 and float(cost) > 0 and shelf >= 0 and isinstance(crit, bool)
    assert cls in "FMSV" and where and set(where) <= set("WIE")
