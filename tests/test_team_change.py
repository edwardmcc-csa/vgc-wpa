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
    teams_from,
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
    found = best_points(new[0], FIELD, speed_judge)
    assert sum(found.mon.sps) <= 66 and max(found.mon.sps) <= 32
    assert found.mon.sps[5] > 20  # it wins them all from 21 on
    assert found.after == pytest.approx(1.0) and found.before == pytest.approx(0.5)
    assert found.searched + found.judged == len(FIELD) and found.judged > 0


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
