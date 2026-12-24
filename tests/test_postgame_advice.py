import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from tests.test_replay_worker import LOG, TAG
from wpa import advise
from wpa.bring import brought_from_log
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

    def test_the_four_the_player_brought_are_known_to_them(self):
        """As in `wpa.advise`: nobody can switch to a Pokemon left at home. The
        opponent's four are not passed on, and neither are fewer than four."""
        path = Path("tests/fixtures/md_games/gen9championsvgc2026regmdbo3-2723356241")
        text = path.with_suffix(".json").read_text(encoding="utf-8")
        with ThreadPoolExecutor(1) as pool:
            with patch.object(advise, "advise", return_value="fixture") as model:
                submit_advice(
                    pool, text, "ManuelSchmitt", 2, object(), "v1"
                ).future.result()
                own = model.call_args.kwargs["own_four"]
                self.assertEqual(own, brought_from_log(json.loads(text)["log"])["p1"])
                self.assertEqual(len(own), 4)
                data = json.dumps({"id": TAG, "log": LOG})
                submit_advice(pool, data, "Beta", 1, object(), "v1").future.result()
                self.assertIsNone(model.call_args.kwargs["own_four"])

    def test_requires_finished_game(self):
        data = json.dumps({"id": TAG, "log": LOG.split("|win|")[0]})
        with ThreadPoolExecutor(1) as pool:
            with self.assertRaises(ValueError):
                submit_advice(pool, data, "Beta", 1, object(), "v1")
