# supply-par

[![ci](https://github.com/chasebuilds/supply-par/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/supply-par/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

Hospital supply par-level analytics on synthetic usage data, modeled on common periodic-review
inventory methods. It reads an item master, a location list, the current par levels and a
transaction history (issues, returns, receipts, counts and waste, with lot and expiry for dated
items), plus a policy file. It replays every location-item's transactions in time order and
reports daily usage and its spread, stockout events, days of supply, stock above the suggested
par, dead stock, lots expired or expiring on the shelf, and the dollars tied up. For each
location-item it suggests a periodic-review order-up-to par, shows the method and the z value
behind it, and compares it with the current par in dollars and in stockout risk. Twelve
data-quality rules `PL001` to `PL012` flag rows that cannot be trusted. The output is text,
JSON, a par-change CSV, and a single-file HTML report with inline SVG charts, tabs, and light
and dark themes.

**Who it's for:** hospital supply chain analysts, materials managers and inventory
coordinators who have a usage export and a par list and want to see which pars run out, which
tie up money, which stock expires on the shelf, and which rows cannot be trusted, before
changing a single par.

**All data in this repository is synthetic.** The demo comes from a seeded generator in the
repo. It describes no real hospital, vendor or brand: the three supply rooms (4W med-surg, 3E
ICU, ED) are invented, item descriptions are generic ("IV start kit", "Exam gloves, nitrile,
medium"), and every item id, cost, lot number, pack size and shelf life is invented. There are
no patient, staff or vendor columns at all.

**Not clinical guidance, and not a purchasing system.** It reads transactions that already
happened; it does not place orders, talk to an ERP or a vendor, or decide what a unit should
stock. Service levels, lead times, holding cost and every other number in `policy.toml` are
illustrative examples: set them to your own supply chain's figures. A suggested par is a
starting point for a person who knows the unit, not an instruction.

![Overview of the supply-par report, light theme](docs/overview-light.png)

![Stockouts tab with the weekend story, dark theme](docs/stockouts-dark.png)

[Live example report](https://chasebuilds.github.io/supply-par/example-report.html) (the committed demo, rendered from synthetic data).

## What it answers

Numbers below are from the committed synthetic demo (`examples/demo/`, 152 items in 3 supply rooms, January to June 2026, as of 2026-06-30, demand window the last 91 days).

- How clean is the feed? 62,252 transaction rows; 62,227 applied to the ledger. 37 findings (25 error, 12 warning) sit on 37 rows. Every rule fires exactly the number of times the generator planted it, and nothing else fires.
- What is on the shelf? $13,588.20 on hand across 343 location-items (341 on par). Current pars are worth $17,188.85 at unit cost; the suggested pars, $13,501.04.
- What should change? 4 raise, 1 add to par, 93 lower, 7 remove from par, 11 review and 226 keep. Taking every change moves par value by -$3,663.01, about -$915.75 a year in holding cost at 25%.
- What keeps running out? This is the first planted story. ED-1 Blood culture bottle set, aerobic and anaerobic (critical) ran out 40 times in 26 weeks, 30 of them on a Saturday or Sunday, and on 22 of the 26 weekends. Its par of 8 gives a 12.3% chance of running out per review cycle; a par of 12 brings that to 0.6% against a 99% service target.
- How often overall? 377 stockout events on 86 location-items, 190 of them in the demand window and 43 on critical items. 11 pars that look right on paper ran out more often than the model expects, so they are marked review rather than keep.
- What expires on the shelf? The second planted story. 3E-ICU Viral transport media, 3 mL tube wasted 66 units in 3 expired lots ($422.40). One pack of 25 lasts about 227 days at 0.11 a day against a 60-day shelf life, so the pack size, not the par, is the problem. At the as-of date 2 lots ($7.00) are past expiry and 1 lot ($108.80) expires within 30 days.
- What is just sitting there? 8 location-items have had no issue in 90 days and hold $686.40; 78 more hold $1,920.68 above their suggested par.

- Stdlib only at runtime (Python 3.11+). No dependencies. Money is integer cents throughout.
- 1,200+ tests (the suite collects at least 1,200), ruff clean. Honest breakdown: about 300
  are the same hygiene check repeated per source or data file, 343 are one consistency check
  repeated per demo location-item, and 152 check one catalog entry each. The remaining 480 or
  so are distinct unit, ledger, rule, report, CLI and README tests, so the count overstates the
  number of distinct behaviors tested.
- Everything is deterministic: the generator is seeded with `random.Random(int)`, replays its
  own output through the same ledger the analysis uses, and every check is plain code.
- Related: [wrvu-prod](https://github.com/chasebuilds/wrvu-prod), physician productivity,
  [lab-tat](https://github.com/chasebuilds/lab-tat), lab turnaround times, and
  [nurse-hppd](https://github.com/chasebuilds/nurse-hppd), nurse staffing hours, built the
  same way.

## Quickstart

```text
pip install -e ".[dev]"
supply-par demo examples/demo
supply-par check examples/demo/items.csv examples/demo/locations.csv examples/demo/par.csv examples/demo/transactions.csv
supply-par check examples/demo/items.csv examples/demo/locations.csv examples/demo/par.csv examples/demo/transactions.csv --rule PL005
supply-par report examples/demo/items.csv examples/demo/locations.csv examples/demo/par.csv examples/demo/transactions.csv
supply-par report examples/demo/items.csv examples/demo/locations.csv examples/demo/par.csv examples/demo/transactions.csv --format html -o report.html
supply-par recommend examples/demo/items.csv examples/demo/locations.csv examples/demo/par.csv examples/demo/transactions.csv --changes-only -o par_changes.csv
supply-par policy -o my-policy.toml
supply-par report items.csv locations.csv par.csv transactions.csv --policy my-policy.toml --as-of 2026-09-30
supply-par rules
```

`check` exits 1 when any error-level finding exists. `--as-of` sets the last day of the data:
timestamps after it are flagged (`PL008`), and on-hand, the demand window, dead stock and
expiry are judged at the end of it. Without it the policy value is used, and with neither the
latest timestamp in the file is used and `PL008` is skipped.

## Input

`items.csv`, one row per item: `item_id, description, category, uom, pack_qty, unit_cost,
shelf_life_days, critical`. The unit of measure is one of `EA BX PK CS RL BT`; `pack_qty` is
the package a par is rounded up to; `unit_cost` is dollars per unit of measure (`12.34`);
`shelf_life_days` is blank for items without an expiry date; `critical` is `Y` or `N`.

`locations.csv`: `location_id, name, unit_type`. `par.csv`, one row per location-item on the
par list: `location_id, item_id, par_level, reorder_point, review_days` (blank `review_days`
uses the policy default). A bad row in any of these three files stops the run, since it is
reference data.

`transactions.csv`, one row per movement: `txn_id, timestamp, location_id, item_id, type, qty,
uom, lot, expiry`. Timestamps are `YYYY-MM-DD HH:MM`. The type is one of:

| Type | Effect on the shelf |
| --- | --- |
| issue | qty leaves, first-expiry-first-out across lots |
| return | qty comes back, to the named lot or the lot last drawn on |
| receipt | qty arrives; dated items carry `lot` and `expiry` |
| count | a physical count sets on-hand to qty; the first activity for a location-item is an opening balance |
| waste | qty is removed as expired, from the named lot first |

## Definitions

| Term | Meaning |
| --- | --- |
| demand window | the demand_window_days days ending on the as-of date (91 days is 13 full weeks, so every weekday counts equally) |
| daily usage | issues minus returns on each day of the window; mean and sample standard deviation (n - 1) over all days, zeros included |
| suggested par | mean x (R + L) + z x sd x sqrt(R + L), rounded up to a whole number of packs; R is review_days, L the category lead time |
| z | the standard normal quantile of the target cycle service level: 2.326 for 99% (critical), 1.645 for 95% (standard) |
| stockout risk | chance that demand over R + L days exceeds a par: 1 - Phi((par - mean x (R + L)) / (sd x sqrt(R + L))), shown for the current and the suggested par |
| stockout | on-hand reaches zero through an issue, waste or count, after the location-item had stock; it ends at the next receipt, return or count above zero |
| expected stockouts | review cycles in the window x the stockout risk at the current par |
| action | raise or lower when the suggestion differs from the par by more than keep_band_pct; keep otherwise; review is a keep that ran out more than twice the expected count plus two; add to par and return to stores are for stock with no par row; remove from par is a par row with no usage in the window |
| par value change | (suggested par - current par) x unit cost; holding cost change is that x holding_cost_pct a year |
| days of supply | on-hand at the as-of date / mean daily usage |
| above suggested par | on-hand at the as-of date minus the suggested par, when positive |
| dead stock | on-hand above zero and no issue in dead_stock_days days (for stock never issued, on the books at least that long) |
| expired, expiring | a lot on the shelf at the as-of date past its expiry date, or expiring within expiry_window_days |

Usage while the shelf is empty is never recorded, so an item that stocks out shows less demand
than it really had, and its suggestion is a floor; the report says so on every such row. Days
are treated as independent, which understates the spread when demand runs in streaks. The
reorder point in `par.csv` is reported but not used by the formula: with a reorder point well
below par, stock runs lower than this model assumes. Every number in the policy TOML
(`supply-par policy` prints it) is an illustrative example; set service levels, lead times,
holding cost and windows to your own supply chain's figures.

Each transaction gets at most one finding, the first that applies, so a count of findings is a
count of bad rows. An error keeps the row out of the ledger; a warning does not.

## Rules

| Rule | Severity | What it flags |
| --- | --- | --- |
| PL001 | error | An issue or waste for more than is on hand (a missed receipt or a double scan; not applied) |
| PL002 | error | Item not in items.csv |
| PL003 | error | Location not in locations.csv |
| PL004 | warning | Receipt for a location-item with no par row (non-par stock; still counted) |
| PL005 | warning | Count far from book: off by more than tolerance_units and tolerance_pct (still applied) |
| PL006 | error | Duplicate transaction id (the later row is ignored) |
| PL007 | error | Expiry on or before the receipt date |
| PL008 | error | Timestamp after the as-of date |
| PL009 | error | Unreadable or impossible value: timestamp, type, qty, expiry, or a blank id or unit |
| PL010 | error | Unit of measure does not match the item master |
| PL011 | warning | Dated item received without lot or expiry (received undated, never expires in the ledger) |
| PL012 | warning | An issue drew on a lot past its expiry date |

## Scope

This is an analytics sketch built from general knowledge of how hospital supply rooms are
replenished. It is modeled on common periodic-review inventory methods, but it is not clinical
guidance, not a purchasing system, not an ERP or a vendor integration, and not a benchmark.
Do not use its numbers to decide what a care unit must stock without the people who run it.

## Development

```text
python -m venv .venv
.venv/bin/pip install -e ".[dev]"     # on Windows: .venv\Scripts\pip
ruff check .
python -m pytest
```

The demo is regenerated byte for byte by `supply-par demo examples/demo`; a test compares it
with the committed files, and `docs/example-report.html` is the same file as
`examples/demo/out/report.html`.
