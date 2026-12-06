"""The demo, generated and analyzed once and shared by the test modules that need it."""

import csv
import io
from collections import Counter

from supply_par.analysis import analyze
from supply_par.demo import demo_inputs
from supply_par.loader import load_text
from supply_par.policy import default_policy

POLICY = default_policy()
INPUTS = demo_inputs()
ITEMS_CSV, LOCS_CSV, PAR_CSV, TXN_CSV = INPUTS
AN = analyze(*load_text(*INPUTS, POLICY), POLICY)
COUNTS = Counter(i.rule for i in AN.issues)
T = AN.totals
RECS = {(x["location"], x["item"]): x for x in AN.recs}


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


TXNS = rows(TXN_CSV)
ITEMS = {r["item_id"]: r for r in rows(ITEMS_CSV)}
PARS = rows(PAR_CSV)
