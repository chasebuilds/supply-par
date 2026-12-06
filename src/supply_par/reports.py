"""Text, JSON and CSV output, and the plain-language story lines shared with the HTML."""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from typing import Any

from supply_par import __version__
from supply_par.analysis import ACTIONS, Analysis
from supply_par.money import fmt, fmt_whole
from supply_par.policy import category_label
from supply_par.rules import RULES

NOTE = ("All data is synthetic. Modeled on common periodic-review inventory methods; not "
        "clinical guidance and not a purchasing system.")
ORDER = {a: n for n, a in enumerate(("raise", "add to par", "review", "lower",
                                     "remove from par", "return to stores", "keep"))}
REC_COLUMNS = ("location_id", "item_id", "description", "category", "critical", "action",
               "current_par", "suggested_par", "change", "pack_qty", "review_days",
               "lead_days", "service_level_pct", "z", "mean_daily", "sd_daily",
               "demand_cover", "safety_stock", "risk_now_pct", "risk_after_pct",
               "stockouts_window", "on_hand", "days_of_supply", "unit_cost",
               "par_value_change", "annual_holding_change", "notes")


def dollars(cents: int) -> str:
    """Plain CSV money: -1234 -> '-12.34'."""
    return f"{'-' if cents < 0 else ''}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def rule_counts(an: Analysis) -> dict[str, int]:
    c = Counter(i.rule for i in an.issues)
    return {r: c[r] for r in RULES}


def rec_order(an: Analysis) -> list[dict[str, Any]]:
    return sorted(an.recs, key=lambda x: (ORDER[x["action"]], -abs(x["par_value_change"]),
                                          x["location"], x["item"]))


def story_lines(an: Analysis) -> list[str]:
    out = []
    so = an.story.get("stockout")
    if so:
        out.append(
            f"{so['location']} {so['description']} (critical) ran out {so['stockouts']} times "
            f"in {so['weeks']} weeks, {so['weekend']} of them on a Saturday or Sunday, and on "
            f"{so['weekends_hit']} of the {so['weekends']} weekends. Its par of {so['par']} "
            f"gives a {so['risk_now']:g}% chance of running out per review cycle; a par of "
            f"{so['suggested']} brings that to {so['risk_after']:g}% against a "
            f"{so['service_level']:g}% service target.")
    ex = an.story.get("expiry")
    if ex:
        out.append(
            f"{ex['location']} {ex['description']} wasted {ex['wasted_qty']} units in "
            f"{ex['wasted_lots']} expired lots ({fmt(ex['wasted_value'])}). One pack of "
            f"{ex['pack_qty']} lasts about {ex['days_per_pack']:g} days at "
            f"{ex['mean_daily']:g} a day against a {ex['shelf_life_days']}-day shelf life, so "
            "the pack size, not the par, is the problem.")
    t = an.totals
    if t["dead_count"] or t["excess_count"]:
        out.append(
            f"{t['dead_count']} location-items have had no issue in "
            f"{an.policy.dead_stock_days} days and hold {fmt(t['dead_value'])}; "
            f"{t['excess_count']} more hold {fmt(t['excess_value'])} above their suggested par.")
    return out


def issues_csv(an: Analysis) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["file", "line", "ref", "rule", "severity", "field", "text"])
    for i in an.issues:
        w.writerow([i.file, i.line, i.ref, i.rule, i.severity, i.field, i.text])
    return buf.getvalue()


def recommendations_csv(an: Analysis) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(REC_COLUMNS)
    for x in rec_order(an):
        dos = x["days_of_supply"]
        w.writerow([x["location"], x["item"], x["description"], x["category"],
                    "Y" if x["critical"] else "N", x["action"], x["par"], x["suggested"],
                    x["change"], x["pack_qty"], x["review_days"], x["lead_days"],
                    f"{x['service_level']:g}", f"{x['z']:.3f}", f"{x['mean_daily']:.3f}",
                    f"{x['sd_daily']:.3f}", f"{x['demand_cover']:.2f}",
                    f"{x['safety_stock']:.2f}", f"{x['risk_now']:.1f}",
                    f"{x['risk_after']:.1f}", x["stockouts_window"], x["on_hand"],
                    "" if dos is None else f"{dos:.1f}", dollars(x["unit_cost"]),
                    dollars(x["par_value_change"]), dollars(x["holding_change"]),
                    "; ".join(x["notes"])])
    return buf.getvalue()


def to_json(an: Analysis) -> str:
    counts = rule_counts(an)
    p = an.policy
    data = {
        "tool": "supply-par", "version": __version__, "note": NOTE,
        "policy": {"name": p.name, "as_of": an.as_of.isoformat(),
                   "demand_window_days": p.demand_window_days,
                   "dead_stock_days": p.dead_stock_days,
                   "expiry_window_days": p.expiry_window_days,
                   "holding_cost_pct": float(p.holding_cost_pct),
                   "keep_band_pct": p.keep_band_pct,
                   "service_levels": p.service_levels,
                   "z": {k: round(p.z(k == "critical"), 3) for k in ("critical", "standard")},
                   "lead_time_days": p.lead_times, "round_to_pack": p.round_to_pack},
        "money": "integer cents",
        "totals": an.totals, "story": an.story, "story_lines": story_lines(an),
        "rules": {r.id: {"severity": r.severity, "title": r.title, "count": counts[r.id]}
                  for r in RULES.values()},
        "locations": an.locations, "categories": an.categories,
        "recommendations": rec_order(an), "lots": an.lots, "waste": an.waste,
        "stockouts": an.stockouts, "months": an.months,
        "weekday_stockouts": an.weekday_stockouts,
        "issues": [{"file": i.file, "line": i.line, "ref": i.ref, "rule": i.rule,
                    "severity": i.severity, "field": i.field, "text": i.text}
                   for i in an.issues],
    }
    return json.dumps(data, indent=1, sort_keys=False) + "\n"


def _row(cells: list[str], widths: list[int], left: int) -> str:
    return "  ".join(c.ljust(w) if i < left else c.rjust(w)
                     for i, (c, w) in enumerate(zip(cells, widths, strict=True))).rstrip()


def table(headers: list[str], rows: list[list[str]], left: int = 1) -> list[str]:
    """Plain text table: the first `left` columns left-aligned, the rest right-aligned."""
    widths = [max(len(str(x)) for x in col) for col in zip(headers, *rows, strict=True)]
    return [_row(headers, widths, left), _row(["-" * w for w in widths], widths, left),
            *(_row([str(c) for c in r], widths, left) for r in rows)]


def to_text(an: Analysis) -> str:
    t, p = an.totals, an.policy
    acts = t["actions"]
    lines = [f"supply-par {__version__} report: {p.name}",
             f"as of {t['as_of']}; demand window {t['window_start']} to {t['as_of']} "
             f"({t['window_days']} days)", NOTE, "",
             "FEED",
             f"  {t['rows']:,} transaction rows, {t['applied']:,} applied to the ledger; "
             f"{t['issues']} findings ({t['errors']} error, {t['warnings']} warning)",
             f"  {t['items']} items, {t['locations']} locations, {t['location_items']} "
             f"location-items ({t['on_par']} on par)", "",
             "HEADLINE",
             f"  Inventory on hand {fmt(t['value'])}; par value {fmt(t['current_par_value'])} "
             f"now, {fmt(t['suggested_par_value'])} suggested",
             f"  Par changes: {acts['raise']} raise, {acts['add to par']} add to par, "
             f"{acts['lower']} lower, {acts['remove from par']} remove from par, "
             f"{acts['review']} review, {acts['keep']} keep; "
             f"net {fmt(t['par_value_change'], True)} "
             f"({fmt(t['holding_change'], True)} a year in holding cost at "
             f"{p.holding_cost_pct}%)",
             f"  Stockouts: {t['stockouts']} events on {t['stockout_items']} location-items "
             f"({t['stockouts_window']} in the window, {t['critical_stockouts']} on critical "
             "items)",
             f"  Expired waste {fmt(t['wasted_value'])} ({t['wasted_qty']} units); expired on "
             f"shelf {fmt(t['expired_value'])}; expiring within {p.expiry_window_days} days "
             f"{fmt(t['expiring_value'])}",
             f"  Dead stock {fmt(t['dead_value'])} on {t['dead_count']} location-items; above "
             f"suggested par {fmt(t['excess_value'])} on {t['excess_count']}", ""]
    lines += ["WHAT CHANGED"] + [f"  - {s}" for s in story_lines(an)] + [""]
    lines += ["METHOD",
              "  suggested par = mean x (R + L) + z x sd x sqrt(R + L), rounded up to the pack",
              *(f"  {k}: {p.service_levels[k]:g}% cycle service level, z = "
                f"{p.z(k == 'critical'):.3f}" for k in ("critical", "standard")), ""]
    order = rec_order(an)
    for title, keep in (("RAISE OR ADD", ("raise", "add to par")),
                        ("LOWER OR REMOVE", ("lower", "remove from par"))):
        rows = [[f"{x['location']} {x['item']}", x["description"][:34], str(x["par"]),
                 str(x["suggested"]), f"{x['mean_daily']:.2f}", f"{x['risk_now']:g}%",
                 f"{x['risk_after']:g}%", fmt(x["par_value_change"], True)]
                for x in order if x["action"] in keep]
        lines += [title] + ["  " + s for s in table(
            ["Location item", "Description", "Par", "Suggest", "Mean/d", "Risk now",
             "After", "Par value"], rows[:25], 2)]
        if len(rows) > 25:
            lines.append(f"  ... {len(rows) - 25} more in the CSV")
        lines.append("")
    top = sorted((x for x in an.recs if x["stockouts"]),
                 key=lambda x: (-x["stockouts"], x["location"], x["item"]))[:10]
    lines += ["MOST STOCKOUTS"] + ["  " + s for s in table(
        ["Location item", "Description", "Events", "Weekend", "Hours", "Par", "Suggest"],
        [[f"{x['location']} {x['item']}", x["description"][:34], str(x["stockouts"]),
          str(x["weekend_stockouts"]), f"{x['stockout_hours']:g}", str(x["par"]),
          str(x["suggested"])] for x in top], 2)] + [""]
    lines += ["LOTS EXPIRED OR EXPIRING"] + ["  " + s for s in table(
        ["Location item", "Lot", "Expiry", "Qty", "Value", "State"],
        [[f"{x['location']} {x['item']}", x["lot"] or "-", x["expiry"], str(x["qty"]),
          fmt(x["value"]), x["state"]] for x in an.lots], 3)] + [""]
    dead = sorted((x for x in an.recs if x["dead"]), key=lambda x: (-x["value"], x["item"]))
    lines += ["DEAD STOCK"] + ["  " + s for s in table(
        ["Location item", "Description", "On hand", "Value", "Last issue"],
        [[f"{x['location']} {x['item']}", x["description"][:34], str(x["on_hand"]),
          fmt(x["value"]), x["last_issue"] or "never"] for x in dead], 2)] + [""]
    lines += ["BY LOCATION"] + ["  " + s for s in table(
        ["Location", "Items", "On hand", "Par change", "Stockouts", "Dead", "Wasted"],
        [[g["location"], str(g["location_items"]), fmt_whole(g["value"]),
          fmt_whole(g["par_value_change"], True), str(g["stockouts"]),
          fmt_whole(g["dead_value"]), fmt_whole(g["wasted_value"])]
         for g in an.locations])] + [""]
    lines += ["BY CATEGORY"] + ["  " + s for s in table(
        ["Category", "Items", "On hand", "Par change", "Stockouts"],
        [[category_label(g["category"]), str(g["location_items"]), fmt_whole(g["value"]),
          fmt_whole(g["par_value_change"], True), str(g["stockouts"])]
         for g in an.categories])] + [""]
    counts = rule_counts(an)
    lines += ["RULES"] + ["  " + s for s in table(
        ["Rule", "Severity", "Title", "Count"],
        [[r.id, r.severity, r.title, str(counts[r.id])] for r in RULES.values()], 3)] + [""]
    lines += ["FINDINGS"] + [f"  {i.file}:{i.line} {i.ref or '-'} {i.rule} {i.severity} "
                             f"{i.field}: {i.text}" for i in an.issues]
    assert set(ACTIONS) == set(ORDER)
    return "\n".join(lines) + "\n"
