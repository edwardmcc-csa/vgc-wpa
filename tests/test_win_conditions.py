"""Issue 11: who wins from here, which Pokemon must live, and which can go."""

from __future__ import annotations

from pathlib import Path

import pytest

from wpa.duels import NEVER, Duel, hits_needed, settle
from wpa.win_conditions import Trap, perish_answers, read_board

ROOT = Path(__file__).resolve().parent.parent
MD = (ROOT / "pokemon-showdown-md" / "dist").exists()


def test_hits_needed_count_a_stat_drop_and_a_turn_to_recharge():
    assert hits_needed([(0.6, 1)], 1.0) == 2
    assert hits_needed([(0.6, 1)], 0.5) == 1
    assert hits_needed([(0.6, 2)], 1.0) == 3  # hits on turns 1 and 3
    # Draco Meteor: 60%, then 30% of what is left; two hits don't do it, three do
    assert hits_needed([(0.6, "drop")], 1.0) == 3
    assert hits_needed([], 1.0) == NEVER and hits_needed([(0.0, 1)], 1.0) == NEVER
    assert hits_needed([(0.3, 1), (0.6, 1)], 1.0) == 2  # its best move


def test_a_focus_sash_takes_one_more_attack_from_full_hit_points():
    from wpa.duels import holds_on

    assert holds_on({"item": "focussash", "hp": 1.0}, "blaze")
    assert not holds_on({"item": "focussash", "hp": 0.99}, "blaze")
    assert holds_on({"item": "", "hp": 1.0}, "sturdy")
    assert hits_needed([(1.4, 1)], 1.0, holds=True) == 2
    assert hits_needed([(0.6, 1)], 1.0, holds=True) == 2


def test_the_faster_one_wins_an_even_race():
    assert settle(2, 2, 1.0) == 1.0 and settle(2, 2, 0.0) == 0.0
    assert settle(2, 2, 0.5) == 0.5
    assert settle(1, 2, 0.0) == 1.0 and settle(3, 2, 1.0) == 0.0
    assert settle(NEVER, NEVER, 1.0) == 0.5  # nobody can hurt the other
    # coming in from behind costs a turn: it is hit once before it moves
    assert settle(2, 3, 1.0, behind=True) == 1.0
    assert settle(2, 2, 1.0, behind=True) == 0.0


def duels(**wins) -> dict:
    """d(ours=theirs it beats): a table where every other duel is lost."""
    out = {}
    for name, beats in wins.items():
        for j in range(4):
            won = j in beats
            out[(name, j)] = Duel(1, 3, 1.0) if won else Duel(4, 1, 0.0)
    return out


def test_the_only_answer_to_a_threat_must_live_and_the_rest_can_go():
    table = duels(prim={0}, rilla={1, 2}, incin={2}, zard=set())
    got = read_board(
        table,
        ours=dict.fromkeys(("prim", "rilla", "incin", "zard"), 1.0),
        theirs={0: 1.0, 1: 1.0, 2: 1.0},
    )
    assert got.answers[0] == ("prim",)
    assert set(got.keep) == {"prim", "rilla"}
    assert got.spare == ("zard",)  # it beats nothing that is left
    assert got.uncovered == ()


def test_a_threat_nobody_beats_is_named():
    got = read_board(
        duels(a={1}, b={1}), ours={"a": 1.0, "b": 1.0}, theirs={0: 1.0, 1: 1.0}
    )
    assert got.uncovered == (0,)
    assert got.risk > 0


def test_a_win_condition_beats_everything_left_once_its_stopper_is_gone():
    table = duels(sweeper={1, 2}, partner={0})
    got = read_board(
        table, ours={"sweeper": 1.0, "partner": 1.0}, theirs={0: 1.0, 1: 1.0, 2: 1.0}
    )
    assert got.closer == "sweeper" and got.stoppers == (0,)
    after = read_board(
        table, ours={"sweeper": 1.0, "partner": 1.0}, theirs={1: 1.0, 2: 1.0}
    )
    assert after.closer == "sweeper" and after.stoppers == ()


def test_one_that_may_not_have_been_brought_counts_for_less():
    table = duels(a={1}, b={1})
    ours = {"a": 1.0, "b": 1.0}
    sure = read_board(table, ours, {0: 1.0, 1: 1.0})
    maybe = read_board(table, ours, {0: 0.3, 1: 1.0})
    assert maybe.risk < sure.risk


def test_the_plan_is_not_tied_to_any_species():
    """The same board under other names gives the same plan."""
    one = read_board(duels(x={0}, y={1}), {"x": 1.0, "y": 1.0}, {0: 1.0, 1: 1.0})
    two = read_board(duels(p={0}, q={1}), {"p": 1.0, "q": 1.0}, {0: 1.0, 1: 1.0})
    names = {"x": "p", "y": "q"}
    assert tuple(names[k] for k in one.keep) == two.keep and one.risk == two.risk


def test_perish_trap_is_answered_in_time_or_not_at_all():
    """Mega Gengar's Shadow Tag and Perish Song, three turns to go."""
    trap = Trap(trapper=0, turns=3)
    out = {"rilla": 5, "sneasler": NEVER, "froslass": 4, "heatran": 2}  # turns to KO it
    got = perish_answers(trap, out, leaves={"froslass"}, active={"rilla", "froslass"})
    # Froslass is a Ghost and leaves when it likes. Heatran breaks it in two
    # turns, but can't come in for a Pokemon that is held
    assert got == {"froslass": 0}
    free = perish_answers(
        Trap(0, 3, sung=False), out, {"froslass"}, {"rilla", "sneasler"}
    )
    assert free == {"froslass": 1, "heatran": 3}
    # one turn later the knock-out comes too late
    late = perish_answers(Trap(0, 1), {"heatran": 2}, set(), {"heatran"})
    assert late == {}


@pytest.fixture(scope="module")
def tools():
    if not MD:
        pytest.skip("needs the Reg M-D copy of Showdown, built")
    from wpa.damage import Calc, for_format
    from wpa.durations import FORMAT_MODS, load_all, showdown_for
    from wpa.team_sheets import load_dex

    sd = ROOT / "pokemon-showdown"
    dex = load_dex(showdown_for("regmd", sd), FORMAT_MODS["regmd"])
    return dex, load_all(sd)["regmd"], for_format(Calc(), "regmd")


def packed(species, item, ability, moves, nature, points="32,0,0,32,2,0"):
    return f"{species}||{item}|{ability}|{moves}|{nature}|{points}|M|||50|"


GENGAR = packed(
    "Gengar",
    "Gengarite",
    "CursedBody",
    "PerishSong,ShadowBall,SludgeBomb,Protect",
    "Timid",
    "2,0,0,32,0,32",
)
POLITOED = packed(
    "Politoed",
    "SitrusBerry",
    "Drizzle",
    "PerishSong,WeatherBall,IcyWind,Protect",
    "Modest",
)
REGIDRAGO = packed(
    "Regidrago",
    "DragonFang",
    "DragonsMaw",
    "DragonEnergy,DracoMeteor,EarthPower,Protect",
    "Modest",
    "2,0,0,32,0,32",
)
FILL = packed(
    "Incineroar",
    "SafetyGoggles",
    "Intimidate",
    "FakeOut,FlareBlitz,PartingShot,Protect",
    "Careful",
    "32,0,2,0,32,0",
)
SNEASLER = packed(
    "Sneasler",
    "WhiteHerb",
    "Unburden",
    "CloseCombat,DireClaw,Protect,RockSlide",
    "Adamant",
    "2,32,0,0,0,32",
)
FROSLASS = packed(
    "Froslass",
    "FocusSash",
    "CursedBody",
    "ShadowBall,Blizzard,Protect,IcyWind",
    "Timid",
    "2,0,0,32,0,32",
)
PRIMARINA = packed(
    "Primarina",
    "Leftovers",
    "LiquidVoice",
    "HyperVoice,Moonblast,Protect,Haze",
    "Calm",
    "32,0,2,0,32,0",
)
SALAMENCE = packed(
    "Salamence",
    "LumBerry",
    "Intimidate",
    "DracoMeteor,Protect,HyperVoice,Tailwind",
    "Timid",
    "2,0,0,32,0,32",
)


def log(ours, theirs, ours_out=(0, 1), theirs_out=(0, 1), extra=()):
    def name(m):
        return m.split("|")[0]

    lines = ["|player|p1|Ann|1|", "|player|p2|Bob|2|", "|t:|1797000000"]
    lines += ["|tier|[Gen 9 Champions] VGC 2026 Reg M-D (Bo3)"]
    for r, team in (("p1", ours), ("p2", theirs)):
        lines += [f"|poke|{r}|{name(m)}, L50, M|" for m in team]
    lines += [
        "|showteam|p1|" + "]".join(ours),
        "|showteam|p2|" + "]".join(theirs),
        "|",
        "|start",
    ]
    for r, team, out in (("p1", ours, ours_out), ("p2", theirs, theirs_out)):
        for slot, i in zip("ab", out):
            n = name(team[i])
            lines.append(f"|switch|{r}{slot}: {n}|{n}, L50, M|100/100")
    return "\n".join([*lines, *extra, "|turn|1", "|"])


def test_a_real_board_perish_trap_needs_the_ghost(tools):
    from wpa.win_conditions import plan

    dex, table, calc = tools
    six = [SNEASLER, FILL, FROSLASS, SALAMENCE, PRIMARINA, REGIDRAGO]
    got = plan(
        log(six, [GENGAR, POLITOED, FILL, SNEASLER, PRIMARINA, SALAMENCE]),
        "p1",
        1,
        dex,
        table,
        calc,
    )
    assert got.trap is not None and got.trap.trapper == 0
    assert 2 in got.trap_answers  # Froslass can't be trapped
    assert "Perish" in got.text() and "Froslass" in got.text()
    # without Perish Song there is no trap to answer
    plain = GENGAR.replace("PerishSong", "IcyWind")
    calm = [
        plain,
        POLITOED.replace("PerishSong", "Hypnosis"),
        FILL,
        SNEASLER,
        PRIMARINA,
        SALAMENCE,
    ]
    assert plan(log(six, calm), "p1", 1, dex, table, calc).trap is None


def test_a_real_board_regidrago_is_answered_by_the_fairy(tools):
    from wpa.win_conditions import plan

    dex, table, calc = tools
    six = [SALAMENCE, SNEASLER, PRIMARINA, FROSLASS, FILL, POLITOED]
    foes = [REGIDRAGO, FILL, SNEASLER, SALAMENCE, POLITOED, GENGAR]
    got = plan(log(six, foes, ours_out=(1, 4)), "p1", 1, dex, table, calc)
    # both wait behind: Dragon does nothing to Primarina, so it can come in;
    # Salamence is weak to it and is gone before it moves
    assert 2 in got.board.answers[0]
    assert 0 not in got.board.answers[0]
    assert got.duels[(0, 0)].theirs == 1 and got.duels[(2, 0)].theirs > 2
    assert "Primarina" in got.text()


def test_the_plan_reads_nothing_after_the_turn(tools):
    from wpa.win_conditions import plan

    dex, table, calc = tools
    six = [SALAMENCE, SNEASLER, PRIMARINA, FROSLASS, FILL, POLITOED]
    g = log(six, [REGIDRAGO, FILL, SNEASLER, SALAMENCE, POLITOED, GENGAR])
    more = (
        g
        + "\n|move|p2a: Regidrago|Draco Meteor|p1a: Salamence"
        + "\n|faint|p1a: Salamence\n|\n|turn|2\n|"
    )
    assert plan(g, "p1", 1, dex, table, calc) == plan(more, "p1", 1, dex, table, calc)
