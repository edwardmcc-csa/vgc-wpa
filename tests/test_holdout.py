import unittest

from wpa.holdout import lock_plan


def case(key, split):
    return {
        "set": key,
        "opponent": "player-" + key,
        "teams": ["own-" + key, "other-" + key],
        "archetype": "room",
        "split": split,
    }


class HoldoutTests(unittest.TestCase):
    def setUp(self):
        self.rows = [case("1", "development"), case("2", "bo3"), case("3", "closed")]

    def test_order_independent_and_private(self):
        frozen = lock_plan(self.rows)
        self.assertEqual(frozen, lock_plan(self.rows[::-1]))
        self.assertNotIn("player-", str(frozen))
        self.rows[-1]["teams"][0] = "new"
        self.assertNotEqual(frozen, lock_plan(self.rows))

    def test_leakage_between_any_cohorts(self):
        for field in ("opponent", "set", "teams"):
            for i in (0, 1):
                rows = [dict(row) for row in self.rows]
                rows[2][field] = rows[i][field]
                with self.assertRaises(ValueError):
                    lock_plan(rows)

    def test_missing_cohort_and_results(self):
        with self.assertRaises(ValueError):
            lock_plan(self.rows[:2])
        self.rows[0]["won"] = True
        with self.assertRaises(ValueError):
            lock_plan(self.rows)
