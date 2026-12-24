"""Issue 15: mistakes by kind, archetype and phase, apart from luck, over many games."""

from __future__ import annotations

import copy
import csv
import json
from pathlib import Path

import pytest

from wpa import mistakes as M
from wpa.choices import Action

FIXTURE = Path("tests/fixtures/md_games/gen9championsvgc2026regmdbo3-2723356241.json")


def move(user, name, target=None, mega=False):
    return Action(user, "move", move=name, target=target, mega=mega)


def switch(user, to):
    return Action(user, "switch", switch_to=to)


FOE0, FOE1 = ("foe", 0), ("foe", 1)


@pytest.mark.parametrize(
    "mine, best, kinds",
    [
        ((move(0, "icebeam", FOE0),), (switch(0, 2),), {("switching", "stayed in")}),
        ((switch(0, 2),), (move(0, "icebeam", FOE0),), {("switching", "switched out")}),
        (
            (switch(0, 2),),
            (switch(0, 3),),
            {("switching", "brought in another Pokemon")},
        ),
        (
            (move(0, "icebeam", FOE0),),
            (move(0, "protect"),),
            {("protecting", "did not protect")},
        ),
        (
            (move(0, "spikyshield"),),
            (move(0, "icebeam", FOE0),),
            {("protecting", "protected")},
        ),
        (
            (move(0, "icebeam", FOE0),),
            (move(0, "icebeam", FOE1),),
            {("targeting", "aimed at the other one")},
        ),
        (
            (move(0, "icebeam", FOE0),),
            (move(0, "icebeam", FOE0, mega=True),),
            {("Mega Evolution", "held it back")},
        ),
        (
            (move(0, "icebeam", FOE0),),
            (move(0, "tailwind"),),
            {("speed control", "left it out")},
        ),
        (
            (move(0, "trickroom"),),
            (move(0, "icebeam", FOE0),),
            {("speed control", "used it")},
        ),
        (
            (move(0, "icebeam", FOE0),),
            (move(0, "taunt", FOE0),),
            {("attack or support", "attacked")},
        ),
        (
            (move(0, "swordsdance"),),
            (move(0, "icebeam", FOE0),),
            {("attack or support", "used a support move")},
        ),
        (
            (move(0, "icebeam", FOE0),),
            (move(0, "moonblast", FOE0),),
            {("which attack", "used another attack")},
        ),
        # one of the two was right
        (
            (move(0, "icebeam", FOE0), move(1, "protect")),
            (move(0, "icebeam", FOE0), move(1, "surf")),
            {("protecting", "protected")},
        ),
        # both were wrong, in two ways
        (
            (move(0, "icebeam", FOE0), move(1, "protect")),
            (switch(0, 3), move(1, "surf")),
            {("switching", "stayed in"), ("protecting", "protected")},
        ),
    ],
)
def test_what_kind_of_mistake(mine, best, kinds):
    taken = {a.user: a for a in mine}
    assert set(M.kinds(taken, best)) == kinds


def test_a_choice_the_log_does_not_show_is_not_guessed():
    best = (move(0, "protect"), move(1, "icebeam", FOE0))
    assert M.kinds({0: "fainted", 1: move(1, "icebeam", FOE0)}, best) == []
    # the target is hidden: the move alone says nothing about aiming
    assert M.kinds({0: move(0, "icebeam")}, (move(0, "icebeam", FOE1),)) == []


def side(alive, out=4):
    return [{"fainted": i >= alive, "active": i < 2} for i in range(out)]


@pytest.mark.parametrize(
    "turn, mine, theirs, phase",
    [
        (1, 4, 4, "opening"),
        (2, 4, 4, "opening"),
        (3, 4, 4, "middle"),
        (2, 3, 4, "middle"),
        (6, 2, 3, "endgame"),
        (6, 4, 2, "endgame"),
    ],
)
def test_the_phase_goes_by_who_is_left(turn, mine, theirs, phase):
    assert M.phase("turn", turn, side(mine), side(theirs)) == phase
    assert M.phase("preview", 0, [], []) == "team preview"


def record(turn=1, vs_best=-0.10, **change):
    return {
        "tag": FIXTURE.stem,
        "turn": turn,
        "kind": "turn",
        "role": "p1",
        "before": 0.6,
        "after": 0.5,
        "yours": -0.1,
        "theirs": 0.0,
        "dice": -0.2,
        "vs_best": vs_best,
        "vs_best_usual": vs_best,
        "best_rare": False,
        "best": [
            {"user": 1, "kind": "move", "move": "protect", "target": None},
            {"user": 5, "kind": "switch", "move": "", "switch_to": 0, "target": None},
        ],
        "found": True,
        "partial": [],
        **change,
    }


def answer(records, models="m1", **change):
    return {
        "schema": "vgc-engine-1",
        "kind": "replay",
        "status": "complete",
        "game": FIXTURE.stem,
        "engine": {"models": models, "commit": "c", "changed_code": None},
        "result": {"records": records},
        **change,
    }


def text():
    return FIXTURE.read_text(encoding="utf-8")


def test_one_game_filed_without_a_name():
    got = M.entry(answer([record(), record(2, vs_best=-0.01)]), text(), "p1")
    assert got["schema"] == M.SCHEMA and got["won"] is True
    assert got["engine"] == "m1"
    one, two = got["decisions"]
    # Alcremie used Decorate where Protect was best; Rillaboom's switch was right
    assert one["kinds"] == [["protecting", "did not protect"]]
    assert one["cost"] == pytest.approx(0.10) and one["verdict"] == "mistake"
    assert one["phase"] == "opening"
    assert two["verdict"] == "fine" and two["kinds"] == []
    log = json.loads(text())["log"]
    names = {x.split("|")[3] for x in log.split("\n") if x.startswith("|player|")}
    assert names and not any(n in json.dumps(got) for n in names if n)


@pytest.mark.parametrize(
    "change, verdict, why",
    [
        ({"skipped": "a rule it lacks", "vs_best": None}, "not judged", "a rule"),
        ({"vs_best": None}, "not judged", "no comparison"),
        ({"vs_best_usual": -0.01, "best_rare": True}, "unsure", "rarely"),
        ({"partial": ["ability:illusion"]}, "unsure", "not fully modelled"),
        ({"vs_best": -0.02, "vs_best_usual": -0.02}, "fine", ""),
        ({"found": False}, "mistake", ""),
    ],
)
def test_luck_and_doubt_are_kept_apart_from_mistakes(change, verdict, why):
    d = M.entry(answer([record(**change)]), text(), "p1")["decisions"][0]
    assert d["verdict"] == verdict
    assert why in d["why"]
    # what the dice did is its own figure and never part of the cost
    worse = M.entry(answer([record(**change, dice=-0.9)]), text(), "p1")
    assert worse["decisions"][0]["cost"] == d["cost"]


def test_a_switch_in_after_a_faint_that_was_only_theirs_is_no_decision():
    theirs = record(2, kind="replacement", vs_best=None, best=None)
    got = M.entry(answer([record(), theirs]), text(), "p1")
    assert [d["kind"] for d in got["decisions"]] == ["turn"]


def test_what_cannot_be_filed():
    with pytest.raises(M.MistakesError, match="not finished"):
        M.entry(answer([record()], status="failed"), text(), "p1")
    with pytest.raises(M.MistakesError, match="another game"):
        M.entry(answer([record()], game="other"), text(), "p1")
    with pytest.raises(M.MistakesError, match="no decision"):
        M.entry(answer([record(role="p2")]), text(), "p1")


def decision(kind="protecting", cost=0.1, verdict="mistake", phase="middle", luck=0.0):
    return {
        "kind": "turn",
        "turn": 3,
        "phase": phase,
        "kinds": [[kind, "did not protect"]] if verdict == "mistake" else [],
        "cost": cost,
        "verdict": verdict,
        "why": "",
        "luck": luck,
        "did": "You: Protect",
        "best": "Surf",
    }


def games(costs, kind="protecting", engine="m1", against=("rain",)):
    """One game a cost: a mistake of that cost and two good choices."""
    return [
        {
            "schema": M.SCHEMA,
            "game": f"g{i}",
            "played": 1000 + i,
            "won": i % 2 == 0,
            "engine": engine,
            "against": list(against),
            "decisions": [
                decision(kind, c, luck=0.3 if i % 2 else -0.3),
                decision(cost=0.0, verdict="fine"),
                decision(cost=0.0, verdict="fine"),
            ],
        }
        for i, c in enumerate(costs)
    ]


def test_the_report_adds_up_by_kind_phase_and_archetype():
    many = games([0.10, 0.20, 0.10, 0.20]) + games([0.05], "switching", against=())
    many[-1]["game"], many[-1]["played"] = "x", 2000
    r = M.report(many)
    assert (r["games"], r["judged"], r["mistakes"]) == (5, 15, 5)
    first = r["by"]["kind"][0]
    assert first["what"] == "protecting" and first["mistakes"] == 4
    assert first["games"] == 4 and first["repeated"] is True
    assert first["cost_a_game"] == pytest.approx(0.6 / 5)
    assert first["mostly"] == "did not protect"
    assert r["by"]["kind"][1]["repeated"] is False
    assert {x["what"] for x in r["by"]["against"]} == {"rain", "no clear type"}
    assert r["by"]["phase"][0]["what"] == "middle"
    low, high = r["cost_a_decision_interval"]
    assert low < r["cost_a_decision"] < high
    # luck is added up by itself
    assert r["luck_a_game"] == pytest.approx((-0.3 + 0.3 - 0.3 + 0.3 - 0.3) / 5)


def test_progress_is_only_claimed_when_the_games_show_it():
    better = M.report(games([0.4, 0.38, 0.42, 0.4, 0.39, 0.41, *[0.05] * 6]))
    assert better["progress"]["says"].startswith("better")
    low, high = better["progress"]["interval"]
    assert high < 0
    noisy = M.report(games([0.4, 0.0, 0.3, 0.1, 0.4, 0.0, 0.3, 0.1, 0.4, 0.0]))
    assert noisy["progress"]["says"].startswith("not told apart")
    few = M.report(games([0.4] * 3 + [0.0] * 3))
    assert few["progress"]["says"].startswith("too few games")
    # in the order played, whatever the order of the files
    mixed = games([0.4] * 6 + [0.05] * 6)
    assert M.report(mixed[::-1])["progress"] == M.report(mixed)["progress"]


def test_games_judged_by_another_engine_are_not_mixed_in():
    old, new = games([0.5] * 4, engine="old"), games([0.1] * 2, engine="new")
    for i, g in enumerate(new):
        g["game"], g["played"] = f"n{i}", 5000 + i
    r = M.report(old + new)
    assert r["games"] == 2 and r["other_engine"] == 4
    assert "4 games" in M.in_words(r)


def test_the_words_say_what_is_missing():
    words = M.in_words(M.report(games([0.10, 0.20, 0.10, 0.20])))
    assert "protecting" in words and "4 of 4 games" in words
    assert "Luck" in words and "not counted" in words
    assert "No strong player has checked" in words
    assert "Nothing to add up" in M.in_words(M.report([]))


# --------------------------------------------------------------------------
# Against a strong player's own judgement
# --------------------------------------------------------------------------


def test_a_sheet_to_label_shows_no_number_of_the_engines(tmp_path):
    many = games([0.1] * 6)
    out = tmp_path / "label.csv"
    M.sheet(many, out, 8, seed=1)
    raw = out.read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(raw.splitlines()))
    assert len(rows) == 8 and all(r["verdict"] == "" for r in rows)
    assert {"game", "turn", "you did", "verdict", "what kind"} <= set(rows[0])
    assert "Surf" not in raw and "0.1" not in raw and "mistake" not in raw.lower()
    # nor what came of it
    many[0]["decisions"][0]["did"] = "You: Kyogre Surf → Latias (ally) (missed)"
    M.sheet(many, tmp_path / "all.csv", 100)
    everything = (tmp_path / "all.csv").read_text(encoding="utf-8-sig")
    assert "Kyogre Surf → Latias (ally)," in everything and "missed" not in everything
    # good choices and mistakes both, or agreeing would be easy
    assert len({(r["game"], r["row"]) for r in rows}) == 8
    with pytest.raises(M.MistakesError, match="already there"):
        M.sheet(many, out, 8, seed=1)


def labelled(tmp_path, verdicts):
    many = games([0.1] * 6)
    rows = []
    for i, (engine, expert) in enumerate(verdicts):
        g = many[i % 6]
        n = 0 if engine == "mistake" else 1 + i // 6 % 2
        rows.append(
            {"game": g["game"], "row": n, "turn": 3, "verdict": expert, "what kind": ""}
        )
    path = tmp_path / "done.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)
    return many, path


def test_agreement_with_an_expert(tmp_path):
    pairs = [("mistake", "mistake")] * 4 + [("mistake", "fine")] * 2
    pairs += [("fine", "fine")] * 6
    many, path = labelled(tmp_path, pairs)
    got = M.check(many, path)
    assert got["labelled"] == 12 and got["agreed"] == 10
    assert got["of_the_engines_mistakes"] == [4, 6]
    assert got["of_the_experts_mistakes"] == [4, 4]
    # chance alone would agree on half: 4/12 and 6/12 mistakes
    assert got["kappa"] == pytest.approx((10 / 12 - 0.5) / 0.5)
    low, high = got["interval"]
    assert 0.5 < low < 10 / 12 < high < 1
    assert "too few" in M.check_in_words(got)


def test_labels_that_cannot_be_used(tmp_path):
    many, path = labelled(tmp_path, [("mistake", "maybe")])
    with pytest.raises(M.MistakesError, match="mistake, fine or unsure"):
        M.check(many, path)
    many, path = labelled(tmp_path, [("mistake", "")])
    with pytest.raises(M.MistakesError, match="nothing is labelled"):
        M.check(many, path)
    many, path = labelled(tmp_path, [("mistake", "fine")])
    with pytest.raises(M.MistakesError, match="no such decision"):
        M.check(many[1:], path)


def test_the_command(tmp_path, capsys, monkeypatch):
    kept = tmp_path / "kept"
    review = tmp_path / "review.json"
    review.write_text(json.dumps(answer([record()])), encoding="utf-8")
    player = next(
        x.split("|")[3]
        for x in json.loads(text())["log"].split("\n")
        if x.startswith("|player|p1|")
    )
    add = ["add", str(FIXTURE), "--player", player, "--review", str(review)]
    M.main([*add, "--kept", str(kept)])
    assert "1 mistake" in capsys.readouterr().out
    assert len(list(kept.glob("*.json"))) == 1
    M.main([*add, "--kept", str(kept)])  # the same game again replaces it
    assert len(list(kept.glob("*.json"))) == 1
    capsys.readouterr()
    M.main(["report", "--kept", str(kept)])
    assert "1 game" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="Not done"):
        M.main(["add", str(FIXTURE), "--player", "nobody", "--review", str(review)])


def test_the_input_is_left_as_it_was():
    given = answer([record()])
    before = copy.deepcopy(given)
    M.entry(given, text(), "p1")
    assert given == before


@pytest.mark.parametrize("name", ["add_to_my_mistakes.cmd", "my_mistakes.cmd"])
def test_the_files_to_double_click(name):
    raw = (Path("review") / name).read_bytes()
    assert raw.count(b"\n") == raw.count(b"\r\n")  # Windows line ends
    assert b"-m wpa.mistakes" in raw and b"pause" in raw
