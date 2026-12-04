"""Week 19: positions from the ladder pilot, replayed through the advice.

Game 7 (26 Nov, against Bowish44832): from turn 7 the bot's last Pokemon,
Archaludon (64%), faced Whimsicott (69%, faster, Tailwind up) and used
Protect six turns running. None of Archaludon's moves can win it (Dragon
Pulse does nothing to a Fairy; Aura Sphere and Electro Shot are resisted),
but the win model read 63% for the board, and looking one turn ahead a
Protect kept that board (Task 6, the PO: "Yes, add it"; "Need to be able to
look multiple turns ahead too").

Needs the engine's models and the pinned Showdown builds (skipped without
them, as the PO's games' tests are)."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GAMES = ROOT / "tests" / "fixtures" / "pilot_games"
TAGS = {
    "7": "2720030507",
    "50": "2720144412",
    "51": "2720145487",
}  # the pilot's game number: its battle on Showdown

pytestmark = pytest.mark.skipif(
    not (ROOT / "models_v4" / "regmc" / "policy.json").exists()
    or not (ROOT / "models_v4_avg" / "regmc").exists()
    or not (ROOT / "pokemon-showdown-mc" / "dist").exists(),
    reason="needs the engine's Reg M-C models and the pinned Showdown builds",
)


@pytest.fixture(scope="module")
def tools():
    pytest.importorskip("sklearn")  # the models' calibration (not on Python 3.10)
    from wpa import matches as M

    return M._tools()


def _four(log: str, role: str) -> set[int]:
    """The bot's four: those of its sheet that came out."""
    sheet = next(x for x in log.split("\n") if x.startswith(f"|showteam|{role}|"))
    six = [e.split("|")[0] for e in sheet[len(f"|showteam|{role}|") :].split("]")]
    came = {
        x.split("|")[3].split(",")[0]
        for x in log.split("\n")
        if x.startswith((f"|switch|{role}", f"|drag|{role}"))
    }
    return {i for i, n in enumerate(six) if n in came}


def _advice(tools, game: str, turn: int, ahead: int, role: str = "p1"):
    from wpa import advise as AD

    log = (GAMES / f"{game}.log").read_text(encoding="utf-8").replace("\r", "")
    tag = "gen9championsvgc2026regmc-" + TAGS[game]
    cut = AD.up_to_turn(log, turn)
    return AD.advise(tag, cut, "regmc", tools, role, _four(log, role), ahead=ahead)


def _protects_only(joint) -> bool:
    return all(a.move == "protect" for a in joint)


def test_7_turn_7_one_turn_ahead_protect_keeps_a_misread_board(tools):
    """The fault, as the pilot played it: one turn ahead, Protect is first
    and the board reads about two in three for the bot."""
    adv = _advice(tools, "7", 7, ahead=0)
    assert _protects_only(adv.choices[0][0])
    assert adv.choices[0][1] > 0.6


def test_7_turn_7_looking_ahead_sees_the_one_on_one_as_lost(tools):
    """Looking a turn further, with the race played out at the end: the
    board reads as nearly lost, and Protect no longer comes first."""
    adv = _advice(tools, "7", 7, ahead=1)
    assert not _protects_only(adv.choices[0][0])
    assert adv.choices[0][1] < 0.2


def test_50_turn_7_one_turn_ahead_protect_keeps_a_misread_board(tools):
    """Game 50 (the PO, 26 Nov): the bot's last Pokemon, Archaludon (100%),
    against Basculegion (61%, faster, Last Respects at full power) protected
    on turns 7 to 9, reading 82%; the third Protect failed and a critical
    Last Respects ended it. Attacking at least has its chances."""
    adv = _advice(tools, "50", 7, ahead=0, role="p2")
    assert _protects_only(adv.choices[0][0])
    assert adv.choices[0][1] > 0.6


def test_50_turn_7_looking_ahead_attacks(tools):
    adv = _advice(tools, "50", 7, ahead=1, role="p2")
    assert not _protects_only(adv.choices[0][0])


def test_51_turn_2_sucker_punch_on_charizard_is_valued_first(tools):
    """Game 51 (the PO, 26 Nov): Kingambit's Sucker Punch with Rock Slide takes
    out Charizard before its Mega Heat Wave; the clock had valued 3 of 98
    plays, not it. The plays that knock a foe out before it moves are found
    from the damage alone, in well under a second, and go first (Task 7)."""
    import time

    from wpa import advise as AD

    log = (GAMES / "51.log").read_text(encoding="utf-8").replace("\r", "")
    cut = AD.up_to_turn(log, 2)
    own = AD._own(tools, "regmc", cut)
    tag = "gen9championsvgc2026regmc-" + TAGS["51"]
    pt, tv, _turn, full, _plain, _kept = AD._turn_mixes(
        tag, cut, "regmc", own, "p2", _four(log, "p2"), None, None, ()
    )
    start = time.monotonic()
    firsts = AD.knockouts_first(tv, "p2", full["p2"], full["p1"], lambda: False)
    assert time.monotonic() - start < 2.0
    moves = [{(a.move, a.target) for a in j} for j in firsts]
    assert any(
        ("suckerpunch", ("foe", 1)) in m and ("rockslide", None) in m for m in moves
    )
    # Week 20, Task 5: each play's knock-out chance kept for the ranker, all of
    # them, the ones kept first at least the share
    scores: dict = {}
    again = AD.knockouts_first(
        tv, "p2", full["p2"], full["p1"], lambda: False, scores=scores
    )
    assert again == firsts and set(scores) == {j for j, _p in full["p2"]}
    assert all(scores[j] >= AD.KO_SHARE for j in firsts)
    assert all(0.0 <= v <= 1.0 for v in scores.values())


def test_leads_played_out_see_what_coming_in_does_and_take_seconds(tools):
    """Week 19, Task 11 (the PO, 28 Nov: "I do want the turn 1 lead valuing
    on"): turn 1 played out from the leads' board, with what the leads' coming
    in did. Against Bowish44832's six, Sneasler and Salamence leading into
    Charizard and Whimsicott: in sun (as if a Drought had come in), turn 1 is
    worth something else than without it (the first look, 28 Nov: 75% and 71%,
    their likely plays changing with the weather). Each pairing takes seconds,
    so the preview's 45 can value several of our leads against their
    likeliest."""
    import json
    import time

    from wpa import advise as AD
    from wpa import bot as BT

    pool = json.loads((ROOT / "reports" / "bot" / "pool_regmc.json").read_text())
    team = BT.paste_from_packed(pool[39]["packed"])
    six = ["Garchomp", "Charizard", "Whimsicott", "Sylveon", "Kingambit", "Basculegion"]
    sun = ["|-weather|SunnyDay|[from] ability: Drought"]
    tag = "gen9championsvgc2026regmc-0"
    values = []
    for effects in (sun, []):
        _t, log = AD.preview_log(
            team,
            six,
            "regmc",
            now=1,
            leads={"p1": (0, 3), "p2": (1, 2)},
            effects=effects,
        )
        start = time.monotonic()
        values.append(
            AD.turn1_value(tag, log, "regmc", tools, {0, 1, 2, 3}, lambda: False)
        )
        assert time.monotonic() - start < 30
    assert values[0] != pytest.approx(values[1], abs=0.005)


def test_a_lead_pairing_cut_short_by_the_time_is_not_valued(tools, monkeypatch):
    """30 Nov: with the preview's stop looked at inside a pairing, a pairing cut
    short gave the best of the plays valued so far (Froslass and Sneasler into
    Charizard and Grimmsnarl: 0.42, against 0.71 played out), and the lead
    ranked below one valued in full. A pairing the time cut short is NaN,
    like one not begun, and the lead keeps its place after those valued."""
    import json

    from wpa import advise as AD
    from wpa import attribution as A
    from wpa import bot as BT

    pool = json.loads((ROOT / "reports" / "bot" / "pool_regmc.json").read_text())
    team = BT.paste_from_packed(pool[39]["packed"])
    six = ["Garchomp", "Charizard", "Whimsicott", "Sylveon", "Kingambit", "Basculegion"]
    tag = "gen9championsvgc2026regmc-0"
    _t, log = AD.preview_log(
        team, six, "regmc", now=1, leads={"p1": (0, 3), "p2": (1, 2)}
    )
    whole = AD.turn1_value(tag, log, "regmc", tools, {0, 1, 2, 3}, lambda: False)
    assert whole == whole
    plays = []  # the time is up once the first play is valued against them all
    prepare = A.TurnValues.prepare

    def counted(self, pairs, stop=None):
        done = prepare(self, pairs, stop)
        plays.append(done)
        return done

    monkeypatch.setattr(A.TurnValues, "prepare", counted)
    cut = AD.turn1_value(tag, log, "regmc", tools, {0, 1, 2, 3}, lambda: len(plays) > 0)
    assert plays == [True] and cut != cut


def test_the_look_ahead_is_used_only_from_a_board_that_is_an_endgame(tools):
    """The look-ahead run of 27 Nov: boards after a turn that became endgames
    were raced from turn 3 on, and the search was starved (turn 4: 3 plays
    valued, from 13). Only a turn that starts with two or fewer Pokemon left
    on each side is looked at further: game 7's turn 7 (one on one), not game
    100's turn 2 (four on four)."""
    log = (GAMES / "100.log").read_text(encoding="utf-8")
    from wpa import advise as AD

    cut = AD.up_to_turn(log, 2)
    tag = "gen9championsvgc2026regmc-2721126150"
    early = AD.advise(tag, cut, "regmc", tools, "p1", _four(log, "p1"), ahead=1)
    assert not early.ahead
    assert _advice(tools, "7", 7, ahead=1).ahead


def test_the_best_plays_get_a_second_turn_within_the_time_kept_for_it(tools):
    """The PO, 29 Nov: "Why don't we limit the look ahead ... Or even just
    start with the first 2 turns". The first search as before; then, in the
    time kept for it, our best few plays, each against their likeliest
    replies, are valued by playing the next turn out too (a few of each
    side's strongest plays, the win model after), and ranked again by that.
    Game 51, turn 2, with 25 seconds for the first look and 15 for the
    second."""
    import time

    from wpa import advise as AD
    from wpa import bot as B

    log = (GAMES / "51.log").read_text(encoding="utf-8").replace("\r", "")
    cut = AD.up_to_turn(log, 2)
    tag = "gen9championsvgc2026regmc-" + TAGS["51"]
    stop = B._Stop(B.Deadline(25.0), lambda: True)
    start = time.monotonic()
    adv = AD.advise(
        tag,
        cut,
        "regmc",
        tools,
        "p2",
        _four(log, "p2"),
        stop=stop,
        shortcuts=True,
        second=15.0,
    )
    assert time.monotonic() - start < 25 + 15 + 10
    assert adv.second >= 1
    assert all(v == v for _j, v, _p in adv.choices[: adv.second])
