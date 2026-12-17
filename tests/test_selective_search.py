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
