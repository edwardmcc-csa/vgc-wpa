"""Issue 14: inside a best of three, what they will bring next, and your four."""

# ruff: noqa: E501

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from wpa.set_adapt import (
    PLANS,
    Before,
    Example,
    Model,
    best_plans,
    chances,
    examples,
    fit,
    fours,
    leads,
    load,
    save,
)
from wpa.team_sheets import SheetMon

ROOT = Path(__file__).resolve().parent.parent


def six(prefix: str) -> tuple[SheetMon, ...]:
    return tuple(
        SheetMon(i + 1, f"{prefix}{i}", f"i{i}", "a", ("m1", "m2", "m3", "m4"), "Bold")
        for i in range(6)
    )


EVEN = np.full((6, 6), 0.5)


def example(
    lead=(0, 1), seen=(0, 1, 2, 3), before=None, game=1, won=True, edge=EVEN, k=0
):
    return Example(
        f"set{k}",
        game,
        "p1",
        six("a"),
        six("b"),
        frozenset(lead),
        frozenset(seen),
        before,
        edge,
        won,
    )


def test_there_are_ninety_ways_to_bring_four_and_lead_two():
    assert len(PLANS) == len(set(PLANS)) == 90
    assert all(len({*lead, *back}) == 4 for lead, back in PLANS)


def repeaters(n: int, seed: int = 0) -> list[Example]:
    """People who lead the same after a win and something else after a loss."""
    rng = np.random.default_rng(seed)
    out = []
    for k in range(n):
        lead, back = PLANS[rng.integers(90)]
        won = bool(rng.integers(2))
        b = Before(
            frozenset(lead),
            frozenset((*lead, *back)),
            won,
            frozenset((0, 1)),
            frozenset(range(4)),
        )
        if not won:
            lead, back = PLANS[rng.integers(90)]
        out.append(example(lead, (*lead, *back), b, 2, True, k=k))
    return out


def test_it_learns_that_a_win_is_repeated_and_a_loss_is_not():
    m = fit(repeaters(400))
    last = dict(
        leads=frozenset((2, 4)),
        four=frozenset((0, 2, 4, 5)),
        foe_leads=frozenset((0, 1)),
        foe_four=frozenset(range(4)),
    )
    after_win = leads(chances(m, example(before=Before(won=True, **last), game=2)))
    after_loss = leads(chances(m, example(before=Before(won=False, **last), game=2)))
    assert after_win[frozenset((2, 4))] > 0.8
    assert after_loss[frozenset((2, 4))] < 0.3


def test_chances_add_up_and_fours_hold_what_was_seen():
    p = chances(fit(repeaters(50)), example())
    assert p.shape == (90,) and p.sum() == pytest.approx(1.0)
    assert sum(leads(p).values()) == pytest.approx(1.0)
    assert sum(fours(p).values()) == pytest.approx(1.0) and len(fours(p)) == 15


def test_a_back_that_never_came_out_is_not_guessed_in_training():
    """Only three were seen: any fourth fits, and none is made up."""
    m = fit([example((0, 1), (0, 1, 2), k=k) for k in range(200)])
    f = fours(chances(m, example()))
    held = {i: f[frozenset((0, 1, 2, i))] for i in (3, 4, 5)}
    assert max(held.values()) - min(held.values()) < 0.05


def test_the_pick_answers_what_they_are_likely_to_lead():
    # our 0 and 1 beat their 0 and 1 and lose to the rest; our 4 and 5 the
    # other way round
    edge = np.full((6, 6), 0.5)
    edge[0:2, 0:2], edge[0:2, 2:], edge[4:, 0:2], edge[4:, 2:] = 1.0, 0.0, 0.0, 1.0
    m = Model({}, {}, {}, {"lead_edge": 4.0, "four_edge": 4.0})
    likely = np.array(
        [
            1.0 if set(a) | set(b) == {0, 1, 2, 3} and set(a) == {0, 1} else 0.0
            for a, b in PLANS
        ]
    )
    first = best_plans(m, edge, likely)[0]
    assert set(first.lead) == {0, 1}
    other = np.array(
        [1.0 if set(a) == {4, 5} and set(b) == {2, 3} else 0.0 for a, b in PLANS]
    )
    assert set(best_plans(m, edge, other)[0].lead) == {4, 5}


def test_a_pick_says_how_sure_it_is():
    m = Model({}, {}, {}, {"lead_edge": 4.0, "four_edge": 4.0})
    got = best_plans(m, EVEN, np.full(90, 1 / 90))
    assert got[0].chance == pytest.approx(0.5) and got[0].low == pytest.approx(0.5)
    assert len(got) == 90


SHEET = "]".join(f"Mon{i}||Item{i}|Abil|A,B,C,D|Bold|||||50|" for i in range(6))


def game(number, out1, out2, winner="Ann", names=("Ann", "Bob")):
    lines = [
        f'|uhtml|bestof|<h2><strong>Game {number}</strong> of <a href="/game-bestof3-gen9championsvgc2026regmdbo3-77">a best-of-3</a></h2>',
        "|t:|1797000000",
        f"|player|p1|{names[0]}|1|",
        f"|player|p2|{names[1]}|2|",
        *(f"|poke|{r}|Mon{i}, L50|" for r in ("p1", "p2") for i in range(6)),
        f"|showteam|p1|{SHEET}",
        f"|showteam|p2|{SHEET}",
        "|",
        "|start",
    ]
    for r, out in (("p1", out1), ("p2", out2)):
        lines += [
            f"|switch|{r}{'ab'[k % 2]}: Mon{i}|Mon{i}, L50|100/100"
            for k, i in enumerate(out[:2])
        ]
    lines += ["|turn|1", "|"]
    for r, out in (("p1", out1), ("p2", out2)):
        lines += [f"|switch|{r}a: Mon{i}|Mon{i}, L50|100/100" for i in out[2:]]
    return "\n".join([*lines, f"|win|{winner}"])


def test_an_example_knows_the_game_before_and_nothing_later():
    one, two, three = (
        game(1, (0, 1, 2), (3, 4)),
        game(2, (0, 1), (0, 5, 1), "Bob"),
        game(3, (2, 3), (0, 5)),
    )
    all_three = examples([("t3", three), ("t1", one), ("t2", two)], lambda *a: EVEN)
    second = {(x.role, x.game): x for x in all_three}[("p2", 2)]
    b = second.before
    assert b is not None and b.leads == {3, 4} and b.won is False
    assert b.foe_leads == {0, 1} and b.foe_four == {0, 1, 2}
    assert second.leads == {0, 5} and second.seen == {0, 1, 5} and second.won is True
    # the same without the last game
    alone = {
        (x.role, x.game): x
        for x in examples([("t1", one), ("t2", two)], lambda *a: EVEN)
    }
    assert alone[("p2", 2)].before == b
    # and with the first one missing, nothing is made up
    gap = {(x.role, x.game): x for x in examples([("t2", two)], lambda *a: EVEN)}
    assert gap[("p2", 2)].before is None


def test_players_are_followed_when_they_change_sides():
    one = game(1, (0, 1), (3, 4), "Ann")
    two = game(2, (3, 5), (0, 2), "Ann", names=("Bob", "Ann"))
    got = {
        (x.role, x.game): x
        for x in examples([("t1", one), ("t2", two)], lambda *a: EVEN)
    }
    assert got[("p1", 2)].before.leads == {3, 4}  # Bob, on the other side now
    assert got[("p2", 2)].before.won is True


def test_a_saved_model_gives_the_same_chances_and_holds_no_names(tmp_path):
    m = fit(repeaters(50))
    save(m, tmp_path / "m.json")
    assert np.allclose(
        chances(load(tmp_path / "m.json"), example()), chances(m, example())
    )
    assert "set1" not in json.dumps(json.loads((tmp_path / "m.json").read_text()))


def test_the_fit_climbs_the_right_way():
    """The slope the fit uses, against small steps of the same loss."""
    from scipy.optimize import check_grad

    from wpa import set_adapt as A

    seen = {}

    def keep(fun, x0, jac, method):
        seen["f"] = fun
        seen["n"] = len(x0)
        raise StopIteration

    import scipy.optimize

    real, scipy.optimize.minimize = scipy.optimize.minimize, keep
    try:
        with pytest.raises(StopIteration):
            A.fit([*repeaters(20), example((0, 1), (0, 1, 2))])
    finally:
        scipy.optimize.minimize = real
    f = seen["f"]
    at = np.random.default_rng(3).normal(size=seen["n"]) / 3
    assert check_grad(lambda w: f(w)[0], lambda w: f(w)[1], at) < 1e-3


def test_only_training_games_are_learned_from_when_the_splits_are_given(tmp_path):
    from wpa.set_adapt import read

    logs = {f"g-{k}": [100 + k, f"log {k}"] for k in range(4)}
    (tmp_path / "logs_x.json").write_text(json.dumps(logs), encoding="utf-8")
    line = json.dumps({"id": "g-4", "uploadtime": 1, "log": "log 4"})
    (tmp_path / "logs_x.jsonl").write_text(line + "\n", encoding="utf-8")
    splits = {"games": {"g-0": "train", "g-1": "test", "g-2": "val", "g-4": "train"}}
    (tmp_path / "splits.json").write_text(json.dumps(splits), encoding="utf-8")
    assert len(read(tmp_path)) == 5
    assert [t for t, _ in read(tmp_path, tmp_path / "splits.json")] == ["g-0", "g-4"]


def test_advice_for_the_next_game_names_their_likely_leads_and_your_plans():
    from wpa.set_adapt import next_game
    from wpa.team_sheets import Dex

    dex = Dex({f"mon{i}": {"name": f"Mon {i}"} for i in range(6)}, {}, {})
    one = game(1, (0, 1, 2, 3), (3, 4, 0, 1), "Bob")
    m = fit(repeaters(100))
    said = next_game(m, [("t1", one)], "Ann", lambda *a: EVEN, dex)
    assert "Before game 2. They won the last one." in said
    first = said.split("probably lead:\n")[1].split("\n")[0]
    assert "Mon 3 + Mon 4" in first  # a winner leads the same again
    assert said.count("behind") == 3
    assert next_game(m, [("t1", one)], "p1", lambda *a: EVEN, dex) == said
    with pytest.raises(ValueError, match="didn't finish a game"):
        next_game(m, [("t1", one)], "Zed", lambda *a: EVEN, dex)


@pytest.mark.skipif(
    not (ROOT / "pokemon-showdown-md" / "dist").exists()
    or not (ROOT / "damage-calc-md" / "calc" / "dist").exists(),
    reason="needs Reg M-D's rules and calculator, built",
)
def test_real_matchups_are_the_two_sides_of_one_race():
    from wpa.damage import Calc, for_format
    from wpa.durations import FORMAT_MODS, showdown_for
    from wpa.set_adapt import edges_from
    from wpa.team_sheets import load_dex, sheets_from_log

    name = "gen9championsvgc2026regmdbo3-2723356241"
    path = ROOT / "tests" / "fixtures" / "md_games" / f"{name}.json"
    log = json.loads(path.read_text("utf-8"))["log"]
    dex = load_dex(
        showdown_for("regmd", ROOT / "pokemon-showdown"), FORMAT_MODS["regmd"]
    )
    of = edges_from(dex, for_format(Calc(), "regmd"), lambda tag, log: {})
    sheets = sheets_from_log(log)
    ours, theirs = (of(name, log, sheets, r) for r in ("p1", "p2"))
    assert np.allclose(ours, 1 - theirs.T)
    assert 0 < ours.mean() < 1 and ours.std() > 0.2
    # Latias against Rotom-Heat: levitating Dragon, resists what it throws
    assert ours[3, 4] == 1.0
