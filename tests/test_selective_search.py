import unittest

from wpa.selective_search import search


class SearchTests(unittest.TestCase):
    def test_two_turn_reversal(self):
        def expand(state):
            if len(state) >= 2:
                return {}
            return {a: [(1.0, state + a)] for a in "ab"}

        def score(state):
            return float(state.startswith("a") == (len(state) == 1))

        result = search("", expand, score, 2, 10)
        self.assertEqual(result.action, "b")
        self.assertEqual(result.depth, 2)

    def test_incomplete_iteration_never_replaces_previous(self):
        def expand(state):
            return {"x": [(1.0, state + "x")]}

        result = search("", expand, len, 4, 2)
        self.assertEqual(result.depth, 1)
        self.assertEqual(result.nodes, 2)

    def test_low_probability_danger(self):
        def expand(state):
            return {"risk": [(0.9, 1), (0.1, -10)], "safe": [(1.0, 0)]}

        self.assertEqual(search(0, expand, float, 1, 4).action, "safe")

    def test_weighted_tail_draw_keeps_tail_mass_and_reports_coverage(self):
        def expand(state):
            return {"play": [(0.7, 0), (0.2, 1), (0.1, -1)]}

        positive = search(0, expand, float, 1, 2, seed=1)
        negative = search(0, expand, float, 1, 2, seed=2)
        self.assertAlmostEqual(positive.value, 0.3)
        self.assertAlmostEqual(negative.value, -0.3)
        self.assertAlmostEqual(positive.coverage, 0.9)
        self.assertAlmostEqual(negative.coverage, 0.8)
        self.assertEqual(negative.nodes, 2)

    def test_zero_tail_stays_exact(self):
        def expand(state):
            return {"play": [(1, 5), (0, 4), (0, 3)]}

        self.assertEqual(search(0, expand, float, 1, 1, seed=0).value, 5)
