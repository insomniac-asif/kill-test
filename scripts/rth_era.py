#!/usr/bin/env python3
"""The one follow-up that decides whether the RTH split is a finding or an artifact.

The replication KILLED the strategy overall (2010-2018 mean R -0.1150, CI excludes 0
on the negative side, 14-year pooled -0.0223). But the pre-specified session split
showed something the kill hides:

    inside RTH 09:00-16:00 :  +0.1180R  (n=17,690, 36% of trades)
    outside RTH            :  -0.1011R  (n=31,471, 64% of trades)

If RTH is positive ONLY in the recent era it is the same overfit as everything else —
the parameters were chosen on an excursion study running through 2026-03-17, so
2018+ is in-sample. If RTH is positive in 2010-2018 TOO, that is an era-independent
structural result and the first real finding in seven investigations.

This is ONE additional cell on a pre-specified split, not a fishing expedition, and
it is reported with that caveat attached.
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
df = pd.read_parquet(parquet_path(SYM))
if not isinstance(df.index, pd.DatetimeIndex):
    df = df.set_index(pd.DatetimeIndex(df["timestamp"])).drop(columns=["timestamp"])
df.index.name = "timestamp"
df = sanitize_df(df)
df = df[(df.index.year >= 2010) & (df.index.year <= 2023)]

c = df["close"].to_numpy(float); hi = df["high"].to_numpy(float)
lo = df["low"].to_numpy(float); idx = df.index
prev = np.concatenate([[c[0]], c[:-1]])
tr = np.maximum(hi - lo, np.maximum(np.abs(hi - prev), np.abs(lo - prev)))
atr = pd.Series(tr).rolling(14, min_periods=14).mean().to_numpy()
slip = OB_SLIPPAGE_TICKS * OB_TICK[SYM]
bday = np.array(idx.date)

ob = OrderBlockSetup(db_path="/tmp/_ob_era_scratch.db")
seen, zones = set(), []
for e in range(OB_LOOK, len(df) + OB_STEP, OB_STEP):
    e = min(e, len(df)); l0 = max(0, e - OB_LOOK); a = atr[e - 1]
    if not np.isfinite(a) or a <= 0:
        continue
    try:
        zz = ob._derive_zones_locally(df.iloc[l0:e].assign(atr=atr[l0:e]), float(a))
    except Exception:
        continue
    for z in zz:
        gi = int(z.bar_index) + l0
        k = (z.direction, round(z.ob_high, 4), round(z.ob_low, 4), gi)
        if k not in seen:
            seen.add(k); zones.append(k)

queue = []
for d, zhi, zlo, gi in zones:
    s = gi + OB_MIN_LAG; e = min(s + OB_MAX_WAIT, len(df))
    if s >= e:
        continue
    w = np.flatnonzero((lo[s:e] <= zhi) & (hi[s:e] >= zlo))
    if w.size:
        queue.append((s + int(w[0]), d))
queue.sort(key=lambda z: z[0])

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
            if lo[j] <= stop:   exit_px, last_j = stop - slip, j; break
            if hi[j] >= target: exit_px, last_j = target - slip, j; break
        else:
            if hi[j] >= stop:   exit_px, last_j = stop + slip, j; break
            if lo[j] <= target: exit_px, last_j = target + slip, j; break
    if exit_px is None:
        exit_px = c[last] - slip if long_ else c[last] + slip
    pts = (exit_px - entry) if long_ else (entry - exit_px)
    pv = trade_risk_dollars(1.0, SYM, 1)
    net = pts * pv * n_ct - MICRO_COMMISSION_RT * n_ct
    risk_d = trade_risk_dollars(risk_pts, SYM, n_ct)
    if risk_d <= 0:
        continue
    T.append((idx[ei].year, idx[ei].hour, net / risk_d, str(bday[ei])))
    open_until = last_j + 1
    day_pnl += net

yr = np.array([t[0] for t in T]); hh = np.array([t[1] for t in T])
r = np.array([t[2] for t in T]); dd = [t[3] for t in T]
rth = (hh >= 9) & (hh < 16)


def boot(x, days, b=4000, seed=20260730):
    rng = np.random.default_rng(seed)
    by = {}
    for v, d in zip(x, days):
        by.setdefault(d, []).append(v)
    arrs = [np.array(v) for v in by.values()]
    out = np.empty(b)
    for i in range(b):
        p = rng.integers(0, len(arrs), len(arrs))
        out[i] = np.concatenate([arrs[j] for j in p]).mean()
    return np.percentile(out, [2.5, 97.5])


print("=== THE DECISIVE CUT: is RTH positive in the OUT-OF-ERA window too? ===\n")
print(f"{'window':>14} {'session':>10} {'n':>8} {'mean R':>9} {'PF':>6} {'95% CI':>22}")
for lab, m_era in (("2010-2018", (yr >= 2010) & (yr <= 2018)),
                   ("2019-2023", (yr >= 2019) & (yr <= 2023)),
                   ("2010-2023", np.ones(len(yr), bool))):
    for sess, m_s in (("RTH", rth), ("overnight", ~rth)):
        m = m_era & m_s
        v = r[m]; d = [dd[i] for i in np.flatnonzero(m)]
        if v.size < 50:
            continue
        gw, gl = v[v > 0].sum(), -v[v <= 0].sum()
        ci = boot(v, d)
        print(f"{lab:>14} {sess:>10} {v.size:>8,} {v.mean():>+9.4f} "
              f"{gw/gl if gl else float('inf'):>6.2f}   [{ci[0]:+.4f}, {ci[1]:+.4f}]")

print("\n=== RTH-only, year by year ===")
print(f"{'year':>6} {'n':>7} {'mean R':>9} {'PF':>6}")
pos = 0
for y in range(2010, 2024):
    m = (yr == y) & rth
    if m.sum() < 20:
        continue
    v = r[m]; gw, gl = v[v > 0].sum(), -v[v <= 0].sum()
    if v.mean() > 0:
        pos += 1
    print(f"{y:>6} {m.sum():>7,} {v.mean():>+9.4f} {gw/gl if gl else float('inf'):>6.2f}")
print(f"\n   positive RTH years: {pos}/14")

m = (yr <= 2018) & rth
v = r[m]
ci = boot(v, [dd[i] for i in np.flatnonzero(m)])
print("\n=== VERDICT ON THE RTH SPLIT ===")
if v.mean() > 0 and ci[0] > 0:
    print(f"   RTH is POSITIVE in the out-of-era 2010-2018 window: {v.mean():+.4f}R, "
          f"CI [{ci[0]:+.4f}, {ci[1]:+.4f}] excludes zero.")
    print("   That is era-INDEPENDENT and cannot be the parameter overfit, because")
    print("   the losing overnight trades share the identical parameters.")
else:
    print(f"   RTH in 2010-2018: {v.mean():+.4f}R, CI [{ci[0]:+.4f}, {ci[1]:+.4f}]")
    print("   -> NOT established out of era; the RTH split is the same overfit.")
