import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from tests.test_replay_worker import LOG, TAG
from wpa import advise
from wpa.review_jobs import submit_advice


class AdviceTests(unittest.TestCase):
    def test_turn_cutoff_and_role(self):
        log = LOG.replace("|win|", "|move|p1a: Pikachu|Protect\n|turn|2\n|win|")
        data = json.dumps({"id": TAG, "log": log})
        with ThreadPoolExecutor(1) as pool:
            with patch.object(advise, "advise", return_value="fixture") as model:
                job = submit_advice(pool, data, "Beta", 1, object(), "v1")
                self.assertEqual(job.future.result()["advice"], "fixture")
                tag, prefix, fmt, _, side = model.call_args.args
                self.assertEqual((tag, fmt, side), (TAG, "regmd", "p2"))
                self.assertIn("|turn|1", prefix)
                self.assertNotIn("|move|", prefix)
                self.assertNotIn("|win|", prefix)

    def test_requires_finished_game(self):
        data = json.dumps({"id": TAG, "log": LOG.split("|win|")[0]})
        with ThreadPoolExecutor(1) as pool:
            with self.assertRaises(ValueError):
                submit_advice(pool, data, "Beta", 1, object(), "v1")
