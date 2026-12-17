import unittest

from wpa.set_belief import Hypothesis, posterior


class BeliefTests(unittest.TestCase):
    def setUp(self):
        self.a = Hypothesis(("Protect",), "Orb", "Sun", (4, 252), ("A", "B"))
        self.b = Hypothesis(("Surf",), "Berry", "Rain", (252, 4), ("A", "C"))
        self.prior = {self.a: 3.0, self.b: 1.0}

    def test_correlated_reveals(self):
        result = posterior(self.prior, moves={"Surf"}, brought={"C"})
        self.assertEqual(result, {self.b: 1.0})
        self.assertEqual(self.prior[self.a], 3.0)

    def test_damage_and_speed(self):
        result = posterior(
            self.prior,
            damage={self.a: 0.2, self.b: 0.6},
            speed={self.a: 0.25, self.b: 0.75},
        )
        self.assertAlmostEqual(result[self.a], 0.25)

    def test_contradiction_and_bad_weight(self):
        with self.assertRaises(ValueError):
            posterior(self.prior, item="Orb", ability="Rain")
        with self.assertRaises(ValueError):
            posterior(self.prior, damage={self.a: float("nan"), self.b: 0.4})
