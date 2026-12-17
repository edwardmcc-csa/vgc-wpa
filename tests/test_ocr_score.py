import unittest

from wpa.ocr_score import score
from wpa.video_import import capture


class ScoreTests(unittest.TestCase):
    def test_duplicate_and_wrong_actor(self):
        frames = ["A used Surf!", "", "A used Surf!", "B used Protect!", "?"]
        record = capture(frames, "local", "md")
        truth = [(0, "A", "Surf"), (1500, "A", "Protect")]
        metrics = score(record, truth, 1000)
        self.assertEqual(metrics["matches"], 1)
        self.assertEqual(metrics["false_positives"], 2)
        self.assertEqual(metrics["missed"], 1)
        self.assertEqual(metrics["unknown"], 1)

    def test_window_and_order(self):
        record = capture(["B used X!", "A used Y!"], "local", "md")
        truth = [(0, "A", "Y"), (500, "B", "X")]
        self.assertEqual(score(record, truth, 500)["matches"], 1)
        self.assertEqual(score(record, truth, 499)["matches"], 0)
        with self.assertRaises(ValueError):
            score(record, truth[::-1], 500)
