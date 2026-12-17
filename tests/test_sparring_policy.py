import unittest

from wpa.sparring_policy import STYLES, distribution


class SparringTests(unittest.TestCase):
    def test_preferences_and_counterplay(self):
        actions = {key: {key: 1.0} for key in STYLES}
        for style in STYLES:
            weights = distribution(style, actions)
            self.assertEqual(max(weights, key=weights.get), style)
            self.assertAlmostEqual(sum(weights.values()), 1.0)
            self.assertTrue(min(weights.values()) > 0)
        actions["setup"]["exposure"] = 2.0
        weights = distribution("setup", actions)
        self.assertNotEqual(max(weights, key=weights.get), "setup")

    def test_legal_only(self):
        self.assertEqual(distribution("balance", {"switch": {}}), {"switch": 1.0})
        with self.assertRaises(ValueError):
            distribution("weather", {})
