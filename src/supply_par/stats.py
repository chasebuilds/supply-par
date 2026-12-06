"""Small statistics: mean, sample standard deviation, normal tail, percentile."""

from __future__ import annotations

import math
from collections.abc import Sequence
from statistics import NormalDist

_N = NormalDist()


def mean(xs: Sequence[float]) -> float:
    return math.fsum(xs) / len(xs) if xs else 0.0


def sd(xs: Sequence[float]) -> float:
    """Sample standard deviation (n - 1); 0 for fewer than two values."""
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(math.fsum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def cv(xs: Sequence[float]) -> float | None:
    """Coefficient of variation, sd over mean; None when the mean is zero."""
    m = mean(xs)
    return sd(xs) / m if m else None


def normal_cdf(z: float) -> float:
    return _N.cdf(z)


def percentile(xs: Sequence[float], p: float) -> float:
    """Linear interpolation between order statistics (R type 7, Excel PERCENTILE.INC)."""
    if not xs:
        raise ValueError("percentile of nothing")
    s = sorted(xs)
    h = (len(s) - 1) * p / 100
    lo = math.floor(h)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (h - lo)


def r(x: float, nd: int = 2) -> float:
    """Round for output, turning -0.0 into 0.0 so text and JSON stay stable."""
    v = round(x, nd)
    return v + 0.0 if v else 0.0
