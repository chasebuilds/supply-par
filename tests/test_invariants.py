"""Properties that hold for every location-item in the demo, checked one by one."""

import math

import pytest
from demo_data import AN, POLICY, T

from supply_par.parmodel import stockout_risk

IDS = [f"{x['location']}-{x['item']}" for x in AN.recs]


@pytest.mark.parametrize("x", AN.recs, ids=IDS)
def test_recommendation_is_consistent(x):
    cover = x["review_days"] + x["lead_days"]
    assert x["suggested"] % x["pack_qty"] == 0
    assert x["change"] == x["suggested"] - x["par"]
    assert x["par_value_change"] == x["change"] * x["unit_cost"]
    assert x["value"] == x["on_hand"] * x["unit_cost"] and x["on_hand"] >= 0
    assert x["lead_days"] == POLICY.lead_time(x["category"])
    assert x["z"] == round(POLICY.z(x["critical"]), 3)
    if x["mean_daily"] > 0:
        raw = x["demand_cover"] + x["safety_stock"]
        assert x["suggested"] >= raw - 0.01
        assert x["suggested"] - x["pack_qty"] < raw + 0.01
        assert x["demand_cover"] == pytest.approx(x["mean_daily"] * cover, abs=0.01)
        assert x["risk_after"] <= 100 - x["service_level"] + 0.2
        assert x["safety_stock"] == pytest.approx(
            x["z"] * x["sd_daily"] * math.sqrt(cover), abs=0.02)
    else:
        assert x["suggested"] == 0
    if x["on_par"]:
        assert x["risk_now"] == pytest.approx(
            stockout_risk(x["par"], x["mean_daily"], x["sd_daily"], cover), abs=0.2)
    assert x["action"] in T["actions"]
    if x["action"] in ("raise", "lower"):
        assert abs(x["change"]) > POLICY.keep_band_pct * x["par"] / 100
    if x["action"] in ("keep", "review"):
        assert abs(x["change"]) <= POLICY.keep_band_pct * x["par"] / 100
    assert x["weekend_stockouts"] <= x["stockouts"]
    assert x["stockouts_window"] <= x["stockouts"]
    assert (x["excess"] > 0) == (x["mean_daily"] > 0 and x["on_hand"] > x["suggested"])
    if x["dead"]:
        assert x["on_hand"] > 0 and (x["days_since_issue"] is None
                                     or x["days_since_issue"] >= POLICY.dead_stock_days)
    if x["days_of_supply"] is not None:
        assert x["days_of_supply"] == pytest.approx(x["on_hand"] / x["mean_daily"], rel=0.02,
                                                    abs=0.1)
    assert len(x["weekday_mean"]) == 7


def test_lots_belong_to_dated_items_and_sum_to_on_hand_or_less():
    recs = {(x["location"], x["item"]): x for x in AN.recs}
    for lot in AN.lots:
        x = recs[(lot["location"], lot["item"])]
        assert x["shelf_life_days"] and lot["qty"] <= x["on_hand"]


def test_waste_value_matches_totals():
    assert sum(w["value"] for w in AN.waste) == T["wasted_value"]
    assert sum(m["waste_value"] for m in AN.months) == T["wasted_value"]


def test_stockout_lists_agree():
    assert len(AN.stockouts) == T["stockouts"] == sum(x["stockouts"] for x in AN.recs)
    assert sum(AN.weekday_stockouts) == T["stockouts"]
    assert sum(m["stockouts"] for m in AN.months) == T["stockouts"]
