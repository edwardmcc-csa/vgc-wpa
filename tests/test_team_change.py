"""Issue 17: what a change to your team gains and what it gives up."""

# ruff: noqa: E501

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from wpa.duels import Duel
from wpa.team_change import (
    FieldTeam,
    best_points,
    changes,
    compare,
    keep_version,
    read_field,
    read_team,
    say,
    teams_from,
    unseen,
)

ROOT = Path(__file__).resolve().parent.parent
PASTE = "\n\n".join(
    f"Mon{i} @ Item {i}\nAbility: Abil\nLevel: 50\nEVs: 2 HP / 32 Atk / 32 Spe\nAdamant Nature\n- Tackle\n- Protect\n- Bite\n- Surf"
    for i in range(6)
)


def team(prefix: str, n: int = 6):
    return tuple(
        replace(m, species=f"{prefix}{k}") for k, m in enumerate(read_team(PASTE)[:n])
    )


def speed_judge(mon, foes):
    """The one with more points in Speed wins; foe number k has 4k."""
    return [
        Duel(1, 1, 1.0 if mon.sps[5] > 4 * int(f.species[-1]) else 0.0) for f in foes
    ]


FIELD = [FieldTeam(team("foe"), ("sun",) if k % 2 else ("rain",)) for k in range(20)]


def slower(points: int):
    old = read_team(PASTE)
    sps = (2 + 32 - points, 32, 0, 0, 0, points)
    return old, [replace(old[0], sps=sps), *old[1:]]


def test_a_change_is_named_in_words():
    old = read_team(PASTE)
    new = [
        replace(old[0], item="lifeorb", moves=("tackle", "protect", "bite", "crunch")),
        *old[1:],
    ]
    assert changes(old, old) == {}
    (said,) = changes(old, new).values()
    assert said == ["item item0 -> lifeorb", "surf -> crunch"]
    old2, new2 = slower(20)
    assert changes(old2, new2)[0] == ["points HP 2 -> 14, Spe 32 -> 20"]


def test_gains_and_losses_are_counted_against_the_same_teams():
    old, new = slower(10)
    got = compare(old, new, FIELD, speed_judge)
    row = got.mons[0]
    assert row.before == pytest.approx(1.0)  # 32 beats 0, 4, ..., 20
    assert row.after == pytest.approx(3 / 6)  # 10 beats 0, 4 and 8
    assert {f.species for f in row.lost} == {"foe3", "foe4", "foe5"} and not row.gained
    assert set(got.mons) == {0}  # the others didn't change


def test_a_difference_carries_an_interval_and_no_change_is_no_difference():
    old, new = slower(10)
    got = compare(old, new, FIELD, speed_judge)
    m, lo, hi = got.mons[0].change
    assert lo <= m <= hi and hi < 0
    assert compare(old, old, FIELD, speed_judge).mons == {}


def test_each_kind_of_team_is_shown_apart():
    old, new = slower(10)
    got = compare(old, new, FIELD, speed_judge)
    assert set(got.kinds) == {"sun", "rain"} and got.kinds["sun"][3] == 10


def test_the_points_found_are_legal_and_judged_on_teams_not_searched_on():
    old, new = slower(10)
    found = best_points(new[0], FIELD, speed_judge, speed=True)
    assert sum(found.mon.sps) <= 66 and max(found.mon.sps) <= 32
    assert found.mon.sps[5] > 20  # it wins them all from 21 on
    assert found.after == pytest.approx(1.0) and found.before == pytest.approx(0.5)
    assert found.searched + found.judged == len(FIELD) and found.judged > 0


def bulk_judge(mon, foes):
    """Every point in HP wins one more of six; who is faster is told apart."""
    return [
        Duel(2, 1 + 2 * (mon.sps[0] > 5 * int(f.species[-1])), float(mon.sps[5] > 16))
        for f in foes
    ]


def test_speed_given_up_for_bulk_is_called_a_trade_and_not_better():
    old = read_team(PASTE)
    new = [replace(old[0], sps=(32, 32, 0, 0, 0, 2)), *old[1:]]
    # the others can't fight, so the changed one decides the team's figure
    got = compare(old[:1], new[:1], FIELD, bulk_judge)
    row = got.mons[0]
    assert row.after > row.before and (row.first_before, row.first_after) == (1.0, 0.0)
    said = say(got, old[:1], new[:1], str)
    assert "moves first against 0% of them, before 100%" in said
    assert "a trade" in said and "better" not in said


def test_the_search_leaves_speed_alone_unless_told():
    mon = read_team(PASTE)[0]
    kept = best_points(mon, FIELD, bulk_judge)
    assert kept.mon.sps[5] == mon.sps[5] and kept.mon.sps[0] > mon.sps[0]
    slow = replace(mon, sps=(2, 32, 0, 0, 22, 10))
    assert best_points(slow, FIELD, speed_judge).mon == slow
    assert best_points(slow, FIELD, speed_judge, speed=True).mon.sps[5] > 20


def test_the_same_pokemon_with_the_same_item_is_listed_once():
    old, new = slower(10)
    twice = [
        FieldTeam(tuple(replace(m, nature=n) for m in t.mons), t.kinds)
        for t, n in zip(FIELD, ["bold", "calm"] * 10)
    ]
    said = say(compare(old, new, twice, speed_judge), old, new, str)
    assert said.count("foe5 @") == 1 and "foe5 @ item5 (on 20 of 20 teams)" in said


def test_nothing_better_is_said_as_nothing_better():
    old = read_team(PASTE)
    assert best_points(old[0], FIELD, speed_judge).mon == old[0]


def test_a_version_is_kept_and_never_written_over(tmp_path):
    one = keep_version(PASTE, tmp_path, "main")
    assert one.read_text(encoding="utf-8") == PASTE
    assert keep_version(PASTE, tmp_path, "main") == one  # the same team, once
    two = keep_version(PASTE.replace("Bite", "Crunch"), tmp_path, "main")
    assert two != one and one.read_text(encoding="utf-8") == PASTE
    assert len(list(tmp_path.iterdir())) == 2


SHEET = "]".join(f"Mon{i}||Item{i}|Abil|A,B,C,D|Bold|||||50|" for i in range(6))


def test_the_field_holds_each_players_team_once_and_no_names(tmp_path):
    log = f"|player|p1|Ann|1|\n|player|p2|Bob|2|\n|showteam|p1|{SHEET}\n|showteam|p2|{SHEET}"
    got = teams_from(
        [("g1", log), ("g2", log), ("g3", log.replace("Ann", "Cy"))], lambda t: ("sun",)
    )
    assert len(got) == 3
    from wpa.team_change import save_field

    save_field(got, tmp_path / "field.json")
    text = (tmp_path / "field.json").read_text(encoding="utf-8")
    assert "Ann" not in text and "Bob" not in text
    assert read_field(tmp_path / "field.json") == got


@pytest.mark.skipif(
    not (ROOT / "pokemon-showdown-md" / "dist").exists(),
    reason="needs the Reg M-D copy of Showdown, built",
)
def test_showdown_says_what_is_not_allowed():
    from wpa.team_change import not_allowed

    text = "Sneasler @ White Herb\nAbility: Unburden\nLevel: 50\nEVs: 2 HP / 32 Atk / 32 Spe\nAdamant Nature\n- Close Combat\n- Surf\n- Protect\n- Rock Slide"
    said = not_allowed(text, "regmd", ROOT / "pokemon-showdown")
    assert any("Surf" in x for x in said)


def test_only_training_games_make_the_field_when_the_splits_are_given(tmp_path):
    import json

    from wpa.team_change import read_logs

    logs = {f"g-{k}": [100 + k, f"log {k}"] for k in range(3)}
    (tmp_path / "logs_x.json").write_text(json.dumps(logs), encoding="utf-8")
    splits = {"games": {"g-0": "train", "g-1": "test"}}
    (tmp_path / "splits.json").write_text(json.dumps(splits), encoding="utf-8")
    assert len(read_logs(tmp_path)) == 3
    assert read_logs(tmp_path, tmp_path / "splits.json") == [("g-0", "log 0")]


def test_what_a_duel_cannot_see_is_named_and_nothing_is_called_better():
    old = read_team(PASTE)
    kinds = {
        "tackle": "Physical",
        "bite": "Physical",
        "surf": "Special",
        "protect": "Status",
        "crunch": "Physical",
    }
    new = [
        replace(old[0], item="assaultvest", moves=("tackle", "crunch", "bite", "surf")),
        *old[1:],
    ]
    old = [replace(old[0], item="sitrusberry"), *old[1:]]
    got = unseen(old, new, lambda m: kinds[m])
    assert got == ["mon0 gives up protect", "mon0 gives up sitrusberry"]
    # and the other way round it isn't counted either
    assert unseen(new, old, lambda m: kinds[m])[0] == "mon0 gains protect"
    assert unseen(old, old, lambda m: kinds[m]) == []
    said = say(compare(old, new, FIELD, speed_judge), old, new, str, got)
    assert "Not counted" in said and "gives up protect" in said
    assert "better" not in said and "worse" not in said
