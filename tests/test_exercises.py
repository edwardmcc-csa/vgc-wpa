"""Issue 16: blind exercises from a player's own games, with nothing from later on."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from wpa import exercises as E
from wpa import replay as RP
from wpa.durations import built

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/md_games/gen9championsvgc2026regmdbo3-2723356241.json"
pytestmark = pytest.mark.skipif(
    not built("regmd", ROOT / "pokemon-showdown"),
    reason="needs the simulator's data for the current rules",
)
GAME = FIXTURE.stem
DID = "Alcremie Entrainment → Regigigas (ally); Regigigas Drain Punch → Kingambit"


def text():
    return FIXTURE.read_text(encoding="utf-8")


def player():
    log = json.loads(text())["log"]
    return next(x.split("|")[3] for x in log.split("\n") if x.startswith("|player|p1|"))


def advice(choices=None, turn=2, **change):
    choices = choices or [
        ("Regigigas Protect; Alcremie switch to Rillaboom", 0.67, 0.01),
        ("Regigigas Protect; Alcremie Protect", 0.65, 0.02),
        ("Regigigas Drain Punch → Rotom-Heat; Alcremie Protect", 0.60, 0.05),
        (DID, 0.55, 0.20),
        ("Regigigas Thunder Punch → Rotom-Heat; Alcremie Protect", 0.50, 0.10),
        ("Regigigas switch to Rillaboom; Alcremie Protect", 0.40, 0.08),
        ("Regigigas Drain Punch → Rotom-Heat; Alcremie Yawn → Kingambit", 0.30, 0.0),
    ]
    return {
        "schema": "vgc-engine-1",
        "kind": "advice",
        "status": "complete",
        "game": GAME,
        "engine": {"models": "m1"},
        "result": {
            "turn": turn,
            "side": "p1",
            "win_chance": 0.66,
            "after_a_typical_choice": 0.48,
            "their_sheet_hidden": False,
            "note": "",
            "choices_the_rules_allow": 118,
            "choices": [
                {"choice": c, "win_chance": v, "how_often_chosen": p}
                for c, v, p in choices
            ],
            "their_replies": [
                {"choice": "Kingambit Kowtow Cleave → Regigigas", "chance": 0.2}
            ],
            **change,
        },
    }


def test_the_position_is_what_the_player_saw():
    p = E.puzzle(text(), player(), advice())["prompt"]
    assert p["turn"] == 2
    you = {m["name"]: m for m in p["you"]}
    assert set(you) == {"Regigigas", "Alcremie", "Latias", "Rillaboom"}  # brought
    assert you["Regigigas"]["where"] == "in play" and you["Regigigas"]["hp"] == 70
    assert you["Latias"]["where"] == "on your bench"
    assert "Protect" in you["Regigigas"]["moves"]
    assert "U-turn" in you["Rillaboom"]["moves"]
    they = {m["name"]: m for m in p["they"]}
    assert they["Kingambit"]["where"] == "in play"
    # four of theirs have not been seen: which came is not known at this point
    assert they["Dondozo"]["where"] == "not seen yet"
    assert any("Rotom-Heat Overheat" in x for x in p["before"])


def test_nothing_from_later_in_the_game_is_in_the_exercise():
    raw = json.loads(text())
    log = raw["log"]
    whole = E.puzzle(text(), player(), advice())
    # another future after the same start: the exercise is the same
    at = log.index("|turn|2")
    for rest in ("|turn|2\n|\n|upkeep\n|turn|3\n|\n|win|somebody else", "|turn|2\n"):
        other = json.dumps({**raw, "log": log[:at] + rest})
        got = E.prompt(other, player(), 2, four=[0, 1, 3, 5])
        assert got == {k: v for k, v in whole["prompt"].items() if k != "options"}
    shown = json.dumps(whole["prompt"], ensure_ascii=False)
    assert GAME not in shown and player() not in shown
    assert not re.search(r"\b(win|wins|won|lost|best|better)\b", shown, re.I)
    assert "%" not in shown
    assert not re.search(r"\d\.\d", shown)  # no estimate


def test_the_choices_do_not_give_the_answer_away():
    got = E.puzzle(text(), player(), advice())
    options, answer = got["prompt"]["options"], got["answer"]
    assert 4 <= len(options) <= E.OPTIONS and len(set(options)) == len(options)
    good = [o for o in options if answer["choices"][o]["accepted"]]
    # more than one can be right: the best, and those within 3 points of it
    assert set(good) == {
        "Regigigas Protect; Alcremie switch to Rillaboom",
        "Regigigas Protect; Alcremie Protect",
    }
    assert DID in options and answer["did"] == DID
    # the same exercise is made the same way again, and the best is not always first
    assert got == E.puzzle(text(), player(), advice())
    firsts = set()
    for n in range(12):
        lines = advice()["result"]["choices"]
        choices = [(c["choice"], c["win_chance"], n * 1e-6) for c in lines]
        firsts.add(E.pick_options(choices, DID, seed=str(n))[0])
    assert len(firsts) > 2


def test_what_the_player_did_is_found_whatever_the_order():
    a, b = DID.split("; ")
    choices = [
        ("Regigigas Protect; Alcremie Protect", 0.7, 0.1),
        (f"{b}; {a}", 0.5, 0.1),
        ("Regigigas Protect; Alcremie Yawn → Kingambit", 0.4, 0.1),
        ("Regigigas switch to Rillaboom; Alcremie Protect", 0.4, 0.1),
    ]
    got = E.puzzle(text(), player(), advice(choices))
    assert got["answer"]["did"] == f"{b}; {a}"
    assert got["answer"]["choices"][f"{b}; {a}"]["behind"] == pytest.approx(0.2)


@pytest.mark.parametrize(
    "values, why",
    [([0.60, 0.59, 0.58, 0.58], "about as good"), ([0.60, 0.40], "too few")],
)
def test_a_position_with_no_lesson_makes_no_exercise(values, why):
    choices = [
        (f"Regigigas Protect; Alcremie move {i}", v, 0.1) for i, v in enumerate(values)
    ]
    with pytest.raises(E.ExerciseError, match=why):
        E.puzzle(text(), player(), advice(choices))


def test_answers_that_do_not_fit():
    with pytest.raises(E.ExerciseError, match="another game"):
        E.puzzle(text(), player(), {**advice(), "game": "x"})
    with pytest.raises(E.ExerciseError, match="not finished"):
        E.puzzle(text(), player(), {**advice(), "status": "failed"})
    with pytest.raises(E.ExerciseError, match="other side"):
        E.puzzle(text(), player(), advice(side="p2"))


def test_the_explanation():
    a = E.puzzle(text(), player(), advice())["answer"]
    assert a["best"] == "Regigigas Protect; Alcremie switch to Rillaboom"
    assert a["game"] == GAME and a["turn"] == 2
    assert a["replies"][0]["text"] == "Kingambit Kowtow Cleave → Regigigas"
    # what was different about the choice made then
    assert a["choices"][DID]["behind"] == pytest.approx(0.12)
    assert a["choices"]["Regigigas Protect; Alcremie Protect"][
        "behind"
    ] == pytest.approx(0.02)


def record(turn, vs_best, **change):
    return {"kind": "turn", "role": "p1", "turn": turn, "vs_best": vs_best, **change}


def test_which_turns_become_exercises():
    records = [
        record(1, -0.01),
        record(2, -0.20),
        record(3, -0.40),
        record(4, 0.0),
        record(5, -0.35, partial=["ability:illusion"]),
        record(6, None),
        record(7, -0.10),
        record(8, -0.5, kind="replacement"),
        record(9, -0.9, role="p2"),
        record(10, -0.02),
    ]
    # two mistakes for one good choice, or "it was wrong" would be the answer
    assert E.turns_for(records, "p1", 3) == [2, 3, 10]
    assert E.turns_for(records, "p1", 6) == [2, 3, 4, 7, 10]
    assert E.turns_for([record(1, None)], "p1", 3) == []


def test_the_days_between_tries_are_those_of_the_grader():
    assert E.days_between() == {"wrong": 1, "right": [2, 4, 8, 16, 30]}


def test_the_page_holds_everything_and_fetches_nothing(tmp_path):
    p = E.puzzle(text(), player(), advice())
    p["answer"]["best"] += "</script><b>"
    E.keep(p, tmp_path)
    page = E.build(tmp_path).read_text(encoding="utf-8")
    assert page.count("</script><b>") == 0
    data = re.search(r'<script id="exercises"[^>]*>(.*?)</script>', page, re.S)
    assert data
    held = json.loads(data[1])
    assert held["exercises"][0]["prompt"] == p["prompt"]
    assert held["days"] == E.days_between()
    assert not re.search(r'(src|href)="(?!https://replay\.)', page)


def test_the_page_by_itself_shows_the_public_example():
    page = (ROOT / "practice/index.html").read_text(encoding="utf-8")
    held = json.loads(
        re.search(r'<script id="exercises"[^>]*>(.*?)</script>', page, re.S)[1]
    )
    assert held["days"] == E.days_between()
    (one,) = held["exercises"]
    now = E.prompt(text(), player(), 2, four=[0, 1, 3, 5])
    assert {k: v for k, v in one["prompt"].items() if k != "options"} == now
    assert player() not in page


def test_the_command(tmp_path, capsys):
    adv = tmp_path / "advice.json"
    adv.write_text(json.dumps(advice()), encoding="utf-8")
    out = tmp_path / "kept"
    args = [str(FIXTURE), "--player", player(), "--advice", str(adv), "--out", str(out)]
    E.main([*args, "--no-open"])
    assert "1 exercise" in capsys.readouterr().out
    assert (out / "practice.html").exists() and len(list(out.glob("*.json"))) == 1
    with pytest.raises(SystemExit, match="Not made"):
        E.main([str(FIXTURE), "--player", "nobody", "--advice", str(adv), "--no-open"])


def test_the_file_to_double_click():
    raw = (ROOT / "practice/make_exercises.cmd").read_bytes()
    assert raw.count(b"\n") == raw.count(b"\r\n") and b"-m wpa.exercises" in raw


def test_the_reader_leaves_the_game_alone():
    before = RP.from_text(text(), "local.log")
    E.puzzle(text(), player(), advice())
    assert RP.from_text(text(), "local.log") == before
