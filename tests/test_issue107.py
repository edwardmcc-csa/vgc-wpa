"""Focused twin configurations and seat/eligibility reporting."""

from wpa import twins as T
from wpa.team_pool import sides


def test_settled_switches_can_be_left_out():
    runs = T.runs(("duels", "whole-sets"))
    assert len(runs) == 4
    for run in runs:
        assert set(run.ours) | set(run.theirs) == {"duels", "whole-sets"}
        assert not set(run.ours) & set(run.theirs)


def test_seat_and_eligible_counts_do_not_treat_missing_data_as_false():
    rows = [
        {"role": "p1", "won": True, "decisions": [{"eligible": ["duels"]}]},
        {"role": "p2", "won": False, "decisions": [{"eligible": []}]},
        {"role": "p1", "won": True, "decisions": []},
    ]
    assert T.seat_counts(rows) == {"p1": (2, 2), "p2": (0, 1)}
    assert T.eligible_game(rows[0], [], "duels") is True
    assert T.eligible_game(rows[1], [], "duels") is None
    assert T.eligible_game(rows[2], [], "duels") is None
    assert T.eligible_game(rows[1], [{"eligible": []}], "duels") is False


def test_ladder_pool_keeps_rare_distinct_sheets():
    log = "|player|p1|A|x|1600\n|showteam|p1|A|item\n|win|A"
    one = sides(log)[0]["packed"]
    two = sides(log.replace("A|item", "A|rare"))[0]["packed"]
    pool = T.ladder_pool(
        [("a", log), ("b", log), ("c", log.replace("A|item", "A|rare"))]
    )
    assert {p["packed"] for p in pool} == {one, two}
