"""Issue 103: six Pokemon at preview that somebody else was seen with before."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from wpa import known_teams as KT
from wpa import set_inference as SI
from wpa import whole_sets as WS
from wpa.set_inference import FullSet, SetBook, Shown
from wpa.team_sheets import Dex

SIX = ("ant", "bee", "cat", "dog", "elk", "fox")


def one(moves, item):
    return FullSet(tuple(f"{m}move" for m in moves), item, "x")


# teammates never hold the same item, so each has its own three
USUAL = {sp: one("abcd", f"{sp}berry") for sp in SIX}
RARE = {sp: one("abce", f"{sp}scarf") for sp in SIX}
OTHER = {sp: one("abcf", f"{sp}sash") for sp in SIX}
BOOK = SetBook({sp: {USUAL[sp]: 70.0, RARE[sp]: 20.0, OTHER[sp]: 10.0} for sp in SIX})
KEEP = KT.Keep(exact=0.7, item=0.2, copied=(0.8, 0.9, 0.95, 0.98))


def teams(*sheets, keep=KEEP):
    """`sheets`: (each Pokemon's set, by how many players)."""
    made = tuple((tuple(kind[sp] for sp in SIX), n) for kind, n in sheets)
    return KT.TeamBook({SIX: KT.Known(sum(n for _s, n in made), made)}, keep)


COPIED = teams((RARE, 3))
UNSEEN = [(sp, False, Shown()) for sp in SIX]


def chance(rows, known, i=0, of=RARE):
    return SI._team(BOOK, rows, teams=known)[i].sets.get(of[SIX[i]], 0.0)


def test_a_known_team_raises_the_chance_of_its_sets():
    before, after = chance(UNSEEN, None), chance(UNSEEN, COPIED)
    assert before < 0.25 and after > 0.6
    for b in SI._team(BOOK, UNSEEN, teams=COPIED):
        assert sum(b.sets.values()) + b.unknown == pytest.approx(1)


def test_other_six_change_nothing():
    rows = [("owl", False, Shown()), *UNSEEN[1:]]
    book = SetBook({**BOOK.counts, "owl": BOOK.counts["ant"]})
    a, b = (SI._team(book, rows, teams=t) for t in (None, COPIED))
    assert [x.sets for x in a] == [x.sets for x in b]


def test_the_order_at_preview_does_not_matter():
    kinds = (RARE, USUAL, OTHER, RARE, USUAL, OTHER)
    mixed = teams(({sp: kind[sp] for sp, kind in zip(SIX, kinds)}, 4))
    back = SI._team(BOOK, UNSEEN[::-1], teams=mixed)[::-1]
    there = SI._team(BOOK, UNSEEN, teams=mixed)
    for x, y in zip(back, there):
        assert x.sets == pytest.approx(y.sets)


def test_a_set_that_the_game_contradicts_is_dropped():
    rows = [("ant", True, Shown(item="antsash")), *UNSEEN[1:]]
    got = SI._team(BOOK, rows, teams=COPIED)[0]
    assert RARE["ant"] not in got.sets and got.item("antsash") == pytest.approx(1)


def test_a_teammate_that_differs_makes_the_rest_less_sure():
    """It may be a team of their own after all."""
    against = [*((sp, True, Shown(item="focussash")) for sp in SIX[:3]), *UNSEEN[3:]]
    fits = [(sp, True, Shown(moves=("emove",))) for sp in SIX[:3]] + UNSEEN[3:]
    plain = chance(UNSEEN, COPIED, 5)
    assert chance(against, COPIED, 5) < plain < chance(fits, COPIED, 5)


def test_of_two_known_versions_the_one_that_fits_counts():
    two = teams((RARE, 5), (OTHER, 5))
    rows = [("ant", True, Shown(item="antsash")), *UNSEEN[1:]]
    assert chance(rows, two, 3, OTHER) > 3 * chance(rows, two, 3, RARE)


def test_the_same_item_counts_when_a_move_differs():
    """Copied teams often change a move and keep the item."""
    near = one("abdf", "antscarf")
    book = SetBook({**BOOK.counts, "ant": {**BOOK.counts["ant"], near: 10.0}})
    a, b = (SI._team(book, UNSEEN, teams=t)[0].sets[near] for t in (None, COPIED))
    far = OTHER["ant"]
    c, d = (SI._team(book, UNSEEN, teams=t)[0].sets[far] for t in (None, COPIED))
    assert b / a > 2 * d / c


def test_a_set_nobody_was_seen_with_keeps_a_share():
    for b in SI._team(BOOK, UNSEEN, teams=COPIED):
        assert b.unknown > 0


# --------------------------------------------------------------------------
# What is learned
# --------------------------------------------------------------------------


def brought(n, sheet, who="p"):
    return [(f"{who}{k}", SIX, sheet) for k in range(n)]


def test_copies_are_told_from_teams_of_their_own():
    """A hundred and fifty pairs of players: in the first lot nine of ten copied
    the whole team, in the second one of ten."""
    import random

    rng = random.Random(3)

    def drawn():
        kinds = rng.choices([USUAL, RARE, OTHER], [7, 2, 1], k=6)
        return tuple(kind[sp] for sp, kind in zip(SIX, kinds))

    def line(copied):
        rows = []
        for t in range(150):
            six = tuple(f"{sp}{t}" for sp in SIX)
            first = drawn()
            rows.append((f"a{t}", six, first))
            rows.append((f"b{t}", six, first if rng.random() < copied else drawn()))
        return rows

    counts = {f"{sp}{t}": BOOK.counts[sp] for sp in SIX for t in range(150)}
    often, seldom = (KT.fit(line(c), SetBook(counts)) for c in (0.9, 0.1))
    # here a set goes with its item, so the two can't be told apart
    assert often.copied[0] * (often.exact + often.item) > 0.75
    assert seldom.copied[0] * (seldom.exact + seldom.item) < 0.3
    assert often.exact + often.item < 1  # a changed set stays possible


def test_a_player_counts_once_and_no_name_is_kept(tmp_path):
    sheet = tuple(RARE[sp] for sp in SIX)
    rows = brought(2, sheet) + brought(1, sheet)  # p0 twice
    book = KT.collect(rows, KEEP)
    known = book.teams[SIX]
    assert known.players == 2 and known.sheets == ((sheet, 2),)
    path = tmp_path / "teams.json"
    KT.save(book, path)
    text = path.read_text(encoding="utf-8")
    assert "p0" not in text and "p1" not in text
    again = KT.load(path)
    assert again.teams == book.teams and again.keep == book.keep


def game(who, item="antscarf", tag="g-1"):
    """Two players with the same six; only the log's sheets matter here."""
    mon = "{sp}||{item}|x|amove,bmove,cmove,emove||||||"
    sheet = "]".join(
        mon.format(sp=sp, item=item if sp == "ant" else f"{sp}scarf") for sp in SIX
    )
    lines = [f"|player|p{k}|{w}|1|" for k, w in enumerate(who, start=1)]
    lines += [f"|showteam|p{k}|{sheet}" for k in (1, 2)]
    return tag, "\n".join(lines)


def test_rows_come_from_open_sheets():
    rows = list(KT.rows_of([game(("Ann B", "Cy"))]))
    assert [r[0] for r in rows] == ["annb", "cy"]
    assert all(r[1] == SIX for r in rows)
    assert rows[0][2][0].item == "antscarf" and len(rows[0][2]) == 6
    closed = ("g-2", "|player|p1|Ann|1|\n|player|p2|Cy|1|")
    assert list(KT.rows_of([closed])) == []


def test_the_check_counts_what_was_right():
    t = KT.Tally()
    t.add("one", {"a": 0.9, "b": 0.6, "c": 0.5}, {"a", "c"})
    assert t.right["one"] == (1, 2)
    assert t.error["one"] == (pytest.approx(0.01 + 0.36 + 0.25), 1)
    t.add("one", {}, {"d"})  # nothing was offered
    assert t.right["one"] == (1, 3) and t.error["one"][1] == 2


def test_the_check_sees_a_known_team(monkeypatch):
    from wpa import features

    monkeypatch.setattr(SI, "_shown_by_turn", lambda log, dex: {"p1": {}, "p2": {}})
    monkeypatch.setattr(features, "unit_of", lambda tag, log: (tag, 1))
    games = [game(("Ann", "Cy"))]
    dex = Dex({}, {}, {})
    got = KT.check(games, COPIED, BOOK, dex)
    assert (got.sides, got.matched) == (2, 2)
    # each side: one usual guess wrong in the item and one of four moves
    assert got.of("preview", "before", "item").right["g-1"] == (0, 12)
    assert got.of("preview", "with", "item").right["g-1"] == (12, 12)
    assert got.of("preview", "before", "move").right["g-1"] == (36, 48)
    assert "+100.0" in KT.report(got)
    assert KT.check(games, COPIED, BOOK, dex, {"cy"}).sides == 1


# --------------------------------------------------------------------------
# In the engine
# --------------------------------------------------------------------------


def test_the_bot_asks_with_the_known_teams(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(
        WS, "side_beliefs", lambda *a, teams=None: asked.append(teams) or []
    )
    path = tmp_path / "teams.json"
    KT.save(COPIED, path)
    import dataclasses

    @dataclasses.dataclass
    class T:
        whole_sets: object
        calc: object = None
        store: object = None

    with_them = WS.with_known_teams(T(WS.WholeSets(BOOK)), path)
    with_them.whole_sets.beliefs("log", "p1", 1, None)
    WS.WholeSets(BOOK).beliefs("log", "p1", 1, None)
    assert asked[0].teams == COPIED.teams and asked[1] is None


def test_clues_keep_the_known_teams(monkeypatch):
    """The ladder bot reads damage too: neither may put the other out."""
    import dataclasses

    from wpa import damage

    monkeypatch.setattr(damage, "for_format", lambda calc, fmt: "calc")

    @dataclasses.dataclass
    class T:
        whole_sets: object
        calc: object = None
        store: object = "store"

    got = WS.with_clues(T(WS.WholeSets(BOOK, teams=COPIED)), "regmd").whole_sets
    assert got.teams is COPIED and got.clues == ("calc", "store")


def test_team_preview_takes_a_known_team_and_leaves_others_alone():
    tools = SimpleNamespace(
        hidden=SimpleNamespace(), whole_sets=WS.WholeSets(BOOK, teams=COPIED)
    )
    got = WS.preview_beliefs(tools, "", SIX)
    assert got is not None
    assert max(got[0].sets, key=lambda x: got[0].sets[x]) == RARE["ant"]
    assert WS.preview_beliefs(tools, "", ("owl", *SIX[1:])) is None
    tools.whole_sets = WS.WholeSets(BOOK)
    assert WS.preview_beliefs(tools, "", SIX) is None


def test_a_turn_says_when_the_team_was_known():
    """For the games against the twin: where could it act at all? (issue 107)"""
    tools = SimpleNamespace(
        hidden=SimpleNamespace(), whole_sets=WS.WholeSets(BOOK, teams=COPIED)
    )
    assert WS.recognizes(tools, SIX)
    assert not WS.recognizes(tools, ("owl", *SIX[1:]))
    tools.hidden = None  # the sheets are open
    assert not WS.recognizes(tools, SIX)
    assert not WS.recognizes(SimpleNamespace(hidden=1), SIX)


def test_a_switch_that_is_off_by_default():
    from wpa import ladder as L
    from wpa import matches as M
    from wpa import twins as T

    assert M.parser().parse_args([]).known_teams is None
    assert L.settings(L.parser().parse_args(["--format", "regmd"])).known_teams is None
    a = M.parser().parse_args(["--known-teams", "--whole-sets", "--vs", "twin"])
    assert a.known_teams == KT.DEFAULT and M.twin_of(a).known_teams is None
    assert M._under_test(a) == "-wholesets-knownteams"
    assert "known-teams" in T.NAMES and "known-teams" not in T.SWITCHES


def test_it_needs_whole_sets(tmp_path):
    path = tmp_path / "teams.json"
    KT.save(COPIED, path)
    with pytest.raises(SystemExit, match="--whole-sets"):
        WS.with_known_teams(SimpleNamespace(whole_sets=None), path)
    with pytest.raises(SystemExit, match="known_teams build"):
        WS.with_known_teams(
            SimpleNamespace(whole_sets=WS.WholeSets(BOOK)), tmp_path / "none.json"
        )


def test_the_ladder_stops_before_the_login_without_the_file(tmp_path):
    from wpa import ladder as L

    line = ["--format", "regmd", "--known-teams", str(tmp_path / "none.json")]
    with pytest.raises(SystemExit, match="known_teams build"):
        L.check_guess_files(L.settings(L.parser().parse_args(line)))


def test_the_frozen_engine_has_the_file(tmp_path, monkeypatch):
    from wpa import baseline_manifest as BM

    path = tmp_path / "teams.json"
    path.write_text(json.dumps({}), encoding="utf-8")
    got = BM.snapshot({"known_teams": str(path)}, inputs=())
    assert str(path) in got["inputs"]
