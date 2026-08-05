#!/usr/bin/env python3
"""Reproduce the tie-break sensitivity result from the shipped CSV.

Requires only Python 3.9+ and the standard library. No private repo, no market
data feed, no dependencies.

    python scripts/tiebreak_standalone.py

WHAT IT SHOWS. The strategy runs two opposing arms. When both fire on the same
instrument at the same instant, the self-hedge dedup keeps exactly one — and
something arbitrary decides which. This measures how much of the headline result
is that arbitrary choice rather than signal.
"""
from __future__ import annotations

import csv
import os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(HERE, "..", "data", "forward_trades.csv")

RTH_OPEN, RTH_CLOSE = 9, 16   # hours, US/Eastern, as stored


def load():
    with open(CSV, newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["r_multiple"] = float(r["r_multiple"])
        # The TRUE ledger rowid, shipped in the CSV. Do NOT substitute CSV line
        # number: if the file happens to be sorted by (entry_time, strategy), that
        # makes the "rowid" rule identical to the "strategy" rule and two of the
        # four comparisons vanish without any error being raised.
        r["_rowid"] = int(r["rowid"])
    return rows


def dedup(rows, key):
    """One open position per instrument at a time, first come first served.

    Without this the raw table double-counts signals that fired while a position
    was already open. WITH it, the ORDER decides which of two simultaneous
    opposing trades survives -- which is the whole point of this script.
    """
    busy, kept = {}, []
    for r in sorted(rows, key=key):
        a = datetime.fromisoformat(r["entry_time"])
        b = datetime.fromisoformat(r["exit_time"])
        inst = r["instrument"]
        if inst in busy and a < busy[inst]:
            continue
        busy[inst] = b
        kept.append(r)
    return kept


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def split(kept):
    rth, on = [], []
    for r in kept:
        h = datetime.fromisoformat(r["entry_time"]).hour
        (rth if RTH_OPEN <= h < RTH_CLOSE else on).append(r["r_multiple"])
    return rth, on


RULES = {
    "entry_time, strategy":       lambda r: (r["entry_time"], r["strategy"]),
    "entry_time, rowid":          lambda r: (r["entry_time"], r["_rowid"]),
    "entry_time, rowid DESC":     lambda r: (r["entry_time"], -r["_rowid"]),
    "entry_time, strategy DESC":  lambda r: (r["entry_time"], r["strategy"][::-1]),
}

rows = load()
print(f"loaded {len(rows):,} closed trades from the shipped CSV\n")

ties = {}
for r in rows:
    ties.setdefault((r["instrument"], r["entry_time"]), []).append(r)
collisions = {k: v for k, v in ties.items() if len(v) > 1}
print(f"simultaneous same-instrument collisions : {len(collisions)}")
print(f"rows involved                           : {sum(len(v) for v in collisions.values())}"
      f" ({100*sum(len(v) for v in collisions.values())/len(rows):.1f}% of the book)")
print("each is a coin flip between a trade and its exact mirror\n")

print(f"{'tie-break rule':<28} {'kept':>6} {'RTH n':>6} {'RTH R':>9} "
      f"{'ON n':>6} {'ON R':>9} {'RTH-ON':>9}")
print("-" * 80)
diffs = []
for name, key in RULES.items():
    kept = dedup(rows, key)
    rth, on = split(kept)
    d = mean(rth) - mean(on)
    diffs.append(d)
    print(f"{name:<28} {len(kept):>6} {len(rth):>6} {mean(rth):>+9.4f} "
          f"{len(on):>6} {mean(on):>+9.4f} {d:>+9.4f}")

distinct = len({round(d, 6) for d in diffs})
if distinct < 2:
    print()
    print("!! ALL TIE-BREAK RULES PRODUCED THE SAME ANSWER. That is not a finding,")
    print("!! it is a bug: the orderings collapsed. Check that the rowid column is")
    print("!! the real ledger rowid and not the CSV line number.")

lo, hi = min(diffs), max(diffs)
point = diffs[0]                      # the reference rule, declared first
spread = hi - lo
print()
print(f"reference rule (entry_time, strategy) : {point:+.4f}R")
print(f"range across defensible tie-breaks    : {lo:+.4f} .. {hi:+.4f}")
print(f"spread                                : {spread:.4f}R")
print(f"spread / |effect|                     : {spread/abs(point):.2f}")
print()
if spread >= abs(point):
    print("THE SPREAD IS LARGER THAN THE EFFECT.")
    print("The measured difference is smaller than the arbitrariness in how ties")
    print("are broken. There is no reading of this in which it is an edge.")
else:
    print(f"{100*spread/abs(point):.0f}% of the effect is tie-break choice.")
