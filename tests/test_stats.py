import math

import pytest

from supply_par.stats import cv, mean, normal_cdf, percentile, r, sd


def test_mean_and_empty():
    assert mean([1, 2, 3, 6]) == 3 and mean([]) == 0.0


def test_sample_sd_matches_hand_value():
    assert sd([2, 4, 4, 4, 5, 5, 7, 9]) == pytest.approx(math.sqrt(32 / 7))
    assert sd([5]) == 0.0 and sd([]) == 0.0 and sd([3, 3, 3]) == 0.0


def test_cv():
    assert cv([0, 0]) is None
    assert cv([1, 3]) == pytest.approx(sd([1, 3]) / 2)


@pytest.mark.parametrize("z,p", [(0, 0.5), (1.6448536, 0.95), (2.3263479, 0.99),
                                 (-1.6448536, 0.05)])
def test_normal_cdf(z, p):
    assert normal_cdf(z) == pytest.approx(p, abs=1e-6)


@pytest.mark.parametrize("p,want", [(0, 1), (50, 3), (100, 5), (90, 4.6), (25, 2)])
def test_percentile_type7(p, want):
    assert percentile([5, 1, 3, 2, 4], p) == pytest.approx(want)


def test_percentile_empty_raises():
    with pytest.raises(ValueError):
        percentile([], 50)


def test_r_kills_negative_zero():
    assert str(r(-0.0001)) == "0.0" and r(1.23456, 3) == 1.235
