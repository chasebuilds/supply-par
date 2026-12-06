"""Turn a loaded dataset into par suggestions, stockouts, expiry, dead stock and value.

Transactions are replayed per location-item in time order (see ledger.py). Demand is the
daily net usage (issues minus returns) over the demand window ending on the as-of date.
Everything here is deterministic plain code.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

from supply_par.dates import days, fmt_stamp, is_weekend, month_key
from supply_par.ledger import Book
from supply_par.model import Dataset, Issue
from supply_par.money import pct_of
from supply_par.parmodel import implied_z, stockout_risk, suggest
from supply_par.policy import Policy
from supply_par.stats import mean, r, sd

ACTIONS = ("raise", "review", "lower", "keep", "add to par", "remove from par",
           "return to stores")
CHANGE = ("raise", "lower", "add to par", "remove from par")
TRACE_DAYS = 42


@dataclass
class Analysis:
    policy: Policy
    as_of: date
    window: tuple[date, date]
    recs: list[dict[str, Any]]
    issues: list[Issue]
    totals: dict[str, Any]
    locations: list[dict[str, Any]]
    categories: list[dict[str, Any]]
    lots: list[dict[str, Any]]
    waste: list[dict[str, Any]]
    stockouts: list[dict[str, Any]]
    months: list[dict[str, Any]]
    weekday_stockouts: list[int]
    story: dict[str, Any] = field(default_factory=dict)


def replay(ds: Dataset, policy: Policy) -> dict[tuple[str, str], Book]:
    """Apply accepted transactions per location-item in time order; add ledger findings."""
    by_key: dict[tuple[str, str], list] = defaultdict(list)
    for t in ds.txns:
        by_key[t.key].append(t)
    books: dict[tuple[str, str], Book] = {}
    for key in sorted(by_key):
        book = books[key] = Book()
        for t in sorted(by_key[key], key=lambda x: (x.at, x.line)):
            rule = book.apply(t, policy.count_tolerance_units, policy.count_tolerance_pct)
            if rule:
                ds.issues.append(Issue("transactions.csv", t.line, t.id, rule, *_why(rule, t,
                                                                                        book)))
    ds.issues.sort(key=lambda i: (i.line, i.rule))
    return books


def _why(rule: str, t: Any, book: Book) -> tuple[str, str]:
    if rule == "PL001":
        return "qty", (f"{t.type} of {t.qty} with {book.on_hand} on hand; row not applied "
                       "(a missed receipt or a double scan)")
    if rule == "PL005":
        adj = book.count_adjust[-1][1] if book.count_adjust else 0
        return "qty", f"count {t.qty} against a book of {t.qty - adj} ({adj:+d})"
    return "lot", "FEFO drew on a lot past its expiry date; check the shelf"


def close_by_day(book: Book, first: date, last: date) -> list[int]:
    """On-hand at the end of each day from first to last."""
    out, i, now = [], 0, 0
    for d in days(first, last):
        end = datetime.combine(d, time(23, 59))
        while i < len(book.trace) and book.trace[i][0] <= end:
            now = book.trace[i][1]
            i += 1
        out.append(now)
    return out


def analyze(ds: Dataset, as_of: date | None, policy: Policy) -> Analysis:
    books = replay(ds, policy)
    if as_of is None:
        as_of = max((t.at.date() for t in ds.txns), default=date(2026, 1, 1))
    start = as_of - timedelta(policy.demand_window_days - 1)
    window = days(start, as_of)
    end_dt = datetime.combine(as_of + timedelta(1), time(0, 0))
    soon = as_of + timedelta(policy.expiry_window_days)
    recs: list[dict[str, Any]] = []
    lots: list[dict[str, Any]] = []
    waste: list[dict[str, Any]] = []
    outs: list[dict[str, Any]] = []
    for key in sorted(set(ds.pars) | set(books)):
        loc, iid = key
        item, par_row, book = ds.items[iid], ds.pars.get(key), books.get(key, Book())
        cost = item.unit_cost
        net = [book.issued.get(d, 0) - book.returned.get(d, 0) for d in window]
        m, s = mean(net), sd(net)
        review = par_row.review_days if par_row else policy.default_review_days
        lead = policy.lead_time(item.category)
        z = policy.z(item.critical)
        sug = suggest(m, s, review, lead, z, item.pack_qty, policy.round_to_pack)
        suggested = sug.par if m > 0 else 0
        par = par_row.par if par_row else 0
        change = suggested - par
        on_hand = book.on_hand
        since = (as_of - book.last_issue).days if book.last_issue else None
        # Never issued: dead only once the stock has been on the books dead_stock_days.
        idle = since if since is not None else (
            (as_of - book.first_seen.date()).days if book.first_seen else 0)
        dead = on_hand > 0 and idle >= policy.dead_stock_days
        excess = max(on_hand - suggested, 0) if m > 0 else 0
        wd = [mean([net[i] for i, d in enumerate(window) if d.weekday() == k]) for k in range(7)]
        if not par_row:
            action = "add to par" if m > 0 else "return to stores"
        elif m <= 0:
            action = "remove from par"
        elif abs(change) <= policy.keep_band_pct * par / 100:
            action = "keep"
        else:
            action = "raise" if change > 0 else "lower"
        expired_q = expiring_q = 0
        for lot in book.lots_on_hand():
            if lot.expiry is None or lot.expiry > soon:
                continue
            state = "expired" if lot.expiry < as_of else "expiring"
            if state == "expired":
                expired_q += lot.qty
            else:
                expiring_q += lot.qty
            lots.append({"location": loc, "item": iid, "description": item.description,
                         "lot": lot.lot, "expiry": lot.expiry.isoformat(), "qty": lot.qty,
                         "value": lot.qty * cost, "days_left": (lot.expiry - as_of).days,
                         "state": state})
        for w in book.wasted:
            waste.append({"location": loc, "item": iid, "description": item.description,
                          "at": fmt_stamp(w.at), "month": month_key(w.at.date()), "lot": w.lot,
                          "expiry": w.expiry.isoformat() if w.expiry else "", "qty": w.qty,
                          "value": w.qty * cost})
        in_window = 0
        for so in book.stockouts:
            hrs = so.hours(end_dt)
            inw = so.start.date() >= start
            in_window += inw
            outs.append({"location": loc, "item": iid, "description": item.description,
                         "critical": item.critical, "start": fmt_stamp(so.start),
                         "end": fmt_stamp(so.end) if so.end else "", "hours": r(hrs, 1),
                         "weekday": so.start.weekday(), "month": month_key(so.start.date()),
                         "in_window": inw})
        shrink = -sum(d for _, d in book.count_adjust if d < 0)
        risk_now = stockout_risk(par, m, s, sug.cover_days) if par_row else 100.0 if m else 0.0
        iz = implied_z(par, m, s, sug.cover_days) if par_row else None
        notes = []
        expected = len(window) / review * risk_now / 100 if par_row else 0.0
        if in_window:
            times = "once" if in_window == 1 else f"{in_window} times"
            notes.append(f"ran out {times} in the window; demand while out is not recorded, "
                         "so this suggestion is a floor")
        if action == "keep" and in_window > 2 * expected + 2:
            action = "review"
            notes.append(f"more stockouts than the model expects at this par (about "
                         f"{expected:.1f}); check the reorder point, lead time and demand "
                         "spikes")
        if item.shelf_life_days and m > 0 and suggested > m * item.shelf_life_days:
            notes.append(f"par {suggested} exceeds use over the {item.shelf_life_days}-day "
                         f"shelf life ({m * item.shelf_life_days:.1f}); expect expiry, consider "
                         "a smaller pack")
        if dead:
            notes.append("dead stock: no issue in "
                         + (f"{since} days" if since is not None else "the data"))
        recs.append({
            "location": loc, "location_name": ds.locations[loc].name, "item": iid,
            "description": item.description, "category": item.category, "uom": item.uom,
            "pack_qty": item.pack_qty, "unit_cost": cost, "critical": item.critical,
            "shelf_life_days": item.shelf_life_days, "on_par": par_row is not None,
            "par": par, "reorder_point": par_row.reorder_point if par_row else 0,
            "review_days": review, "lead_days": lead,
            "service_level": policy.service_level(item.critical), "z": r(z, 3),
            "window_issued": sum(book.issued.get(d, 0) for d in window),
            "window_returned": sum(book.returned.get(d, 0) for d in window),
            "mean_daily": r(m, 3), "sd_daily": r(s, 3),
            "weekday_mean": [r(x, 2) for x in wd],
            "demand_cover": r(sug.demand, 2), "safety_stock": r(sug.safety, 2),
            "suggested": suggested, "change": change,
            "par_value_change": change * cost,
            "holding_change": pct_of(change * cost, policy.holding_cost_pct),
            "risk_now": r(risk_now, 1),
            "risk_after": r(stockout_risk(suggested, m, s, sug.cover_days), 1),
            "implied_z": r(iz, 2) if iz is not None else None,
            "on_hand": on_hand, "value": on_hand * cost,
            "days_of_supply": r(on_hand / m, 1) if m > 0 else None,
            "stockouts": len(book.stockouts), "stockouts_window": in_window,
            "expected_window": r(expected, 1) if par_row else None,
            "stockout_hours": r(sum(x.minutes(end_dt) for x in book.stockouts) / 60, 1),
            "weekend_stockouts": sum(is_weekend(x.start.date()) for x in book.stockouts),
            "last_issue": book.last_issue.isoformat() if book.last_issue else None,
            "days_since_issue": since, "dead": dead,
            "excess": excess, "excess_value": excess * cost,
            "expired_qty": expired_q, "expired_value": expired_q * cost,
            "expiring_qty": expiring_q, "expiring_value": expiring_q * cost,
            "wasted_qty": sum(w.qty for w in book.wasted),
            "wasted_value": sum(w.qty for w in book.wasted) * cost,
            "wasted_lots": len({(w.lot, w.expiry) for w in book.wasted}),
            "shrink_qty": shrink, "shrink_value": shrink * cost,
            "expired_draws": book.expired_draws,
            "action": action, "notes": notes,
        })
    lots.sort(key=lambda x: (x["expiry"], x["location"], x["item"], x["lot"]))
    waste.sort(key=lambda x: (x["at"], x["location"], x["item"]))
    outs.sort(key=lambda x: (x["start"], x["location"], x["item"]))
    an = Analysis(policy, as_of, (start, as_of), recs, ds.issues, {}, [], [], lots, waste, outs,
                  _months(waste, outs), [0] * 7)
    for o in outs:
        an.weekday_stockouts[o["weekday"]] += 1
    an.locations = _group(recs, "location", lambda k: ds.locations[k].name)
    an.categories = _group(recs, "category", lambda k: k)
    an.totals = _totals(ds, recs, lots, waste, outs, as_of, start, policy.holding_cost_pct)
    an.story = _story(an, books)
    return an


def _months(waste: list[dict], outs: list[dict]) -> list[dict[str, Any]]:
    keys = sorted({w["month"] for w in waste} | {o["month"] for o in outs})
    return [{"month": k, "waste_value": sum(w["value"] for w in waste if w["month"] == k),
             "waste_qty": sum(w["qty"] for w in waste if w["month"] == k),
             "stockouts": sum(1 for o in outs if o["month"] == k)} for k in keys]


def _group(recs: list[dict], key: str, name: Any) -> list[dict[str, Any]]:
    out = []
    for k in sorted({x[key] for x in recs}):
        rs = [x for x in recs if x[key] == k]
        acts = Counter(x["action"] for x in rs)
        out.append({key: k, "name": name(k), "location_items": len(rs),
                    "on_par": sum(x["on_par"] for x in rs),
                    "value": sum(x["value"] for x in rs),
                    "par_value_change": sum(x["par_value_change"] for x in rs),
                    "stockouts": sum(x["stockouts"] for x in rs),
                    "raise": acts["raise"], "lower": acts["lower"], "keep": acts["keep"],
                    "dead_value": sum(x["value"] for x in rs if x["dead"]),
                    "excess_value": sum(x["excess_value"] for x in rs),
                    "expired_value": sum(x["expired_value"] for x in rs),
                    "wasted_value": sum(x["wasted_value"] for x in rs)})
    return out


def _totals(ds: Dataset, recs: list[dict], lots: list[dict], waste: list[dict],
            outs: list[dict], as_of: date, start: date, holding_pct: Any) -> dict[str, Any]:
    acts = Counter(x["action"] for x in recs)
    sev = Counter(i.severity for i in ds.issues)
    applied = len(ds.txns) - sum(1 for i in ds.issues if i.rule == "PL001")
    raises = [x for x in recs if x["action"] in ("raise", "add to par")]
    lowers = [x for x in recs if x["action"] in ("lower", "remove from par")]
    crit_outs = [o for o in outs if o["critical"]]
    change = sum(x["par_value_change"] for x in recs if x["action"] in CHANGE)
    return {
        "as_of": as_of.isoformat(), "window_start": start.isoformat(),
        "window_days": (as_of - start).days + 1,
        "first_day": min((t.at.date() for t in ds.txns), default=as_of).isoformat(),
        "rows": ds.rows, "applied": applied,
        "by_type": dict(sorted(Counter(t.type for t in ds.txns).items())),
        "issues": len(ds.issues), "errors": sev["error"], "warnings": sev["warning"],
        "flagged_rows": len({i.line for i in ds.issues}),
        "items": len(ds.items), "locations": len(ds.locations),
        "location_items": len(recs), "on_par": sum(x["on_par"] for x in recs),
        "critical_location_items": sum(x["critical"] for x in recs if x["on_par"]),
        "actions": {a: acts[a] for a in ACTIONS},
        "value": sum(x["value"] for x in recs),
        "raise_value": sum(x["par_value_change"] for x in raises),
        "lower_value": sum(x["par_value_change"] for x in lowers),
        "par_value_change": change,
        # A percent of the total, not a sum of per-row rounded cents, so it is exactly
        # holding_cost_pct of the headline par value change.
        "holding_change": pct_of(change, holding_pct),
        "current_par_value": sum(x["par"] * x["unit_cost"] for x in recs),
        "suggested_par_value": sum(x["suggested"] * x["unit_cost"] for x in recs),
        "stockouts": len(outs), "stockouts_window": sum(o["in_window"] for o in outs),
        "stockout_items": sum(1 for x in recs if x["stockouts"]),
        "critical_stockouts": len(crit_outs),
        "weekend_stockouts": sum(1 for o in outs if o["weekday"] >= 5),
        "dead_count": sum(x["dead"] for x in recs),
        "dead_value": sum(x["value"] for x in recs if x["dead"]),
        "excess_count": sum(1 for x in recs if x["excess"]),
        "excess_value": sum(x["excess_value"] for x in recs),
        "expired_lots": sum(1 for x in lots if x["state"] == "expired"),
        "expired_value": sum(x["value"] for x in lots if x["state"] == "expired"),
        "expiring_lots": sum(1 for x in lots if x["state"] == "expiring"),
        "expiring_value": sum(x["value"] for x in lots if x["state"] == "expiring"),
        "wasted_qty": sum(w["qty"] for w in waste), "wasted_value": sum(w["value"] for w in waste),
        "wasted_events": len(waste),
        "shrink_value": sum(x["shrink_value"] for x in recs),
        "high_risk_now": sum(1 for x in recs if x["on_par"] and x["mean_daily"] > 0
                             and x["risk_now"] > 100 - x["service_level"]),
    }


def _story(an: Analysis, books: dict[tuple[str, str], Book]) -> dict[str, Any]:
    story: dict[str, Any] = {}
    crit = [x for x in an.recs if x["critical"] and x["stockouts"]]
    if crit:
        x = max(crit, key=lambda v: (v["stockouts"], v["location"], v["item"]))
        first = an.as_of - timedelta(TRACE_DAYS - 1)
        story["stockout"] = {
            "location": x["location"], "item": x["item"], "description": x["description"],
            "stockouts": x["stockouts"], "weekend": x["weekend_stockouts"], "par": x["par"],
            "suggested": x["suggested"], "risk_now": x["risk_now"],
            "risk_after": x["risk_after"], "service_level": x["service_level"],
            "weekday_mean": x["weekday_mean"], "trace_first": first.isoformat(),
            "weekends_hit": len({_weekend_of(o["start"]) for o in an.stockouts
                                 if o["location"] == x["location"] and o["item"] == x["item"]
                                 and o["weekday"] >= 5}),
            "trace": close_by_day(books[(x["location"], x["item"])], first, an.as_of),
            "weeks": _weeks(an), "weekends": _weekends(an),
        }
    wasted = [x for x in an.recs if x["wasted_value"]]
    if wasted:
        x = max(wasted, key=lambda v: (v["wasted_value"], v["location"], v["item"]))
        story["expiry"] = {
            "location": x["location"], "item": x["item"], "description": x["description"],
            "wasted_qty": x["wasted_qty"], "wasted_lots": x["wasted_lots"],
            "wasted_value": x["wasted_value"], "pack_qty": x["pack_qty"],
            "mean_daily": x["mean_daily"], "shelf_life_days": x["shelf_life_days"],
            "days_per_pack": r(x["pack_qty"] / x["mean_daily"], 0) if x["mean_daily"] else None,
            "par": x["par"], "suggested": x["suggested"],
        }
    return story


def _weekend_of(stamp: str) -> str:
    d = date.fromisoformat(stamp[:10])
    return (d - timedelta(d.weekday() - 5)).isoformat()


def _weekends(an: Analysis) -> int:
    first = date.fromisoformat(an.totals["first_day"])
    return sum(1 for d in days(first, an.as_of) if d.weekday() == 5)


def _weeks(an: Analysis) -> int:
    first = date.fromisoformat(an.totals["first_day"])
    return round(((an.as_of - first).days + 1) / 7)
