import unittest

from wpa.endgame_plan import Answer, Threat
from wpa.set_preview import Scenario, rank


class PreviewTests(unittest.TestCase):
    def test_adapts_to_reveals_and_deadlines(self):
        team = tuple("abcdef")
        options = [Scenario(3, {"sun"}, (Threat("fire", 0, 1),))]
        options.append(Scenario(1, {"rain"}, (Threat("water", 0, 1),)))
        answers = [Answer("a", "fire", 0), Answer("b", "fire", 0)]
        answers += [Answer("c", "water", 0), Answer("d", "water", 0)]
        scores = {("a", "b"): 0.35, ("c", "d"): 0.35}
        first = rank(team, options, answers, scores)
        self.assertEqual(len(first), 90)
        self.assertIn("a", first[0].lead)
        later = rank(team, options, answers, scores, revealed={"rain"})
        self.assertEqual(later[0].lead, ("c", "d"))
        self.assertEqual(len(set(later[0].lead + later[0].back)), 4)

    def test_unexplained_reveal(self):
        with self.assertRaises(ValueError):
            rank(tuple("abcdef"), [Scenario(1, set(), ())], [], {}, {"new"})
