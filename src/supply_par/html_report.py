"""Self-contained HTML report: inline SVG charts, tabs, light and dark, no external assets."""

from __future__ import annotations

import math
from datetime import date, timedelta
from html import escape
from typing import Any

from supply_par import __version__
from supply_par._style import CSS as BASE_CSS
from supply_par.analysis import Analysis
from supply_par.dates import WEEKDAYS
from supply_par.money import fmt, fmt_whole
from supply_par.policy import category_label
from supply_par.reports import NOTE, rec_order, rule_counts, story_lines
from supply_par.rules import RULES

TABS = (("overview", "Overview"), ("par", "Par review"), ("stockouts", "Stockouts"),
        ("expiry", "Expiry"), ("inventory", "Inventory"), ("method", "Method"),
        ("flags", "Flags"))
ACTION_CLASS = {"raise": 4, "review": 3, "add to par": 3, "lower": 1, "remove from par": 5,
                "return to stores": 5, "keep": 2}

EXTRA_CSS = """
.callout{border-left:4px solid var(--accent);padding:8px 14px;margin:0 0 10px;font-size:14px}
.illus{border:1px dashed var(--warn);border-radius:14px;padding:8px 14px;margin:0 0 12px;
font-size:13px}
.formula{font-family:Consolas,"Cascadia Mono",ui-monospace,monospace;font-size:14px;
padding:10px 14px;border-radius:14px;background:var(--pill);border:1px solid var(--edge);
margin:0 0 12px;overflow-x:auto;white-space:nowrap}
tr.flag td:first-child{border-left:3px solid var(--bad)}
.tiles{grid-template-columns:repeat(4,minmax(0,1fr))}
@media (max-width:640px){.tiles{grid-template-columns:repeat(2,minmax(0,1fr))}}
.grid{stroke:var(--track);stroke-width:1}
.band{fill:var(--muted);opacity:.12}
.out{fill:var(--bad);opacity:.2}
.step{fill:none;stroke:var(--blue);stroke-width:2.2}
.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px}
@media (max-width:860px){.two{grid-template-columns:1fr}}
.act{display:inline-block;padding:1px 9px;border-radius:999px;font-size:11px;font-weight:600;
color:#fff;white-space:nowrap}
.act.a4{background:var(--bad)}.act.a3{background:var(--warn);color:#2b1d16}
.act.a1{background:var(--blue)}.act.a5{background:var(--muted)}.act.a2{background:var(--ok)}
td.notes{font-size:12px;color:var(--muted);min-width:300px;text-align:left;white-space:normal}
td:first-child{white-space:nowrap}
#partable td:nth-child(2){white-space:nowrap}#partable td:nth-child(3){min-width:210px}
h3{font-size:14px;margin:0 0 6px}
"""

JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=%TABS%;
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[href="#'+x+'"]');if(a){a.classList.toggle('on',x===id);
if(x===id)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');}});}
window.addEventListener('hashchange',function(){show(location.hash.slice(1));});
show(location.hash.slice(1));window.scrollTo(0,0);
setTimeout(function(){window.scrollTo(0,0);},0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
function rows(sel,table){document.querySelectorAll(sel+' button').forEach(function(b){
b.addEventListener('click',function(){var k=b.getAttribute('data-k');
document.querySelectorAll(sel+' button').forEach(function(x){x.classList.toggle('on',x===b);
x.setAttribute('aria-pressed',x===b?'true':'false');});
document.querySelectorAll(table+' tbody tr').forEach(function(tr){
tr.hidden=!(k==='all'||tr.getAttribute('data-g').split(' ').indexOf(k)>=0);});});});}
rows('#afilter','#partable');
rows('#rfilter','#issuetable');
})();
""".replace("%TABS%", "[" + ",".join(f"'{k}'" for k, _ in TABS) + "]")


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _g(v: float) -> str:
    return f"{v:,.1f}".rstrip("0").rstrip(".") if abs(v) >= 1000 else f"{v:g}"


def _tile(k: str, v: str, hi: bool = False) -> str:
    return (f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
            f'<div class="v">{_e(v)}</div></div>')


def _table(headers: list[str], rows: list[list[Any]], left: int = 1,
           keys: list[str] | None = None, table_id: str = "", raw: set[int] | None = None,
           notes: int | None = None) -> str:
    """A table. Cells in columns listed in raw are already HTML; the notes column wraps."""
    def cls(i: int) -> str:
        return "notes" if i == notes else "" if i < left else "n"

    head = "".join(f'<th class="{"" if i < left or i == notes else "n"}">{_e(h)}</th>'
                   for i, h in enumerate(headers))
    body = []
    for k, r in enumerate(rows):
        cells = "".join(f'<td class="{cls(i)}">{c if raw and i in raw else _e(c)}</td>'
                        for i, c in enumerate(r))
        attr = f' data-g="{_e(keys[k])}"' if keys else ""
        body.append(f"<tr{attr}>{cells}</tr>")
    tid = f' id="{table_id}"' if table_id else ""
    return (f'<div class="scroll"><table{tid}><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _svg(w: int, h: int, aria: str, body: str) -> str:
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="{_e(aria)}" '
            f'xmlns="http://www.w3.org/2000/svg">{body}</svg>')


def _none() -> str:
    return '<p class="note">Nothing to show.</p>'


def nice_ticks(top: float, n: int = 4) -> list[float]:
    """Round tick values from 0 to at least top, about n steps of 1, 2 or 5 times a power of 10."""
    if top <= 0:
        return [0.0, 1.0]
    raw = top / n
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw)
    return [step * i for i in range(math.ceil(top / step - 1e-9) + 1)]


def hbar(items: list[tuple[str, float, int]], aria: str, left: int = 170, fmt_v: Any = None,
         w: int = 560) -> str:
    """Horizontal bars from zero, sized by absolute value. Each item is (label, value, color)."""
    if not items or max(abs(v) for _, v, _ in items) == 0:
        return _none()
    show = fmt_v or _g
    right, row = 84, 24
    top = max(abs(v) for _, v, _ in items) * 1.05
    sc = (w - left - right) / top
    p = []
    for i, (label, v, c) in enumerate(items):
        y = 4 + row * i
        bw = abs(v) * sc
        p.append(f'<text class="muted" x="{left - 8}" y="{y + 15}" text-anchor="end">'
                 f'{_e(label)}</text><rect class="bar b{c}" x="{left}" y="{y + 3}" '
                 f'width="{max(bw, 1.5):.1f}" height="{row - 8}" rx="4"><title>{_e(label)}: '
                 f'{_e(show(v))}</title></rect><text x="{left + bw + 6:.1f}" y="{y + 15}">'
                 f'{_e(show(v))}</text>')
    return _svg(w, 8 + row * len(items), aria, "".join(p))


def columns(values: list[tuple[str, float, str]], aria: str, fmt_v: Any = None) -> str:
    """Vertical bars, one per label. Each value is (label, value, css class)."""
    if not values or max(v for _, v, _ in values) <= 0:
        return _none()
    show = fmt_v or (lambda v: _g(round(v, 2)))
    w, h, left, bottom, pad = 560, 200, 12, 24, 18
    plot = h - bottom - pad
    top = max(v for _, v, _ in values) * 1.12
    step = (w - left - 8) / len(values)
    p = [f'<line class="axis" x1="{left}" x2="{w - 8}" y1="{pad + plot}" y2="{pad + plot}"/>']
    for i, (label, v, cls) in enumerate(values):
        x = left + i * step
        bh = plot * max(v, 0) / top
        p.append(f'<text class="muted" x="{x + step / 2:.1f}" y="{h - 8}" '
                 f'text-anchor="middle">{_e(label)}</text><rect class="{cls}" '
                 f'x="{x + 6:.1f}" y="{pad + plot - bh:.1f}" width="{max(step - 12, 1):.1f}" '
                 f'height="{bh:.1f}" rx="3"><title>{_e(label)}: {_e(show(v))}</title></rect>'
                 f'<text x="{x + step / 2:.1f}" y="{pad + plot - bh - 4:.1f}" '
                 f'text-anchor="middle">{_e(show(v))}</text>')
    return _svg(w, h, aria, "".join(p))


def onhand_steps(trace: list[int], first: date, par: int, suggested: int, aria: str) -> str:
    """End-of-day on hand as a step line, weekends shaded, zero days marked, with the current
    and suggested par as reference lines."""
    if not trace:
        return _none()
    w, h, left, right, bottom, pad = 760, 240, 36, 96, 26, 12
    ticks = nice_ticks(max(max(trace), suggested, par) * 1.05)
    hi = ticks[-1]
    plot_w, plot_h = w - left - right, h - bottom - pad
    step = plot_w / len(trace)

    def y(v: float) -> float:
        return pad + plot_h - plot_h * v / hi

    p = []
    for i, v in enumerate(trace):
        d = first + timedelta(i)
        x = left + i * step
        if d.weekday() >= 5:
            p.append(f'<rect class="band" x="{x:.1f}" y="{pad}" width="{step:.1f}" '
                     f'height="{plot_h}"/>')
        if v == 0:
            p.append(f'<rect class="out" x="{x:.1f}" y="{pad}" width="{step:.1f}" '
                     f'height="{plot_h}"><title>{d.isoformat()}: ended the day at 0</title>'
                     '</rect>')
        if d.weekday() == 0:
            p.append(f'<text class="muted" x="{x:.1f}" y="{h - 8}">{d:%b} {d.day}</text>')
    for tv in ticks:
        p.append(f'<line class="{"axis" if tv == 0 else "grid"}" x1="{left}" x2="{w - right}" '
                 f'y1="{y(tv):.1f}" y2="{y(tv):.1f}"/><text class="muted" x="{left - 6}" '
                 f'y="{y(tv) + 4:.1f}" text-anchor="end">{_g(tv)}</text>')
    pts = []
    for i, v in enumerate(trace):
        pts += [f"{left + i * step:.1f},{y(v):.1f}", f"{left + (i + 1) * step:.1f},{y(v):.1f}"]
    p.append(f'<polyline class="step" points="{" ".join(pts)}"/>')
    for val, cls, name in ((par, "tgt", "par now"), (suggested, "ln l2", "suggested")):
        p.append(f'<line class="{cls}" x1="{left}" x2="{w - right}" y1="{y(val):.1f}" '
                 f'y2="{y(val):.1f}"/><text x="{w - right + 6}" y="{y(val) + 4:.1f}">'
                 f'{name} {val}</text>')
    return _svg(w, h, aria, "".join(p)) + (
        '<div class="legend"><span><span class="sw b1"></span>on hand at end of day</span>'
        '<span><span class="sw b5"></span>weekend</span><span><span class="sw b4"></span>'
        'ended the day at zero</span></div>')


def _act(a: str) -> str:
    return f'<span class="act a{ACTION_CLASS[a]}">{_e(a)}</span>'


def _pct(v: float | None) -> str:
    return "-" if v is None else f"{v:g}%"


def _money_bar(v: float) -> str:
    return fmt_whole(int(v), True)


def to_html(an: Analysis) -> str:
    t, pol = an.totals, an.policy
    acts = t["actions"]
    so = an.story.get("stockout")
    tiles = "".join([
        _tile("On hand", fmt_whole(t["value"])),
        _tile("Location-items", f"{t['location_items']} ({t['on_par']} on par)"),
        _tile("Raise or add / lower or remove", f"{acts['raise'] + acts['add to par']} / "
              f"{acts['lower'] + acts['remove from par']}", True),
        _tile("Net par change", fmt_whole(t["par_value_change"], True), True),
        _tile("Stockouts", f"{t['stockouts']} on {t['stockout_items']}"),
        _tile("Expired waste", fmt_whole(t["wasted_value"])),
        _tile("Dead stock", fmt_whole(t["dead_value"])),
        _tile("Findings", str(t["issues"]), True)])
    stories = "".join(f'<p class="callout">{_e(s)}</p>' for s in story_lines(an)) or (
        '<p class="note">No story found.</p>')
    loc_value = hbar([(g["location"], g["value"], 1) for g in an.locations],
                     "Inventory on hand by location", 90, fmt_whole)
    loc_change = hbar([(g["location"], g["par_value_change"],
                        4 if g["par_value_change"] > 0 else 1) for g in an.locations],
                      "Net par value change by location", 90, _money_bar)
    act_bars = hbar([(a, acts[a], ACTION_CLASS[a]) for a in acts], "Location-items by action",
                    130)
    order = rec_order(an)
    afilt = '<button class="on" aria-pressed="true" data-k="all">all</button>' + "".join(
        f'<button aria-pressed="false" data-k="{_e(a.replace(" ", "-"))}">{_e(a)} '
        f'({acts[a]})</button>' for a in acts if acts[a]) + (
        '<button aria-pressed="false" data-k="critical">critical only</button>')
    par_rows = [[x["location"], x["item"], x["description"] + (" *" if x["critical"] else ""),
                 _act(x["action"]), x["par"], x["suggested"], f"{x['change']:+d}",
                 f"{x['mean_daily']:.2f}", f"{x['sd_daily']:.2f}",
                 x["review_days"] + x["lead_days"], f"{x['z']:.3f}", _pct(x["risk_now"]),
                 _pct(x["risk_after"]), x["stockouts_window"],
                 fmt(x["par_value_change"], True), "; ".join(x["notes"]) or "-"]
                for x in order]
    par_keys = [x["action"].replace(" ", "-") + (" critical" if x["critical"] else "")
                for x in order]
    par_table = _table(["Loc", "Item", "Description", "Action", "Par", "Suggest", "Change",
                        "Mean/day", "SD/day", "R+L", "z", "Risk now", "Risk after",
                        "Outs (window)", "Par value", "Notes"], par_rows, 4, par_keys,
                       "partable", raw={3}, notes=15)
    cat_change = hbar([(category_label(g["category"]), g["par_value_change"],
                        4 if g["par_value_change"] > 0 else 1) for g in an.categories],
                      "Net par value change by category", 150, _money_bar)
    trace = wd_chart = ""
    if so:
        trace = onhand_steps(so["trace"], date.fromisoformat(so["trace_first"]), so["par"],
                             so["suggested"], f"On hand for {so['description']} at "
                             f"{so['location']}, last six weeks")
        wd_chart = columns([(WEEKDAYS[i], v, "bar b4" if i >= 5 else "bar b1")
                            for i, v in enumerate(so["weekday_mean"])],
                           "Mean daily usage by weekday")
    outs_wd = columns([(WEEKDAYS[i], v, "bar b4" if i >= 5 else "bar b1")
                       for i, v in enumerate(an.weekday_stockouts)],
                      "Stockout events by weekday, all items")
    top = sorted((x for x in an.recs if x["stockouts"]),
                 key=lambda x: (-x["stockouts"], x["location"], x["item"]))[:20]
    out_rows = [[x["location"], x["item"], x["description"] + (" *" if x["critical"] else ""),
                 x["stockouts"], x["weekend_stockouts"], f"{x['stockout_hours']:g}",
                 x["stockouts_window"], "-" if x["expected_window"] is None else
                 f"{x['expected_window']:g}", x["par"], x["suggested"], _act(x["action"])]
                for x in top]
    lot_rows = [[x["location"], x["item"], x["description"], x["lot"] or "-", x["expiry"],
                 x["days_left"], x["qty"], fmt(x["value"]), x["state"]] for x in an.lots]
    waste_rows = [[x["at"], x["location"], x["item"], x["description"], x["lot"] or "-",
                   x["expiry"] or "-", x["qty"], fmt(x["value"])] for x in an.waste]
    waste_cols = columns([(m["month"][5:], m["waste_value"] / 100, "bar b3")
                          for m in an.months], "Expired waste by month, dollars",
                         lambda v: f"${v:,.0f}")
    shelf = [x for x in an.recs if any("shelf life" in n for n in x["notes"])]
    shelf_rows = [[x["location"], x["item"], x["description"], x["shelf_life_days"],
                   x["pack_qty"], f"{x['mean_daily']:.2f}", x["suggested"],
                   fmt(x["wasted_value"])] for x in shelf]
    cat_value = hbar([(category_label(g["category"]), g["value"], 1) for g in an.categories],
                     "Inventory on hand by category", 150, fmt_whole)
    dead = sorted((x for x in an.recs if x["dead"]), key=lambda x: (-x["value"], x["item"]))
    dead_rows = [[x["location"], x["item"], x["description"], x["on_hand"], fmt(x["value"]),
                  x["last_issue"] or "never", _act(x["action"])] for x in dead]
    over = sorted((x for x in an.recs if x["excess"]),
                  key=lambda x: (-x["excess_value"], x["location"], x["item"]))[:25]
    over_rows = [[x["location"], x["item"], x["description"], x["on_hand"], x["suggested"],
                  x["excess"], fmt(x["excess_value"]),
                  "-" if x["days_of_supply"] is None else f"{x['days_of_supply']:g}"]
                 for x in over]
    loc_rows = [[g["location"], g["name"], g["location_items"], fmt_whole(g["value"]),
                 fmt_whole(g["par_value_change"], True), g["raise"], g["lower"], g["stockouts"],
                 fmt_whole(g["dead_value"]), fmt_whole(g["excess_value"]),
                 fmt_whole(g["wasted_value"])] for g in an.locations]
    z_rows = [[k, f"{pol.service_levels[k]:g}%", f"{pol.z(k == 'critical'):.3f}",
               f"{100 - pol.service_levels[k]:g}%"] for k in ("critical", "standard")]
    lead_rows = [[category_label(k) if k != "default" else "default (any other)", v]
                 for k, v in pol.lead_times.items()]
    counts = rule_counts(an)
    rule_rows = [[r.id, r.severity, r.title, counts[r.id]] for r in RULES.values()]
    rfilt = '<button class="on" aria-pressed="true" data-k="all">all</button>' + "".join(
        f'<button aria-pressed="false" data-k="{r}">{r}</button>' for r in RULES if counts[r])
    issue_rows = [[i.file, i.line, i.ref or "-", i.rule, i.severity, i.field, i.text]
                  for i in an.issues]
    nav = "".join(f'<a href="#{k}">{v}</a>' for k, v in TABS)
    head = ('<header><div><h1>supply-par report</h1><div class="sub">Synthetic usage, '
            f'{_e(pol.name)}, as of {_e(t["as_of"])}, supply-par {__version__}</div></div>'
            f'<nav aria-label="Report sections">{nav}<button id="theme" type="button" '
            'aria-label="Switch light or dark theme">Theme</button></nav></header>')
    formula = ('<div class="formula">suggested par = mean &times; (R + L) + z &times; sd '
               '&times; &radic;(R + L), rounded up to the pack</div>')
    so_title = f"{_e(so['description'])} at {_e(so['location'])}" if so else "Stockouts"
    none = '<p class="note">None.</p>'
    sections = f"""
<section id="overview"><div class="panel"><h2>Overview</h2><div class="tiles">{tiles}</div>
</div><div class="panel"><h2>What changed</h2>{stories}</div>
<div class="two"><div class="panel"><h2>On hand by location</h2><p class="note">Book value at
the end of {_e(t["as_of"])}: on-hand units times unit cost.</p>{loc_value}</div>
<div class="panel"><h2>Par value change if every suggestion is taken</h2><p class="note">
(suggested par minus current par) times unit cost, for raise, add to par, lower and
remove from par; keep and review rows left out. About
{fmt_whole(t["holding_change"], True)} a year in holding cost at {pol.holding_cost_pct}%.
</p>{loc_change}</div></div>
<div class="two"><div class="panel"><h2>Actions</h2><p class="note">Keep: the suggestion is
within {pol.keep_band_pct:g}% of the current par. Review: a keep that ran out more often than
the model expects.</p>{act_bars}</div><div class="panel"><h2>On hand by category</h2>
{cat_value}</div></div></section>
<section id="par" hidden><div class="panel"><h2>Par review</h2>{formula}<p class="note">R is
the review cadence from par.csv, L the lead time for the category, mean and sd the daily net
usage (issues minus returns) over the {t["window_days"]} days to {_e(t["as_of"])}. Risk is the
chance of running out in one review cycle at that par (normal approximation). * marks a
critical item.</p><div class="filters" id="afilter">{afilt}</div>{par_table}</div>
<div class="panel"><h2>Par value change by category</h2>{cat_change}</div></section>
<section id="stockouts" hidden><div class="panel"><h2>{so_title}</h2><p class="note">End-of-day
on hand for the last six weeks. Grey columns are weekends; red columns ended the day at
zero.</p>{trace}</div>
<div class="two"><div class="panel"><h2>Its usage by weekday</h2><p class="note">Mean daily
net usage in the demand window, weekends in red. Usage while the shelf was empty is not seen,
so true weekend demand is higher.</p>{wd_chart}</div>
<div class="panel"><h2>Stockout events by weekday</h2><p class="note">All location-items,
by the day the shelf hit zero.</p>{outs_wd}</div></div>
<div class="panel"><h2>Most stockouts</h2><p class="note">An event starts when an issue, waste
or count takes on hand to zero and ends at the next receipt, return or count above zero.
Expected is
the window's review cycles times the stockout risk at the current par.</p>
{_table(["Loc", "Item", "Description", "Events", "Weekend", "Hours out", "In window",
         "Expected", "Par", "Suggest", "Action"], out_rows, 3, raw={10})}</div></section>
<section id="expiry" hidden><div class="panel"><h2>Lots expired or expiring on the shelf</h2>
<p class="note">Lots on hand at the end of {_e(t["as_of"])} that are past expiry or expire
within {pol.expiry_window_days} days.</p>{_table(["Loc", "Item", "Description", "Lot",
"Expiry", "Days left", "Qty", "Value", "State"], lot_rows, 5) if lot_rows else none}</div>
<div class="two"><div class="panel"><h2>Expired waste by month</h2>{waste_cols}</div>
<div class="panel"><h2>Par above shelf-life demand</h2><p class="note">Dated items whose
suggested par is more than a shelf life's worth of use: stock expires before it is used,
whatever the par. A smaller pack is the fix.</p>{_table(["Loc", "Item", "Description",
"Shelf life", "Pack", "Mean/day", "Par", "Wasted"], shelf_rows, 3) if shelf_rows else none}
</div></div>
<div class="panel"><h2>Waste events</h2>{_table(["When", "Loc", "Item", "Description", "Lot",
"Expiry", "Qty", "Value"], waste_rows, 6) if waste_rows else none}</div></section>
<section id="inventory" hidden><div class="panel"><h2>By location</h2>{_table(["Loc", "Name",
"Items", "On hand", "Par change", "Raise", "Lower", "Stockouts", "Dead", "Above par",
"Wasted"], loc_rows, 2)}</div>
<div class="panel"><h2>Dead stock</h2><p class="note">On hand with no issue in
{pol.dead_stock_days} days.</p>{_table(["Loc", "Item", "Description", "On hand", "Value",
"Last issue", "Action"], dead_rows, 3, raw={6}) if dead_rows else none}</div>
<div class="panel"><h2>Above suggested par</h2><p class="note">On hand at the as-of date above
the suggested par, largest dollar amounts first (top 25).</p>{_table(["Loc", "Item",
"Description", "On hand", "Suggest", "Excess", "Value", "Days of supply"], over_rows, 3)}</div>
</section>
<section id="method" hidden><div class="panel"><h2>Method</h2>{formula}
<p class="illus"><b>Modeled on common periodic-review inventory methods.</b> Not clinical
guidance and not a purchasing system: it reads a transaction history and suggests par levels
for a person to review.</p>
<p class="note">Each review period of R days the shelf is filled back up to par; an order
placed at a review lands L days later, so stock on hand after a review must cover demand over
R + L days. Daily usage is treated as independent from day to day, which understates the
spread when demand runs in streaks. Demand while the shelf is empty is not recorded, so items
that stock out get a suggestion that is a floor. The reorder point in par.csv is reported but
not used by the formula: with a reorder point well below par, stock can run lower than this
model assumes.</p><div class="two"><div><h3>Service levels and z</h3>{_table(["Class",
"Cycle service level", "z", "Risk per cycle"], z_rows, 1)}</div><div><h3>Lead times
(days)</h3>{_table(["Category", "Days"], lead_rows, 1)}</div></div></div></section>
<section id="flags" hidden><div class="panel"><h2>Rules</h2>
{_table(["Rule", "Severity", "Title", "Count"], rule_rows, 3)}</div>
<div class="panel"><h2>Every finding</h2><div class="filters" id="rfilter">{rfilt}</div>
{_table(["File", "Line", "Ref", "Rule", "Severity", "Field", "Text"], issue_rows, 7,
        [i.rule for i in an.issues], "issuetable")}</div></section>"""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>supply-par report</title><style>{BASE_CSS}{EXTRA_CSS}</style></head><body>"
            f'<div class="wrap">{head}{sections}<footer>{_e(NOTE)}</footer></div>'
            f"<script>{JS}</script></body></html>\n")
