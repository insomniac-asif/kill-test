#!/usr/bin/env python3
"""Verify the load-bearing claim from the adversarial review.

CLAIM: the forward book's per-leg mean R is implementation-defined by an arbitrary
tie-break on same-timestamp rows, swinging overnight from +0.1140 to +0.0837 --
0.0303R, which is 54% of the whole +0.0560R effect being disclosed.

If true this is far more important than the endpoint bug that surfaced it, because
the SAME arbitrariness sits underneath fwd_confirm.py (+0.1046), the +0.1272
headline, and the p=0.39 test. Every one of those would be a number nobody can
reproduce without knowing the tie-break.

Measures the spread across every tie-break rule, and counts the ties directly.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime

import numpy as np

DB = "/home/sun-night/futures/data/paper_ledger.db"
CUT = "2026-03-17"

con = sqlite3.connect(DB)
con.row_factory = sqlite3.Row
rows = [dict(r) for r in con.execute(
    "select rowid as rid, entry_time, exit_time, instrument, strategy, r_multiple "
    "from ob_forward_trades where status='TRADED' and exit_time is not null "
    "and r_multiple is not null and trade_date > ? ", (CUT,)).fetchall()]
con.close()
print(f"candidate rows: {len(rows):,}")

# --- how many rows actually collide on (instrument, entry_time)? ------------
from collections import Counter
key = Counter((r["instrument"], r["entry_time"]) for r in rows)
tied = {k: n for k, n in key.items() if n > 1}
print(f"distinct (instrument, entry_time) keys : {len(key):,}")
print(f"keys with >1 row (TIES)                : {len(tied):,}")
print(f"rows sitting on a tied key             : {sum(tied.values()):,} "
      f"({100*sum(tied.values())/len(rows):.1f}% of candidates)")
print(f"max rows on one key                    : {max(key.values())}")
strats = sorted({r['strategy'] for r in rows})
print(f"strategies present                     : {strats}")


def dedup(order_key, label):
    """Reference algorithm: one open position per instrument, first-come-first-served."""
    ordered = sorted(rows, key=order_key)
    busy, kept = {}, []
    for r in ordered:
        a = datetime.fromisoformat(r["entry_time"])
        b = datetime.fromisoformat(r["exit_time"])
        if r["instrument"] in busy and a < busy[r["instrument"]]:
            continue
        busy[r["instrument"]] = b
        kept.append(r)
    v = np.array([k["r_multiple"] for k in kept], float)
    hh = np.array([datetime.fromisoformat(k["entry_time"]).hour for k in kept])
    rth = (hh >= 9) & (hh < 16)
    out = {"label": label, "n": len(kept)}
    for nm, m in (("RTH", rth), ("ON", ~rth)):
        x = v[m]
        gw, gl = x[x > 0].sum(), -x[x <= 0].sum()
        out[nm] = (x.size, x.mean(), gw / gl if gl else float("inf"))
    out["diff"] = out["RTH"][1] - out["ON"][1]
    return out


RULES = [
    (lambda r: (r["entry_time"], r["strategy"]),        "entry_time, strategy      (fwd_confirm.py reference)"),
    (lambda r: (r["entry_time"], r["rid"]),             "entry_time, rowid         (the endpoint as shipped)"),
    (lambda r: (r["entry_time"], -r["rid"]),            "entry_time, rowid DESC"),
    (lambda r: (r["entry_time"], r["strategy"][::-1]),  "entry_time, strategy DESC"),
    (lambda r: (r["entry_time"], -r["r_multiple"]),     "entry_time, best R first   (adversarial worst case)"),
    (lambda r: (r["entry_time"], r["r_multiple"]),      "entry_time, worst R first  (adversarial worst case)"),
]

res = [dedup(k, lab) for k, lab in RULES]
print(f"\n{'tie-break rule':<52} {'n':>5} {'RTH n':>6} {'RTH R':>9} {'ON n':>6} {'ON R':>9} {'RTH-ON':>9}")
for o in res:
    print(f"{o['label']:<52} {o['n']:>5} {o['RTH'][0]:>6} {o['RTH'][1]:>+9.4f} "
          f"{o['ON'][0]:>6} {o['ON'][1]:>+9.4f} {o['diff']:>+9.4f}")

honest = [o for o in res if "adversarial" not in o["label"]]
on = [o["ON"][1] for o in honest]
rt = [o["RTH"][1] for o in honest]
df = [o["diff"] for o in honest]
print(f"\n=== SPREAD ACROSS NON-ADVERSARIAL TIE-BREAKS (all equally defensible) ===")
print(f"   overnight mean R : {min(on):+.4f} .. {max(on):+.4f}   spread {max(on)-min(on):.4f}R")
print(f"   RTH mean R       : {min(rt):+.4f} .. {max(rt):+.4f}   spread {max(rt)-min(rt):.4f}R")
print(f"   RTH - overnight  : {min(df):+.4f} .. {max(df):+.4f}   spread {max(df)-min(df):.4f}R")
print(f"\n   the effect being disclosed is {max(df)-min(df):.4f}R wide on tie-break choice alone,")
print(f"   against a point estimate of {honest[0]['diff']:+.4f}R.")
if max(df) - min(df) > 0.5 * abs(honest[0]["diff"]):
    print("   -> CONFIRMED: the headline is implementation-defined. Reporting it to 4dp")
    print("      without a sensitivity range is not defensible.")
else:
    print("   -> the review OVERSTATED it; the tie-break moves the number only marginally.")
