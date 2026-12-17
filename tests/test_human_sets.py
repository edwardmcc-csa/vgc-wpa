import unittest

from wpa.human_sets import SetResult, report


class HumanTests(unittest.TestCase):
    def test_cluster_and_infrastructure(self):
        rows = [
            SetResult("1", "a", "rain", "WW", "v1", True),
            SetResult("2", "a", "rain", "LL", "v1", True, "timeout"),
            SetResult("3", "b", "sun", "LWW", "v1", True),
        ]
        result = report(rows, "v1")
        self.assertEqual(result["opponents"], 2)
        self.assertAlmostEqual(result["set_rate"], 2 / 3)
        self.assertEqual(result["failures"], {"timeout": 1})
        self.assertFalse(result["sample_target_met"])

    def test_invalid_evidence(self):
        row = SetResult("1", "a", "rain", "WW", "v1", True)
        for rows in ([row, row], [SetResult("2", "b", "sun", "WWW", "v1", True)]):
            with self.assertRaises(ValueError):
                report(rows, "v1")
        with self.assertRaises(ValueError):
            report([row], "v2")

    def test_repetition_does_not_create_independent_evidence(self):
        rows = [SetResult(str(i), "a", "rain", "WW", "v1", True) for i in range(100)]
        self.assertEqual(report(rows, "v1")["lower_95"], 0)
        with self.assertRaises(ValueError):
            report([SetResult("1", "a", "rain", "WW", "v1", False)], "v1")
