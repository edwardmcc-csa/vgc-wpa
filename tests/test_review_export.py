import json
import unittest
from concurrent.futures import ThreadPoolExecutor

from wpa.review_jobs import export_review, submit_review


class ExportTests(unittest.TestCase):
    def test_selected_side_only_and_no_private_metadata(self):
        row = dict(role="p1", turn=1, before=0.7, after=0.6, opponent="private")
        with ThreadPoolExecutor(1) as pool:
            job = submit_review(pool, [row, dict(row, role="p2")], "p1", "v1")
            payload = export_review(job)
        self.assertNotIn("private", payload)
        record = json.loads(payload)
        self.assertEqual(record["schema"], "vgc-review-1")
        self.assertEqual(record["model"], "v1")
        self.assertEqual([r["role"] for r in record["records"]], ["p1"])

    def test_nonfinite_values_do_not_reach_json(self):
        row = dict(role="p1", before=0.5, after=0.6, vs_best=float("nan"))
        with ThreadPoolExecutor(1) as pool:
            job = submit_review(pool, [row], "p1", "v1")
            with self.assertRaises(ValueError):
                export_review(job)
