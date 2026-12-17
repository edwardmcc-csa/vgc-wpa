import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from wpa import replay
from wpa.review_jobs import submit_replay

LOG = """|player|p1|Alpha
|player|p2|Beta
|showteam|p1|Pikachu|||static|protect|Timid||||||
|showteam|p2|Ditto|||limber|transform|Hardy||||||
|turn|1
|win|Alpha"""
TAG = "gen9championsvgc2026regmd-123"


class ReplayWorkerTests(unittest.TestCase):
    def test_local_preparation_and_model_boundary(self):
        data = json.dumps({"id": TAG, "log": LOG})
        rows = [{"role": "p1", "before": 0.4, "after": 1.0}]
        with ThreadPoolExecutor(1) as pool:
            with patch.object(replay, "analyse", return_value=[rows]) as analyse:
                job = submit_replay(pool, data, "Alpha", "fixture")
                result = job.future.result(timeout=5)
                games, options = analyse.call_args.args
                self.assertEqual(games, [(TAG, LOG, "regmd")])
                self.assertFalse(options.out.exists())
                self.assertEqual(result["totals"]["start"], 0.4)
                self.assertEqual(result["records"], rows)

    def test_rejects_path_ids_before_analysis(self):
        with ThreadPoolExecutor(1) as pool:
            data = json.dumps({"id": "../escape", "log": LOG})
            with self.assertRaises(ValueError):
                submit_replay(pool, data, "Alpha", "fixture")
