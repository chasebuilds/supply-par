"""The local policy: service levels, lead times, review cadence, holding cost and windows.

Every number in the policy is an illustrative example for a made-up hospital. Set service
levels, lead times and costs to your own supply chain's figures; none of them is a published
standard or a benchmark.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from statistics import NormalDist
from typing import Any

from supply_par.dates import ParseError, parse_date

POLICY_TOML = """\
# supply-par policy. Every number here is an ILLUSTRATIVE EXAMPLE for a made-up hospital.
# Set service levels, lead times, review cadence and holding cost to your own supply chain's
# figures. These are not published standards, not benchmarks and not clinical guidance.

[policy]
name = "Example hospital supply par policy"
# Timestamps after the end of this day are flagged as in the future (PL008), and on-hand,
# dead stock and expiry are judged at the end of it. Leave it out to use the latest
# timestamp in the file.
as_of = "2026-06-30"
# Demand is measured over this many days ending on the as-of date. 91 days is 13 full weeks,
# so every weekday counts the same number of times.
demand_window_days = 91
# Stock on hand with no issue in this many days is dead stock.
dead_stock_days = 90
# Lots that expire within this many days after the as-of date are expiring soon.
expiry_window_days = 30
# Annual cost of holding inventory, as a percent of its value (money, space, handling, loss).
holding_cost_pct = 25
# A suggested par within this percent of the current par is a keep.
keep_band_pct = 15
# Review cadence in days when a par row leaves review_days blank.
default_review_days = 1

[service_level]
# Target cycle service level in percent: the chance a review cycle ends without running out.
# The safety factor z is the standard normal quantile of this value.
critical = 99
standard = 95

[lead_time_days]
# Days from placing a replenishment order to the stock being on the shelf, by item category.
# default covers any category not listed.
default = 2
iv_therapy = 1
infection_prevention = 1
patient_care = 1
specimen_collection = 1
wound_care = 2
respiratory = 2
urology = 2
monitoring = 2
procedure = 3

[counts]
# A physical count is far from book (PL005) when it differs by more than both of these.
tolerance_units = 3
tolerance_pct = 20

[rounding]
# Round a suggested par up to a whole number of packages (pack_qty in the item master).
to_pack = true
"""


class PolicyError(ValueError):
    """The policy file is missing, unreadable or has a bad value."""


@dataclass(frozen=True)
class Policy:
    name: str
    as_of: date | None
    demand_window_days: int
    dead_stock_days: int
    expiry_window_days: int
    holding_cost_pct: Decimal
    keep_band_pct: float
    default_review_days: int
    service_levels: dict[str, float] = field(default_factory=dict)
    lead_times: dict[str, int] = field(default_factory=dict)
    count_tolerance_units: int = 3
    count_tolerance_pct: float = 20.0
    round_to_pack: bool = True

    def service_level(self, critical: bool) -> float:
        return self.service_levels["critical" if critical else "standard"]

    def z(self, critical: bool) -> float:
        """Safety factor: the standard normal quantile of the target service level."""
        return z_for(self.service_level(critical))

    def lead_time(self, category: str) -> int:
        return self.lead_times.get(category, self.lead_times["default"])


def z_for(service_pct: float) -> float:
    return NormalDist().inv_cdf(service_pct / 100)


def category_label(key: str) -> str:
    text = key.replace("_", " ").capitalize()
    return "IV" + text[2:] if key.startswith("iv_") else text


def _num(table: dict[str, Any], key: str, where: str, lo: float, hi: float,
         default: float | None = None) -> float:
    if key not in table:
        if default is None:
            raise PolicyError(f"{where}.{key} is required")
        return default
    v = table[key]
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise PolicyError(f"{where}.{key} must be a number, not {v!r}")
    if not lo <= v <= hi:
        raise PolicyError(f"{where}.{key} = {v} is outside {lo:g} to {hi:g}")
    return float(v)


def _int(table: dict[str, Any], key: str, where: str, lo: int, hi: int, default: int) -> int:
    v = _num(table, key, where, lo, hi, default)
    if v != int(v):
        raise PolicyError(f"{where}.{key} must be a whole number")
    return int(v)


def _table(data: dict[str, Any], key: str) -> dict[str, Any]:
    v = data.get(key, {})
    if not isinstance(v, dict):
        raise PolicyError(f"[{key}] must be a table")
    return v


def parse_policy(text: str) -> Policy:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise PolicyError(f"policy is not valid TOML: {e}") from e
    known = {"policy", "service_level", "lead_time_days", "counts", "rounding"}
    extra = sorted(set(data) - known)
    if extra:
        raise PolicyError(f"unknown policy section {extra[0]!r}")
    p = _table(data, "policy")
    name = p.get("name", "Unnamed policy")
    if not isinstance(name, str) or not name.strip():
        raise PolicyError("policy.name must be a non-empty string")
    as_of = None
    if "as_of" in p:
        raw = p["as_of"]
        if isinstance(raw, date):
            as_of = raw
        elif isinstance(raw, str):
            try:
                as_of = parse_date(raw)
            except ParseError as e:
                raise PolicyError(f"policy.as_of: {e}") from e
        else:
            raise PolicyError("policy.as_of must be a YYYY-MM-DD string")
    sl = _table(data, "service_level")
    levels = {k: _num(sl, k, "service_level", 50, 99.99, d)
              for k, d in (("critical", 99.0), ("standard", 95.0))}
    extra = sorted(set(sl) - set(levels))
    if extra:
        raise PolicyError(f"service_level.{extra[0]} is not critical or standard")
    lt = _table(data, "lead_time_days")
    leads: dict[str, int] = {"default": _int(lt, "default", "lead_time_days", 0, 120, 2)}
    for k in lt:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", k):
            raise PolicyError(f"lead_time_days key {k!r} must be lowercase letters, digits and _")
        leads[k] = _int(lt, k, "lead_time_days", 0, 120, 0)
    c = _table(data, "counts")
    r = _table(data, "rounding")
    to_pack = r.get("to_pack", True)
    if not isinstance(to_pack, bool):
        raise PolicyError("rounding.to_pack must be true or false")
    hold = _num(p, "holding_cost_pct", "policy", 0, 100, 25)
    return Policy(
        name=name.strip(), as_of=as_of,
        demand_window_days=_int(p, "demand_window_days", "policy", 7, 730, 91),
        dead_stock_days=_int(p, "dead_stock_days", "policy", 7, 730, 90),
        expiry_window_days=_int(p, "expiry_window_days", "policy", 0, 365, 30),
        holding_cost_pct=Decimal(str(hold)).normalize(),
        keep_band_pct=_num(p, "keep_band_pct", "policy", 0, 100, 15),
        default_review_days=_int(p, "default_review_days", "policy", 1, 90, 1),
        service_levels=levels, lead_times=leads,
        count_tolerance_units=_int(c, "tolerance_units", "counts", 0, 100000, 3),
        count_tolerance_pct=_num(c, "tolerance_pct", "counts", 0, 1000, 20),
        round_to_pack=to_pack)


def default_policy() -> Policy:
    return parse_policy(POLICY_TOML)


def load_policy(path: str | Path | None) -> Policy:
    if path is None:
        return default_policy()
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise PolicyError(f"cannot read policy {path}: {e.strerror or e}") from e
    return parse_policy(text)
