"""Data-quality rules PL001 to PL012 for the transaction file."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str
    title: str


_ALL = (
    Rule("PL001", "error", "Issue or waste takes on-hand below zero"),
    Rule("PL002", "error", "Item not in the item master"),
    Rule("PL003", "error", "Location not in the location list"),
    Rule("PL004", "warning", "Receipt with no par row"),
    Rule("PL005", "warning", "Count far from book"),
    Rule("PL006", "error", "Duplicate transaction id"),
    Rule("PL007", "error", "Expiry on or before the receipt date"),
    Rule("PL008", "error", "Timestamp after the as-of date"),
    Rule("PL009", "error", "Unreadable or impossible value"),
    Rule("PL010", "error", "Unit of measure does not match the item"),
    Rule("PL011", "warning", "Dated item received without lot or expiry"),
    Rule("PL012", "warning", "Issue drew on an expired lot"),
)
RULES: dict[str, Rule] = {r.id: r for r in _ALL}
