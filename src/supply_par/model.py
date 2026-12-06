"""Column names, record types and the findings list shared by the loader and analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from supply_par.rules import RULES

ITEM_COLUMNS = ("item_id", "description", "category", "uom", "pack_qty", "unit_cost",
                "shelf_life_days", "critical")
LOCATION_COLUMNS = ("location_id", "name", "unit_type")
PAR_COLUMNS = ("location_id", "item_id", "par_level", "reorder_point", "review_days")
TXN_COLUMNS = ("txn_id", "timestamp", "location_id", "item_id", "type", "qty", "uom", "lot",
               "expiry")
TYPES = ("issue", "return", "receipt", "count", "waste")
UOMS = ("EA", "BX", "PK", "CS", "RL", "BT")


@dataclass(frozen=True)
class Item:
    id: str
    description: str
    category: str
    uom: str
    pack_qty: int
    unit_cost: int  # cents per unit of measure
    shelf_life_days: int | None
    critical: bool

    @property
    def dated(self) -> bool:
        return self.shelf_life_days is not None


@dataclass(frozen=True)
class Location:
    id: str
    name: str
    unit_type: str


@dataclass(frozen=True)
class Par:
    location: str
    item: str
    par: int
    reorder_point: int
    review_days: int


@dataclass(frozen=True)
class Txn:
    line: int
    id: str
    at: datetime
    location: str
    item: str
    type: str
    qty: int
    uom: str
    lot: str
    expiry: date | None

    @property
    def key(self) -> tuple[str, str]:
        return (self.location, self.item)


@dataclass(frozen=True)
class Issue:
    file: str
    line: int
    ref: str
    rule: str
    field: str
    text: str

    @property
    def severity(self) -> str:
        return RULES[self.rule].severity


@dataclass
class Dataset:
    items: dict[str, Item]
    locations: dict[str, Location]
    pars: dict[tuple[str, str], Par]
    txns: list[Txn] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    rows: int = 0
