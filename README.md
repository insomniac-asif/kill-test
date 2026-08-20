<div align="center">

# kill-test

**A pre-registered falsification test on 49,161 trades, and what it found about the part that survived.**

![verdict](https://img.shields.io/badge/verdict-KILLED-DC143C)
![sample](https://img.shields.io/badge/sample-49%2C161_trades-DC143C)
![reproducer](https://img.shields.io/badge/reproducer-stdlib_only-DC143C)
![python](https://img.shields.io/badge/python-3.9%2B-DC143C)
![execution](https://img.shields.io/badge/execution-paper_only-DC143C)

*I killed my own trading strategy, then found the survivor was smaller than my rounding.*

</div>

---

## Why this exists

I had a strategy that looked good on a forward paper book: order-block retests on
NQ futures, positive expectancy, both legs green, every number on the dashboard
telling me to ship it.

I wrote down kill criteria **before** running the test, replicated it over 14 years
of history, and it failed. Then the interesting part: the piece that *did* survive
turned out to be smaller than the uncertainty created by an arbitrary
implementation detail I hadn't known was load-bearing.

Most public strategy repos exist to show something that worked. This one exists
because the negative result *is* the result — pre-registration, kill rules, what
died, and why the thing that survived doesn't get to be called an edge either.
Both halves are here, with the scripts that produced them, unedited.

## The method, in one picture

```mermaid
flowchart TD
    A["Forward paper book<br/>1,359 trades, both legs green"] --> B["Pre-register kill criteria<br/>in the script header, before running"]
    B --> C["Replicate over 2010–2023<br/>49,161 trades, 4,127 sessions"]
    C --> D{"Kill criteria"}
    D -->|"2 of 3 fired"| E["KILLED<br/>2010–2018 mean R −0.1150,<br/>CI excludes 0 on the negative side"]
    E --> F["Pre-specified session split<br/>RTH vs overnight"]
    F --> G["Survivor: RTH positive<br/>in 13 of 14 years"]
    G --> H["Tie-break sensitivity<br/>4 equally defensible orderings"]
    H --> I["Effect +0.0248R vs spread 0.0264R<br/>smaller than the convention that measured it"]

    classDef killed stroke:#DC143C,stroke-width:2px;
    class E,I killed;
```

Three cheap steps, none clever: pre-register, replicate out of era, then measure
how much of the survivor is implementation choice rather than signal.

---

## 1. The kill test

Pre-registered in the script header before execution
([`replication.py`](scripts/replication.py)):

> **KILL** if pooled 2010–2018 mean R < +0.05, **OR** the 95% session-block
> bootstrap CI includes 0, **OR** fewer than 7 of 9 calendar years are positive.
>
> **A PASS PROVES NOTHING.** The excursion study that chose the stop/target
> parameters ran through 2026-03-17, so this window is in-sample for parameter
> selection. Only a FAILURE is informative.

That last clause matters more than the criteria. I could not have won this test.
I could only have lost it, and I ran it anyway.

**Result — 49,161 trades over 4,127 sessions:**

| window | n | mean R | PF | 95% CI (session-block bootstrap) |
|---|---|---|---|---|
| 2010–2018 (kill window) | 31,731 | **−0.1150** | 0.74 | [−0.1259, −0.1033] |
| 2010–2023 (full clean slice) | 49,161 | −0.0223 | 0.94 | [−0.0319, −0.0123] |

**KILLED.** Two of three criteria fired. The confidence interval excludes zero on
the *negative* side.

### The year-by-year is not noise

```
2010 −0.2464   2013 −0.2380   2016 −0.0307   2019 +0.0718   2022 +0.1852
2011 −0.1504   2014 −0.1577   2017 −0.0784   2020 +0.1903   2023 +0.1590
2012 −0.1934   2015 −0.0684   2018 +0.0645   2021 +0.1225
```

A monotone march from −0.25 to +0.19, flipping sign in 2018 — precisely where the
parameter-selection window begins. That is what fitting to a regime looks like
from the inside.

---

## 2. The part that survived, and why I don't trust it either

Splitting by session (this split was written into the script before the run, not
found afterwards — [`rth_era.py`](scripts/rth_era.py)):

| | 2010–2018 | 2019–2023 |
|---|---|---|
| RTH 09:00–16:00 ET | **+0.0713** CI [+0.0562, +0.0860] | +0.2024 |
| overnight | **−0.2192** PF 0.56 | +0.1148 |

RTH is positive in **13 of 14 years**, including the out-of-era window the
parameters did not come from. The losing overnight trades carry *identical*
parameters, so this isn't the parameter fit.

Overnight flipped sign around 2018 and stayed flipped. Which meant the live book
had a property I had never declared: **71% of its trades sat on the leg that lost
money for nine consecutive years.** Not a strategy — an undeclared bet that
post-2018 conditions hold.

### Then the tie-break

The strategy fires two opposing arms. Sometimes both fire on the same instrument
at the same instant. Something has to decide which one you keep, and I had never
thought about what.

There are 36 such collisions — 72 rows, 5.3% of the book. Each is a coin flip
between a trade and its exact mirror. Across four equally defensible ordering
rules (1,359 closed trades, 955 surviving dedup):

| ordering rule | RTH mean R | overnight mean R | RTH − overnight |
|---|---|---|---|
| `entry_time, strategy` *(reference)* | +0.1299 | +0.1051 | **+0.0248** |
| `entry_time, rowid` | +0.1370 | +0.1135 | +0.0236 |
| `entry_time, rowid DESC` | +0.1364 | +0.0864 | +0.0499 |
| `entry_time, strategy DESC` | +0.1435 | +0.0948 | +0.0487 |

```
effect (reference rule) :  +0.0248R
range across tie-breaks :  +0.0236 .. +0.0499
spread                  :   0.0264R
spread / |effect|       :   1.06
```

**The spread is larger than the effect.** The thing I would have traded is smaller
than my own tie-breaking convention. There is no version of this where I get to
call it an edge.

It got worse as the sample grew, which is the opposite of what a real effect does.
At 855 trades the gap was +0.0560R against a 0.0296R spread — 53% convention. At
955 the gap halved to +0.0248R while the spread barely moved. More data made the
signal smaller and left the arbitrariness intact.

> **A note on how I nearly fooled myself here.** The first version of the
> standalone reproducer below used the CSV line number in place of the ledger
> `rowid`. Because the file was sorted by `(entry_time, strategy)`, that made the
> "rowid" rule *identical* to the "strategy" rule — two of four comparisons
> silently collapsed and the spread came out 10% too narrow, with no error raised.
> The script now ships the real `rowid` and checks that the rules produce
> distinct answers, printing a loud warning if they ever collapse again. A measurement of arbitrariness is worthless if the measurement
> is itself arbitrary in a way you didn't notice.

---

## 3. What this is actually about

The forward book still shows both legs positive. I could have shipped it. Every
number on the dashboard was green.

What killed it was writing the kill criteria down first, replicating out of the
era the parameters came from, and then measuring how much of the survivor was
implementation choice rather than signal. Three cheap steps, none clever.

The failure mode this defends against isn't being wrong. It's being **right about
the direction and wrong about the size** — holding a thesis that eventually pays
while the position that expressed it doesn't survive long enough to collect. A
strategy can be genuinely positive in the half of the book you looked at and
still be carrying an undeclared regime bet in the other 71%.

---

## Reproduce it

The two findings have different data requirements, so the repo offers two paths.

### Runnable by anyone — the tie-break result

Needs only Python 3.9+ and the stdlib. No dependencies, no market data, no
private repo. The trade rows are included.

```bash
git clone https://github.com/insomniac-asif/kill-test
cd kill-test
python scripts/tiebreak_standalone.py
```

It ships [`data/forward_trades.csv`](data/forward_trades.csv) — 1,359 closed
paper trades, columns
`rowid, entry_time, exit_time, instrument, strategy, direction, r_multiple`.
Prices, contract counts, dollar P&L and account state are deliberately omitted:
none of them are needed for the arithmetic.

This reproduces the headline number exactly, including the 1.06 ratio. The CSV
is a point-in-time snapshot (2026-08-05); [`NOTES.md`](NOTES.md) explains why a
fresher export would move the numbers and which direction that cuts.

### Evidence of method — the 14-year kill test

```bash
scripts/replication.py            # the kill test, pre-registered header intact
scripts/rth_era.py                # is the survivor era-independent?
scripts/tiebreak_sensitivity.py   # the original, against the live ledger
```

**These will not run for you as-is.** They import from a private futures repo and
read a licensed NQ bar history I can't redistribute. They are here verbatim — the
pre-registration header, the kill criteria, the exact semantics, the absolute
paths — so the method can be read and criticised, not so it can be executed.
Their outputs are quoted above unedited.

I'd rather ship an honest unrunnable script than a cleaned-up one that no longer
matches what actually produced the numbers.

## What I am NOT claiming

- Not that this generalises to other markets, instruments, or strategies.
- Not that the RTH result is an edge. It failed the significance test forward
  (p=0.39), and the effect is now inside the tie-break spread.
- Not that the 2018 regime break is understood. It's a candidate explanation that
  would need its own pre-registered out-of-sample test, which I have not run.
- The forward book has now had four tests run against it. It is burned. A fifth
  would be p-hacking and I'm not doing it.

## Limits worth naming

Slippage is one tick adverse at both ends, commissions included. Sizing is fixed
at a strict risk budget. Zones are re-derived from bars rather than read from the
outcome-selected zone table. The 2024–2025 window is excluded because those years
are RTH-only in the data and would silently change what "overnight" means.

No licence is declared, so default copyright applies. Read it, check the
arithmetic, argue with the method — that's the point of publishing it.

---

*Everything here is paper. No real-money execution is or was enabled.*

Part of [Absent Born Labs](https://absentbornlabs.org) · more at [github.com/insomniac-asif](https://github.com/insomniac-asif)
