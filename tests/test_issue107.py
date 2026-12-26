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


def test_endgame_start_requires_three_faints_each_before_the_turn():
    from wpa.twin_endgames import ending_turn

    log = (
        "|turn|1\n"
        + "\n".join(f"|faint|{role}a: {n}" for role in ("p1", "p2") for n in range(3))
        + "\n|turn|2"
    )
    assert ending_turn(log) == 2
    assert ending_turn(log.replace("|faint|p2a: 2", "")) is None


def test_endgame_simulation_runs_both_enabled_seats():
    from types import SimpleNamespace

    from wpa.choices import Action
    from wpa.twin_endgames import play

    action = (Action(0, "move", move="tackle"),)

    class Resolver:
        def resolve(self, sides, field, selected):
            return [SimpleNamespace(prob=1.0, winner="p1", sides=sides, field=field)]

    sides = {r: [{"active": True, "fainted": False}] for r in ("p1", "p2")}
    pt = SimpleNamespace(rv=Resolver(), sides=sides, fld=None, bw=lambda _: [])
    four = {r: {0} for r in sides}
    for seat in sides:
        assert play(pt, four, lambda *_: [action], 0.0, seat, 1) == ("p1", 1)
