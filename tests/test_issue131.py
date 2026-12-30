"""Issue 131: the item read from damage and turn order, in the bot's own guess."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from wpa import set_inference as SI
from wpa import whole_sets as WS
from wpa.set_inference import FullSet, SetBook, believe, hit_likelihood

ROOT = Path(__file__).resolve().parents[1]
NAME = "gen9championsvgc2026regmdbo3-2723672443"
BAND = FullSet(("closecombat", "ironhead", "knockoff", "uturn"), "choiceband", "x")
VEST = FullSet(("closecombat", "ironhead", "knockoff", "uturn"), "assaultvest", "x")
BOTH = SetBook({"cat": {BAND: 50.0, VEST: 50.0}})

# --------------------------------------------------------------------------
# Unknown stat points
# --------------------------------------------------------------------------


def rolls(lo, hi):
    return [(1.0, list(range(lo, hi)), 100)]


def test_a_hit_a_little_outside_the_rolls_still_counts_with_slack():
    """The stat points are a guess: 39 where the rolls say 40 to 55 is no proof."""
    near = {"choiceband": rolls(60, 76), "assaultvest": rolls(40, 56)}
    exact = hit_likelihood(100, 61, False, lambda s: near[s.item])
    assert exact(VEST) == exact(BAND) == 0.0
    slack = hit_likelihood(100, 61, False, lambda s: near[s.item], slack=0.1)
    assert slack(VEST) > 5 * slack(BAND) > 0.0
    assert believe(BOTH, "cat", evidence=[slack]).item("assaultvest") > 0.8


def test_a_clear_hit_still_tells_the_items_apart_with_slack():
    far = {"choiceband": rolls(60, 76), "assaultvest": rolls(40, 56)}
    likely = hit_likelihood(100, 33, False, lambda s: far[s.item], slack=0.1)
    assert believe(BOTH, "cat", evidence=[likely]).item("choiceband") > 0.9


def test_a_knock_out_with_slack_is_as_likely_as_the_damage_that_makes_it():
    far = {"choiceband": rolls(60, 76), "assaultvest": rolls(30, 40)}
    likely = hit_likelihood(55, 0, True, lambda s: far[s.item], slack=0.1)
    assert likely(BAND) > 0.95 and likely(VEST) < 0.05


def test_a_calculator_without_an_answer_says_nothing_with_slack():
    silent = hit_likelihood(100, 35, False, lambda s: [], slack=0.1)
    assert silent(BAND) == silent(VEST) == 1.0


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
    assert asked == [("t-1", "calc", "store", {"slack": SI.SLACK})]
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
    ask = SI.battle_evidence(NAME, text, md.dex, md.calc, md.store, slack=0.1)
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
