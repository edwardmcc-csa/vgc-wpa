"""Week 21 (the PO, 14 Dec: "we also should track likely items (and confirmed
items) across opponents"): what the games say about an opponent's item when
they never show it.

SunRainCoach's Regidrago on the ladder (games 131, 168 and 185, 13-14 Dec):
- game 168: Froslass's Cursed Body disabled its Dragon Energy, and the next
  turn it used Struggle, which only a Choice item's lock forces;
- games 131 and 185: it moved before its own Sneasler (base Speed 120 against
  its 80), as only a Choice Scarf allows;
- it never took Life Orb damage after hitting;
- its hits fit no item that raises damage: 56% on our Heatran, whose Special
  Defense Gengar's Shadow Ball had just lowered, is the most it can do with
  none. (On 14 Dec I first read that hit as a Choice Specs, missing the drop.)"""

from __future__ import annotations

from pathlib import Path

import pytest

from wpa import book as B
from wpa.hidden import SetUsage

ROOT = Path(__file__).resolve().parent.parent
GAMES = ROOT / "tests" / "fixtures" / "ladder_md"
GAME = GAMES / "168.log"
OURS = {"chasemunk"}

pytestmark = pytest.mark.skipif(
    not (ROOT / "pokemon-showdown-md" / "dist").exists(),
    reason="needs the Reg M-D copy of Showdown (the dex)",
)

# the M-D statistics' Regidrago: Life Orb, as the training games showed
DRAGO = SetUsage(100, {"dragonenergy": 0.9}, {"lifeorb": 0.99, "dragonfang": 0.01}, {})


@pytest.fixture(scope="module")
def dex():
    from wpa.durations import FORMAT_MODS, showdown_for
    from wpa.team_sheets import load_dex

    return load_dex(
        showdown_for("regmd", ROOT / "pokemon-showdown"), FORMAT_MODS["regmd"]
    )


@pytest.fixture(scope="module")
def table():
    from wpa.durations import load_all

    return load_all(ROOT / "pokemon-showdown")["regmd"]


def _book(dex, table, calc=None) -> B.Shown:
    book = B.Book()
    log = GAME.read_text(encoding="utf-8").replace("\r", "")
    B.add_game(book, "168", log, dex, table, OURS, calc=calc)
    return book.players["sunraincoach"].mons["regidrago"]


def test_struggle_is_not_a_move_and_says_a_choice_item(dex, table):
    sh = _book(dex, table)
    assert "struggle" not in sh.moves
    assert sh.many_moves == 0 and sh.struggled == 1
    assert B.choice_item(sh, DRAGO, dex) in B.CHOICE


def test_attacking_without_life_orb_damage_rules_life_orb_out(dex, table):
    sh = _book(dex, table)
    assert sh.ruled_out.get("lifeorb") == 1


def test_which_choice_item_follows_the_evidence_not_a_default(dex):
    # one special attack a game; the damage too strong for a Scarf
    sh = B.Shown(games=2, moves={"dragonenergy": 2}, one_move=2)
    assert B.choice_item(sh, DRAGO, dex) == "choicescarf"  # nothing else says
    sh.ruled_out = {"choicescarf": 1, "lifeorb": 1}
    assert B.choice_item(sh, DRAGO, dex) == "choicespecs"
    # moved after one of ours that a Scarf would have outrun: not a Scarf
    sh = B.Shown(games=2, moves={"dragonenergy": 2}, one_move=2, ruled_out={})
    sh.ruled_out = {"choicescarf": 1}
    assert B.choice_item(sh, DRAGO, dex) == "choicespecs"


def test_an_item_the_games_ruled_out_is_not_believed(dex):
    sh = B.Shown(games=2, moves={"dragonenergy": 2}, ruled_out={"lifeorb": 2})
    pl = B.Player("Them", 2, {"regidrago": sh})
    got = B.player_sets({"regidrago": DRAGO}, pl, dex)["regidrago"]
    assert "lifeorb" not in got.items


@pytest.fixture(scope="module")
def calc():
    from wpa.damage import CALC_DIR, Calc, for_format

    if not (CALC_DIR / "dist").exists() and not (CALC_DIR / "package.json").exists():
        pytest.skip("needs the damage calculator")
    return for_format(Calc(), "regmd")


def test_the_clean_hits_are_read_from_the_game(dex):
    log = GAME.read_text(encoding="utf-8").replace("\r", "")
    hits = B.clean_hits(log, dex, "p2")
    drago = [h for h in hits if h.species == "regidrago"]
    # turn 2: Dragon Energy at full health on Salamence and Heatran (57 -> 1)
    assert any(h.move == "dragonenergy" and round(h.dealt) == 56 for h in drago)
    assert all(h.requests for h in drago)


def test_a_hit_rules_out_the_items_too_weak_for_it(dex):
    """The most it could do with no item (100 of 200 hit points, 50%), raised
    as far as each item can, against what it dealt."""

    class Calc:
        def run(self, requests):
            return [{"rolls": [85, 100], "max_hp": 200} for _ in requests]

    hits = [B.Hit("regidrago", "dragonenergy", 70.0, [{}])]
    items = ("choicescarf", "choicespecs", "choiceband", "lifeorb", "dragonfang")
    got = B.ruled_out_by_hits(hits, Calc(), dex, items)["regidrago"]
    # 50% raised: Scarf and Band 50, Life Orb 65, Dragon Fang 60, Specs 75
    assert got == {"choicescarf", "choiceband", "lifeorb", "dragonfang"}


def test_moving_before_a_faster_partner_counts_as_outspeeding(dex):
    for n in ("131", "185"):
        log = (GAMES / f"{n}.log").read_text(encoding="utf-8").replace("\r", "")
        assert B.turn_facts(log, dex)[_them(log)]["regidrago"].outsped, n


def _them(log: str) -> str:
    return "p1" if "|player|p1|SunRainCoach|" in log else "p2"


def test_sunraincoachs_regidrago_reads_as_a_choice_scarf(dex, table, calc):
    book = B.Book()
    for n in ("131", "168", "185"):
        log = (GAMES / f"{n}.log").read_text(encoding="utf-8").replace("\r", "")
        B.add_game(book, n, log, dex, table, OURS, calc=calc)
    sh = book.players["sunraincoach"].mons["regidrago"]
    assert sh.outsped >= 2 and sh.struggled == 1
    assert sh.ruled_out.get("lifeorb", 0) >= 1
    assert "choicescarf" not in sh.ruled_out
    assert B.choice_item(sh, DRAGO, dex) == "choicescarf"


def test_show_keeps_the_items_shown_apart_from_the_ones_read(dex):
    pl = B.Player("Them", 3)
    pl.mons["regidrago"] = B.Shown(
        games=3,
        moves={"dragonenergy": 3},
        one_move=3,
        outsped=2,
        struggled=1,
        ruled_out={"lifeorb": 3},
    )
    pl.mons["kingambit"] = B.Shown(
        games=2, moves={"suckerpunch": 2}, items={"lifeorb": 2}
    )
    text = B.describe(pl, dex)
    assert "kingambit (2 games): suckerpunch; item shown: lifeorb (2 games)" in text
    line = next(x for x in text.split("\n") if x.strip().startswith("regidrago"))
    assert "item read: choicescarf" in line
    assert "moved before a faster Pokemon in 2" in line and "Struggle in 1" in line
    assert "not lifeorb (3)" in line


def test_the_items_seen_across_opponents_are_counted_by_species(dex):
    book = B.Book()
    a, b = B.Player("A", 2), B.Player("B", 1)
    a.mons["regidrago"] = B.Shown(
        games=2, moves={"dragonenergy": 2}, one_move=2, outsped=2
    )
    b.mons["regidrago"] = B.Shown(games=1, items={"lifeorb": 1})
    book.players = {"a": a, "b": b}
    got = B.items_seen(book, dex)["regidrago"]
    assert got == {"games": 3, "shown": {"lifeorb": 1}, "read": {"choicescarf": 2}}


def test_thin_statistics_take_the_items_the_ladder_showed(dex):
    book = B.Book()
    p = B.Player("A", 3)
    p.mons["grumpig"] = B.Shown(games=3, items={"sitrusberry": 3})
    book.players = {"a": p}
    thin = SetUsage(4, {"trickroom": 1.0}, {"leftovers": 1.0}, {})
    full = SetUsage(5000, {}, {"leftovers": 1.0}, {})
    got = B.topped_up({"grumpig": thin, "incineroar": full}, book)
    assert got["grumpig"].items["sitrusberry"] == pytest.approx(3 / 7)
    assert got["grumpig"].items["leftovers"] == pytest.approx(4 / 7)
    assert got["incineroar"] is full  # not thin: as it was
