"""Read the four CSV files. Master files must be clean; transactions get findings.

A bad row in items.csv, locations.csv or par.csv stops the run, since it is reference data.
A bad transaction gets one finding, the first rule that applies, and an error keeps it out of
the ledger. Ledger rules (PL001, PL005, PL012) are added by the analysis, which replays
transactions in time order.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from pathlib import Path

from supply_par.dates import ParseError, parse_date, parse_stamp
from supply_par.model import (
    ITEM_COLUMNS,
    LOCATION_COLUMNS,
    PAR_COLUMNS,
    TXN_COLUMNS,
    TYPES,
    UOMS,
    Dataset,
    Issue,
    Item,
    Location,
    Par,
    Txn,
)
from supply_par.money import MoneyError, parse_cents
from supply_par.policy import Policy

Row = Mapping[str, str]
TXN_FILE = "transactions.csv"
_INT = re.compile(r"\d{1,9}")


class InputError(ValueError):
    """A file is missing, has the wrong columns, or a reference row is bad."""


def _read(path: str | Path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8-sig")
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror or e}") from e
    except UnicodeDecodeError as e:
        raise InputError(f"{path} is not UTF-8 text") from e


def _rows(text: str, name: str, columns: tuple[str, ...]) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip() for h in reader.fieldnames or []]
    missing = [c for c in columns if c not in header]
    if missing:
        raise InputError(f"{name}: missing column {missing[0]!r}")
    reader.fieldnames = header
    return [{k: (v or "").strip() for k, v in r.items() if k is not None} for r in reader]


def _whole(text: str, where: str, lo: int = 0) -> int:
    if not _INT.fullmatch(text) or int(text) < lo:
        raise InputError(f"{where}: {text!r} must be a whole number of at least {lo}")
    return int(text)


def parse_items(rows: Iterable[Row]) -> dict[str, Item]:
    items: dict[str, Item] = {}
    for n, r in enumerate(rows, 2):
        where = f"items.csv line {n}"
        iid = r.get("item_id", "")
        if not iid:
            raise InputError(f"{where}: blank item_id")
        if iid in items:
            raise InputError(f"{where}: item {iid} is listed twice")
        if not r.get("description"):
            raise InputError(f"{where}: blank description")
        cat = r.get("category", "")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", cat):
            raise InputError(f"{where}: category {cat!r} must be lowercase letters, digits, _")
        uom = r.get("uom", "")
        if uom not in UOMS:
            raise InputError(f"{where}: uom {uom!r} is not one of {', '.join(UOMS)}")
        try:
            cost = parse_cents(r.get("unit_cost", ""))
        except MoneyError as e:
            raise InputError(f"{where}: {e}") from e
        shelf = r.get("shelf_life_days", "")
        crit = r.get("critical", "")
        if crit not in ("Y", "N"):
            raise InputError(f"{where}: critical must be Y or N, not {crit!r}")
        items[iid] = Item(iid, r["description"], cat, uom,
                          _whole(r.get("pack_qty", ""), f"{where} pack_qty", 1), cost,
                          _whole(shelf, f"{where} shelf_life_days", 1) if shelf else None,
                          crit == "Y")
    return items


def parse_locations(rows: Iterable[Row]) -> dict[str, Location]:
    locs: dict[str, Location] = {}
    for n, r in enumerate(rows, 2):
        where = f"locations.csv line {n}"
        lid = r.get("location_id", "")
        if not lid:
            raise InputError(f"{where}: blank location_id")
        if lid in locs:
            raise InputError(f"{where}: location {lid} is listed twice")
        if not r.get("name"):
            raise InputError(f"{where}: blank name")
        locs[lid] = Location(lid, r["name"], r.get("unit_type", ""))
    return locs


def parse_pars(rows: Iterable[Row], items: Mapping[str, Item],
               locs: Mapping[str, Location], policy: Policy) -> dict[tuple[str, str], Par]:
    pars: dict[tuple[str, str], Par] = {}
    for n, r in enumerate(rows, 2):
        where = f"par.csv line {n}"
        loc, iid = r.get("location_id", ""), r.get("item_id", "")
        if loc not in locs:
            raise InputError(f"{where}: location {loc!r} is not in locations.csv")
        if iid not in items:
            raise InputError(f"{where}: item {iid!r} is not in items.csv")
        if (loc, iid) in pars:
            raise InputError(f"{where}: {loc} {iid} has two par rows")
        par = _whole(r.get("par_level", ""), f"{where} par_level")
        rop = _whole(r.get("reorder_point", ""), f"{where} reorder_point")
        if rop > par:
            raise InputError(f"{where}: reorder_point {rop} is above par_level {par}")
        rev = r.get("review_days", "")
        days = _whole(rev, f"{where} review_days", 1) if rev else policy.default_review_days
        pars[(loc, iid)] = Par(loc, iid, par, rop, days)
    return pars


def _txn(n: int, r: Row) -> tuple[Txn | None, str, str]:
    """Parse one transaction row; on failure return (None, field, why) for PL009."""
    for f in ("txn_id", "location_id", "item_id", "uom"):
        if not r.get(f):
            return None, f, f"blank {f}"
    try:
        at = parse_stamp(r.get("timestamp", ""))
    except ParseError as e:
        return None, "timestamp", str(e)
    typ = r.get("type", "")
    if typ not in TYPES:
        return None, "type", f"type {typ!r} is not one of {', '.join(TYPES)}"
    q = r.get("qty", "")
    lo = 0 if typ == "count" else 1
    if not _INT.fullmatch(q) or int(q) < lo:
        return None, "qty", f"qty {q!r} must be a whole number of at least {lo}"
    exp: date | None = None
    if r.get("expiry"):
        try:
            exp = parse_date(r["expiry"])
        except ParseError as e:
            return None, "expiry", str(e)
    return Txn(n, r["txn_id"], at, r["location_id"], r["item_id"], typ, int(q), r["uom"],
               r.get("lot", ""), exp), "", ""


def parse_txns(rows: Iterable[Row], ds: Dataset, as_of: date | None) -> None:
    """Add readable, accepted transactions to ds.txns and static findings to ds.issues."""
    seen: set[str] = set()
    for n, r in enumerate(rows, 2):
        ds.rows += 1
        ref = r.get("txn_id", "")
        t, fld, why = _txn(n, r)

        def flag(rule: str, field: str, text: str, n: int = n, ref: str = ref) -> None:
            ds.issues.append(Issue(TXN_FILE, n, ref, rule, field, text))

        if t is None:
            flag("PL009", fld, why)
            seen.add(ref)
            continue
        if t.id in seen:
            flag("PL006", "txn_id", f"{t.id} appears earlier in the file; this row is ignored")
            continue
        seen.add(t.id)
        item = ds.items.get(t.item)
        if as_of and t.at.date() > as_of:
            flag("PL008", "timestamp", f"{t.at:%Y-%m-%d %H:%M} is after the as-of date {as_of}")
        elif item is None:
            flag("PL002", "item_id", f"item {t.item} is not in items.csv")
        elif t.location not in ds.locations:
            flag("PL003", "location_id", f"location {t.location} is not in locations.csv")
        elif t.uom != item.uom:
            flag("PL010", "uom", f"{t.uom} given; {t.item} is stocked in {item.uom}")
        elif t.type == "receipt" and t.expiry and t.expiry <= t.at.date():
            flag("PL007", "expiry", f"expiry {t.expiry} is not after the receipt date")
        elif t.type == "receipt" and item.dated and not (t.lot and t.expiry):
            flag("PL011", "lot" if not t.lot else "expiry",
                 f"{t.item} has a {item.shelf_life_days}-day shelf life; lot and expiry are "
                 "needed to track it (received undated)")
            ds.txns.append(t)
        elif t.type == "receipt" and t.key not in ds.pars:
            flag("PL004", "item_id", f"{t.item} has no par row at {t.location} (non-par stock)")
            ds.txns.append(t)
        else:
            ds.txns.append(t)


def latest_date(rows: Iterable[Row]) -> date | None:
    best: datetime | None = None
    for r in rows:
        try:
            at = parse_stamp(r.get("timestamp", ""))
        except ParseError:
            continue
        best = at if best is None or at > best else best
    return best.date() if best else None


def parse_all(items: Iterable[Row], locations: Iterable[Row], pars: Iterable[Row],
              txns: list[dict[str, str]], policy: Policy) -> tuple[Dataset, date | None]:
    it = parse_items(items)
    loc = parse_locations(locations)
    ds = Dataset(it, loc, parse_pars(pars, it, loc, policy))
    as_of = policy.as_of
    parse_txns(txns, ds, as_of)
    return ds, as_of or latest_date(txns)


def load_text(items: str, locations: str, pars: str, txns: str,
              policy: Policy) -> tuple[Dataset, date | None]:
    return parse_all(_rows(items, "items.csv", ITEM_COLUMNS),
                     _rows(locations, "locations.csv", LOCATION_COLUMNS),
                     _rows(pars, "par.csv", PAR_COLUMNS),
                     _rows(txns, TXN_FILE, TXN_COLUMNS), policy)


def load(items: str | Path, locations: str | Path, pars: str | Path, txns: str | Path,
         policy: Policy) -> tuple[Dataset, date | None]:
    return load_text(_read(items), _read(locations), _read(pars), _read(txns), policy)
