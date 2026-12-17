import unittest

from wpa.team_lab import compare


class LabTests(unittest.TestCase):
    def test_tradeoffs_and_original_preserved(self):
        team = [{"moves": ["A"], "item": "orb", "nature": "bold", "ev": [4]}]
        variant = [{"moves": ["B"], "item": "berry", "nature": "bold", "ev": [4]}]

        def evaluate(roster, matchup, seed):
            move = roster[0]["moves"].pop()
            return 0.5 if move == "A" else {"rain": 0.8, "sun": 0.3}[matchup]

        report = compare(team, variant, ["rain", "sun"], [1, 2], evaluate)
        self.assertAlmostEqual(report["rain"].delta, 0.3)
        self.assertAlmostEqual(report["sun"].delta, -0.2)
        self.assertEqual(team[0]["moves"], ["A"])
        self.assertEqual(variant[0]["moves"], ["B"])

    def test_no_pseudoreplication(self):
        with self.assertRaises(ValueError):
            compare([{}], [{}], ["sun"], [1, 1], lambda *args: 0.5)
