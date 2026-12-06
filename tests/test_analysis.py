import math
from datetime import date, timedelta

import pytest
from helpers import daily, rec, run, tx, with_policy

from supply_par.analysis import ACTIONS, close_by_day
from supply_par.ledger import Book

P = with_policy(as_of=date(2026, 6, 30))


def test_flat_demand_gives_cover_demand_and_no_safety():
    x = rec(run(daily(per_day=2), P))
    assert x["mean_daily"] == 2 and x["sd_daily"] == 0
    assert x["review_days"] == 1 and x["lead_days"] == 1 and x["suggested"] == 4
    assert x["change"] == -6 and x["action"] == "lower"
    assert x["par_value_change"] == -1200 and x["holding_change"] == -300


def test_window_is_the_last_91_days_ending_as_of():
    an = run(daily(per_day=2), P)
    assert an.window == (date(2026, 4, 1), date(2026, 6, 30))
    assert an.totals["window_days"] == 91 and rec(an)["window_issued"] == 182


def test_usage_outside_the_window_is_ignored():
    rows = daily(per_day=2) + [tx("receipt", 50, "2026-02-01 06:00"),
                               tx("issue", 50, "2026-02-01 10:00")]
    assert rec(run(rows, P))["mean_daily"] == 2


def test_returns_net_against_issues():
    rows = daily(per_day=2) + [tx("return", 91, "2026-06-30 20:00")]
    assert rec(run(rows, P))["mean_daily"] == pytest.approx(1.0)


def test_sd_and_safety_stock_by_hand():
    rows = [tx("receipt", 999, "2026-03-31 06:00")]
    for n in range(91):
        d = date(2026, 4, 1) + timedelta(n)
        rows.append(tx("issue", 1 if n % 2 else 3, f"{d} 10:00"))
    x = rec(run(rows, P))
    vals = [1 if n % 2 else 3 for n in range(91)]
    m = sum(vals) / 91
    s = math.sqrt(sum((v - m) ** 2 for v in vals) / 90)
    assert x["mean_daily"] == round(m, 3) and x["sd_daily"] == round(s, 3)
    assert x["safety_stock"] == round(1.6448536 * s * math.sqrt(2), 2)
    assert x["suggested"] == math.ceil(m * 2 + 1.6448536269514722 * s * math.sqrt(2))


def test_critical_items_use_the_critical_z():
    x = rec(run(daily("C", per_day=1), P), iid="C")
    assert x["z"] == 2.326 and x["service_level"] == 99 and x["lead_days"] == 2


def test_suggestion_rounds_up_to_the_pack():
    x = rec(run(daily("G", per_day=1), P), iid="G")
    assert x["suggested"] == 2 and x["pack_qty"] == 2
    rows = daily("G", per_day=3)
    assert rec(run(rows, P), iid="G")["suggested"] == 6


def test_no_rounding_when_the_policy_says_so():
    x = rec(run(daily("B", per_day=1), with_policy(as_of=date(2026, 6, 30),
                                                   round_to_pack=False)), iid="B")
    assert x["suggested"] == 8


def test_keep_band():
    rows = daily(per_day=5)
    x = rec(run(rows, P))
    assert x["suggested"] == 10 and x["action"] == "keep" and x["change"] == 0
    x = rec(run(rows, with_policy(as_of=date(2026, 6, 30), keep_band_pct=0)))
    assert x["action"] == "keep"


def test_raise_when_demand_outgrows_par():
    x = rec(run(daily(per_day=8), P))
    assert x["suggested"] == 16 and x["action"] == "raise" and x["risk_now"] == 100


def test_remove_from_par_when_nothing_moves():
    rows = [tx("receipt", 10, "2026-01-02 06:00")]
    x = rec(run(rows, P))
    assert x["action"] == "remove from par" and x["suggested"] == 0 and x["dead"]
    assert x["days_since_issue"] is None and "dead stock: no issue in the data" in x["notes"]


def test_never_issued_stock_is_not_dead_until_it_has_sat_dead_stock_days():
    x = rec(run([tx("receipt", 10, "2026-06-20 06:00")], P))
    assert x["days_since_issue"] is None and x["on_hand"] == 10 and not x["dead"]
    assert rec(run([tx("receipt", 10, "2026-04-01 06:00")], P))["dead"]
    assert not rec(run([tx("receipt", 10, "2026-04-02 06:00")], P))["dead"]


def test_total_holding_change_is_the_percent_of_the_total_par_change():
    rows = daily(per_day=2) + daily("C", per_day=1) + daily("A", "U2", per_day=3)
    t = run(rows, P).totals
    assert t["par_value_change"] != 0
    assert abs(t["holding_change"] - t["par_value_change"] * P.holding_cost_pct / 100) <= 0.5


def test_par_rows_with_no_transactions_are_reported():
    an = run(daily(per_day=2), P)
    x = rec(an, "U2", "A")
    assert x["on_hand"] == 0 and x["action"] == "remove from par" and not x["dead"]


def test_add_to_par_and_return_to_stores_for_non_par_stock():
    rows = daily(per_day=2) + [tx("receipt", 6, "2026-04-02 06:00", "U2", "C"),
                               tx("issue", 1, "2026-05-02 10:00", "U2", "C"),
                               tx("receipt", 6, "2026-02-02 06:00", "U2", "G")]
    an = run(rows, P)
    assert rec(an, "U2", "C")["action"] == "add to par"
    assert rec(an, "U2", "G")["action"] == "return to stores"
    assert not rec(an, "U2", "C")["on_par"] and rec(an, "U2", "C")["par"] == 0


def test_dead_stock_by_days_since_last_issue():
    rows = [tx("receipt", 10, "2026-01-02 06:00"), tx("issue", 1, "2026-04-01 10:00")]
    x = rec(run(rows, P))
    assert x["days_since_issue"] == 90 and x["dead"]
    rows[1] = tx("issue", 1, "2026-04-02 10:00")
    assert not rec(run(rows, P))["dead"]


def test_on_hand_value_and_days_of_supply():
    x = rec(run(daily(per_day=2, open_qty=10), P))
    assert x["on_hand"] == 10 and x["value"] == 2000 and x["days_of_supply"] == 5


def test_excess_over_suggested():
    x = rec(run(daily(per_day=2, open_qty=10), P))
    assert x["excess"] == 6 and x["excess_value"] == 1200


def test_expired_and_expiring_lots_at_as_of():
    rows = daily("B", per_day=1, open_qty=1)
    rows += [tx("receipt", 3, "2026-06-01 06:00", iid="B", lot="OLD", expiry="2026-06-29"),
             tx("receipt", 4, "2026-06-01 06:00", iid="B", lot="SOON", expiry="2026-07-20"),
             tx("receipt", 5, "2026-06-01 06:00", iid="B", lot="FAR", expiry="2026-12-01")]
    rows = [r for r in rows if not (r["type"] == "issue" and r["timestamp"] >= "2026-06-01")]
    an = run(rows, P)
    states = {x["lot"]: (x["state"], x["qty"], x["days_left"]) for x in an.lots}
    assert states["OLD"] == ("expired", 3, -1) and states["SOON"] == ("expiring", 4, 20)
    assert "FAR" not in states
    x = rec(an, iid="B")
    assert x["expired_value"] == 1500 and x["expiring_value"] == 2000
    assert an.totals["expired_lots"] == 1 and an.totals["expiring_value"] == 2000


def test_waste_is_valued_and_feeds_the_expiry_story():
    rows = [tx("receipt", 10, "2026-03-01 06:00", iid="B", lot="L1", expiry="2026-04-01"),
            tx("issue", 2, "2026-03-05 10:00", iid="B"),
            tx("waste", 8, "2026-04-02 05:45", iid="B", lot="L1")]
    an = run(rows, P)
    assert an.waste == [{"location": "U1", "item": "B", "description": "Test kit",
                         "at": "2026-04-02 05:45", "month": "2026-04", "lot": "L1",
                         "expiry": "2026-04-01", "qty": 8, "value": 4000}]
    assert an.story["expiry"]["wasted_value"] == 4000 and an.months[0]["waste_value"] == 4000


def test_shelf_life_note_when_par_outlasts_the_shelf():
    rows = [tx("receipt", 999, "2026-03-31 06:00", iid="B", lot="L", expiry="2027-01-01")]
    rows += [tx("issue", 1, f"{date(2026, 4, 1) + timedelta(n)} 10:00", iid="B")
             for n in range(0, 91, 10)]
    x = rec(run(rows, P), iid="B")
    assert x["suggested"] == 10 and any("shelf life" in n for n in x["notes"])


def test_stockouts_are_counted_with_weekday_and_hours():
    rows = [tx("receipt", 2, "2026-06-26 06:00"), tx("issue", 2, "2026-06-27 10:00"),
            tx("receipt", 2, "2026-06-29 06:00")]
    an = run(rows, P)
    x = rec(an)
    assert x["stockouts"] == 1 and x["weekend_stockouts"] == 1 and x["stockout_hours"] == 44
    assert an.stockouts[0]["weekday"] == 5 and an.weekday_stockouts[5] == 1
    assert an.totals["stockouts"] == 1 and an.totals["weekend_stockouts"] == 1


def test_open_stockout_counts_to_the_end_of_as_of():
    rows = [tx("receipt", 2, "2026-06-30 06:00"), tx("issue", 2, "2026-06-30 12:00")]
    assert rec(run(rows, P))["stockout_hours"] == 12


def test_review_action_when_stockouts_beat_the_model():
    rows = []
    for n in range(91):
        d = date(2026, 4, 1) + timedelta(n)
        rows += [tx("receipt", 5, f"{d} 06:00"), tx("issue", 5, f"{d} 10:00")]
    x = rec(run(rows, P))
    assert x["suggested"] == 10 and x["stockouts_window"] == 91
    assert x["action"] == "review" and any("more stockouts" in n for n in x["notes"])


def test_story_picks_the_critical_item_with_most_stockouts():
    rows = []
    for d in (date(2026, 6, 6), date(2026, 6, 13), date(2026, 6, 17)):
        rows += [tx("receipt", 1, f"{d} 06:00", iid="C"), tx("issue", 1, f"{d} 09:00", iid="C")]
    rows += [tx("receipt", 1, "2026-06-01 06:00"), tx("issue", 1, "2026-06-01 09:00")]
    so = run(rows, P).story["stockout"]
    assert so["item"] == "C" and so["stockouts"] == 3 and so["weekend"] == 2
    assert so["weekends_hit"] == 2 and len(so["trace"]) == 42


def test_no_story_without_critical_stockouts():
    assert "stockout" not in run(daily(per_day=2), P).story


def test_ledger_findings_are_added_and_sorted_by_line():
    rows = [tx("receipt", 2, "2026-03-01 06:00"), tx("issue", 5, "2026-03-01 07:00"),
            tx(iid="NOPE"), tx("count", 50, "2026-03-02 03:00")]
    an = run(rows, P)
    assert [(i.rule, i.line) for i in an.issues] == [("PL001", 3), ("PL002", 4),
                                                     ("PL005", 5)]
    assert "count 50 against a book of 2 (+48)" in an.issues[2].text


def test_as_of_defaults_to_the_latest_date():
    an = run([tx("receipt", 5, "2026-05-10 06:00")])
    assert an.as_of == date(2026, 5, 10) and an.totals["window_start"] == "2026-02-09"


def test_totals_add_up():
    rows = daily(per_day=2) + [tx("receipt", 6, "2026-04-02 06:00", "U2", "C")]
    an = run(rows, P)
    t = an.totals
    assert t["value"] == sum(x["value"] for x in an.recs)
    assert sum(t["actions"].values()) == t["location_items"] == len(an.recs)
    assert set(t["actions"]) == set(ACTIONS)
    assert sum(g["value"] for g in an.locations) == t["value"]
    assert sum(g["value"] for g in an.categories) == t["value"]


def test_close_by_day():
    b = Book()
    b.trace = [(date(2026, 6, 1), 0)]
    from datetime import datetime
    b.trace = [(datetime(2026, 6, 1, 6), 5), (datetime(2026, 6, 1, 10), 2),
               (datetime(2026, 6, 3, 9), 0)]
    assert close_by_day(b, date(2026, 5, 31), date(2026, 6, 3)) == [0, 2, 2, 0]
