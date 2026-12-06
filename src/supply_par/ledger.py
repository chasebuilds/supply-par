"""Replay one location-item's transactions in time order: lots, on-hand and stockouts.

On-hand is the sum of lots. Issues and waste draw first-expiry-first-out (FEFO); undated
stock sorts last. The generator replays its own output through this same code, so a planted
finding fires exactly where it was planted.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from supply_par.model import Txn

FAR = date.max


@dataclass
class Lot:
    lot: str
    expiry: date | None
    qty: int
    seq: int

    def order(self) -> tuple[date, int]:
        return (self.expiry or FAR, self.seq)


@dataclass
class Stockout:
    start: datetime
    end: datetime | None = None

    def minutes(self, until: datetime) -> int:
        return ((self.end or until) - self.start) // timedelta(minutes=1)

    def hours(self, until: datetime) -> float:
        return self.minutes(until) / 60


@dataclass
class Waste:
    at: datetime
    lot: str
    expiry: date | None
    qty: int


@dataclass
class Book:
    """Running state for one (location, item)."""

    lots: list[Lot] = field(default_factory=list)
    issued: dict[date, int] = field(default_factory=lambda: defaultdict(int))
    returned: dict[date, int] = field(default_factory=lambda: defaultdict(int))
    received: int = 0
    receipts: int = 0
    wasted: list[Waste] = field(default_factory=list)
    count_adjust: list[tuple[datetime, int]] = field(default_factory=list)
    stockouts: list[Stockout] = field(default_factory=list)
    trace: list[tuple[datetime, int]] = field(default_factory=list)
    last_issue: date | None = None
    first_seen: datetime | None = None
    expired_draws: int = 0
    _seq: int = 0
    _ever_stocked: bool = False
    _last_drawn: tuple[str, date | None] | None = None

    @property
    def on_hand(self) -> int:
        return sum(lot.qty for lot in self.lots)

    def _add(self, lot: str, expiry: date | None, qty: int) -> None:
        for x in self.lots:
            if x.lot == lot and x.expiry == expiry:
                x.qty += qty
                return
        self._seq += 1
        self.lots.append(Lot(lot, expiry, qty, self._seq))

    def _take(self, qty: int, first: str = "") -> list[Lot]:
        """Remove qty, from the lot named first and then FEFO; returns the lots drawn on."""
        drawn: list[Lot] = []
        order = sorted(self.lots, key=lambda x: (x.lot != first or not first, *x.order()))
        for x in order:
            if qty == 0:
                break
            n = min(qty, x.qty)
            if n:
                x.qty -= n
                qty -= n
                drawn.append(x)
        self.lots = [x for x in self.lots if x.qty > 0]
        if drawn:
            self._last_drawn = (drawn[-1].lot, drawn[-1].expiry)
        return drawn

    def _after(self, at: datetime, before: int) -> None:
        now = self.on_hand
        if now > 0:
            self._ever_stocked = True
            if self.stockouts and self.stockouts[-1].end is None:
                self.stockouts[-1].end = at
        elif before > 0 and self._ever_stocked:
            self.stockouts.append(Stockout(at))
        if now != before:
            self.trace.append((at, now))

    def apply(self, t: Txn, tolerance_units: int, tolerance_pct: float) -> str | None:
        """Apply one transaction. Returns a ledger rule id when it fires: PL001 (row not
        applied), PL005 or PL012 (row applied)."""
        before = self.on_hand
        if t.type in ("issue", "waste") and t.qty > before:
            return "PL001"
        opening = self.first_seen is None
        if opening:
            self.first_seen = t.at
            self.trace.append((t.at, before))
        rule: str | None = None
        if t.type in ("issue", "waste"):
            drawn = self._take(t.qty, t.lot if t.type == "waste" else "")
            if t.type == "issue":
                self.issued[t.at.date()] += t.qty
                self.last_issue = t.at.date()
                if any(x.expiry is not None and x.expiry < t.at.date() for x in drawn):
                    self.expired_draws += 1
                    rule = "PL012"
            else:
                exp = drawn[0].expiry if drawn else t.expiry
                self.wasted.append(Waste(t.at, t.lot or (drawn[0].lot if drawn else ""), exp,
                                         t.qty))
        elif t.type == "receipt":
            self._add(t.lot, t.expiry, t.qty)
            self.received += t.qty
            self.receipts += 1
        elif t.type == "return":
            self.returned[t.at.date()] += t.qty
            if t.lot:
                self._add(t.lot, t.expiry, t.qty)
            elif self._last_drawn:
                self._add(*self._last_drawn, t.qty)
            else:
                self._add("", None, t.qty)
        elif t.type == "count":
            diff = t.qty - before
            if not opening and abs(diff) > tolerance_units and (
                    before == 0 or abs(diff) * 100 > tolerance_pct * before):
                rule = "PL005"
            if diff < 0:
                self._take(-diff)
            elif diff > 0:
                newest = max(self.lots, key=lambda x: x.order(), default=None)
                self._add(newest.lot if newest else "", newest.expiry if newest else None,
                          diff)
            if diff and not opening:
                self.count_adjust.append((t.at, diff))
        self._after(t.at, before)
        return rule

    def lots_on_hand(self) -> list[Lot]:
        return sorted(self.lots, key=lambda x: x.order())
