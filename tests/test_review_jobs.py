import unittest
from concurrent.futures import ThreadPoolExecutor

from wpa import replay
from wpa.review_jobs import submit_review


class ReviewTests(unittest.TestCase):
    def test_snapshot_and_perspective(self):
        rows = [
            dict(role="p1", before=0.75, after=0.25),
            dict(role="p2", before=0.25, after=0.75),
        ]
        expected = replay.totals(rows, "p1")
        with ThreadPoolExecutor(1) as pool:
            job = submit_review(pool, rows, "p1", "fixture-v1")
            rows[0]["after"] = 1
            self.assertEqual(job.future.result(timeout=5)["totals"], expected)
            self.assertEqual(job.status, "complete")
            self.assertEqual(job.model_version, "fixture-v1")

    def test_reject_invalid_inputs(self):
        with ThreadPoolExecutor(1) as pool:
            for value in (float("nan"), -1, 2, True, None):
                row = dict(role="p1", before=value, after=0.5)
                with self.assertRaises(ValueError):
                    submit_review(pool, [row], "p1", "fixture")
