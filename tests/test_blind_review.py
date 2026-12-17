import unittest
from datetime import date

from wpa.blind_review import build, grade


class PuzzleTests(unittest.TestCase):
    def test_blind_and_multiple_lines(self):
        row = {"turn": 3, "after": 0.1, "winner": "p2", "best": "A"}
        puzzle = build(row, ["before", "future"], 1, {"A": 0.7, "B": 0.69, "C": 0.4})
        self.assertEqual(set(puzzle.prompt), {"turn", "history", "options"})
        self.assertEqual(puzzle.prompt["history"], ("before",))
        today = date(2026, 12, 17)
        self.assertTrue(grade(puzzle, "B", today, 1).accepted)
        self.assertEqual(grade(puzzle, "C", today, 3).due.day, 18)
        self.assertEqual(grade(puzzle, "A", today, 1).due.day, 21)

    def test_invalid_boundary(self):
        with self.assertRaises(ValueError):
            build({"turn": 1}, [], -1, {"A": 1, "B": 0})
