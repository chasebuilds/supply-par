from datetime import date
from decimal import Decimal

import pytest

from supply_par.policy import (
    POLICY_TOML,
    PolicyError,
    category_label,
    default_policy,
    load_policy,
    parse_policy,
)

P = default_policy()


def test_default_policy_values():
    assert P.as_of == date(2026, 6, 30)
    assert P.demand_window_days == 91 and P.dead_stock_days == 90
    assert P.expiry_window_days == 30 and P.holding_cost_pct == Decimal("25")
    assert P.service_levels == {"critical": 99.0, "standard": 95.0}
    assert P.default_review_days == 1 and P.round_to_pack is True
    assert (P.count_tolerance_units, P.count_tolerance_pct) == (3, 20.0)


def test_z_values():
    assert P.z(True) == pytest.approx(2.3263, abs=1e-4)
    assert P.z(False) == pytest.approx(1.6449, abs=1e-4)


@pytest.mark.parametrize("cat,days", [("iv_therapy", 1), ("procedure", 3),
                                      ("specimen_collection", 1), ("wound_care", 2),
                                      ("never_heard_of", 2)])
def test_lead_time_by_category_with_default(cat, days):
    assert P.lead_time(cat) == days


def test_empty_policy_uses_defaults():
    p = parse_policy("")
    assert p.as_of is None and p.name == "Unnamed policy"
    assert p.service_levels == {"critical": 99.0, "standard": 95.0}
    assert p.lead_times == {"default": 2}


def test_policy_says_illustrative():
    assert "ILLUSTRATIVE EXAMPLE" in POLICY_TOML and "not clinical guidance" in POLICY_TOML


@pytest.mark.parametrize("text,msg", [
    ("[policy\n", "not valid TOML"),
    ("[extra]\nx = 1\n", "unknown policy section"),
    ("[policy]\nname = ''\n", "non-empty"),
    ("[policy]\nas_of = '2026-02-30'\n", "as_of"),
    ("[policy]\nas_of = 5\n", "as_of"),
    ("[policy]\ndemand_window_days = 3\n", "outside"),
    ("[policy]\ndemand_window_days = 14.5\n", "whole number"),
    ("[policy]\nholding_cost_pct = 'x'\n", "must be a number"),
    ("[policy]\nholding_cost_pct = true\n", "must be a number"),
    ("[service_level]\ncritical = 100\n", "outside"),
    ("[service_level]\nurgent = 99\n", "not critical or standard"),
    ("[lead_time_days]\nIV = 1\n", "lowercase"),
    ("[lead_time_days]\niv_therapy = -1\n", "outside"),
    ("[counts]\ntolerance_units = 1.5\n", "whole number"),
    ("[rounding]\nto_pack = 1\n", "true or false"),
    ("policy = 1\n", "must be a table"),
])
def test_bad_policy(text, msg):
    with pytest.raises(PolicyError, match=msg):
        parse_policy(text)


def test_date_literal_as_of_is_accepted():
    assert parse_policy("[policy]\nas_of = 2026-05-01\n").as_of == date(2026, 5, 1)


def test_load_policy_missing_file(tmp_path):
    with pytest.raises(PolicyError, match="cannot read"):
        load_policy(tmp_path / "nope.toml")


def test_load_policy_none_is_default():
    assert load_policy(None) == P


def test_load_policy_from_file(tmp_path):
    f = tmp_path / "p.toml"
    f.write_text(POLICY_TOML.replace("critical = 99", "critical = 97.5"), encoding="utf-8")
    assert load_policy(f).z(True) == pytest.approx(1.96, abs=1e-3)


@pytest.mark.parametrize("key,label", [("iv_therapy", "IV therapy"),
                                       ("wound_care", "Wound care"),
                                       ("specimen_collection", "Specimen collection")])
def test_category_label(key, label):
    assert category_label(key) == label
