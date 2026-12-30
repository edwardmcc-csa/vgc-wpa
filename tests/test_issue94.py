"""Issue 94: when a foe will guard, from what the board shows."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from wpa import guards as G
from wpa.choices import Action, Turn
from wpa.team_sheets import SheetMon
from wpa.timer_join import JoinedTimers


def sheet(*moves, item=""):
    return SheetMon(1, "x", item, "", tuple(moves), "")


def mon(**more):
    return {
        "species": "x",
        "active": False,
        "fainted": False,
        "hp_fraction": 1.0,
        "status": "",
        "item": "",
        "boosts": {},
        "moved": True,
        "protect_streak": 0,
        **more,
    }


THEIRS = (
    sheet("protect", "moonblast"),
    sheet("tailwind", "moonblast"),
    sheet("fakeout"),
)
OURS = (sheet("fakeout", "uturn"), sheet("earthquake", "protect"))
SHEETS = {"p1": THEIRS, "p2": OURS}


def turn(number=3, ours=(), theirs=(), taken=None, role="p1", **more):
    """A turn of the guarding side: two Pokemon out on both sides, changed as said."""
    mine = [mon(active=True), mon(active=True), mon()]
    foes = [mon(active=True), mon(active=True)]
    for side, changes in ((mine, ours), (foes, theirs)):
        for i, change in dict(changes).items():
            side[i].update(change)
    return Turn(number, role, mine, foes, dict(taken or {}), **more)


HITS = {(i, k): (0.4, 0.0) for i in (0, 1) for k in (0, 1)}
SPEED = {"ours": {0: 100.0, 1: 90.0}, "theirs": {0: 80.0, 1: 120.0}}


def signs(t, hits=HITS, speed=SPEED, timers=None, habit=G.Habit(), i=0):
    return G.signs(t, i, timers, SHEETS, hits, speed, habit)


# --------------------------------------------------------------------------
# What the board shows
# --------------------------------------------------------------------------


def test_every_sign_has_plain_words_and_a_number():
    got = signs(turn())
    assert set(got) == set(G.SIGNS)
    assert all(isinstance(v, float) for v in got.values())


def test_a_foe_that_can_use_fake_out_is_a_sign_only_while_it_can():
    assert signs(turn(theirs={0: {"moved": False}}))["fake_out"] == 1
    assert signs(turn())["fake_out"] == 0
    # nor right after a guard, when another is unlikely to work
    again = turn(theirs={0: {"moved": False}}, ours={0: {"protect_streak": 1}})
    assert signs(again)["fake_out"] == 0 and signs(again)["again"] == 1


def test_danger_is_the_hardest_hit_and_a_faster_foe_that_knocks_it_out():
    hits = {**HITS, (0, 0): (1.0, 0.9), (0, 1): (0.7, 0.0)}
    got = signs(turn(), hits)
    assert got["danger"] == 1.0
    assert got["falls_first"] == 0.0  # the one that knocks it out is slower
    got = signs(turn(), {**HITS, (0, 1): (1.0, 0.9)})
    assert got["falls_first"] == 0.9
    assert signs(turn(), dict.fromkeys(HITS, (1.0, 1.0)))["two_can_fell"] == 1


def test_trick_room_turns_who_is_in_danger_first_around():
    room = JoinedTimers(field=(("trickroom", "field", 1, 1),))
    hits = {**HITS, (0, 0): (1.0, 0.9)}
    got = signs(turn(), hits, timers=room)
    assert got["falls_first"] == 0.9  # the slower foe moves first now
    fast = {"ours": {0: 150.0, 1: 90.0}, "theirs": SPEED["theirs"]}
    got = signs(turn(), HITS, fast, room)
    assert got["room_against"] == 1 and got["room_ends"] == 1 and got["room_for"] == 0
    slow = {"ours": {0: 10.0, 1: 90.0}, "theirs": SPEED["theirs"]}
    assert signs(turn(), HITS, slow, room)["room_for"] == 1


def test_waiting_out_their_tailwind_and_a_perish_count():
    wind = JoinedTimers(theirs=(("tailwind", "side", 1, 1),))
    got = signs(turn(theirs={1: {"perish": 2}}), timers=wind)
    assert got["wind_against"] == 1 and got["wind_ends"] == 1 and got["wind_for"] == 0
    assert got["foes_perish"] == 1 and got["perishes"] == 0


def test_what_its_partner_is_doing():
    got = signs(turn(ours={1: {"protect_streak": 1, "moved": False}}))
    assert got["partner_again"] == 1 and got["partner_new"] == 1
    assert got["partner_sets_up"] == 1  # Tailwind, on its first turn out
    assert signs(turn(ours={1: {"active": False}}))["partner_new"] == 0


def test_habits_count_the_turns_on_the_field_so_far():
    guard = Action(0, "move", move="protect")
    hit = Action(0, "move", move="moonblast", target=("foe", 0))
    turns = [
        turn(1, taken={0: guard}),
        turn(2, taken={0: hit}),
        turn(3, taken={0: "fainted"}),
        turn(4, taken={0: guard}),
    ]
    assert G.habit(turns, "p1", 0, before=4) == G.Habit(2, 1)
    assert G.habit(turns, "p2", 0, before=4) == G.Habit(0, 0)
    assert signs(turn(), habit=G.Habit(2, 1))["has_guarded"] == 1
    assert signs(turn(), habit=G.Habit(3, 0))["never_guards"] == 1
    assert signs(turn(), habit=G.Habit(2, 0))["never_guards"] == 0


# --------------------------------------------------------------------------
# What is known of a choice that the log doesn't show
# --------------------------------------------------------------------------


def test_a_pokemon_stopped_before_it_acted_did_not_guard():
    """A guard comes before nearly every move, so the log would have shown it."""
    guard = Action(0, "move", move="protect")
    assert G.guarded(turn(taken={0: guard}), 0, True) is True
    assert G.guarded(turn(taken={0: Action(0, "switch", switch_to=2)}), 0, True) is (
        False
    )
    assert G.guarded(turn(taken={0: "fainted"}), 0, True) is False
    assert G.guarded(turn(taken={0: "cant"}, why={0: "flinch"}), 0, True) is False
    # asleep, or fully paralysed: nobody can say
    assert G.guarded(turn(taken={0: "cant"}, why={0: "par"}), 0, True) is None
    # nothing seen of it: not a guard only if others got to move
    assert G.guarded(turn(taken={0: "none"}), 0, True) is False
    assert G.guarded(turn(taken={0: "none"}), 0, False) is None


def test_the_reason_a_pokemon_could_not_move_is_read():
    from tests.test_board_actions import T1, log
    from wpa import choices as C

    mine = next(t for t in C.turns(log(T1)) if t.role == "p1")
    assert mine.taken[0] == "cant" and mine.why == {0: "flinch"}


# --------------------------------------------------------------------------
# The model, and what it does to the choices
# --------------------------------------------------------------------------

OPTIONS = [
    Action(0, "move", move="protect"),
    Action(0, "move", move="moonblast", target=("foe", 0)),
    Action(0, "move", move="moonblast", target=("foe", 1)),
    Action(0, "switch", switch_to=2),
]


def test_only_the_guard_changes_and_the_others_keep_their_proportions():
    got = G.adjusted(OPTIONS, [0.2, 0.4, 0.2, 0.2], 0.6)
    assert got == pytest.approx([0.6, 0.2, 0.1, 0.1])
    # a guard with Mega Evolution and without share its chance as before
    both = [OPTIONS[0], Action(0, "move", move="protect", mega=True), OPTIONS[1]]
    assert G.adjusted(both, [0.1, 0.3, 0.6], 0.2) == pytest.approx([0.05, 0.15, 0.8])


def test_nothing_changes_without_a_guard_or_without_another_choice():
    assert G.adjusted(OPTIONS[1:], [0.5, 0.25, 0.25], 0.6) == [0.5, 0.25, 0.25]
    assert G.adjusted(OPTIONS[:1], [1.0], 0.1) == [1.0]


def test_the_fit_finds_a_sign_and_the_average(tmp_path):
    import random

    rng = random.Random(1)
    rows = []
    for _ in range(4000):
        x = dict.fromkeys(G.SIGNS, 0.0)
        x["fake_out"] = float(rng.random() < 0.3)
        rows.append((x, rng.random() < (0.5 if x["fake_out"] else 0.1)))
    model = G.fit(rows)
    calm = dict.fromkeys(G.SIGNS, 0.0)
    assert model.chance({**calm, "fake_out": 1.0}) == pytest.approx(0.5, abs=0.05)
    assert model.chance(calm) == pytest.approx(0.1, abs=0.03)
    model.save(tmp_path / "g.json", games=7)
    again = G.GuardModel.load(tmp_path / "g.json")
    assert again == model
    old = json.loads((tmp_path / "g.json").read_text(encoding="utf-8"))
    old["weights"].pop("fake_out")
    (tmp_path / "g.json").write_text(json.dumps(old), encoding="utf-8")
    with pytest.raises(ValueError, match="build it again"):
        G.GuardModel.load(tmp_path / "g.json")


def test_the_test_games_are_never_read(tmp_path):
    with pytest.raises(ValueError, match="test"):
        list(G.games(tmp_path, tmp_path / "s.json", "test", 10, 6))


def test_a_player_counts_with_a_few_games_only(tmp_path):
    import gzip

    folder = tmp_path / "logs"
    folder.mkdir()
    tag = "gen9championsvgc2026regmd-{}"
    with gzip.open(folder / "part-000.jsonl.gz", "wt") as f:
        for n in range(5):
            log = f"|player|p1|Ann|1|\n|player|p2|Foe{n}|2|\n"
            f.write(json.dumps({"tag": tag.format(n), "log": log}) + "\n")
    split = tmp_path / "s.json"
    split.write_text(json.dumps({"games": {tag.format(n): "train" for n in range(5)}}))
    assert len(list(G.games(folder, split, "train", 10, 2))) == 2


# --------------------------------------------------------------------------
# The switch
# --------------------------------------------------------------------------


def test_the_switch_is_off_and_goes_to_both_ways_of_playing():
    from wpa import ladder as L
    from wpa import matches as M
    from wpa import twins as T

    for parser in (M.parser, L.parser):
        assert parser().parse_args([]).guards is None
        assert parser().parse_args(["--guards"]).guards == G.DEFAULT
    a = M.parser().parse_args(["--guards", "--vs", "twin"])
    assert M.twin_of(a).guards is None
    assert "guards" in T.NAMES and "guards" not in T.SWITCHES
    assert "-guards" in M.run_name(a)


def test_the_tools_carry_it_and_are_not_changed(tmp_path):
    from wpa import attribution as A

    model = G.fit([(dict.fromkeys(G.SIGNS, 0.0), n % 5 == 0) for n in range(50)])
    model.save(tmp_path / "g.json", games=1)
    tools = A.Tools({}, {}, {}, None, None, None, None, {})
    assert tools.guards is None
    assert G.with_guards(tools, tmp_path / "g.json").guards == model
    assert tools.guards is None


def test_only_pokemon_that_can_guard_are_asked_about(monkeypatch):
    model = SimpleNamespace(chance=lambda x: 0.5)
    monkeypatch.setattr(G, "measured", lambda *a: (HITS, SPEED))
    t = turn()
    listed = {0: OPTIONS, 1: [Action(1, "move", move="tailwind")]}
    assert G.foreseen(model, [t], t, None, SHEETS, {}, None, {}, None, listed) == {
        0: 0.5
    }


def test_with_whole_sets_each_set_that_can_guard_does_so_as_often_as_foreseen():
    """The options list every move some set has. Cut down to one set, the guard's share
    would grow with every move that falls away."""
    from wpa import whole_sets as WS
    from wpa.set_inference import Belief, FullSet

    has = FullSet(("moonblast", "protect"), "", "x")
    has_not = FullSet(("moonblast", "psychic"), "", "x")
    listed = [
        Action(0, "move", move="protect"),
        Action(0, "move", move="moonblast"),
        Action(0, "move", move="psychic"),
    ]
    foe = WS.Foe(Belief("x", {has: 0.5, has_not: 0.5}, 0.0, {}, {}))
    options, chances = WS.shared_out(listed, [0.2, 0.4, 0.4], foe, {}, {}, guard=0.6)
    got = dict(zip([a.move for a in options], chances))
    assert got["protect"] == pytest.approx(0.5 * 0.6)
    assert got["moonblast"] == pytest.approx(0.5 * 0.4 + 0.5 * 0.5)
    assert got["psychic"] == pytest.approx(0.5 * 0.5)
    # and where the set isn't known, as often as it may have the move
    foe = WS.Foe(Belief("x", {}, 1.0, {"protect": 0.5, "moonblast": 1.0}, {}))
    options, chances = WS.shared_out(listed, [0.2, 0.4, 0.4], foe, {}, {}, guard=0.6)
    assert dict(zip([a.move for a in options], chances))["protect"] == pytest.approx(
        0.3
    )
