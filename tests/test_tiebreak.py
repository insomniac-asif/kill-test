"""Lock the public trade-row conventions; no intrabar OHLC model is shipped."""

import contextlib
import io
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "tiebreak_standalone.py"
HEADER = "rowid,entry_time,exit_time,instrument,strategy,r_multiple\n"


class TieBreakTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cls.reproducer = runpy.run_path(str(SCRIPT))
        cls.output = output.getvalue()

    def load_synthetic(self, body):
        with patch("builtins.open", return_value=io.StringIO(HEADER + body)):
            return self.reproducer["load"]()

    def test_simultaneous_rows_keep_the_declared_ledger_rowid(self):
        # CSV order deliberately disagrees with ledger order. Substituting line
        # numbers for rowid used to silently collapse the public comparisons.
        rows = self.load_synthetic(
            "20,2026-01-02T10:00:00,2026-01-02T10:05:00,TEST,alpha,1\n"
            "10,2026-01-02T10:00:00,2026-01-02T10:05:00,TEST,beta,-1\n"
        )
        self.assertEqual([row["_rowid"] for row in rows], [20, 10])
        conventions = {
            "entry_time, rowid": [(10, -1.0)],
            "entry_time, rowid DESC": [(20, 1.0)],
        }
        for name, expected in conventions.items():
            for candidates in (rows, rows[::-1]):
                with self.subTest(rule=name, input_rowids=[
                    row["_rowid"] for row in candidates
                ]):
                    kept = self.reproducer["dedup"](
                        candidates, self.reproducer["RULES"][name]
                    )
                    self.assertEqual(
                        [(row["_rowid"], row["r_multiple"]) for row in kept],
                        expected,
                    )

    def test_nonoverlapping_rows_agree_across_all_conventions(self):
        # A new entry exactly at the preceding exit is not an overlap.
        rows = self.load_synthetic(
            "10,2026-01-02T10:05:00,2026-01-02T10:10:00,TEST,beta,-1\n"
            "20,2026-01-02T10:00:00,2026-01-02T10:05:00,TEST,alpha,1\n"
        )
        for name, key in self.reproducer["RULES"].items():
            with self.subTest(rule=name):
                kept = self.reproducer["dedup"](rows, key)
                self.assertEqual(
                    [(row["strategy"], row["r_multiple"]) for row in kept],
                    [("alpha", 1.0), ("beta", -1.0)],
                )

    def test_shipped_snapshot_preserves_the_no_edge_conclusion(self):
        # These are the public snapshot's rounded figures, not a fresh backtest.
        self.assertEqual(len(self.reproducer["rows"]), 1359)
        for key in self.reproducer["RULES"].values():
            self.assertEqual(
                len(self.reproducer["dedup"](self.reproducer["rows"], key)),
                955,
            )
        self.assertAlmostEqual(self.reproducer["point"], 0.0248, places=4)
        self.assertAlmostEqual(self.reproducer["spread"], 0.0264, places=4)
        self.assertGreaterEqual(
            self.reproducer["spread"], abs(self.reproducer["point"])
        )
        self.assertIn("THE SPREAD IS LARGER THAN THE EFFECT.", self.output)
        self.assertNotIn("!! ALL TIE-BREAK RULES PRODUCED THE SAME ANSWER", self.output)


if __name__ == "__main__":
    unittest.main()
