import unittest

from wpa.capture_health import assess_stream


class HealthTests(unittest.TestCase):
    def test_detects_drops_and_stall(self):
        report = assess_stream([(1, 0, 10), (3, 100, 1100)], 500)
        self.assertEqual(report["missing"], 1)
        self.assertEqual(report["p95_ms"], 1000)
        self.assertTrue(report["use_recording"])

    def test_no_evidence_and_clock_errors(self):
        self.assertTrue(assess_stream([], 100)["use_recording"])
        with self.assertRaises(ValueError):
            assess_stream([(1, 40, 30)], 100)
