"""README claims are backed by real output: demo numbers, links, counts, rule table."""

import re
import subprocess
import sys
from pathlib import Path

import pytest
from demo_data import AN, COUNTS, POLICY, T

from supply_par.demo import PLANTED
from supply_par.money import fmt
from supply_par.reports import story_lines
from supply_par.rules import RULES

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
FLAT = " ".join(README.split())
STATED_TESTS = 1200
A = T["actions"]


def test_first_line():
    assert README.splitlines()[0] == "# supply-par"


def test_badge_line_is_second_block():
    badge = README.split("\n\n")[1]
    assert badge.startswith("[![ci](https://github.com/chasebuilds/supply-par/actions/"
                            "workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/"
                            "supply-par/actions)")
    assert "python-3.11%2B-blue" in badge and "license-MIT-green" in badge


def test_top_section_order():
    order = ["**Who it's for:**", "**All data in this repository is synthetic.**",
             "**Not clinical guidance, and not a purchasing system.**",
             "![Overview of the supply-par report, light theme](docs/overview-light.png)",
             "![Stockouts tab with the weekend story, dark theme](docs/stockouts-dark.png)",
             "[Live example report](https://chasebuilds.github.io/supply-par/"
             "example-report.html)", "## What it answers"]
    at_ = [README.index(s) for s in order]
    assert at_ == sorted(at_)


def test_who_its_for_names_the_audience():
    who = README.split("**Who it's for:**")[1].split("\n\n")[0].lower()
    assert "supply chain analysts" in who and "materials managers" in who


@pytest.mark.parametrize("name", ["overview-light.png", "stockouts-dark.png"])
def test_screenshots_exist_and_are_png(name):
    data = (ROOT / "docs" / name).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 20_000


def test_related_repos_line():
    for repo in ("wrvu-prod", "lab-tat", "nurse-hppd"):
        assert f"https://github.com/chasebuilds/{repo}" in README


def test_demo_scope_line():
    assert f"{T['items']} items in {T['locations']} supply rooms, January to June 2026, as " \
        f"of {T['as_of']}, demand window the last {T['window_days']} days" in FLAT


def test_feed_claims():
    assert f"{T['rows']:,} transaction rows; {T['applied']:,} applied to the ledger" in FLAT
    assert f"{T['issues']} findings ({T['errors']} error, {T['warnings']} warning) sit on " \
        f"{T['flagged_rows']} rows" in FLAT


def test_every_rule_fires_exactly_planted():
    assert dict(COUNTS) == PLANTED


def test_shelf_claims():
    assert f"{fmt(T['value'])} on hand across {T['location_items']} location-items " \
        f"({T['on_par']} on par)" in FLAT
    assert f"Current pars are worth {fmt(T['current_par_value'])} at unit cost; the " \
        f"suggested pars, {fmt(T['suggested_par_value'])}" in FLAT


def test_action_claims():
    assert f"{A['raise']} raise, {A['add to par']} add to par, {A['lower']} lower, " \
        f"{A['remove from par']} remove from par, {A['review']} review and {A['keep']} " \
        "keep" in FLAT
    assert f"moves par value by {fmt(T['par_value_change'])}, about " \
        f"{fmt(T['holding_change'])} a year in holding cost at " \
        f"{POLICY.holding_cost_pct}%" in FLAT


@pytest.mark.parametrize("line", story_lines(AN), ids=["stockout", "expiry", "dead"])
def test_story_sentences_appear_verbatim(line):
    assert line in FLAT


def test_stockout_claims():
    assert f"{T['stockouts']} stockout events on {T['stockout_items']} location-items, " \
        f"{T['stockouts_window']} of them in the demand window and " \
        f"{T['critical_stockouts']} on critical items" in FLAT
    assert f"{A['review']} pars that look right on paper" in FLAT


def test_expiry_claims():
    assert f"{T['expired_lots']} lots ({fmt(T['expired_value'])}) are past expiry and " \
        f"{T['expiring_lots']} lot ({fmt(T['expiring_value'])}) expires within " \
        f"{POLICY.expiry_window_days} days" in FLAT


def test_test_count_is_stated_and_true():
    assert f"{STATED_TESTS:,}+ tests (the suite collects at least {STATED_TESTS:,})" in README
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p",
                        "no:cacheprovider", str(ROOT / "tests")], capture_output=True, text=True,
                       cwd=ROOT, check=False)
    m = re.search(r"(\d+) tests? collected", r.stdout)
    assert m and int(m.group(1)) >= STATED_TESTS


def test_test_breakdown_is_honest():
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p",
                        "no:cacheprovider", str(ROOT / "tests")], capture_output=True, text=True,
                       cwd=ROOT, check=False)
    ids = [ln for ln in r.stdout.splitlines() if "::" in ln]
    hygiene = sum(1 for i in ids if "test_hygiene.py" in i and "[" in i)
    invariants = sum(1 for i in ids if "test_recommendation_is_consistent[" in i)
    catalog = sum(1 for i in ids if "test_catalog_entry_is_well_formed[" in i)
    assert 250 <= hygiene <= 350 and invariants == len(AN.recs) == 343 and catalog == 152
    assert "343 are one consistency check" in FLAT and "152 check one catalog entry" in FLAT
    rest = len(ids) - hygiene - invariants - catalog
    assert 430 <= rest <= 530, rest
    assert "The remaining 480 or so" in FLAT


@pytest.mark.parametrize("rid", list(RULES))
def test_rule_table_matches_rules(rid):
    m = re.search(rf"\| {rid} \| (\w+) \| (.+?) \|", README)
    assert m and m.group(1) == RULES[rid].severity


def test_rule_range_stated():
    assert "`PL001` to `PL012`" in FLAT


@pytest.mark.parametrize("cmd", ["demo", "check", "report", "recommend", "policy", "rules"])
def test_quickstart_commands_exist(cmd):
    assert f"supply-par {cmd}" in README


def test_scope_wording():
    for s in ("modeled on common periodic-review inventory methods", "not clinical guidance",
              "not a purchasing system", "your own supply chain's figures",
              "All data in this repository is synthetic"):
        assert s.lower() in FLAT.lower(), s


def test_definitions_state_the_method_and_z():
    assert "mean x (R + L) + z x sd x sqrt(R + L), rounded up to a whole number of packs" in \
        FLAT
    assert f"{POLICY.z(True):.3f} for 99% (critical), {POLICY.z(False):.3f} for 95% " \
        "(standard)" in FLAT


def test_review_rule_in_readme_matches_code():
    src = (ROOT / "src" / "supply_par" / "analysis.py").read_text(encoding="utf-8")
    assert "in_window > 2 * expected + 2" in src
    assert "ran out more than twice the expected count plus two" in FLAT


@pytest.mark.parametrize("name", ["items.csv", "locations.csv", "par.csv", "transactions.csv",
                                  "policy.toml", "out/report.html"])
def test_readme_mentions_committed_example_paths(name):
    assert (ROOT / "examples" / "demo" / name).exists()
    assert name.split("/")[-1] in README


def test_readme_input_columns_match_the_loader():
    from supply_par.model import (
        ITEM_COLUMNS,
        LOCATION_COLUMNS,
        PAR_COLUMNS,
        TXN_COLUMNS,
        TYPES,
        UOMS,
    )

    section = README.split("## Input")[1].split("## Definitions")[0]
    for col in (*ITEM_COLUMNS, *LOCATION_COLUMNS, *PAR_COLUMNS, *TXN_COLUMNS, *TYPES, *UOMS):
        assert col in section, col


@pytest.mark.parametrize("term", ["demand window", "daily usage", "suggested par", "z",
                                  "stockout risk", "stockout", "expected stockouts", "action",
                                  "par value change", "days of supply", "above suggested par",
                                  "dead stock", "expired, expiring"])
def test_definitions_table_has_term(term):
    assert f"| {term} |" in README


@pytest.mark.parametrize("key", ["demand_window_days", "dead_stock_days", "expiry_window_days",
                                 "holding_cost_pct", "keep_band_pct", "tolerance_units",
                                 "tolerance_pct"])
def test_readme_names_real_policy_keys(key):
    from supply_par.policy import POLICY_TOML

    assert key in README and f"{key} =" in POLICY_TOML
