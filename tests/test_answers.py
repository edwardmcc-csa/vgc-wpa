"""Week 21 (the PO, 14 Dec: "Are you bringing av rillaboom and fairy type
primarina into that matchup and preserving them in case the drago is in the
back?"): against SunRainCoach's Regidrago team the bot never brought both,
led Salamence (weak to Dragon) every game, and twice led Primarina into their
Mega Gengar, whose Sludge Bomb knocked it out first.

Team preview's answers rule: against a player the book knows, the four keeps
an answer to each Pokemon they bring most (one that survives its strongest
likely hit from full health, and hits it hard back or stops it first with
Fake Out or a priority move), and an answer is not led into their usual lead
when one of those knocks it out first."""

from __future__ import annotations

from pathlib import Path

import pytest

from wpa import answers as AN
from wpa.advise import Pick

ROOT = Path(__file__).resolve().parent.parent
GAMES = ROOT / "tests" / "fixtures" / "ladder_md"
TEAM5 = (
    "Froslass||Froslassite|CursedBody|Blizzard,ShadowBall,AuroraVeil,Protect|Modest"
    "|2,0,0,32,0,32|F|||50|]Salamence||Salamencite|Intimidate|HyperVoice,DracoMeteor,"
    "Tailwind,Protect|Timid|2,0,0,32,0,32|M|||50|]Heatran||ShucaBerry|FlashFire|"
    "HeatWave,EarthPower,FlashCannon,Protect|Modest|32,0,0,32,0,2|M|||50|]Rillaboom||"
    "AssaultVest|GrassySurge|FakeOut,GrassyGlide,WoodHammer,HighHorsepower|Adamant|"
    "31,31,0,0,2,2|M|||50|]Primarina||Leftovers|LiquidVoice|Moonblast,HyperVoice,Haze,"
    "Protect|Modest|31,0,1,32,1,1|M|||50|]Sneasler||WhiteHerb|Unburden|FakeOut,"
    "CloseCombat,GunkShot,Protect|Adamant|2,32,0,0,0,32|F|||50|"
)
THEIRS = ["Regidrago", "Charizard", "Rillaboom", "Gengar", "Kingambit", "Sneasler"]
FROSLASS, SALAMENCE, HEATRAN, RILLABOOM, PRIMARINA, SNEASLER = range(6)


def test_the_four_keeps_an_answer_and_does_not_lead_it_into_their_lead():
    answers = {"regidrago": {RILLABOOM, PRIMARINA}}
    exposed = {PRIMARINA}
    choices = [
        (Pick((PRIMARINA, SNEASLER), (FROSLASS, HEATRAN)), 0.65, 0.0),
        (Pick((SALAMENCE, SNEASLER), (FROSLASS, HEATRAN)), 0.60, 0.0),
        (Pick((FROSLASS, SNEASLER), (HEATRAN, PRIMARINA)), 0.55, 0.0),
    ]
    got = AN.keep_answers(choices, answers, exposed)
    assert got[0][0] == Pick((FROSLASS, SNEASLER), (HEATRAN, PRIMARINA))
    # none keeps an answer: the best one, its least likely back one swapped
    # for an answer that is not exposed
    choices = [(Pick((SALAMENCE, SNEASLER), (FROSLASS, HEATRAN)), 0.6, 0.0)]
    got = AN.keep_answers(choices, answers, exposed)
    assert got[0][0] == Pick((SALAMENCE, SNEASLER), (FROSLASS, RILLABOOM))
    # never the last Mega Stone holder in the four: the other back one goes
    got = AN.keep_answers(
        choices, answers, exposed, hold={FROSLASS, SALAMENCE, HEATRAN}
    )
    assert got[0][0] == Pick((SALAMENCE, SNEASLER), (FROSLASS, RILLABOOM))
    choices2 = [(Pick((SNEASLER, HEATRAN), (PRIMARINA, FROSLASS)), 0.6, 0.0)]
    got = AN.keep_answers(
        choices2, {"x": {RILLABOOM}}, set(), hold={FROSLASS, SALAMENCE}
    )
    assert got[0][0] == Pick((SNEASLER, HEATRAN), (RILLABOOM, FROSLASS))
    # nothing to answer: as they were
    assert AN.keep_answers(choices, {}, set()) == choices


def test_a_threat_is_one_they_bring_in_half_our_games():
    from wpa import book as B

    p = B.Player("Them", 4)
    p.mons = {
        "regidrago": B.Shown(games=4),
        "gengar": B.Shown(games=2),
        "kingambit": B.Shown(games=1),
    }
    assert AN.threats(p, ["regidrago", "gengar", "kingambit", "sneasler"]) == [
        "regidrago",
        "gengar",
    ]
    assert AN.threats(None, ["regidrago"]) == []


@pytest.fixture(scope="module")
def tools():
    if not (ROOT / "models_v4" / "regmd").exists():
        pytest.skip("needs the engine's Reg M-D models")
    pytest.importorskip("sklearn")
    from dataclasses import replace

    from wpa import book as B
    from wpa import matches as M
    from wpa.damage import for_format

    t = M._tools()
    book = B.Book()
    dex, table = t.dexes["regmd"], t.tables["regmd"]
    calc = for_format(t.calc, "regmd")
    for n in ("131", "137", "145", "168", "185"):
        log = (GAMES / f"{n}.log").read_text(encoding="utf-8").replace("\r", "")
        B.add_game(book, n, log, dex, table, ["chasemunk"], calc=calc)
    return replace(t, hidden=B.BookStore(t.hidden, book, dex, ["chasemunk"]))


def test_regidrago_is_answered_by_primarina_and_rillaboom(tools):
    from wpa.bot import paste_from_packed

    got = AN.answers_for(
        tools, "regmd", paste_from_packed(TEAM5), THEIRS, "SunRainCoach"
    )
    assert {PRIMARINA, RILLABOOM} <= got.answers["regidrago"]
    assert SALAMENCE not in got.answers["regidrago"]
    assert PRIMARINA in got.exposed  # Mega Gengar's Sludge Bomb, first


def test_the_mega_stone_holders_are_read_from_the_paste():
    from wpa.bot import paste_from_packed
    from wpa.durations import FORMAT_MODS, showdown_for
    from wpa.team_sheets import load_dex

    if not (ROOT / "pokemon-showdown-md" / "dist").exists():
        pytest.skip("needs the Reg M-D copy of Showdown (the dex)")
    dex = load_dex(
        showdown_for("regmd", ROOT / "pokemon-showdown"), FORMAT_MODS["regmd"]
    )
    assert AN.stone_holders(paste_from_packed(TEAM5), dex) == {FROSLASS, SALAMENCE}


def test_a_local_test_can_play_a_known_player_under_another_name():
    """For the 200-game test (Week 21): the sparring account plays as
    SunRainCoach, so their book record (the threats, our lost leads) is used."""
    from wpa import book as B

    book = B.Book()
    book.players["sunraincoach"] = B.Player(
        "SunRainCoach", 14, against={("a",): [2, 0]}
    )
    store = B.BookStore(
        None,
        book,
        None,  # pyright: ignore[reportArgumentType]
        ["wpabot"],
        as_player="SunRainCoach",
    )
    log = "|player|p1|wpabot|\n|player|p2|wpaoppx|\n"
    assert store.opponent(log) is book.players["sunraincoach"]
    assert store.player("wpaoppx") is book.players["sunraincoach"]

    class Tools:
        hidden = store

    assert B.record_against(Tools(), "wpaoppx") == {("a",): [2, 0]}
    plain = B.BookStore(None, book, None, ["wpabot"])  # pyright: ignore[reportArgumentType]
    assert plain.player("wpaoppx") is None
    assert plain.player("SunRainCoach") is book.players["sunraincoach"]


def _local(*more):
    from wpa import matches as MA

    line = "--format regmd --vs engine --team 1 --against 2".split()
    return MA.parser().parse_args([*line, *more])


def test_the_rule_is_off_unless_a_run_asks_for_it():
    """Issue 140: it won 17 of 200 games with the rule, 81 of 200 without."""
    import inspect

    from wpa import ladder as L
    from wpa.bot import EngineBot

    assert L.parser().parse_args([]).answers is False
    assert L.parser().parse_args(["--answers"]).answers is True
    assert _local().answers is False
    assert _local("--answers").answers is True
    # a bot made without saying so, as `wpa.play` does
    assert inspect.signature(EngineBot.__init__).parameters["answers"].default is False


def test_commands_from_before_still_work_and_mean_the_same_as_the_default():
    from wpa import ladder as L

    assert vars(L.parser().parse_args(["--no-answers"])) == vars(
        L.parser().parse_args([])
    )
    assert vars(_local("--no-answers")) == vars(_local())


def test_a_run_with_a_book_says_whether_the_rule_was_on():
    """The runs of December had no mark with the rule on. A new run without it
    must not go on in their folder, so with a book the name always says it."""
    from wpa.matches import run_name

    book = ("--book", "x.json", "--opponent-is", "SunRainCoach")
    assert run_name(_local(*book)).endswith("-as-sunraincoach-no-answers")
    assert run_name(_local(*book, "--no-answers")) == run_name(_local(*book))
    assert run_name(_local(*book, "--answers")).endswith("-as-sunraincoach-answers")
    # without a book the rule can't act, and the names stay as they were
    assert "answers" not in run_name(_local())
