"""Week 20 (the PO, 12 Dec: "Scripted Perish player first"): a local opponent
that plays Perish Trap as SilverGale24 did in the M-D pilot (8 games, 7 won)
and as WolfeyVGC describes it (PERISH-TRAP-LESSONS.md). The engine, given
SilverGale24's team, sang in only 69% of games and won mostly by attacking, so
the Perish tests measured the bot against a different opponent.

The rules, each a test below:
- team preview: the trapper (Mega Gengar) and a Fake Out user lead, a second
  singer and a Protect user behind (SilverGale24's four, every game);
- no song running: sing (the trapper itself if it can, Mega Evolving), and
  with the trapper on the bench, it comes in as the song lands;
- a Pokemon's first turn in: Fake Out the bigger threat (not a Ghost);
- their count running and they cannot leave: survive it, Protect (not twice
  in a row) or Parting Shot out at a count of 2;
- our own count at 1 (it faints at the end of the turn): switch out;
- otherwise the strongest attack."""

from __future__ import annotations

from wpa.perish_player import Foe, Ours, Spare, View, plan, preview_order

GENGAR = Ours(
    "gengar",
    moves=frozenset({"perishsong", "sludgebomb", "shadowball", "protect"}),
    can_mega=True,
    trapper=True,
)
INCIN = Ours(
    "incineroar", moves=frozenset({"fakeout", "partingshot", "throatchop", "protect"})
)
POLITOED = Ours(
    "politoed", moves=frozenset({"perishsong", "weatherball", "icebeam", "protect"})
)
RILLA = Foe("rillaboom", threat=125)
SNEASLER = Foe("sneasler", threat=130)
FROSLASS = Foe("froslass", threat=80, ghost=True)


def _first(prefs):
    return prefs[0] if prefs else None


def test_team_preview_leads_the_trapper_and_a_fake_out_user():
    def mon(species, moves, trapper=False):
        return (species, frozenset(moves.split()), trapper)

    team = [
        mon("gengar", "perishsong sludgebomb shadowball protect", True),
        mon("incineroar", "fakeout partingshot throatchop protect"),
        mon("politoed", "perishsong weatherball icebeam protect"),
        mon("archaludon", "electroshot flashcannon dragonpulse protect"),
        mon("rillaboom", "fakeout grassyglide woodhammer highhorsepower"),
        mon("garchomp", "stompingtantrum dragonclaw rockslide protect"),
    ]
    assert preview_order(team) == "/team 1234"
    # in another order: Incineroar over Rillaboom (both Fake Out; it can also
    # Parting Shot out), and the first Protect user in that order behind
    assert preview_order(team[::-1]) == "/team 6541"


def test_turn_one_the_trapper_sings_mega_evolving_fake_out_on_the_bigger_threat():
    v = View(
        (GENGAR, Ours(INCIN.species, moves=INCIN.moves, first_turn=True)),
        (RILLA, SNEASLER),
    )
    a, b = plan(v)
    assert _first(a) == ("sing", True)
    assert _first(b) == ("fakeout", 1)  # Sneasler, the bigger threat


def test_fake_out_never_goes_at_a_ghost():
    v = View(
        (GENGAR, Ours(INCIN.species, moves=INCIN.moves, first_turn=True)),
        (FROSLASS, Foe("heatran", threat=130)),
    )
    assert _first(plan(v)[1]) == ("fakeout", 1)
    v = View(
        (GENGAR, Ours(INCIN.species, moves=INCIN.moves, first_turn=True)),
        (FROSLASS, Foe("gholdengo", threat=133, ghost=True)),
    )
    assert all(x[0] != "fakeout" for x in plan(v)[1])


def test_with_their_count_running_and_no_way_out_both_protect():
    gengar = Ours("gengarmega", moves=GENGAR.moves, trapper=True, count=3)
    incin = Ours(INCIN.species, moves=INCIN.moves, count=3)
    v = View((gengar, incin), (Foe("rillaboom", count=3), Foe("sneasler", count=3)))
    a, b = plan(v)
    assert _first(a) == ("protect",) and _first(b) == ("protect",)


def test_protect_is_not_used_twice_in_a_row():
    gengar = Ours("gengarmega", moves=GENGAR.moves, trapper=True, count=2)
    gengar = Ours(**{**gengar.__dict__, "protected_last": True})
    v = View((gengar, None), (Foe("rillaboom", count=2), None))
    assert _first(plan(v)[0]) == ("attack", False)


def test_parting_shot_out_at_a_count_of_two():
    gengar = Ours("gengarmega", moves=GENGAR.moves, trapper=True, count=2)
    incin = Ours(INCIN.species, moves=INCIN.moves, count=2, protected_last=True)
    v = View(
        (gengar, incin),
        (
            RILLA_2 := Foe("rillaboom", threat=125, count=2),
            Foe("sneasler", threat=130, count=2),
        ),
    )
    assert RILLA_2.count == 2
    assert _first(plan(v)[1]) == ("partingshot", 1)


def test_at_a_count_of_one_ours_switch_out_singer_first():
    gengar = Ours("gengarmega", moves=GENGAR.moves, trapper=True, count=1)
    incin = Ours(INCIN.species, moves=INCIN.moves, count=1)
    spares = (Spare("archaludon"), Spare("politoed", singer=True))
    v = View(
        (gengar, incin), (Foe("rillaboom", count=1), Foe("sneasler", count=1)), spares
    )
    a, b = plan(v)
    assert _first(a) == ("switch", "politoed") and _first(b) == ("switch", "politoed")
    assert ("switch", "archaludon") in a and ("switch", "archaludon") in b


def test_a_fresh_pokemon_protects_while_their_last_count_runs():
    gengar = Ours("gengarmega", moves=GENGAR.moves, trapper=True, count=1)
    archa = Ours("archaludon", moves=frozenset({"electroshot", "protect"}))
    v = View(
        (gengar, archa),
        (Foe("rillaboom", count=1), Foe("sneasler", count=1)),
        (Spare("politoed", singer=True),),
    )
    assert _first(plan(v)[1]) == ("protect",)


def test_the_next_song_lands_as_the_trapper_comes_back_in():
    archa = Ours("archaludon", moves=frozenset({"electroshot", "protect"}))
    v = View(
        (POLITOED, archa),
        (Foe("heatran"), Foe("primarina")),
        (Spare("gengar", trapper=True),),
    )
    a, b = plan(v)
    assert _first(a) == ("sing", False)
    assert _first(b) == ("switch", "gengar")


def test_no_stalling_against_foes_that_can_leave():
    """A Ghost cannot be trapped, and without the trapper on the field none
    are: protecting while their count runs only helps them."""
    archa = Ours("archaludon", moves=frozenset({"electroshot", "protect"}))
    v = View(
        (POLITOED, archa),
        (Foe("froslass", ghost=True, count=2), Foe("heatran", count=2)),
    )
    assert all(x[0] != "protect" for x in plan(v)[1])
    assert _first(plan(v)[1]) == ("attack", False)


def test_only_one_pokemon_sings_a_turn():
    gengar = Ours("gengar", moves=GENGAR.moves, can_mega=True, trapper=True)
    v = View((POLITOED, gengar), (RILLA, SNEASLER))
    a, b = plan(v)
    assert _first(b) == ("sing", True)  # the trapper sings
    assert all(x[0] != "sing" for x in a)


def test_a_forced_switch_brings_the_trapper_while_no_song_runs():
    spares = (
        Spare("archaludon"),
        Spare("politoed", singer=True),
        Spare("gengar", trapper=True),
    )
    v = View((None, POLITOED), (RILLA, SNEASLER), spares, forced=(True, False))
    a, b = plan(v)
    assert _first(a) == ("switch", "gengar") and b == []
    # with a song running, a singer first, for the next one
    v = View(
        (None, POLITOED),
        (Foe("rillaboom", count=2), SNEASLER),
        spares,
        forced=(True, False),
    )
    assert _first(plan(v)[0]) == ("switch", "politoed")


def test_every_plan_ends_in_an_attack_or_a_switch():
    """So there is always something to fall back on."""
    v = View((GENGAR, INCIN), (RILLA, SNEASLER))
    for prefs in plan(v):
        assert prefs and prefs[-1][0] in ("attack", "switch")


def test_the_local_runs_know_it():
    from wpa import matches as M

    assert "perish" in M.OPPONENTS and "perish" in M.VS_CODE
    others = {v for k, v in M.VS_CODE.items() if k != "perish"}
    assert M.VS_CODE["perish"] not in others


def test_a_pair_is_picked_by_each_places_order_and_an_empty_place_takes_any():
    from wpa.perish_player import pick

    class Half:
        def __init__(self, message):
            self.message = message

    class Pair:
        def __init__(self, a, b):
            self.first_order, self.second_order = a, b

    sing, protect, attack = Half("sing"), Half("protect"), Half("attack")
    fake, switch = Half("fakeout"), Half("switch")
    legal = [Pair(attack, fake), Pair(sing, switch), Pair(sing, fake)]
    assert pick(legal, [sing, attack], [fake, switch]) is legal[2]
    # the second place empty (fainted, nothing to bring in): any of its halves
    legal = [Pair(protect, None), Pair(sing, None)]
    assert pick(legal, [sing, protect], []) is legal[1]
    # the first place empty
    legal = [Pair(None, switch), Pair(None, fake)]
    assert pick(legal, [], [fake]) is legal[1]


# --------------------------------------------------------------------------
# Week 20 (the PO, 13 Dec): SilverGale24's rotation. Against the bot the
# scripted player won 35 of 200 where he won 7 of 8: it switched a third as
# often as he did (0.65 a game against 1.9) and Protected more (48% of its
# moves against 37%). In his games, after the first song: the trapper attacks
# while its own count runs (it leaves at a count of 1 anyway); the singer that
# came in Protects, then switches out to the bench, so the trapper still has
# somewhere to go at a count of 1 (the one game he lost, he did not, and his
# Gengar fainted to its own song).
# --------------------------------------------------------------------------

ARCHA = Ours("archaludon", moves=frozenset({"electroshot", "flashcannon", "protect"}))


def test_the_trapper_attacks_while_its_own_count_runs_and_it_has_a_way_out():
    gengar = Ours("gengarmega", moves=GENGAR.moves, trapper=True, count=3)
    politoed = Ours(POLITOED.species, moves=POLITOED.moves, first_turn=True)
    v = View(
        (gengar, politoed),
        (Foe("rillaboom", count=3), Foe("sneasler", count=3)),
        (Spare("archaludon"),),
    )
    a, b = plan(v)
    assert _first(a) == ("attack", False)
    assert ("protect",) not in a
    assert _first(b) == ("protect",)  # the singer that came in waits


def test_the_singer_that_protected_rotates_out_to_the_bench():
    gengar = Ours("gengarmega", moves=GENGAR.moves, trapper=True, count=2)
    politoed = Ours(POLITOED.species, moves=POLITOED.moves, protected_last=True)
    v = View(
        (gengar, politoed),
        (Foe("rillaboom", count=2), Foe("sneasler", count=2)),
        (Spare("archaludon"),),
    )
    a, b = plan(v)
    assert _first(a) == ("attack", False)
    assert _first(b) == ("switch", "archaludon")


def test_the_singer_keeps_its_place_on_the_bench_for_the_trappers_escape():
    """The turn after: the trapper at 1 goes to the singer, who sings next;
    the one that came in Protects."""
    gengar = Ours("gengarmega", moves=GENGAR.moves, trapper=True, count=1)
    archa = Ours(ARCHA.species, moves=ARCHA.moves, first_turn=True)
    v = View(
        (gengar, archa),
        (Foe("sneasler", count=1), Foe("heatran")),
        (Spare("politoed", singer=True),),
    )
    a, b = plan(v)
    assert _first(a) == ("switch", "politoed")
    assert _first(b) == ("protect",)


def test_a_partner_that_is_not_a_singer_does_not_rotate():
    gengar = Ours("gengarmega", moves=GENGAR.moves, trapper=True, count=2)
    archa = Ours(ARCHA.species, moves=ARCHA.moves, protected_last=True)
    v = View(
        (gengar, archa),
        (Foe("rillaboom", count=2), Foe("sneasler", count=2)),
        (Spare("politoed", singer=True),),
    )
    assert _first(plan(v)[1]) == ("attack", False)


def test_with_no_way_out_they_protect_and_attack_by_turns():
    """After the second song, nothing on the bench: Protect, then attack."""
    gengar = Ours("gengarmega", moves=GENGAR.moves, trapper=True)
    politoed = Ours(POLITOED.species, moves=POLITOED.moves, count=2)
    foes = (Foe("froslass", ghost=True, count=2), Foe("heatran", count=2))
    a, b = plan(View((gengar, politoed), foes))
    assert _first(a) == ("protect",) and _first(b) == ("protect",)
    gengar = Ours(**{**gengar.__dict__, "protected_last": True})
    politoed = Ours(**{**politoed.__dict__, "protected_last": True})
    a, b = plan(View((gengar, politoed), foes))
    assert _first(a) == ("attack", False) and _first(b) == ("attack", False)
