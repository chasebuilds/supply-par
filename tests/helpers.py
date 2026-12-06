"""Small builders shared by the tests."""

from dataclasses import replace

from supply_par.analysis import analyze
from supply_par.loader import parse_all
from supply_par.policy import default_policy

POLICY = replace(default_policy(), as_of=None)
ITEMS = [
    {"item_id": "A", "description": "IV start kit", "category": "iv_therapy", "uom": "EA",
     "pack_qty": "1", "unit_cost": "2.00", "shelf_life_days": "", "critical": "N"},
    {"item_id": "B", "description": "Test kit", "category": "specimen_collection", "uom": "EA",
     "pack_qty": "10", "unit_cost": "5.00", "shelf_life_days": "60", "critical": "N"},
    {"item_id": "C", "description": "Airway", "category": "respiratory", "uom": "EA",
     "pack_qty": "1", "unit_cost": "10.00", "shelf_life_days": "", "critical": "Y"},
    {"item_id": "G", "description": "Gloves", "category": "infection_prevention", "uom": "BX",
     "pack_qty": "2", "unit_cost": "6.20", "shelf_life_days": "", "critical": "N"},
]
LOCS = [{"location_id": "U1", "name": "Unit one supply room", "unit_type": "med_surg"},
        {"location_id": "U2", "name": "Unit two supply room", "unit_type": "icu"}]


def item(iid="A", **over):
    base = next(dict(i) for i in ITEMS if i["item_id"] == iid) if any(
        i["item_id"] == iid for i in ITEMS) else dict(ITEMS[0], item_id=iid)
    base.update(over)
    return base


def par(loc="U1", iid="A", level="10", rop="8", review="1"):
    return {"location_id": loc, "item_id": iid, "par_level": level, "reorder_point": rop,
            "review_days": review}


PARS = [par("U1", "A"), par("U1", "B", "20", "10", "7"), par("U1", "C", "4", "3"),
        par("U1", "G", "6", "4"), par("U2", "A", "10", "8")]

_N = [0]


def tx(typ="issue", qty="1", at="2026-03-02 10:00", loc="U1", iid="A", uom=None, lot="",
       expiry="", tid=None):
    _N[0] += 1
    u = uom or ("BX" if iid == "G" else "EA")
    return {"txn_id": tid or f"X{_N[0]:07d}", "timestamp": at, "location_id": loc,
            "item_id": iid, "type": typ, "qty": str(qty), "uom": u, "lot": lot,
            "expiry": expiry}


def ds(txns, policy=POLICY, items=None, locs=None, pars=None):
    return parse_all(items or ITEMS, locs or LOCS, PARS if pars is None else pars, txns, policy)


def run(txns, policy=POLICY, **kw):
    d, as_of = ds(txns, policy, **kw)
    return analyze(d, as_of, policy)


def rules_of(txns, policy=POLICY, **kw):
    return [i.rule for i in run(txns, policy, **kw).issues]


def with_policy(**kw):
    return replace(POLICY, **kw)


def rec(an, loc="U1", iid="A"):
    return next(x for x in an.recs if x["location"] == loc and x["item"] == iid)


def daily(iid="A", loc="U1", per_day=2, days=91, start="2026-04-01", hour=10, open_qty=None):
    """An opening receipt then per_day units issued every day, refilled each morning."""
    from datetime import date, timedelta

    d0 = date.fromisoformat(start)
    rows = [tx("receipt", open_qty or per_day * 3, f"{d0 - timedelta(1)} 06:00", loc, iid)]
    for n in range(days):
        d = d0 + timedelta(n)
        rows.append(tx("receipt", per_day, f"{d} 06:00", loc, iid))
        rows.append(tx("issue", per_day, f"{d} {hour:02d}:00", loc, iid))
    return rows
