"""Issue 131: the item read from damage and turn order, in the bot's own guess."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from wpa import set_inference as SI
from wpa import whole_sets as WS
from wpa.set_inference import (
    FullSet,
    SeenHit,
    SetBook,
    believe,
    hit_likelihood,
    hits_together,
)

ROOT = Path(__file__).resolve().parents[1]
NAME = "gen9championsvgc2026regmdbo3-2723672443"
BAND = FullSet(("closecombat", "ironhead", "knockoff", "uturn"), "choiceband", "x")
VEST = FullSet(("closecombat", "ironhead", "knockoff", "uturn"), "assaultvest", "x")
BOTH = SetBook({"cat": {BAND: 50.0, VEST: 50.0}})

# --------------------------------------------------------------------------
# Unknown stat points
# --------------------------------------------------------------------------


def seen(before, after, by_item):
    """One hit: `by_item` has the lowest and highest damage in percent."""
    return SeenHit(
        before,
        after,
        after == 0,
        lambda s: (
            [(1.0, list(range(*by_item[s.item])), 100)] if s.item in by_item else []
        ),
    )


NORMAL = {"choiceband": (60, 76), "assaultvest": (40, 56)}


def test_a_hit_a_little_outside_the_rolls_still_counts():
    """Their stat points are a guess: 38 where the rolls say 40 to 55 is no proof."""
    likely = hits_together([seen(100, 62, NORMAL)])
    assert likely(VEST) > 5 * likely(BAND) > 0.0
    assert believe(BOTH, "cat", evidence=[likely]).item("assaultvest") > 0.8


def test_a_clear_hit_tells_the_items_apart():
    likely = hits_together([seen(100, 32, NORMAL)])
    assert believe(BOTH, "cat", evidence=[likely]).item("choiceband") > 0.8


def test_the_same_doubt_does_not_count_again_with_every_hit():
    """A Pokemon a little bulkier than usual takes a little less from every hit.
    Three such hits are hardly more of a sign than one."""
    plain = FullSet(VEST.moves, "leftovers", "x")
    cat = SetBook({"cat": {plain: 50.0, VEST: 50.0}})
    # usual: 30 to 35; with a vest 20 to 23; every hit takes 27
    hit = seen(100, 73, {"leftovers": (30, 36), "assaultvest": (20, 24)})
    one, three = (
        believe(cat, "cat", evidence=[hits_together([hit] * n)]).item("assaultvest")
        for n in (1, 3)
    )
    alone = believe(cat, "cat", evidence=[hits_together([hit])] * 3)
    assert abs(three - 0.5) < abs(alone.item("assaultvest") - 0.5)
    assert one < 0.5 and three < 0.5


def test_a_knock_out_is_as_likely_as_the_damage_that_makes_it():
    far = {"choiceband": (60, 76), "assaultvest": (20, 30)}
    likely = hits_together([seen(45, 0, far)])
    assert likely(BAND) > 0.9 and likely(VEST) < 0.05


def test_an_item_the_calculator_does_not_know_is_no_perfect_fit():
    """It counted as certain (1.0) next to real chances of a few percent, so any
    unknown item beat the Assault Vest after one hit."""
    odd = FullSet(VEST.moves, "berserkgene", "x")
    cat = SetBook({"cat": {odd: 10.0, VEST: 45.0, BAND: 45.0}})
    before = believe(cat, "cat")
    hit = seen(100, 53, NORMAL)  # right in the middle of the vest's rolls
    for likely in (hits_together([hit]), hit_likelihood(100, 53, False, hit.rolls)):
        assert likely(odd) is None
        got = believe(cat, "cat", evidence=[likely])
        assert got.item("berserkgene") == pytest.approx(before.item("berserkgene"))
        assert got.item("assaultvest") > 0.8


def test_a_hit_the_calculator_cannot_say_anything_about_changes_nothing():
    silent = hits_together([seen(100, 35, {})])
    assert silent(BAND) is None
    got = believe(BOTH, "cat", evidence=[silent])
    assert got.item("choiceband") == pytest.approx(got.item("assaultvest"))


# --------------------------------------------------------------------------
# The bot's own guess
# --------------------------------------------------------------------------


def test_the_bots_guess_asks_for_the_clues_only_when_told_to(monkeypatch):
    asked = []

    def evidence(tag, log, dex, calc, store, **kw):
        asked.append((tag, calc, store, kw))
        return lambda viewer, turn, rows: {0: [lambda s: float(s.item != "choiceband")]}

    monkeypatch.setattr(SI, "battle_evidence", evidence)
    rows = {"p1": {3: [("cat", True, SI.Shown())]}, "p2": {}}
    monkeypatch.setattr(SI, "_shown_by_turn", lambda log, dex: rows)
    tools = SimpleNamespace(hidden=object(), whole_sets=WS.WholeSets(BOTH))
    got = WS.beliefs_for(tools, "log", "p1", 3, None, tag="t-1")
    assert not asked and got[0].item("choiceband") == pytest.approx(
        got[0].item("assaultvest")
    )
    tools.whole_sets = WS.WholeSets(BOTH, clues=("calc", "store"))
    got = WS.beliefs_for(tools, "log", "p1", 3, None, tag="t-1")
    assert got[0].item("assaultvest") > 0.9
    # stat points aren't known, so the bot always allows for that
    assert asked == [("t-1", "calc", "store", {"guessed": True})]
    # asked again for the same turn (the bot does): no second look at the log
    WS.beliefs_for(tools, "log", "p1", 3, None, tag="t-1")
    assert len(asked) == 1
    WS.beliefs_for(tools, "log and more", "p1", 3, None, tag="t-1")
    assert len(asked) == 2


def test_the_switch_is_off_by_default_and_the_twin_can_differ_in_it():
    from wpa import ladder as L
    from wpa import matches as M
    from wpa import twins as T

    assert M.parser().parse_args([]).damage_clues is False
    assert L.parser().parse_args([]).damage_clues is False
    a = M.parser().parse_args(["--damage-clues", "--whole-sets", "--vs", "twin"])
    assert a.damage_clues and not M.twin_of(a).damage_clues
    assert M._under_test(a) == "-wholesets-clues"
    a.theirs = "--whole-sets --damage-clues"
    assert M.twin_of(a).damage_clues
    assert "damage-clues" in T.NAMES and "damage-clues" not in T.SWITCHES


def test_the_clues_need_the_whole_sets():
    from wpa.whole_sets import with_clues

    tools = SimpleNamespace(whole_sets=None, hidden=object(), calc=None, store=None)
    with pytest.raises(SystemExit, match="--whole-sets"):
        with_clues(tools, "regmd")


# --------------------------------------------------------------------------
# A real game
# --------------------------------------------------------------------------

BUILT = (ROOT / "pokemon-showdown-md" / "dist").exists() and (
    ROOT / "damage-calc-md" / "calc" / "dist"
).exists()
real = pytest.mark.skipif(not BUILT, reason="needs Reg M-D's rules, built")


@pytest.fixture(scope="module")
def md():
    from wpa.damage import Calc, for_format
    from wpa.durations import FORMAT_MODS, showdown_for
    from wpa.spreads import UsageStore
    from wpa.team_sheets import load_dex

    path = ROOT / "tests" / "fixtures" / "md_games" / f"{NAME}.json"
    log = json.loads(path.read_text("utf-8"))["log"]
    dex = load_dex(
        showdown_for("regmd", ROOT / "pokemon-showdown"), FORMAT_MODS["regmd"]
    )
    return SimpleNamespace(
        log=log,
        dex=dex,
        calc=for_format(Calc(), "regmd"),
        store=UsageStore("no such folder"),
    )


def hidden(log, role):
    """The game as `role` saw it on the ladder: of the other side only the species."""
    out = []
    for x in log.split("\n"):
        p = x.split("|", 3)
        if x.startswith("|showteam|") and p[2] != role:
            mons = [m.split("|") for m in p[3].split("]")]
            blank = [
                "|".join([m[0], m[1], *[""] * 5, *m[7:8], "", "", *m[10:]])
                for m in mons
            ]
            x = f"|showteam|{p[2]}|" + "]".join(blank)
        out.append(x)
    return "\n".join(out)


@real
def test_an_item_counts_in_the_damage_when_the_sheet_is_hidden(md):
    """The guessed item was taken as "not held", so no item ever fitted better."""
    from wpa.spreads import events_from_log

    text = hidden(md.log, "p2")
    hits, _orders = events_from_log(text, md.dex)
    assert hits and all("gone" in h.att_state for h in hits)
    book = SI.learn([(NAME, md.log)], md.dex)
    for sets in book.counts.values():
        for s in list(sets):
            sets[FullSet(s.moves, "choiceband", s.ability, s.nature)] = 1.0
    turn = max(SI._shown_by_turn(text, md.dex)["p2"])
    rows = SI._shown_by_turn(text, md.dex)["p2"][turn]
    ask = SI.battle_evidence(NAME, text, md.dex, md.calc, md.store, guessed=True)
    told = 0
    for i, likely in ask("p2", turn, rows).items():
        sets = book.counts[rows[i][0]]
        for one in likely:
            told += len({round(one(s), 6) for s in sets}) > 1
    assert told >= 3


@real
def test_an_item_that_was_seen_to_go_is_not_held_any_more(md):
    from wpa.spreads import events_from_log

    a = "|move|p1a: X|Tackle|p2a: Y\n|-damage|p2a: Y|50/100"
    head = "|showteam|p1|X|||||||M|||50|\n|showteam|p2|Y|||||||M|||50|\n"
    head += "|start\n|switch|p1a: X|X, L50, M|100/100\n|switch|p2a: Y|Y, L50, M|100/100"
    text = f"{head}\n|turn|1\n|\n{a}\n|-enditem|p2a: Y|Sitrus Berry|[eat]\n|upkeep\n"
    text += f"|turn|2\n|\n{a.replace('50/', '20/')}\n|upkeep\n|turn|3"
    hits, _ = events_from_log(text, None)
    assert [h.def_state["gone"] for h in hits] == [False, True]


@real
def test_nothing_from_the_turn_itself_is_read(md):
    """Line numbers were counted in two ways, so a whole game gave away the first
    lines of the turn."""
    for turn in range(2, 9):
        cut = md.log.split(f"|turn|{turn}\n")[0] + f"|turn|{turn}\n"
        rows = SI._shown_by_turn(cut, md.dex)["p2"].get(turn)
        if rows is None:
            continue
        seen = [
            {
                i: len(v)
                for i, v in SI.battle_evidence(NAME, t, md.dex, md.calc, md.store)(
                    "p2", turn, rows
                ).items()
            }
            for t in (cut, md.log)
        ]
        assert seen[0] == seen[1], turn


@real
def test_a_pokemon_that_mega_evolved_holds_its_stone_with_a_hidden_sheet_too(md):
    """The board has no item for a hidden sheet, so the stone was forgotten."""
    from wpa.choices import turns

    seen = 0
    for role in ("p1", "p2"):
        text = hidden(md.log, role)
        shown = SI._shown_by_turn(text, md.dex)[role]
        for t in turns(text, md.dex):
            if t.role != role:
                continue
            for m, row in zip(t.theirs, shown[t.turn]):
                if m.get("mega"):
                    seen += 1
                    assert row[2].item.endswith(("ite", "itex", "itey", "itez"))
    assert seen


@real
def test_the_bots_own_stat_points_are_known_so_there_is_less_doubt(md, monkeypatch):
    used = []
    plain = SI.hits_together
    monkeypatch.setattr(
        SI, "hits_together", lambda h, off: used.append(off) or plain(h, off)
    )

    def ask(text):
        used.clear()
        turn = max(SI._shown_by_turn(text, md.dex)["p2"])
        rows = SI._shown_by_turn(text, md.dex)["p2"][turn]
        SI.battle_evidence(NAME, text, md.dex, md.calc, md.store, guessed=True)(
            "p2", turn, rows
        )
        return set(used)

    text = hidden(md.log, "p2")
    assert ask(text) == {SI.OFF}
    lines = []
    for x in text.split("\n"):
        if x.startswith("|showteam|p2|"):
            mons = [m.split("|") for m in x.split("|", 3)[3].split("]")]
            own = "]".join("|".join([*m[:6], "2,32,0,0,0,32", *m[7:]]) for m in mons)
            x = f"|showteam|p2|{own}"
        lines.append(x)
    assert ask("\n".join(lines)) == {SI.OFF_ONE} and SI.OFF_ONE < SI.OFF
