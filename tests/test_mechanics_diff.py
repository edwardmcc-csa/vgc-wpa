"""Issue 3: the comparison with Showdown's own battle (`wpa.mechanics_diff`): that it
passes on a fixed set of games, that it catches a wrong engine, and what it adds up."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wpa import mechanics_diff as M
from wpa import resolver as R

ROOT = Path(__file__).resolve().parents[1]
built = pytest.mark.skipif(
    not (ROOT / "pokemon-showdown-md/dist/sim").exists()
    or not (ROOT / "damage-calc-md/calc/dist").exists(),
    reason="needs the built Reg M-D simulator and calculator",
)


def mon(species, item, ability, moves, nature="Serious", points="2,0,0,0,0,0", sex="M"):
    return f"{species}||{item}|{ability}|{moves}|{nature}|{points}|{sex}|||50|"


# made up for this test, from what is common in the regulation
SUN = "]".join(
    [
        mon(
            "Charizard", "CharizarditeY", "Blaze", "HeatWave,WeatherBall,Protect,Roost"
        ),
        mon(
            "Rillaboom", "AssaultVest", "GrassySurge", "FakeOut,GrassyGlide,WoodHammer"
        ),
        mon(
            "Sneasler", "WhiteHerb", "Unburden", "FakeOut,CloseCombat,DireClaw,Protect"
        ),
        mon("Whimsicott", "FocusSash", "Prankster", "Tailwind,Encore,Moonblast,Taunt"),
    ]
)
ROOM = "]".join(
    [
        mon(
            "Gardevoir", "Gardevoirite", "Trace", "TrickRoom,HyperVoice,ExpandingForce"
        ),
        mon(
            "Indeedee-F",
            "RockyHelmet",
            "PsychicSurge",
            "FollowMe,HelpingHand,Psychic",
            sex="F",
        ),
        mon(
            "Incineroar", "SitrusBerry", "Intimidate", "FakeOut,PartingShot,FlareBlitz"
        ),
        mon("Torkoal", "ShucaBerry", "Drought", "Eruption,HeatWave,EarthPower,Protect"),
    ]
)
RAIN = "]".join(
    [
        mon(
            "Pelipper", "DampRock", "Drizzle", "Hurricane,WeatherBall,WideGuard,Protect"
        ),
        mon("Basculegion", "ChoiceScarf", "Adaptability", "WaveCrash,LastRespects"),
        mon("Kingambit", "BlackGlasses", "Defiant", "SuckerPunch,KowtowCleave,Protect"),
        mon(
            "Salamence", "Salamencite", "Intimidate", "HyperVoice,DracoMeteor,Tailwind"
        ),
    ]
)
PAIRS = [(SUN, ROOM), (ROOM, RAIN), (RAIN, SUN)]


@pytest.fixture(scope="module")
def tools():
    rules, oracle = M.Rules(root=ROOT), M.Oracle()
    yield rules, oracle
    oracle.close()
    rules.close()


@built
@pytest.mark.parametrize("game", range(6))
def test_engine_and_showdown_agree(tools, game):
    """The same games on every run: any new difference is a change in the rules."""
    rules, oracle = tools
    a, b = PAIRS[game % 3]
    rows = M.play_game(
        oracle, rules, {"p1": a, "p2": b}, seed=game + 1, turns=6, plays=30
    )
    assert rows
    for r in rows:
        where = (r["seed"], r["turn"], r.get("differs"), r.get("left_out"))
        assert M.verdict(r) == "exact", where
        assert r["mass"] == pytest.approx(1), where
        assert not r["reading"], (where, r["reading"])
        assert not any(r["legal"].values()), (where, r["legal"])


@built
def test_a_wrong_engine_does_not_pass(tools, monkeypatch):
    """Intimidate left out: the comparison must see it."""
    rules, oracle = tools
    monkeypatch.setattr(R.Resolver, "_intimidate", lambda *a: None)
    seen = []
    for seed in range(1, 7):
        teams = {"p1": SUN, "p2": ROOM}
        seen += M.play_game(oracle, rules, teams, seed=seed, turns=6, plays=20)
    wrong = [r for r in seen if M.verdict(r) == "silent"]
    assert wrong
    assert any("boosts" in d for r in wrong for d in r["differs"])


def turn(seed, n, **more):
    return {
        "seed": seed,
        "turn": n,
        "partial": [],
        "missing": 0,
        "odds": 0.5,
        "reading": [],
        "legal": {"p1": [], "p2": []},
        "on": ["move:protect", "ability:blaze"],
        **more,
    }


def test_the_report_counts_every_turn():
    rows = [turn(g, t) for g in range(10) for t in (1, 2)]
    rows[0].update(missing=3, differs=["p1 0 hp: 4, Showdown 5"])
    rows[1].update(partial=["move:round"], missing=9)
    rows[2] = {"seed": 1, "turn": 1, "left_out": "too slow to list every board"}
    rows[3]["legal"]["p1"] = [{"idx": 0, "only_ours": ["roar"], "only_showdown": []}]
    s = M.report(rows, {"move:protect": 0.9, "move:roar": 0.1})
    assert (s["exact"], s["silent"], s["marked"], s["left_out"]) == (17, 1, 1, 1)
    assert s["exact_rate"] == pytest.approx(17 / 20)
    low, high = s["exact_interval"]
    assert low < 17 / 20 <= high
    assert (s["choices"], s["choices_agree"]) == (38, 37)
    assert [f["seed"] for f in s["failures"]] == [0, 1]
    assert s["unsupported"] == {"move:round": 1}
    assert s["families"]["move:protect"] == {"silent": 1, "marked": 1, "exact": 17}
    untried = [x["what"] for x in s["inventory"]["least_tried"]]
    assert untried == ["move:protect", "move:roar"]  # 19 turns are not 20
    text = M.as_text(s)
    assert "17 of 20" in text and "p1 0 hp: 4, Showdown 5" in text


def test_the_inventory_is_by_the_teams_that_bring_it():
    teams = [{"packed": SUN, "count": 3}, {"packed": RAIN, "count": 1}]
    use = M.usage_of(teams)
    assert use["move:fakeout"] == 0.75
    assert use["ability:drizzle"] == 0.25
    assert use["item:choicescarf"] == 0.25


def test_a_run_is_not_added_to_another(tmp_path, monkeypatch):
    pool = tmp_path / "pool.json"
    pool.write_text(json.dumps([{"packed": SUN}, {"packed": RAIN}]), encoding="utf-8")
    out = tmp_path / "run"
    out.mkdir()
    (out / "manifest.json").write_text('{"pool": "another"}', encoding="utf-8")
    with pytest.raises(SystemExit, match="other code, rules or teams"):
        M.main(["--pool", str(pool), "--out", str(out)])


def test_common_teams_meet_more_often():
    teams = [
        {"packed": "a", "count": 98},
        {"packed": "b", "count": 1},
        {"packed": "c", "count": 1},
    ]
    drawn = [M.two_teams(teams, s) for s in range(50)]
    assert all(t["p1"] != t["p2"] for t in drawn)
    assert sum("a" in t.values() for t in drawn) >= 48


@built
@pytest.mark.parametrize("role", ["p1", "p2"])
@pytest.mark.parametrize("blocked", [False, True])
def test_switch_and_flip_turn_with_one_bench_against_showdown(tools, role, blocked):
    """Issue 92: the only available replacement is the Pokemon that just left."""
    from wpa import attribution as A
    from wpa import choices as C
    from wpa.team_sheets import sheets_from_log

    rules, oracle = tools
    other = "p2" if role == "p1" else "p1"
    teams = {
        role: M.named(
            "]".join(
                [
                    mon("Scrafty", "", "Intimidate", "Protect"),
                    mon("Basculegion", "", "Adaptability", "FlipTurn,Protect"),
                    mon("Froslass", "", "CursedBody", "Protect"),
                ]
            )
        ),
        other: M.named(
            "]".join(
                [
                    mon("Incineroar", "", "Blaze", "SwordsDance,Protect"),
                    mon("Kingambit", "", "Defiant", "SwordsDance,Protect"),
                    mon("Whimsicott", "", "Prankster", "Protect"),
                ]
            )
        ),
    }
    four = {r: {0, 1, 2} for r in teams}
    lead = {r: "123" for r in teams}
    now = oracle.ask(cmd="new", **teams, lead=lead, seed=12)
    assert now["legal"]["bench"][role] == [2]
    sides, fld = M.position(M.with_sheets(now["log"], teams), rules.table, four)
    sheets = {r: sheets_from_log(f"|showteam|{r}|{teams[r]}")[r] for r in teams}
    opts = C.options(sides[role], sides[other], sheets[role], rules.dex, four[role])
    expanded, weights = A.expand_pivots(
        opts, {i: [1 / len(o)] * len(o) for i, o in opts.items()}
    )
    mix = dict(A.mixture({i: list(zip(o, weights[i])) for i, o in expanded.items()}))
    chosen = (
        C.Action(0, "switch", switch_to=2),
        C.Action(1, "move", move="flipturn", target=("foe", 0), switch_to=0),
    )
    assert mix[chosen] > 0
    acts = {
        role: chosen,
        other: (
            C.Action(0, "move", move="protect" if blocked else "swordsdance"),
            C.Action(1, "move", move="swordsdance"),
        ),
    }
    tried = oracle.ask(
        cmd="try",
        actions={r: M._sent(a) for r, a in acts.items()},
        seeds=[1, 2, 3],
        roll=8,
        crit=False,
    )
    rv = M.FixedRolls(rules.dex, rules.moves, rules.calc, sheets, M.spreads_of(teams))
    rv.roll, rv.crit = 8, False
    outcomes = rv.resolve(sides, fld, acts)
    for o in outcomes:
        assert [m["active"] for m in o.sides[role]] == [not blocked, blocked, True]
        assert o.sides[role][2]["slot"] == "a"
        assert o.sides[role][1 if blocked else 0]["slot"] == "b"
    result = M.compare(outcomes, rv, four, tried["boards"])
    assert result["missing"] == 0, result
    assert result["mass"] == pytest.approx(1)
    assert not result["partial"], result
