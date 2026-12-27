"""Week 19, Task 11 (the PO, 26 Nov: "we need to play the first couple of turns
out with the leads"; "Concur on mixing"; "at least one [Mega] should be
brought 90+% of the time"): team preview.

In the pilot the bot brought no Mega in 34 of 64 games (won 15, 44%), and the
same six against the same six always got the same lead (Kingambit and
Sneasler all 10 games against Bowish44832, won 2). Here: the switch that
brings a Mega when the four has none, near-equal leads mixed, the opponent's
own past leads (the book, Task 8) in the guess at theirs, and the pilot's
record by lead and by four."""

from __future__ import annotations

import random
from pathlib import Path
from types import SimpleNamespace

import pytest

from wpa import advise as AD
from wpa import book as B
from wpa import ladder as L
from wpa.attribution import lead_joint
from wpa.lead_model import pairs
from wpa.team_sheets import SheetMon

ROOT = Path(__file__).resolve().parent.parent

needs_dex = pytest.mark.skipif(
    not (ROOT / "pokemon-showdown-mc" / "dist").exists(),
    reason="needs the Reg M-C copy of Showdown (the dex)",
)


@pytest.fixture(scope="module")
def dex():
    from wpa.durations import FORMAT_MODS, showdown_for
    from wpa.team_sheets import load_dex

    return load_dex(
        showdown_for("regmc", ROOT / "pokemon-showdown"), FORMAT_MODS["regmc"]
    )


TEAM40 = (
    SheetMon(1, "sneasler", "whiteherb", "unburden", (), ""),
    SheetMon(2, "archaludon", "sitrusberry", "stamina", (), ""),
    SheetMon(3, "basculegion", "focussash", "adaptability", (), ""),
    SheetMon(4, "salamence", "salamencite", "intimidate", (), ""),
    SheetMon(5, "froslass", "froslassite", "cursedbody", (), ""),
    SheetMon(6, "kingambit", "blackglasses", "defiant", (), ""),
)
ODDS = [0.9, 0.8, 0.7, 0.5, 0.3, 0.85]  # each one's odds of being brought


@needs_dex
def test_a_four_without_a_mega_brings_the_likeliest_mega(dex):
    """The pilot's usual pick: Sneasler and Kingambit lead, Archaludon and
    Basculegion behind, no Mega. With the switch on, the likelier Mega
    (Salamence) takes the place of the less likely of the back two
    (Basculegion). A four with a Mega already is left as it is."""
    usual = AD.Pick((0, 5), (1, 2))
    assert AD.mega_four(usual, TEAM40, ODDS, dex) == AD.Pick((0, 5), (1, 3))
    with_mega = AD.Pick((0, 5), (1, 4))
    assert AD.mega_four(with_mega, TEAM40, ODDS, dex) == with_mega
    mega_leads = AD.Pick((0, 3), (1, 2))
    assert AD.mega_four(mega_leads, TEAM40, ODDS, dex) == mega_leads


def test_leads_within_a_point_of_the_best_are_chosen_between_at_random():
    a, b, c, d = (AD.Pick((0, k), (2, 3)) for k in (1, 4, 5, 2))
    choices = [
        (a, 0.620, 0.3),
        (b, 0.612, 0.2),
        (c, 0.600, 0.4),
        (d, float("nan"), 0.1),
    ]
    got = {AD.pick_near(choices, random.Random(seed)) for seed in range(60)}
    assert got == {a, b}
    assert AD.pick_near(choices, random.Random(1), within=0.0) == a
    assert AD.pick_near(choices[:1], random.Random(1)) == a


SIX = ["garchomp", "charizard", "whimsicott", "sylveon", "kingambit", "basculegion"]


def test_their_own_past_leads_move_the_guess_at_theirs():
    """Bowish44832 (10 games): Charizard and Whimsicott led 6 times, Sylveon and
    Whimsicott 4. The lead model's guess (even here) gives way to theirs, the
    more the more games; a lead with a Pokemon not in this six is left out."""
    model = [(lead_joint(p), 1 / 15) for p in pairs(6)]
    leads = {
        ("charizard", "whimsicott"): 6,
        ("sylveon", "whimsicott"): 4,
        ("pelipper", "sylveon"): 3,
    }
    got = dict(B.book_leads(model, SIX, leads, games=10))
    assert sum(got.values()) == pytest.approx(1.0)
    top = sorted(got, key=lambda j: -got[j])[:2]
    assert top == [lead_joint((1, 2)), lead_joint((2, 3))]
    assert got[lead_joint((1, 2))] > 0.4
    assert dict(B.book_leads(model, SIX, leads, games=0)) == dict(model)
    fewer = dict(B.book_leads(model, SIX, leads, games=2))
    assert fewer[lead_joint((1, 2))] < got[lead_joint((1, 2))]


TEAM = "\n\n".join(
    f"{s}\nAbility: {a}\nLevel: 50\n- Protect"
    for s, a in [
        ("Sneasler", "Unburden"),
        ("Archaludon", "Stamina"),
        ("Basculegion", "Adaptability"),
        ("Salamence", "Intimidate"),
        ("Froslass", "Cursed Body"),
        ("Kingambit", "Defiant"),
    ]
)


def test_the_preview_names_the_opponent_so_the_book_knows_them():
    _tag, log = AD.preview_log(
        TEAM, [s.title() for s in SIX], "regmc", now=1, opponent="Bowish44832"
    )
    assert "|player|p2|Bowish44832|" in log
    assert B.players(log)["p2"] == "Bowish44832"


def _row(n, choice, won):
    return {"n": n, "won": won, "decisions": [{"kind": "preview", "choice": choice}]}


def test_the_record_by_lead_and_by_four_is_reported():
    """Kept, not yet used (the PO: "the sample size can complicate things")."""
    six = [
        "Sneasler",
        "Archaludon",
        "Basculegion",
        "Salamence",
        "Froslass",
        "Kingambit",
    ]
    rows = [
        _row(1, "/team 1623", False),
        _row(2, "/team 6123", True),
        _row(3, "/team 1423", True),
        _row(4, "/team 1623", None),  # no result: left out
    ]
    text = L.pick_records(rows, six)
    assert "Kingambit + Sneasler: 2 games, won 1" in text
    assert "Salamence + Sneasler: 1 games, won 1" in text
    assert "Archaludon, Basculegion, Kingambit, Sneasler: 2 games, won 1" in text


def test_the_six_in_sheet_order_comes_from_the_packed_team():
    """The pool lists a team's species in alphabetical order; "/team 1623"
    counts in the sheet's order, the packed team's."""
    packed = "]".join(
        [
            "Sneasler||WhiteHerb|Unburden|Protect|||M|||50|",
            "Archaludon||||||||||50|",
            "Basculegion-F|||||||||50|",
        ]
    )
    assert L.packed_six(packed) == ["Sneasler", "Archaludon", "Basculegion-F"]
    nick = "Gambit|Kingambit|BlackGlasses|Defiant|Protect|||M|||50|"
    assert L.packed_six(nick) == ["Kingambit"]


def test_the_mega_and_the_mixing_are_switches_for_the_runs_and_the_ladder():
    import inspect

    from wpa import bot as BT
    from wpa import matches as M

    a = M.parser().parse_args(["--vs", "before", "--mega-four", "--mix-leads"])
    assert a.mega_four and a.mix_leads and M.run_name(a) == "before-mega-mix"
    a = M.parser().parse_args([])
    assert not a.mega_four and not a.mix_leads and not a.lead_turns
    assert (
        M.run_name(M.parser().parse_args(["--vs", "engine", "--lead-turns"]))
        == "engine-leads"
    )
    assert L.parser().parse_args(["--mega-four", "--mix-leads"]).mix_leads
    assert L.parser().parse_args(["--lead-turns"]).lead_turns
    # on Showdown the leads are played out unless asked not to (the PO, 28 Nov:
    # "I do want the turn 1 lead valuing on")
    live = ["--server", "showdown"]
    assert L.settings(L.parser().parse_args(live)).lead_turns
    assert not L.settings(L.parser().parse_args(live + ["--no-lead-turns"])).lead_turns
    assert not L.settings(L.parser().parse_args([])).lead_turns
    params = inspect.signature(BT.EngineBot.__init__).parameters
    assert params["mega_four"].default is False and params["mix_leads"].default is False
    assert params["lead_turns"].default is False


# -- leads valued by playing their first turn ---------------------------------

BOWISH = ["Garchomp", "Charizard", "Whimsicott", "Sylveon", "Kingambit", "Basculegion"]


def test_the_first_turns_log_has_the_leads_asked_and_what_their_coming_in_did():
    """Turn 1's start for one pair of leads on each side: Salamence and
    Kingambit (4th and 6th) against Charizard and Whimsicott (2nd and 3rd),
    with Intimidate's drop on the board before turn 1."""
    from wpa.decisions import build_game
    from wpa.durations import load_all

    drop = [
        "|-ability|p1a: Salamence|Intimidate|boost",
        "|-unboost|p2a: Charizard|atk|1",
    ]
    _tag, log = AD.preview_log(
        TEAM, BOWISH, "regmc", now=1, leads={"p1": (3, 5), "p2": (1, 2)}, effects=drop
    )
    switches = [x for x in log.split("\n") if x.startswith("|switch|")]
    assert switches == [
        "|switch|p1a: Salamence|Salamence, L50|100/100",
        "|switch|p1b: Kingambit|Kingambit, L50|100/100",
        "|switch|p2a: Charizard|Charizard, L50|100/100",
        "|switch|p2b: Whimsicott|Whimsicott, L50|100/100",
    ]
    assert log.index("|-unboost|p2a: Charizard|atk|1") < log.index("|turn|1")
    if (ROOT / "pokemon-showdown").exists():
        game = build_game(log, load_all(ROOT / "pokemon-showdown")["regmc"])
        theirs = game.states["p1"][-1]["opp_pokemon"]
        assert theirs[1]["boosts"] == {"atk": -1} and theirs[1]["active"]


def test_what_the_leads_coming_in_did_is_written_as_the_log_shows_it():
    """From the board after the leads come in (`Resolver.lead`): stat changes
    and the weather or terrain an ability set."""
    from wpa.resolver import Field

    sides = {
        "p1": [{"active": True, "slot": "a", "boosts": {}, "species": "salamence"}],
        "p2": [
            {"active": False, "boosts": {}, "species": "garchomp"},
            {
                "active": True,
                "slot": "b",
                "boosts": {"atk": -1},
                "species": "charizard",
            },
        ],
    }
    names = {"p1": ["Salamence"], "p2": ["Garchomp", "Charizard"]}
    fld = Field(weather="sunnyday")
    lines = AD.entry_lines(sides, fld, names)
    assert "|-unboost|p2b: Charizard|atk|1" in lines
    assert any(x.startswith("|-weather|SunnyDay") for x in lines)
    assert AD.entry_lines(sides, Field(), names) == ["|-unboost|p2b: Charizard|atk|1"]


def test_each_lead_is_valued_by_its_first_turn_against_their_likeliest_leads():
    """The leads the preview ranks first (three), each against their two
    likeliest leads, valued by playing turn 1 (here a stand-in); the picks
    ranked again by those values. A pick the time did not reach keeps its
    place after the ones valued."""
    a, b, c, d = (AD.Pick((0, k), (2, 3)) for k in (1, 4, 5, 2))
    picks = [(a, 0.60, 0.4), (b, 0.58, 0.3), (c, 0.57, 0.2), (d, 0.50, 0.1)]
    x, y, z = ("X",), ("Y",), ("Z",)
    theirs = [(x, 0.5), (y, 0.3), (z, 0.2)]
    played = {
        (a, x): 0.40,
        (a, y): 0.50,
        (b, x): 0.70,
        (b, y): 0.60,
        (c, x): 0.55,
        (c, y): 0.55,
    }
    asked = []

    def value(pick, lead):
        asked.append((pick, lead))
        return played[(pick, lead)]

    got = AD.played_leads(picks, theirs, value, lambda: False, top=3, against=2)
    assert [p for p, _v, _q in got] == [b, c, a, d]
    assert got[0][1] == pytest.approx((0.5 * 0.70 + 0.3 * 0.60) / 0.8)
    assert len(asked) == 6 and z not in [lead for _p, lead in asked]
    asked.clear()
    cut = AD.played_leads(
        picks, theirs, value, lambda: len(asked) >= 2, top=3, against=2
    )
    assert [p for p, _v, _q in cut] == [a, b, c, d]  # only a valued: a, then the rest
    assert cut[0][1] == pytest.approx((0.5 * 0.40 + 0.3 * 0.50) / 0.8)


def test_a_pairing_is_started_only_when_the_longest_so_far_would_still_fit():
    """The ladder, 28 Nov: team preview ran past its 45 seconds in 24 of 50
    games (longest 65): a pairing was started with too little time left. A
    pairing now starts only when the longest so far would still fit."""
    now = [0.0]
    budget = AD.Budget(25, clock=lambda: now[0])

    def value(pick, lead):
        now[0] += 10
        return 0.5

    picks = [(AD.Pick((0, k), (2, 3)), 0.6 - k / 100, 0.2) for k in (1, 4, 5)]
    theirs = [(("X",), 0.5), (("Y",), 0.5)]
    got = AD.played_leads(
        picks, theirs, budget.timed(value), lambda: not budget.room(), top=3, against=2
    )
    assert now[0] == 20 and not budget.over()
    assert [p for p, _v, _q in got] == [p for p, _v, _q in picks]


def test_against_a_lead_they_nearly_always_open_with_every_lead_of_ours_is_played():
    """The PO, 29 Nov (SilverGale24: Gengar and Incineroar in all 12 games):
    against one lead of theirs that holds 85% of the guess, each of our leads
    is played out against it alone, and every one of ours gets its turn
    (not only the six ranked first), the time allowing."""
    picks = [(AD.Pick((0, k), (2, 3)), 0.6 - k / 100, 0.1) for k in range(1, 9)]
    x, y = ("X",), ("Y",)
    asked = []

    def value(pick, lead):
        asked.append((pick, lead))
        return 0.5 + pick.leads[1] / 100  # the last-ranked pick is the best

    got = AD.played_leads(picks, [(x, 0.88), (y, 0.12)], value, lambda: False)
    assert {lead for _p, lead in asked} == {x} and len(asked) == 8
    assert got[0][0] == picks[-1][0]


def test_the_lead_values_played_out_are_written_with_the_choice():
    """The ladder, 29 Nov: against SilverGale24 the bot led Sneasler and
    Kingambit where the same preview replayed leads Basculegion and Kingambit
    (70% to 67%); the values it had were not kept. Now the best few, played
    out, go with the choice in the game's record."""
    names = [
        "Sneasler",
        "Archaludon",
        "Basculegion",
        "Salamence",
        "Froslass",
        "Kingambit",
    ]
    choices = [
        (AD.Pick((2, 5), (1, 4)), 0.697, 0.1),
        (AD.Pick((0, 5), (1, 4)), 0.670, 0.3),
        (AD.Pick((0, 1), (2, 4)), float("nan"), 0.2),
    ]
    assert AD.lead_note(choices, names) == (
        "Basculegion + Kingambit 0.697; Sneasler + Kingambit 0.670"
    )


def test_the_lead_values_go_in_their_own_field_not_with_the_replaced_choices(
    monkeypatch,
):
    """The ahead run, 30 Nov: the run's summary counted every preview as a
    choice "replaced by a legal one", because the lead values went where the
    reason for a replaced choice goes. They have their own field now."""
    from wpa import bot as BT

    names = ["Sneasler", "Archaludon", "Basculegion", "Salamence", "Froslass"]
    choices = [(AD.Pick((0, 1), (2, 3)), 0.7, 0.5)]
    note = "Sneasler + Archaludon 0.700"
    monkeypatch.setattr(
        AD,
        "played_preview",
        lambda *a, **k: SimpleNamespace(choices=choices, note=note),
    )
    bot = object.__new__(BT.EngineBot)
    bot.records, bot.idents, bot.clocks, bot.lines, bot.four = [], {}, {}, {}, {}
    bot.lead_turns, bot.timed, bot.mix_leads, bot.mega_four = True, False, False, False
    bot.paste, bot.fmt, bot.tools = "", "regmc", None
    battle = SimpleNamespace(
        battle_tag="battle-1",
        player_role="p1",
        last_request={"side": {"pokemon": [{"ident": f"p1: {n}"} for n in names]}},
        opponent_username="Them",
        team={n: SimpleNamespace() for n in names},
        turn=0,
    )
    assert bot._preview(battle).startswith("/team 12")
    (rec,) = bot.records
    assert rec["why"] == "" and rec["note"] == note


def test_a_lead_pairing_that_runs_long_is_stopped_inside_when_the_time_is_up():
    """The ladder, 29 Nov: team preview still ran past its 45 seconds in 7 of
    50 games, by about 20 seconds, mostly against SunRainCoach: one pairing
    (Froslass's lead into Charizard and Grimmsnarl) took eight times the ones
    before it, and nothing looked at the clock inside it. The preview's stop
    is now looked at inside each pair as it is resolved, as a turn's is."""
    from wpa.attribution import TurnValues
    from wpa.choices import Action
    from wpa.resolver import Stopped

    now = [0.0]
    budget = AD.Budget(10, clock=lambda: now[0])

    class Slow:
        def resolve(self, sides, fld, actions, stop=None):
            for _ in range(40):  # a long resolve: a second a step
                now[0] += 1
                if stop is not None and stop():
                    raise Stopped
            return [SimpleNamespace(prob=1.0, winner="p1")]

    tv = TurnValues(Slow(), {"p1": [], "p2": []}, None, lambda boards: [])
    stop = budget.stop()
    assert not stop() and hasattr(stop, "hard")
    pair = ((Action(0, "move", move="a"),), (Action(0, "move", move="x"),))
    assert tv.prepare([pair], stop) is False
    assert now[0] == 11  # stopped a step after the time was up, not 40


def test_ladder_rare_boards_default_and_opt_out_on_both_servers(monkeypatch):
    from wpa import baseline_manifest as BM
    from wpa import matches as M

    monkeypatch.setattr(BM, "_clock", lambda: {})
    assert not M.parser().parse_args([]).skip_rare
    for server in ("local", "showdown"):
        base = ["--server", server, "--cores", "6"]
        for flags, enabled in (
            ([], True),
            (["--skip-rare"], True),
            (["--no-skip-rare"], False),
        ):
            a = L.settings(L.parser().parse_args(base + flags))
            assert a.skip_rare is enabled
            assert BM.settings_of("wpa.ladder", a)["skip_rare"] is enabled
