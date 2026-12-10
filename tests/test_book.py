"""Week 19, Task 8 (the PO, 26 Nov: "tracking common opponents and their sets"):
an opponent book. The ladder meets the same few players again and again; what
each of their Pokemon has shown (moves, item, ability), the leads they opened
with, and what one-move games and the turn order say about a Choice item are
kept, and the next time we meet them their own sets come first when guessing
what is hidden, the ladder's usage after.

Pilot games 7 and 51 were against Bowish44832, 55 and 57 against
garchamp21349-bot (whose Garchomp used one move all game)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from wpa import book as B
from wpa import hidden as H
from wpa.hidden import SetUsage
from wpa.team_sheets import SheetMon

ROOT = Path(__file__).resolve().parent.parent
GAMES = ROOT / "tests" / "fixtures" / "pilot_games"
OURS = {"chasemunk"}

pytestmark = pytest.mark.skipif(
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


@pytest.fixture(scope="module")
def table():
    from wpa.durations import load_all

    return load_all(ROOT / "pokemon-showdown")["regmc"]


def _log(n: str) -> str:
    return (GAMES / f"{n}.log").read_text(encoding="utf-8").replace("\r", "")


def test_a_game_shows_what_their_pokemon_used_held_and_had(dex, table):
    book = B.Book()
    B.add_game(book, "51", _log("51"), dex, table, OURS)
    assert set(book.players) == {"bowish44832"}  # never ourselves
    p = book.players["bowish44832"]
    assert p.games == 1 and p.name == "Bowish44832"
    cz = p.mons["charizard"]
    assert {"protect", "heatwave"} <= set(cz.moves)
    assert cz.items == {"charizarditey": 1}
    assert "drought" not in cz.abilities  # its Mega's ability, not its own
    assert {"moonblast", "tailwind"} <= set(p.mons["whimsicott"].moves)
    assert p.leads == {("charizard", "whimsicott"): 1}
    assert "kingambit" not in p.mons  # not brought: nothing shown


def test_each_game_counts_once_and_the_games_add_up(dex, table):
    book = B.Book()
    for n in ("7", "51", "51"):
        B.add_game(book, n, _log(n), dex, table, OURS)
    p = book.players["bowish44832"]
    assert p.games == 2 and book.games == ["7", "51"]
    assert p.mons["charizard"].games == 2 and p.mons["charizard"].moves["heatwave"] == 2
    assert p.leads == {("charizard", "whimsicott"): 2}


def test_moving_before_a_faster_pokemon_is_seen_from_the_turn_order(dex):
    """Their Garchomp (base Speed 102) moves before our Sneasler (120) with no
    priority, Tailwind, Trick Room or Speed change: it outsped it."""
    log = "\n".join(
        [
            "|player|p1|Them|1|1500",
            "|player|p2|chasemunk|1|1500",
            "|poke|p1|Garchomp, L50, M|",
            "|poke|p2|Sneasler, L50, M|",
            "|start",
            "|switch|p1a: Garchomp|Garchomp, L50, M|100/100",
            "|switch|p2a: Sneasler|Sneasler, L50, M|100/100",
            "|turn|1",
            "|move|p1a: Garchomp|Earthquake|p2a: Sneasler|[spread] p2a",
            "|-damage|p2a: Sneasler|40/100",
            "|move|p2a: Sneasler|Close Combat|p1a: Garchomp",
            "|-damage|p1a: Garchomp|20/100",
            "|turn|2",
            "|move|p1a: Garchomp|Earthquake|p2a: Sneasler|[spread] p2a",
            "|-damage|p2a: Sneasler|0 fnt",
            "|faint|p2a: Sneasler",
            "|win|Them",
        ]
    )
    facts = B.turn_facts(log, dex)
    assert facts["p1"]["garchomp"].outsped
    assert facts["p1"]["garchomp"].uses == 2
    assert facts["p1"]["garchomp"].moves == {"earthquake"}
    assert not facts["p2"]["sneasler"].outsped
    tailwind = log.replace("|turn|1", "|turn|1\n|-sidestart|p1: Them|move: Tailwind")
    assert not B.turn_facts(tailwind, dex)["p1"]["garchomp"].outsped


SCARF = SetUsage(100, {}, {"choicescarf": 0.3, "choiceband": 0.1, "lifeorb": 0.2}, {})
BAND = SetUsage(100, {}, {"choicescarf": 0.1, "choiceband": 0.3}, {})
LOCKED = B.Shown(games=2, moves={"earthquake": 1, "stompingtantrum": 1}, one_move=2)


def test_one_move_a_game_or_moving_first_says_a_choice_item(dex):
    """One move all game, game after game: a Choice item, the likeliest the
    ladder holds for that set (a Band only with physical moves); moving before
    a faster Pokemon as well: a Choice Scarf. Its own item seen: no guess."""
    assert B.choice_item(LOCKED, SCARF, dex) == "choicescarf"
    assert B.choice_item(LOCKED, BAND, dex) == "choiceband"
    assert B.choice_item(replace(LOCKED, outsped=1), BAND, dex) == "choicescarf"
    assert (
        B.choice_item(replace(LOCKED, one_move=0, outsped=2), BAND, dex)
        == "choicescarf"
    )
    assert B.choice_item(replace(LOCKED, many_moves=1), SCARF, dex) == ""
    assert B.choice_item(replace(LOCKED, one_move=1), SCARF, dex) == ""
    assert B.choice_item(replace(LOCKED, items={"lifeorb": 1}), SCARF, dex) == ""


SETS = {
    "charizard": SetUsage(
        100,
        {
            "airslash": 0.6,
            "protect": 0.9,
            "heatwave": 0.5,
            "solarbeam": 0.4,
            "overheat": 0.3,
        },
        {"lifeorb": 0.3, "charizarditey": 0.2},
        {"blaze": 0.6, "solarpower": 0.4},
    ),
    "charizardmegay": SetUsage(
        50,
        {"heatwave": 0.9, "solarbeam": 0.8, "protect": 0.9, "weatherball": 0.5},
        {"charizarditey": 1.0},
        {"drought": 1.0},
    ),
    "garchomp": SetUsage(
        100,
        {"earthquake": 0.9, "stompingtantrum": 0.5, "dragonclaw": 0.6, "protect": 0.7},
        {"clearamulet": 0.35, "choicescarf": 0.3, "lifeorb": 0.2},
        {"roughskin": 0.9, "sandveil": 0.1},
    ),
}
PUBLIC = (
    SheetMon(1, "charizard", "", "", (), ""),
    SheetMon(2, "garchomp", "", "", (), ""),
)


def test_their_own_sets_come_first_in_the_guess(dex):
    player = B.Player(
        "them",
        games=2,
        mons={
            "charizard": B.Shown(
                games=2,
                moves={"protect": 2, "heatwave": 2, "overheat": 1},
                items={"charizarditey": 2},
            ),
            "garchomp": LOCKED,
        },
    )
    plain = H.belief_sheet(PUBLIC, SETS, dex)
    assert plain[0].item == "lifeorb" and plain[1].item == "clearamulet"
    own = H.belief_sheet(PUBLIC, B.player_sets(SETS, player, dex), dex)
    assert own[0].item == "charizarditey"
    assert {"protect", "heatwave", "overheat"} <= set(own[0].moves)
    assert own[1].item == "choicescarf"
    assert own[1].ability == "roughskin"


class _Usage:
    def for_game(self, tag, log):
        return SETS


def test_the_book_is_used_against_a_player_in_it(dex, table):
    book = B.Book()
    B.add_game(book, "51", _log("51"), dex, table, OURS)
    store = B.BookStore(_Usage(), book, dex, OURS)
    again = store.for_game("7", _log("7"))  # Bowish44832 again
    assert again is not SETS and again["charizardmegay"].count > SETS["charizard"].count
    assert store.for_game("50", _log("50")) is SETS  # Cammy022: not in the book


def test_the_book_is_kept_in_a_file(dex, table, tmp_path):
    book = B.Book()
    for n in ("51", "55", "57"):
        B.add_game(book, n, _log(n), dex, table, OURS)
    B.save(book, tmp_path / "book.json")
    assert B.load(tmp_path / "book.json") == book
    assert B.load(tmp_path / "none.json") == B.Book()


def test_our_lead_and_how_it_went_against_a_player_are_kept(dex, table):
    """Week 20 (PO, 10 Dec, after SilverGale24 beat the same lead 7 times):
    the book keeps, for each player, each lead of ours against them and how
    many of those games we won. Pilot games 7 and 51: Kingambit and Sneasler
    led both, both lost to Bowish44832."""
    book = B.Book()
    for n in ("7", "51"):
        B.add_game(book, n, _log(n), dex, table, OURS)
    assert book.players["bowish44832"].against == {("kingambit", "sneasler"): [2, 0]}
    B.add_game(book, "57", _log("57"), dex, table, OURS)
    assert book.players["garchamp21349bot"].against == {
        ("kingambit", "sneasler"): [1, 0]
    }


def test_the_record_against_a_player_is_kept_in_the_file(dex, table, tmp_path):
    import json

    book = B.Book()
    for n in ("7", "51"):
        B.add_game(book, n, _log(n), dex, table, OURS)
    B.save(book, tmp_path / "book.json")
    assert B.load(tmp_path / "book.json") == book
    # a book saved before Week 20 has no record: it loads with an empty one
    data = json.loads((tmp_path / "book.json").read_text())
    for p in data["players"].values():
        p.pop("against")
    (tmp_path / "old.json").write_text(json.dumps(data))
    assert B.load(tmp_path / "old.json").players["bowish44832"].against == {}


def test_the_guesses_are_checked_against_what_the_next_game_showed(dex, table):
    """Games in order; against a player met before, the guess from team
    preview alone, with the book of the games before and without, against what
    the game went on to show. The same game twice: the second is all known."""
    got = B.check(
        [("51", _log("51")), ("51-again", _log("51"))],
        lambda tag, log: SETS,
        dex,
        table,
        OURS,
    )
    assert got.games == 1
    right, shown = got.moves["book"]
    assert shown > 0 and right == shown
    assert got.moves["usage"][0] < shown
