import csv
import io
import json
from datetime import date

import pytest
from demo_data import AN
from helpers import daily, run, tx, with_policy

from supply_par.reports import (
    NOTE,
    REC_COLUMNS,
    dollars,
    issues_csv,
    rec_order,
    recommendations_csv,
    rule_counts,
    story_lines,
    table,
    to_json,
    to_text,
)
from supply_par.rules import RULES

P = with_policy(as_of=date(2026, 6, 30))
SMALL = run(daily(per_day=8) + [tx(iid="NOPE")], P)


@pytest.mark.parametrize("cents,want", [(0, "0.00"), (5, "0.05"), (-1234, "-12.34"),
                                        (100000, "1000.00")])
def test_dollars(cents, want):
    assert dollars(cents) == want


def test_rule_counts_cover_every_rule():
    c = rule_counts(SMALL)
    assert list(c) == list(RULES) and c["PL002"] == 1 and sum(c.values()) == 1


def test_issues_csv():
    rows = list(csv.DictReader(io.StringIO(issues_csv(SMALL))))
    assert len(rows) == 1 and rows[0]["rule"] == "PL002" and rows[0]["severity"] == "error"


def test_recommendations_csv_columns_and_money():
    rows = list(csv.DictReader(io.StringIO(recommendations_csv(SMALL))))
    assert tuple(rows[0]) == REC_COLUMNS
    top = rows[0]
    assert top["action"] == "raise" and top["current_par"] == "10"
    assert top["suggested_par"] == "16" and top["par_value_change"] == "12.00"
    assert top["annual_holding_change"] == "3.00" and top["unit_cost"] == "2.00"


def test_rec_order_puts_changes_first_and_keeps_last():
    order = [x["action"] for x in rec_order(AN)]
    assert order[0] == "raise" and order[-1] == "keep"
    first_keep = order.index("keep")
    assert all(a == "keep" for a in order[first_keep:])


def test_json_round_trips_and_is_deterministic():
    a, b = to_json(SMALL), to_json(SMALL)
    assert a == b
    data = json.loads(a)
    assert data["tool"] == "supply-par" and data["note"] == NOTE
    assert data["policy"]["z"] == {"critical": 2.326, "standard": 1.645}
    assert data["rules"]["PL002"]["count"] == 1 and len(data["recommendations"]) == 5


def test_text_report_sections():
    text = to_text(AN)
    for s in ("FEED", "HEADLINE", "WHAT CHANGED", "METHOD", "RAISE OR ADD", "LOWER OR REMOVE",
              "MOST STOCKOUTS", "LOTS EXPIRED OR EXPIRING", "DEAD STOCK", "BY LOCATION",
              "BY CATEGORY", "RULES", "FINDINGS", "z = 2.326", "z = 1.645"):
        assert s in text, s
    assert NOTE in text and text.endswith("\n")


def test_text_report_says_more_in_the_csv():
    assert "more in the CSV" in to_text(AN)


def test_story_lines_on_the_demo():
    lines = story_lines(AN)
    assert len(lines) == 3
    assert lines[0].startswith("ED-1 Blood culture bottle set") and "Saturday or Sunday" in \
        lines[0]
    assert "pack size, not the par" in lines[1] and "no issue in 90 days" in lines[2]


def test_no_story_lines_for_a_quiet_dataset():
    assert story_lines(run(daily(per_day=2, open_qty=2), P)) == []


def test_table_alignment():
    out = table(["Name", "N"], [["a", "1"], ["bbb", "22"]])
    assert out == ["Name   N", "----  --", "a      1", "bbb   22"]
    assert table(["A", "B", "C"], [["x", "y", "1"]], 2)[2] == "x  y  1"
