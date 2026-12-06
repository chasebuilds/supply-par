"""Periodic-review order-up-to par, modeled on the common textbook method.

Each review period R days, stock is brought back up to the par level S. An order placed at a
review arrives L days later, so the stock on the shelf right after a review has to cover
demand over R + L days. With daily demand mean d and standard deviation s:

    S = d x (R + L) + z x s x sqrt(R + L)

where z is the standard normal quantile of the target cycle service level, and S is rounded
up to a whole number of packages. Days are treated as independent, which understates the
spread when demand runs in streaks. Stockout risk per review cycle for any par P is
1 - Phi((P - d x (R + L)) / (s x sqrt(R + L))).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from supply_par.stats import normal_cdf


@dataclass(frozen=True)
class Suggestion:
    cover_days: int
    demand: float
    safety: float
    raw: float
    par: int


def round_up(qty: float, pack: int, to_pack: bool = True) -> int:
    """Smallest whole number at least qty, then up to a multiple of pack when to_pack."""
    n = max(math.ceil(qty - 1e-9), 0)
    if to_pack and pack > 1 and n % pack:
        n += pack - n % pack
    return n


def suggest(mean: float, sd: float, review: int, lead: int, z: float, pack: int,
            to_pack: bool = True) -> Suggestion:
    cover = review + lead
    demand = mean * cover
    safety = max(z * sd * math.sqrt(cover), 0.0)
    raw = demand + safety
    return Suggestion(cover, demand, safety, raw, round_up(raw, pack, to_pack))


def stockout_risk(par: int, mean: float, sd: float, cover: int) -> float:
    """Chance in percent that demand over cover days exceeds par (normal approximation)."""
    if mean <= 0 and sd <= 0:
        return 0.0
    sigma = sd * math.sqrt(cover)
    gap = par - mean * cover
    if sigma == 0:
        return 0.0 if gap >= 0 else 100.0
    return 100 * (1 - normal_cdf(gap / sigma))


def implied_z(par: int, mean: float, sd: float, cover: int) -> float | None:
    """The safety factor a par gives today; None when demand does not vary."""
    sigma = sd * math.sqrt(cover)
    return (par - mean * cover) / sigma if sigma else None
