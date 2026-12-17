import unittest

from wpa.progress_review import classify, summarize


class ProgressTests(unittest.TestCase):
    def test_luck_is_not_regret(self):
        row = {"vs_best": 0, "dice": -0.8}
        note = classify(row, "lead", "rain", "early", 0.01)
        self.assertEqual(note.regret, 0)
        self.assertEqual(note.luck, -0.8)

    def test_repetition_and_improvement(self):
        rows = [
            classify({"vs_best": -x}, "guard", "room", "late", 0.02)
            for x in (0.2, 0.1, 0.01)
        ]
        rows.append(classify({"skipped": True}, "guard", "room", "late", 0))
        result = summarize(rows)[("guard", "room", "late")]
        self.assertEqual(result["mistakes"], 2)
        self.assertEqual(result["unscored"], 1)
        self.assertAlmostEqual(result["improvement"], 0.19)
