"""Seeded generator for the synthetic demo: 3 units, 152 items, 6 months of transactions.

Each location-item is simulated day by day with its own random stream: a periodic review
fills back to par, receipts land after the category lead time, expired lots are wasted the
morning after they expire, and a cycle count runs on the 15th. Every transaction is replayed
through the same ledger the analysis uses, so each planted finding fires exactly once and
nothing else fires.

Planted story: the ED's par for blood culture bottle sets covers weekday demand but not the
weekend surge, so it runs out every weekend; viral transport media at the 3E ICU comes in
packs of 10, uses about one a week, and expires on the shelf lot after lot; a handful of
items stopped moving in February and still hold stock.
"""

from __future__ import annotations

import csv
import heapq
import io
import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

from supply_par.catalog import CATALOG
from supply_par.dates import days, fmt_stamp
from supply_par.ledger import Book
from supply_par.model import ITEM_COLUMNS, LOCATION_COLUMNS, PAR_COLUMNS, TXN_COLUMNS, Txn
from supply_par.policy import POLICY_TOML, default_policy

SEED = 20260630
FIRST = date(2026, 1, 1)
AS_OF = date(2026, 6, 30)
LOCATIONS = (("4W-MS", "4W med-surg supply room", "med_surg"),
             ("3E-ICU", "3E ICU supply room", "icu"),
             ("ED-1", "ED main supply room", "emergency"))
WHERE = {"W": "4W-MS", "I": "3E-ICU", "E": "ED-1"}
RATE = {"F": (2.0, 6.5), "M": (0.4, 1.6), "S": (0.12, 0.6), "V": (0.02, 0.1)}
LOC_MULT = {"4W-MS": 1.0, "3E-ICU": 0.7, "ED-1": 1.1}
WEEKEND = {"4W-MS": 0.85, "3E-ICU": 1.0, "ED-1": 1.2}
REVIEW = {"F": (1,), "M": (1, 2, 2), "S": (2, 3, 7), "V": (7,)}
STORY_OUT = ("ED-1", "Blood culture bottle set, aerobic and anaerobic")
STORY_EXP = ("3E-ICU", "Viral transport media, 3 mL tube")
DEAD = (("4W-MS", "Hydrocolloid dressing, 4 x 4 in"),
        ("4W-MS", "Calcium alginate dressing, 4 x 4 in"),
        ("3E-ICU", "Thoracentesis kit"), ("3E-ICU", "Pressure monitoring tubing set"),
        ("ED-1", "Skin stapler, 35 wide"), ("4W-MS", "Urine leg bag"),
        ("3E-ICU", "Foam dressing, 6 x 6 in"))
NON_PAR = (("4W-MS", "Rapid antigen test swab kit"), ("3E-ICU", "Elastic bandage, 6 in"))
PLANTED = {"PL001": 4, "PL002": 3, "PL003": 3, "PL004": 3, "PL005": 4, "PL006": 3,
           "PL007": 2, "PL008": 3, "PL009": 4, "PL010": 3, "PL011": 2, "PL012": 3}


@dataclass
class Row:
    at: datetime
    location: str
    item: str
    type: str
    qty: str
    uom: str
    lot: str = ""
    expiry: str = ""
    seq: int = 0
    txn_id: str = ""
    dup_of: Row | None = None


@dataclass
class Spec:
    loc: str
    iid: str
    desc: str
    cat: str
    uom: str
    pack: int
    shelf: int
    critical: bool
    rate: float
    weekend: float
    review: int
    lead: int
    par: int
    rop: int
    phase: int
    dead_from: date | None = None
    plants: dict[str, int] = field(default_factory=dict)


def _poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    if lam > 40:
        return max(0, round(rng.gauss(lam, math.sqrt(lam))))
    k, p, lim = 0, 1.0, math.exp(-lam)
    while True:
        p *= rng.random()
        if p <= lim:
            return k
        k += 1


def _round_pack(q: float, pack: int) -> int:
    n = max(math.ceil(q - 1e-9), 1)
    return n + (pack - n % pack) % pack


class Gen:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.policy = default_policy()
        self.items: list[dict[str, str]] = []
        self.ids: dict[str, str] = {}
        self.cat: dict[str, tuple] = {}
        self.specs: list[Spec] = []
        self.rows: list[Row] = []
        self.seq = 0
        self.fired: dict[str, int] = {r: 0 for r in PLANTED}

    # master data ---------------------------------------------------------------------------
    def build_master(self) -> None:
        rng = self.rng
        for n, c in enumerate(CATALOG):
            desc, cat, uom, pack, cost, shelf, crit, cls, where = c
            iid = f"IT{1001 + n}"
            self.ids[desc] = iid
            self.cat[iid] = c
            self.items.append({"item_id": iid, "description": desc, "category": cat, "uom": uom,
                               "pack_qty": str(pack), "unit_cost": cost,
                               "shelf_life_days": str(shelf) if shelf else "",
                               "critical": "Y" if crit else "N"})
        dead = {(loc, self.ids[d]) for loc, d in DEAD}
        for n, c in enumerate(CATALOG):
            desc, cat, uom, pack, _cost, shelf, crit, cls, where = c
            iid = f"IT{1001 + n}"
            for code in "WIE":
                if code not in where:
                    continue
                loc = WHERE[code]
                lo, hi = RATE[cls]
                rate = rng.uniform(lo, hi) * LOC_MULT[loc]
                review = rng.choice(REVIEW[cls])
                lead = self.policy.lead_time(cat)
                cover = review + lead
                var = rate * cover * (1 + rate / 4)
                z = rng.uniform(2.6, 3.4) if crit else rng.uniform(1.3, 2.6)
                need = rate * cover + z * math.sqrt(var)
                roll = rng.random()
                if (loc, iid) in dead:
                    mult = rng.uniform(1.2, 1.6)
                elif roll < 0.14 and not crit:
                    mult = rng.uniform(2.6, 3.6)
                elif roll < 0.19 and not crit:
                    mult = rng.uniform(0.6, 0.8)
                else:
                    mult = rng.uniform(0.95, 1.25)
                par = _round_pack(need * mult, pack)
                if par >= 2 * pack:
                    par = max(pack, par // pack * pack)
                weekend = WEEKEND[loc]
                if (loc, desc) == STORY_OUT:
                    rate, weekend, review, par = 1.5, 3.6, 1, 8
                if (loc, desc) == STORY_EXP:
                    rate, review, par = 0.15, 7, 25
                rop = max(0, par - max(1, par // 5))
                if (loc, desc) == STORY_OUT:
                    rop = 7
                if (loc, desc) == STORY_EXP:
                    rop = 4
                self.specs.append(Spec(loc, iid, desc, cat, uom, pack, shelf, crit, rate,
                                       weekend, review, lead, par, rop, rng.randrange(review),
                                       date(2026, 3, 1) if (loc, iid) in dead else None))

    def locations_csv(self) -> str:
        return _csv(LOCATION_COLUMNS, [dict(zip(LOCATION_COLUMNS, x, strict=True))
                                       for x in LOCATIONS])

    def items_csv(self) -> str:
        return _csv(ITEM_COLUMNS, self.items)

    def par_csv(self) -> str:
        rows = [{"location_id": s.loc, "item_id": s.iid, "par_level": str(s.par),
                 "reorder_point": str(s.rop), "review_days": str(s.review)}
                for s in sorted(self.specs, key=lambda s: (s.loc, s.iid))]
        return _csv(PAR_COLUMNS, rows)

    # transactions --------------------------------------------------------------------------
    def emit(self, book: Book, s: Spec, at: datetime, typ: str, qty: int, lot: str = "",
             expiry: date | None = None, uom: str | None = None, apply: bool = True,
             expect: str | None = None) -> None:
        self.seq += 1
        row = Row(at, s.loc, s.iid, typ, str(qty), uom or s.uom, lot,
                  expiry.isoformat() if expiry else "", self.seq)
        self.rows.append(row)
        if apply:
            got = book.apply(Txn(0, "", at, s.loc, s.iid, typ, qty, s.uom, lot, expiry),
                             self.policy.count_tolerance_units, self.policy.count_tolerance_pct)
            if got != expect:
                raise AssertionError(f"{s.loc} {s.iid} {typ} at {at}: got {got}, want {expect}")
            if got:
                self.fired[got] += 1

    def _lot(self, rng: random.Random) -> str:
        return f"L{rng.randrange(100000, 999999)}"

    def receive(self, book: Book, s: Spec, rng: random.Random, at: datetime, qty: int,
                expiry: date | None = None, undated: bool = False) -> None:
        if s.shelf and not undated:
            if expiry is None:
                frac = rng.uniform(0.7, 1.0) if rng.random() < 0.85 else rng.uniform(0.15, 0.5)
                expiry = at.date() + timedelta(max(int(s.shelf * frac), 14))
            self.emit(book, s, at, "receipt", qty, self._lot(rng), expiry)
        else:
            self.emit(book, s, at, "receipt", qty)
            if undated:
                self.fired["PL011"] += 1

    def simulate(self, s: Spec, rng: random.Random) -> None:
        book = Book()
        on_order: dict[date, int] = {}
        hold: set[tuple[str, date | None]] = set()
        self.receive(book, s, rng, datetime.combine(FIRST, time(0, 0)), s.par)
        for d in days(FIRST, AS_OF):
            if d.day == 15:
                self.count(book, s, rng, d)
            if d in on_order:
                undated = s.plants.get("PL011") == 1 and d >= date(2026, 2, 1)
                expiry = None
                if s.plants.get("PL012") and d >= date(2026, 3, 1) and not hold:
                    expiry = d + timedelta(2)
                elif s.plants.get("shelf") and date(2026, 6, 1) <= d <= date(2026, 6, 20):
                    expiry = date(2026, 6, 21) + timedelta(s.plants["shelf"])
                if undated:
                    s.plants["PL011"] = 0
                self.receive(book, s, rng, datetime.combine(d, time(5, 30)), on_order.pop(d),
                             expiry=expiry, undated=undated)
                if expiry and s.plants.get("PL012"):
                    hold.add((book.lots[-1].lot, book.lots[-1].expiry))
            hold &= {(x.lot, x.expiry) for x in book.lots}
            missed = "missed" in s.plants and d >= date(2026, 6, 1)
            for lot in book.lots_on_hand():
                if (lot.expiry and lot.expiry < d and (lot.lot, lot.expiry) not in hold
                        and not missed):
                    self.emit(book, s, datetime.combine(d, time(5, 45)), "waste", lot.qty,
                              lot.lot, lot.expiry)
            if (d - FIRST).days % s.review == s.phase:
                pos = book.on_hand + sum(on_order.values())
                if pos <= s.rop:
                    due = d + timedelta(s.lead)
                    on_order[due] = on_order.get(due, 0) + s.par - pos
            if missed and any(x.expiry and x.expiry < d for x in book.lots):
                continue
            self.day(book, s, rng, d, hold)

    def count(self, book: Book, s: Spec, rng: random.Random, d: date) -> None:
        at = datetime.combine(d, time(3, 0))
        if s.plants.get("PL005", 0) and d.month >= 3:
            s.plants["PL005"] -= 1
            oh = book.on_hand
            self.emit(book, s, at, "count", oh // 3 if oh >= 10 else oh + 12, expect="PL005")
            return
        x = rng.random()
        loss = 0 if x < 0.9 else 1
        self.emit(book, s, at, "count", max(book.on_hand - loss, 0))

    def day(self, book: Book, s: Spec, rng: random.Random, d: date,
            hold: set[tuple[str, date | None]]) -> None:
        """One day of issues and returns, applied in time order."""
        lam = 0.0 if s.dead_from and d >= s.dead_from else s.rate
        if d.weekday() >= 5:
            lam *= s.weekend
        demand = _poisson(rng, lam * rng.gammavariate(4, 0.25)) if lam else 0
        chunk = max(3, round(s.rate * 2))
        queue: list[tuple[int, int, str, int]] = []
        n = 0
        while demand > 0:
            q = min(demand, rng.randint(1, chunk))
            demand -= q
            n += 1
            heapq.heappush(queue, (rng.randrange(7 * 60, 23 * 60), n, "issue", q))
        if s.plants.get("PL001", 0) and d.month >= 2 and d.day == 9 + len(s.desc) % 7:
            s.plants["PL001"] -= 1
            heapq.heappush(queue, (12 * 60, 0, "bad", 0))
        while queue:
            minute, k, kind, q = heapq.heappop(queue)
            at = datetime.combine(d, time(minute // 60, minute % 60))
            if kind == "bad":
                self.emit(book, s, at, "issue", book.on_hand + 3, expect="PL001")
                continue
            if kind == "return":
                self.emit(book, s, at, "return", q)
                continue
            q = min(q, book.on_hand)
            if q <= 0:
                continue
            first = book.lots_on_hand()[0]
            stale = first.expiry is not None and first.expiry < d
            self.emit(book, s, at, "issue", q, expect="PL012" if stale else None)
            if stale:
                s.plants["PL012"] = 0
                hold.discard((first.lot, first.expiry))
                left = sum(x.qty for x in book.lots
                           if (x.lot, x.expiry) == (first.lot, first.expiry))
                if left:
                    self.emit(book, s, at, "waste", left, first.lot, first.expiry)
            elif not s.shelf and rng.random() < 0.03 and minute < 22 * 60:
                n += 1
                heapq.heappush(queue, (minute + rng.randrange(20, 60), n, "return", 1))

    def plan(self) -> None:
        rng = self.rng
        by = {(s.loc, s.desc): s for s in self.specs}
        story = {STORY_OUT, STORY_EXP}
        plain = [s for s in self.specs if (s.loc, s.desc) not in story and not s.dead_from
                 and s.rate > 0.4]
        for s in rng.sample(plain, 4):
            s.plants["PL001"] = 1
        big = [s for s in plain if s.par >= 20 and "PL001" not in s.plants]
        for s in rng.sample(big, 4):
            s.plants["PL005"] = 1
        dated = [s for s in plain if s.shelf >= 180 and not s.plants]
        picks = rng.sample(dated, 2 + 3)
        for s in picks[:2]:
            s.plants["PL011"] = 1
        short = [s for s in dated if s not in picks[:2] and 0.5 <= s.rate <= 3 and s.pack >= 10]
        for s in rng.sample(short, 3):
            s.plants["PL012"] = 1
        slow = [s for s in self.specs if s.shelf and 0.2 < s.rate < 1.2 and not s.plants
                and s.review <= 2 and (s.loc, s.desc) not in story and not s.dead_from]
        for n, s in enumerate(rng.sample(slow, 5)):
            s.plants["shelf"] = 1 + n
            s.plants["missed"] = 1
        assert by[STORY_OUT].critical

    def non_par(self) -> None:
        """Two location-items stocked off the par list (PL004 on each receipt)."""
        rng = self.rng
        for (loc, desc), dates_, rate in zip(
                NON_PAR, ((date(2026, 2, 10), date(2026, 4, 20)), (date(2026, 3, 5),)),
                (0.35, 0.0), strict=True):
            c = self.cat[self.ids[desc]]
            s = Spec(loc, self.ids[desc], desc, c[1], c[2], c[3], c[5], c[6], rate, 1.0, 1,
                     1, 0, 0, 0)
            book = Book()
            for d in days(dates_[0], AS_OF):
                if d in dates_:
                    exp = d + timedelta(int(s.shelf * 0.9)) if s.shelf else None
                    self.emit(book, s, datetime.combine(d, time(10, 15)), "receipt", s.pack,
                              self._lot(rng) if s.shelf else "", exp)
                    self.fired["PL004"] += 1
                if rate and rng.random() < rate and book.on_hand:
                    self.emit(book, s, datetime.combine(d, time(rng.randrange(8, 22), 5)),
                              "issue", 1)

    def static_errors(self) -> None:
        """Rows that fail a per-row rule; none of them reaches the ledger."""
        rng = self.rng
        s0 = self.specs
        pick = [s for s in s0 if not s.shelf and s.uom == "EA" and s.rate > 1]

        def extra(at: datetime, s: Spec, typ: str, qty: str, **kw: str) -> Row:
            self.seq += 1
            row = Row(at, kw.get("location", s.loc), kw.get("item", s.iid), typ, qty,
                      kw.get("uom", s.uom), kw.get("lot", ""), kw.get("expiry", ""), self.seq)
            self.rows.append(row)
            return row

        def when(month: int, day: int, hh: int) -> datetime:
            return datetime(2026, month, day, hh, rng.randrange(60))

        for n, iid in enumerate(("IT9001", "IT9002", "IT9013")):
            extra(when(2 + n, 11, 14), rng.choice(pick), "issue", "2", item=iid)
            self.fired["PL002"] += 1
        for n in range(3):
            extra(when(3 + n, 4, 10), rng.choice(pick), "issue", "1", location="5N-SR")
            self.fired["PL003"] += 1
        for n in range(3):
            extra(datetime(2026, 7, 1 + n, 9, 30), rng.choice(pick), "issue", "2")
            self.fired["PL008"] += 1
        bad = [("timestamp", "2026-02-30 09:15"), ("qty", "two"), ("type", "transfer"),
               ("qty", "0")]
        for n, (fld, val) in enumerate(bad):
            row = extra(when(2 + n, 20, 13), rng.choice(pick), "issue", "1")
            if fld == "timestamp":
                row.qty = "1"
                row.lot = "BADSTAMP"
            elif fld == "qty":
                row.qty = val
            else:
                row.type = val
            self.fired["PL009"] += 1
        for n in range(3):
            extra(when(4 + n, 7, 11), rng.choice(pick), "issue", "1", uom="CS")
            self.fired["PL010"] += 1
        dated = [s for s in s0 if s.shelf >= 365]
        for n in range(2):
            s = rng.choice(dated)
            at = when(3 + 2 * n, 18, 5)
            extra(at, s, "receipt", str(s.pack), lot=self._lot(rng),
                  expiry=(at.date() - timedelta(rng.randrange(20, 400))).isoformat())
            self.fired["PL007"] += 1

    def finish(self) -> str:
        rows = sorted(self.rows, key=lambda r: (r.at, r.location, r.item, r.seq))
        for n, row in enumerate(rows, 1):
            row.txn_id = f"T{n:06d}"
        issues = [r for r in rows if r.type == "issue" and r.at.month in (2, 4, 5)
                  and r.location != "5N-SR"]
        for src in self.rng.sample(issues, PLANTED["PL006"]):
            i = rows.index(src)
            rows.insert(i + 1, Row(src.at, src.location, src.item, src.type, src.qty, src.uom,
                                   src.lot, src.expiry, src.seq, src.txn_id, src))
            self.fired["PL006"] += 1
        out = []
        for r in rows:
            stamp = "2026-02-30 09:15" if r.lot == "BADSTAMP" else fmt_stamp(r.at)
            out.append({"txn_id": r.txn_id, "timestamp": stamp, "location_id": r.location,
                        "item_id": r.item, "type": r.type, "qty": r.qty, "uom": r.uom,
                        "lot": "" if r.lot == "BADSTAMP" else r.lot, "expiry": r.expiry})
        return _csv(TXN_COLUMNS, out)


def _csv(columns: tuple[str, ...], rows: list[dict[str, str]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, columns, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def demo_inputs(seed: int = SEED) -> tuple[str, str, str, str]:
    """items.csv, locations.csv, par.csv and transactions.csv as text."""
    g = Gen(seed)
    g.build_master()
    g.plan()
    for s in g.specs:
        g.simulate(s, random.Random(g.rng.randrange(2**32)))
    g.non_par()
    g.static_errors()
    txns = g.finish()
    if g.fired != PLANTED:
        raise AssertionError(f"planted {g.fired}, expected {PLANTED}")
    return g.items_csv(), g.locations_csv(), g.par_csv(), txns


def write_demo(folder: str | Path, inputs_only: bool = False) -> list[Path]:
    from supply_par.analysis import analyze
    from supply_par.html_report import to_html
    from supply_par.loader import load_text
    from supply_par.reports import issues_csv, recommendations_csv, to_json, to_text

    root = Path(folder)
    items, locs, pars, txns = demo_inputs()
    files = {"items.csv": items, "locations.csv": locs, "par.csv": pars,
             "transactions.csv": txns, "policy.toml": POLICY_TOML}
    if not inputs_only:
        policy = default_policy()
        an = analyze(*load_text(items, locs, pars, txns, policy), policy)
        files |= {"out/issues.csv": issues_csv(an),
                  "out/par_changes.csv": recommendations_csv(an),
                  "out/report.txt": to_text(an), "out/report.json": to_json(an),
                  "out/report.html": to_html(an)}
    written = []
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    return written
