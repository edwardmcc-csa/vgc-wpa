"""Issue 10: complete sets believed together, and what the game shows of them."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from wpa.set_inference import (
    Choice,
    FullSet,
    SetBook,
    Shown,
    believe,
    learn,
    load,
    save,
    score_games,
    sheet_guess,
    side_beliefs,
)
from wpa.team_sheets import Dex

ROOT = Path(__file__).resolve().parent.parent
BAND = FullSet(
    ("closecombat", "fakeout", "flareblitz", "uturn"), "choiceband", "blaze", "adamant"
)
VEST = FullSet(
    ("closecombat", "fakeout", "flareblitz", "knockoff"),
    "assaultvest",
    "blaze",
    "careful",
)
BULK = FullSet(
    ("closecombat", "partingshot", "protect", "willowisp"),
    "sitrusberry",
    "blaze",
    "careful",
)


def book(**counts) -> SetBook:
    sets = {"band": BAND, "vest": VEST, "bulk": BULK}
    return SetBook({"cat": {sets[k]: float(n) for k, n in counts.items()}})


def test_a_reveal_moves_the_whole_set_and_not_one_part():
    b = book(band=50, vest=50, bulk=100)
    before, after = believe(b, "cat"), believe(b, "cat", Shown(moves=("partingshot",)))
    assert before.move("willowisp") < 0.6
    # the item was never shown: it comes with the move
    assert after.item("sitrusberry") > 0.9 and after.move("willowisp") > 0.9
    assert after.item("choiceband") < 0.05


def test_chances_add_up_and_a_set_has_four_moves():
    got = believe(book(band=5, vest=3, bulk=1), "cat", Shown(moves=("fakeout",)))
    assert math.isclose(sum(got.items().values()), 1.0)
    assert math.isclose(sum(got.moves().values()), 4.0, abs_tol=1e-6)
    assert got.move("fakeout") == pytest.approx(1.0)


def test_a_set_nobody_was_seen_with_stays_possible():
    b = book(band=5, vest=3, bulk=1)
    got = believe(b, "cat", Shown(moves=("partingshot", "uturn")))  # no known set
    assert got.move("partingshot") == got.move("uturn") == pytest.approx(1.0)
    assert got.unknown == pytest.approx(1.0)
    odd = believe(b, "cat", Shown(moves=("surf",)))  # a move nobody was seen with
    assert odd.move("surf") == pytest.approx(1.0)


def test_an_unknown_species_says_nothing_rather_than_guess():
    got = believe(SetBook({}), "missingno", Shown(moves=("surf",), item="leftovers"))
    assert got.sets == {} and got.unknown == 1.0
    assert got.moves() == {"surf": 1.0} and got.items() == {"leftovers": 1.0}


def test_a_second_move_without_leaving_rules_out_a_choice_item():
    b = book(band=60, vest=40)
    same = [Choice("closecombat", ""), Choice("closecombat", "closecombat")]
    other = [Choice("closecombat", ""), Choice("flareblitz", "closecombat")]
    start = believe(b, "cat").item("choiceband")
    assert believe(b, "cat", Shown(choices=tuple(same))).item("choiceband") > start
    assert believe(b, "cat", Shown(choices=tuple(other))).item("choiceband") < 0.1


def test_a_move_people_would_have_used_by_now_becomes_less_likely():
    b = book(vest=50, bulk=50)
    b.pull = {"cat": {"fakeout|first": 9.0, "closecombat|first": 1.0}}
    got = believe(
        b,
        "cat",
        Shown(moves=("closecombat",), choices=(Choice("closecombat", "", first=True),)),
    )
    assert got.move("fakeout") < believe(b, "cat", Shown(moves=("closecombat",))).move(
        "fakeout"
    )


def test_no_two_teammates_hold_the_same_item():
    b = book(band=60, vest=40)
    assert believe(b, "cat", taken={"choiceband"}).item("choiceband") == 0
    # and a teammate that very likely holds it makes it unlikely
    assert believe(b, "cat", taken={"choiceband": 0.9}).item("choiceband") < 0.2


def test_likelihoods_from_damage_or_speed_weigh_whole_sets():
    b = book(band=50, vest=50)
    got = believe(b, "cat", evidence=[lambda s: 0.9 if s.item == "choiceband" else 0.1])
    assert got.item("choiceband") > 0.8 and got.move("uturn") > 0.7
    # evidence that nothing explains changes nothing
    assert (
        believe(b, "cat", evidence=[lambda s: 0.0]).items() == believe(b, "cat").items()
    )


SHEET = (
    "|showteam|{r}|Cat||{item}|Blaze|{moves}|Adamant|||||50|]"
    "Dog||Leftovers|Intimidate|Protect,Bite,Crunch,Snarl|Jolly|||||50|"
)


def game(
    turns, item="ChoiceBand", moves="CloseCombat,FakeOut,FlareBlitz,Uturn", name="Ann"
):
    out = [f"|player|p1|{name}|1|", "|player|p2|Bob|2|"]
    out += ["|tier|[Gen 9 Champions] VGC 2026 Reg M-D (Bo3)"]
    out += [SHEET.format(r=r, item=item, moves=moves) for r in ("p1", "p2")]
    out += [
        "|start",
        "|switch|p1a: Cat|Cat, L50|100/100",
        "|switch|p2a: Cat|Cat, L50|100/100",
    ]
    for k, lines in enumerate(turns, start=1):
        out += [f"|turn|{k}", *lines, "|", "|upkeep"]
    return "\n".join([*out, f"|win|{name}"])


DEX = Dex(
    {},
    {
        m: {"target": "normal", "category": "Physical"}
        for m in ("closecombat", "flareblitz")
    },
    {},
)


def test_the_book_counts_a_players_team_once_and_keeps_no_name(tmp_path):
    g = game([["|move|p1a: Cat|Close Combat|p2a: Cat"]])
    b = learn([("g-1", g), ("g-2", g), ("g-3", g.replace("Ann", "Cy"))], DEX)
    (cat,) = [b.counts["cat"]]
    assert list(cat) == [BAND] and cat[BAND] == 3  # Ann, Bob and Cy: once each
    save(b, tmp_path / "sets.json")
    text = (tmp_path / "sets.json").read_text(encoding="utf-8")
    assert "Ann" not in text and "Bob" not in text and "ann" not in json.loads(text)
    assert load(tmp_path / "sets.json").counts == b.counts


def test_a_belief_never_reads_what_the_log_has_not_shown():
    turns = [
        ["|move|p2a: Cat|Close Combat|p1a: Cat"],
        ["|move|p2a: Cat|Close Combat|p1a: Cat"],
    ]
    b = book(band=5, vest=5, bulk=5)
    one = game(turns)
    other = game(
        turns, item="AssaultVest", moves="CloseCombat,KnockOff,FakeOut,FlareBlitz"
    )
    # the same game with another hidden set, and with another future
    later = game([*turns, ["|move|p2a: Cat|Flare Blitz|p1a: Cat"]])
    a, c, d = (side_beliefs(x, "p1", 2, b, DEX)[0] for x in (one, other, later))
    assert a.items() == c.items() == d.items() and a.moves() == c.moves() == d.moves()


def test_the_likeliest_sheet_is_one_whole_set():
    got = sheet_guess([believe(book(band=60, bulk=40), "cat")])
    assert (set(got[0].moves), got[0].item) == (set(BAND.moves), "choiceband")
    assert got[0].nature == "adamant" and got[0].position == 1


def test_scoring_asks_only_about_what_is_still_hidden():
    g = game(
        [
            ["|move|p2a: Cat|Close Combat|p1a: Cat"],
            ["|move|p2a: Cat|Close Combat|p1a: Cat"],
        ]
    )
    got = score_games([("g-1", g)], book(band=5, vest=5), DEX)
    rows = [r for r in got["joint"].rows if r.who[2] == "p2"]
    assert rows and all(r.move != "closecombat" for r in rows if r.turn == 2 and r.move)
    assert {r.cluster for r in rows} == {"g-1"}


def test_a_hit_harder_than_the_other_sets_allow_points_to_the_item():
    """Real rolls: Close Combat from a Choice Band takes 60 to 70 here, from an
    Assault Vest 40 to 47; the log shows a hit of 65."""
    from wpa.set_inference import hit_likelihood

    rolls = {"choiceband": list(range(60, 76)), "assaultvest": list(range(40, 56))}
    likely = hit_likelihood(100, 35, False, lambda s: [(1.0, rolls[s.item], 100)])
    got = believe(book(band=50, vest=50), "cat", evidence=[likely])
    assert got.item("choiceband") > 0.9
    # a calculator with no answer says nothing (it was 1.0, a perfect fit: issue 131)
    silent = hit_likelihood(100, 35, False, lambda s: [])
    assert silent(BAND) is None and silent(VEST) is None


def test_a_knockout_is_as_likely_as_the_sets_that_have_it():
    from wpa.set_inference import knockout_chance

    # Knock Off, which only the vest set has, always knocks out; nothing else does
    hits = {"knockoff": 1.0}
    b = book(band=60, vest=40)
    got = knockout_chance(believe(b, "cat"), lambda s, m: hits.get(m, 0.0))
    assert 0.3 < got < 0.5
    sure = knockout_chance(
        believe(b, "cat", Shown(moves=("knockoff",))), lambda s, m: hits.get(m, 0.0)
    )
    assert sure > 0.95
    assert knockout_chance(believe(b, "cat"), lambda s, m: 0.0) == 0.0


def test_the_commands_build_and_show(tmp_path, capsys, monkeypatch):
    from wpa import set_inference as I

    monkeypatch.setattr(I, "_dex", lambda a: DEX)
    logs = tmp_path / "logs"
    logs.mkdir()
    g = game([["|move|p2a: Cat|Close Combat|p1a: Cat"], []])
    line = json.dumps({"id": "g-1", "uploadtime": 1, "log": g})
    (logs / "logs_x.jsonl").write_text(line + "\n", encoding="utf-8")
    out = tmp_path / "sets.json"
    I.main(["build", "--logs", str(logs), "--out", str(out)])
    assert "1 game" in capsys.readouterr().out
    (tmp_path / "g.json").write_text(json.dumps({"log": g}), encoding="utf-8")
    args = ["show", str(tmp_path / "g.json"), "--player", "ann", "--turn", "2"]
    I.main([*args, "--book", str(out), "--fast"])
    said = capsys.readouterr().out
    assert "Cat" in said and "closecombat (shown)" in said and "choiceband 99%" in said
    with pytest.raises(SystemExit, match="not in this game"):
        I.main([*args[:3], "zed", *args[4:], "--book", str(out), "--fast"])
    with pytest.raises(SystemExit, match="build it first"):
        I.main([*args, "--book", str(tmp_path / "none.json"), "--fast"])


def test_only_training_games_are_learned_from_when_the_splits_are_given(tmp_path):
    from wpa.set_inference import read_logs

    logs = {f"g-{k}": [100 + k, f"log {k}"] for k in range(4)}
    (tmp_path / "logs_x.json").write_text(json.dumps(logs), encoding="utf-8")
    splits = {"games": {"g-0": "train", "g-1": "test", "g-2": "val"}}
    (tmp_path / "splits.json").write_text(json.dumps(splits), encoding="utf-8")
    assert len(read_logs([tmp_path])) == 4
    got = read_logs([tmp_path], splits=tmp_path / "splits.json")
    assert [tag for tag, _log in got] == ["g-0"]  # g-3 is in no split: left out too


@pytest.mark.skipif(
    not (ROOT / "pokemon-showdown-md" / "dist").exists()
    or not (ROOT / "damage-calc-md" / "calc" / "dist").exists(),
    reason="needs Reg M-D's rules and calculator, built",
)
def test_real_damage_moves_a_real_belief_and_reads_nothing_later():
    from wpa.damage import Calc, for_format
    from wpa.durations import FORMAT_MODS, showdown_for
    from wpa.set_inference import _shown_by_turn, battle_evidence
    from wpa.spreads import UsageStore
    from wpa.team_sheets import load_dex

    name = "gen9championsvgc2026regmdbo3-2723672443"
    path = ROOT / "tests" / "fixtures" / "md_games" / f"{name}.json"
    log = json.loads(path.read_text("utf-8"))["log"]
    dex = load_dex(
        showdown_for("regmd", ROOT / "pokemon-showdown"), FORMAT_MODS["regmd"]
    )
    calc, store = for_format(Calc(), "regmd"), UsageStore("no such folder")
    b = learn([(name, log)], dex)
    # every Pokemon could also hold an item that nobody in this game has
    for sets in b.counts.values():
        for s in list(sets):
            sets[FullSet(s.moves, "choiceband", s.ability, s.nature)] = 1.0

    def at(turn: int, text: str):
        ask = battle_evidence(name, text, dex, calc, store)
        rows = _shown_by_turn(text, dex)["p2"][turn]
        got = side_beliefs(text, "p2", turn, b, dex, ask("p2", turn, rows))
        return [x.items() for x in got]

    plain = [x.items() for x in side_beliefs(log, "p2", 7, b, dex)]
    assert at(7, log) != plain
    cut = log[: log.index("|turn|8")]
    assert at(7, cut) == at(7, log)
