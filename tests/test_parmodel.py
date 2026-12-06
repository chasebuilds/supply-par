import math

import pytest

from supply_par.parmodel import implied_z, round_up, stockout_risk, suggest
from supply_par.policy import z_for


@pytest.mark.parametrize("qty,pack,want", [(0, 1, 0), (0.2, 1, 1), (3.0, 1, 3),
                                           (3.0000000001, 1, 3),
                                           (3.01, 1, 4), (11, 10, 20), (10, 10, 10),
                                           (1, 25, 25), (26, 25, 50), (-2, 5, 0)])
def test_round_up(qty, pack, want):
    assert round_up(qty, pack) == want


def test_round_up_without_pack():
    assert round_up(11, 10, to_pack=False) == 11


def test_suggest_matches_the_formula_by_hand():
    s = suggest(2.0, 1.5, review=1, lead=2, z=1.645, pack=1)
    assert s.cover_days == 3
    assert s.demand == pytest.approx(6.0)
    assert s.safety == pytest.approx(1.645 * 1.5 * math.sqrt(3))
    assert s.par == math.ceil(6 + 1.645 * 1.5 * math.sqrt(3))


def test_suggest_rounds_to_pack():
    assert suggest(2.0, 1.5, 1, 2, 1.645, 10).par == 20


def test_suggest_zero_variance_is_just_cover_demand():
    s = suggest(3.0, 0.0, 2, 1, 2.326, 1)
    assert s.safety == 0 and s.par == 9


def test_negative_z_never_gives_negative_safety():
    assert suggest(1.0, 2.0, 1, 1, -1.0, 1).safety == 0


@pytest.mark.parametrize("level,z", [(95, 1.645), (99, 2.326), (90, 1.282), (50, 0.0),
                                     (97.5, 1.960)])
def test_z_for_service_level(level, z):
    assert z_for(level) == pytest.approx(z, abs=1e-3)


def test_risk_at_suggested_par_is_at_most_the_target():
    for mean, sd_, rl, z in [(2, 1.5, 3, 1.645), (0.3, 0.6, 9, 1.645), (8, 4, 2, 2.326)]:
        s = suggest(mean, sd_, rl - 1, 1, z, 1)
        target = 100 * (1 - 0.95 if z < 2 else 1 - 0.99)
        assert stockout_risk(s.par, mean, sd_, rl) <= target + 1e-9


def test_risk_falls_as_par_rises():
    risks = [stockout_risk(p, 2.0, 1.5, 3) for p in range(0, 15)]
    assert risks == sorted(risks, reverse=True) and risks[0] > 98 and risks[-1] < 0.2


def test_risk_edge_cases():
    assert stockout_risk(0, 0, 0, 3) == 0.0
    assert stockout_risk(6, 2, 0, 3) == 0.0
    assert stockout_risk(5, 2, 0, 3) == 100.0


def test_risk_at_exact_cover_demand_is_half():
    assert stockout_risk(6, 2.0, 1.0, 3) == pytest.approx(50.0)


def test_implied_z():
    assert implied_z(10, 2.0, 1.0, 4) == pytest.approx(1.0)
    assert implied_z(10, 2.0, 0.0, 4) is None
    assert implied_z(4, 2.0, 1.0, 4) == pytest.approx(-2.0)
