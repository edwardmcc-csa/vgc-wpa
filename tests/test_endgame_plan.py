import unittest

from wpa.endgame_plan import Answer, Threat, assess


class PlanTests(unittest.TestCase):
    def test_perish_trap_deadline(self):
        trap = Threat("perish", 1, 1)
        late = Answer("bench", "perish", 2)
        escape = Answer("active", "perish", 1)
        self.assertEqual(assess([trap], [late]).uncovered, ("perish",))
        plan = assess([trap], [late, escape])
        self.assertEqual(plan.essential, ("active",))

    def test_regidrago_spread_guard(self):
        burst = Threat("spread", 0, 0.9)
        guard = Answer("guard", "spread", 0)
        backup = Answer("redirect", "single", 0)
        self.assertEqual(assess([burst], [guard, backup]).essential, ("guard",))
        self.assertAlmostEqual(assess([burst], [backup]).risk, 0.9)

    def test_competing_answers(self):
        threats = [Threat("a", 0, 0.4), Threat("b", 0, 0.8)]
        answers = [Answer("one", key, 0) for key in ("a", "b")]
        self.assertEqual(assess(threats, answers).uncovered, ("a",))
        answers.append(Answer("two", "b", 0))
        self.assertEqual(assess(threats, answers).risk, 0)
