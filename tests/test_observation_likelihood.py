import unittest

from wpa.set_belief import Hypothesis, posterior, update_from_rolls


class RollTests(unittest.TestCase):
    def setUp(self):
        self.a = Hypothesis(("A",), "x", "y", (1,), ("A",))
        self.b = Hypothesis(("B",), "x", "y", (2,), ("B",))
        self.prior = {self.a: 1, self.b: 1}

    def test_roll_multiplicity_and_speed_tie(self):
        rolls = {self.a: [10, 10, 12], self.b: [10, 12, 13]}
        speeds = {self.a: 80, self.b: 100}
        result = update_from_rolls(self.prior, rolls, (9, 10), speeds, 80)
        self.assertAlmostEqual(result[self.a], 0.5)
        slow = update_from_rolls(self.prior, rolls, (9, 10), speeds, 90, reverse=True)
        self.assertEqual(slow, posterior({self.a: 1}))

    def test_ko_censoring_and_missing_rolls(self):
        rolls = {self.a: [40, 50], self.b: [60, 70]}
        result = update_from_rolls(self.prior, rolls, (50, None))
        self.assertAlmostEqual(result[self.a], 1 / 3)
        with self.assertRaises(ValueError):
            update_from_rolls(self.prior, {self.a: [50]}, (50, None))
