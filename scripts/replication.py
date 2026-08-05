#!/usr/bin/env python3
"""THE KILL TEST — order-block retest replicated over the clean ETH history.

PRE-COMMITTED BEFORE RUNNING (this is not a hunt, it is a falsification attempt):

  * WINDOW: 2010-2023 only. 2024-2025 are RTH-ONLY in the parquet (NQ medians 91 and
    88 bars/session vs 267-276 elsewhere) and are therefore a different instrument
    for a strategy that trades the full electronic session. 2026 is held out because
    it overlaps the live forward book.
  * A PASS PROVES NOTHING. The excursion study that chose OB_STOP_ATR=1.85 /
    OB_TARGET_ATR=1.75 ran through 2026-03-17, so this window is IN-SAMPLE for
    parameter selection. Only a FAILURE is informative.
  * KILL if pooled 2010-2018 mean R < +0.05, OR the 95% session-block bootstrap CI
    includes 0, OR fewer than 7 of 9 calendar years are positive.
  * EXPECTED MODAL OUTCOME, written down first: +0.00R to +0.05R, i.e. the fourth
    deflation. That is the win condition for this test, not its failure.

Semantics are copied from scripts/paper_harness.run_ob_forward_arms line for line:
same detector, same OB_LOOK/OB_STEP (step <= lookback, so the 16%-sampling bug
cannot recur), same 1-tick adverse slippage each way, same $250 strict sizing, same
12-bar horizon, same one-slot-and-$500-cap-per-session competition between BULL and
BEAR in ONE chronological queue.
"""
from __future__ import annotations

import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, "/home/sun-night/futures")
sys.path.insert(0, "/home/sun-night/futures/scripts")
sys.path.insert(0, "/home/sun-night/market-harness/src")

from market_harness import MICRO_COMMISSION_RT, prop_size, trade_risk_dollars  # noqa
from src.signals.setups.order_block import OrderBlockSetup  # noqa
from paper_harness import (OB_DAILY_CAP, OB_HORIZON, OB_LOOK, OB_MAX_WAIT,  # noqa
                           OB_MIN_LAG, OB_SLIPPAGE_TICKS, OB_STEP, OB_STOP_ATR,
                           OB_TARGET_ATR, OB_TICK, parquet_path, sanitize_df)

SYM = "NQ"
Y0, Y1 = 2010, 2023

t0 = time.time()
df = pd.read_parquet(parquet_path(SYM))
if not isinstance(df.index, pd.DatetimeIndex):
    if "timestamp" in df.columns:
        df = df.set_index(pd.DatetimeIndex(df["timestamp"])).drop(columns=["timestamp"])
df.index.name = "timestamp"
df = sanitize_df(df)
df = df[(df.index.year >= Y0) & (df.index.year <= Y1)]
print(f"{SYM} ETH slice {Y0}-{Y1}: {len(df):,} bars  "
      f"{df.index.min()} .. {df.index.max()}")
sessions = len(set(df.index.date))
print(f"sessions: {sessions:,}   median bars/session: "
      f"{int(pd.Series(1, index=df.index).resample('1D').sum().pipe(lambda s: s[s>0]).median())}")

c = df["close"].to_numpy(float); hi = df["high"].to_numpy(float)
lo = df["low"].to_numpy(float); idx = df.index
prev = np.concatenate([[c[0]], c[:-1]])
tr = np.maximum(hi - lo, np.maximum(np.abs(hi - prev), np.abs(lo - prev)))
atr = pd.Series(tr).rolling(14, min_periods=14).mean().to_numpy()
slip = OB_SLIPPAGE_TICKS * OB_TICK[SYM]
bday = np.array(idx.date)

print("\nderiving zones (step <= lookback, so no 16% sampling)…", flush=True)
ob = OrderBlockSetup(db_path="/tmp/_ob_repl_scratch.db")
seen, zones = set(), []
wins = 0
for e in range(OB_LOOK, len(df) + OB_STEP, OB_STEP):
    e = min(e, len(df)); l0 = max(0, e - OB_LOOK); a = atr[e - 1]
    if not np.isfinite(a) or a <= 0:
        continue
    wins += 1
    try:
        zz = ob._derive_zones_locally(df.iloc[l0:e].assign(atr=atr[l0:e]), float(a))
    except Exception:
        continue
    for z in zz:
        gi = int(z.bar_index) + l0
        k = (z.direction, round(z.ob_high, 4), round(z.ob_low, 4), gi)
        if k not in seen:
            seen.add(k); zones.append(k)
print(f"  windows {wins:,}  unique zones {len(zones):,}  ({time.time()-t0:.0f}s)")

queue = []
for d, zhi, zlo, gi in zones:
    s = gi + OB_MIN_LAG; e = min(s + OB_MAX_WAIT, len(df))
    if s >= e:
        continue
    m = (lo[s:e] <= zhi) & (hi[s:e] >= zlo)
    w = np.flatnonzero(m)
    if w.size:
        queue.append((s + int(w[0]), d))
queue.sort(key=lambda z: z[0])
print(f"  retest fires {len(queue):,}  = {len(queue)/sessions:.1f}/session "
      f"(live book fires ~12.8-22/session — sanity check on the sampling fix)")

open_until, cur_day, day_pnl = -1, None, 0.0
T = []
for ei, direction in queue:
    long_ = direction == "BULLISH"
    if bday[ei] != cur_day:
        cur_day, day_pnl, open_until = bday[ei], 0.0, -1
    if ei < open_until or day_pnl <= -OB_DAILY_CAP:
        continue
    a = atr[ei]
    if not np.isfinite(a) or a <= 0 or ei + OB_HORIZON >= len(df):
        continue
    entry = c[ei] + (slip if long_ else -slip)
    risk_pts = OB_STOP_ATR * a
    stop = entry - risk_pts if long_ else entry + risk_pts
    target = entry + OB_TARGET_ATR * a if long_ else entry - OB_TARGET_ATR * a
    n_ct = prop_size(risk_pts, SYM, risk_budget=250.0, wide_stop_cap=0.0)
    if n_ct <= 0:
        continue
    exit_px, reason, last = None, "TIME", ei + OB_HORIZON
    last_j = last
    for j in range(ei + 1, last + 1):
        if long_:
            if lo[j] <= stop:  exit_px, reason, last_j = stop - slip, "STOP", j; break
            if hi[j] >= target: exit_px, reason, last_j = target - slip, "TARGET", j; break
        else:
            if hi[j] >= stop:  exit_px, reason, last_j = stop + slip, "STOP", j; break
            if lo[j] <= target: exit_px, reason, last_j = target + slip, "TARGET", j; break
    if exit_px is None:
        exit_px = c[last] - slip if long_ else c[last] + slip
    pts = (exit_px - entry) if long_ else (entry - exit_px)
    pv = trade_risk_dollars(1.0, SYM, 1)
    net = pts * pv * n_ct - MICRO_COMMISSION_RT * n_ct
    risk_d = trade_risk_dollars(risk_pts, SYM, n_ct)
    if risk_d <= 0:
        continue
    T.append(dict(day=str(bday[ei]), year=idx[ei].year, hour=idx[ei].hour,
                  r=net / risk_d, reason=reason))
    open_until = last_j + 1
    day_pnl += net

print(f"  TRADED {len(T):,}  ({time.time()-t0:.0f}s)\n")

r = np.array([x["r"] for x in T]); yr = np.array([x["year"] for x in T])
print("=== BY YEAR ===")
print(f"{'year':>6} {'n':>7} {'mean R':>9} {'PF':>6} {'win%':>7}")
pos_years = 0
for y in range(Y0, Y1 + 1):
    m = yr == y
    if m.sum() < 20:
        print(f"{y:>6} {m.sum():>7}   (too few)"); continue
    v = r[m]; gw, gl = v[v > 0].sum(), -v[v <= 0].sum()
    if v.mean() > 0:
        pos_years += 1
    print(f"{y:>6} {m.sum():>7} {v.mean():>+9.4f} {gw/gl if gl else float('inf'):>6.2f} "
          f"{100*(v>0).mean():>6.1f}%")


def boot(x, days, b=5000, seed=20260730):
    """Session-block bootstrap: resample whole sessions, not trades."""
    rng = np.random.default_rng(seed)
    by = {}
    for v, d in zip(x, days):
        by.setdefault(d, []).append(v)
    keys = list(by); arrs = [np.array(by[k]) for k in keys]
    out = np.empty(b)
    for i in range(b):
        pick = rng.integers(0, len(arrs), len(arrs))
        out[i] = np.concatenate([arrs[j] for j in pick]).mean()
    return np.percentile(out, [2.5, 97.5])


days_all = [x["day"] for x in T]
for lab, lo_y, hi_y in (("2010-2018 (the pre-committed kill window)", 2010, 2018),
                        ("2010-2023 (full clean ETH slice)", 2010, 2023)):
    m = (yr >= lo_y) & (yr <= hi_y)
    v = r[m]; d = [days_all[i] for i in np.flatnonzero(m)]
    ci = boot(v, d)
    gw, gl = v[v > 0].sum(), -v[v <= 0].sum()
    print(f"\n=== {lab} ===")
    print(f"   n {len(v):,}   sessions {len(set(d)):,}")
    print(f"   mean R {v.mean():+.4f}   PF {gw/gl if gl else float('inf'):.2f}   "
          f"win {100*(v>0).mean():.1f}%")
    print(f"   95% session-block bootstrap CI [{ci[0]:+.4f}, {ci[1]:+.4f}]")

m18 = (yr >= 2010) & (yr <= 2018)
v18 = r[m18]
ci18 = boot(v18, [days_all[i] for i in np.flatnonzero(m18)])
print("\n=== PRE-COMMITTED VERDICT ===")
fails = []
if v18.mean() < 0.05:
    fails.append(f"mean R {v18.mean():+.4f} < +0.05")
if ci18[0] <= 0 <= ci18[1]:
    fails.append(f"95% CI [{ci18[0]:+.4f},{ci18[1]:+.4f}] includes 0")
if pos_years < 7:
    fails.append(f"only {pos_years} positive years (need >=7)")
print("   KILLED — " + "; ".join(fails) if fails
      else "   SURVIVES all three kill criteria (which still proves nothing — "
           "this window is in-sample for the parameter choice)")

print("\n=== ETH vs RTH: when does it actually trade? ===")
h = np.array([x["hour"] for x in T])
rth = (h >= 9) & (h < 16)
print(f"   entries inside 09:00-16:00 ET : {100*rth.mean():.1f}%")
print(f"   entries OUTSIDE (overnight/ETH): {100*(~rth).mean():.1f}%")
print(f"   mean R inside RTH  {r[rth].mean():+.4f}  (n={rth.sum():,})")
print(f"   mean R outside RTH {r[~rth].mean():+.4f}  (n={(~rth).sum():,})")
