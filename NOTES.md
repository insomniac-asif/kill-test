# Notes on what is and isn't here

**`data/forward_trades.csv` is a point-in-time snapshot.** Exported 2026-08-05 with
1,359 closed trades. The live ledger keeps growing — it was 1,660 rows twenty
minutes after this export. Re-running the standalone script against a fresher
export will move the numbers. That is expected, and the direction it moved is
discussed in the README: as the sample grew, the effect shrank while the
tie-break spread did not.

**The three evidence scripts are unedited.** They contain absolute paths like
`/home/sun-night/...` and import from a private futures repo. They will not run
for you. They are included exactly as they ran, because a cleaned-up script is no
longer evidence of what produced the numbers.

**Everything here is paper.** No real-money execution was or is enabled.

**No licence is declared**, so default copyright applies. Read it, check the
arithmetic, argue with the method — that's the point of publishing it.
