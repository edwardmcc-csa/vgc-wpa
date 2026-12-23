"""Issue 13: scripted sparring partners for the archetypes the bot meets on
the ladder, so its tests are not run against one kind of opponent only.

Eight players, each a few rules on a plain description of the turn (`View`),
tested here without a server:

- sun, rain, sand, snow: lead the weather setter, put the weather up on turn 1,
  put it back (a bench setter comes in) when someone overwrites it, otherwise
  Fake Out on the first turn and the strongest attack;
- room (Trick Room): lead a Trick Room user and a Fake Out or redirect partner,
  set the room when it is down, never use Trick Room while it is up (it would
  end it), and swap a fast Pokemon for a slow one on the bench while it runs;
- balance: Fake Out first turn, a hurt Pokemon pivots or leaves for the bench,
  otherwise the strongest attack;
- offense: Tailwind, then Fake Out, then a spread move when both foes are up;
  never Protects, never switches unless forced;
- setup: the redirector covers the partner while it sets up (two boosts),
  then both attack.

These are scripted stand-ins, not evidence of human play (issue 13, and gate 5
of docs/COMPETITIVE-BENCHMARK.md): a win against them says nothing about how
the bot does against people who play these teams."""

from __future__ import annotations

import pytest

from wpa.sparring_players import (
    STYLES,
    Field,
    Foe,
    Ours,
    Spare,
    View,
    plan,
    preview_order,
)


def mon(species="x", moves=(), **kw) -> Ours:
    return Ours(species, moves=frozenset(moves), **kw)


def view(a=None, b=None, foes=(Foe("f1", 100), Foe("f2", 90)), **kw) -> View:
    return View((a, b), (foes[0], foes[1]), **kw)


def first(prefs):
    return prefs[0] if prefs else None


def test_there_are_eight_styles():
    assert sorted(STYLES) == [
        "balance",
        "offense",
        "rain",
        "room",
        "sand",
        "setup",
        "snow",
        "sun",
    ]


# ---- weather ---------------------------------------------------------------


@pytest.mark.parametrize(
    "style,move",
    [
        ("sun", "sunnyday"),
        ("rain", "raindance"),
        ("sand", "sandstorm"),
        ("snow", "snowscape"),
    ],
)
def test_the_weather_move_goes_up_when_the_weather_is_not_ours(style, move):
    v = view(mon("a", {move, "protect"}), mon("b", {"tackle"}))
    a, _ = plan(style, v)
    assert first(a) == ("move", move)


@pytest.mark.parametrize("style,weather", [("sun", "sun"), ("rain", "rain")])
def test_the_weather_move_is_not_used_when_it_is_already_up(style, weather):
    v = view(
        mon("a", {"sunnyday", "raindance", "tackle"}),
        mon("b", {"tackle"}),
        field=Field(weather=weather),
    )
    a, _ = plan(style, v)
    assert all(i[0] != "move" for i in a)
    assert first(a) == ("attack", False)


def test_a_bench_setter_comes_in_when_the_weather_is_overwritten():
    ninetales = Spare("ninetales", ability="drought")
    v = view(
        mon("a", {"tackle"}),
        mon("b", {"tackle"}, ability="drought"),
        spares=(ninetales,),
        field=Field(weather="rain"),
    )
    a, b = plan("sun", v)
    assert first(a) == ("switch", "ninetales")  # the one that is not a setter
    assert first(b) != ("switch", "ninetales")


def test_no_switch_for_the_weather_when_no_bench_pokemon_sets_it():
    v = view(
        mon("a", {"tackle"}),
        mon("b", {"tackle"}),
        spares=(Spare("c", ability="static"),),
        field=Field(weather="rain"),
    )
    a, b = plan("sun", v)
    assert first(a) == ("attack", False)
    assert first(b) == ("attack", False)


def test_weather_players_fake_out_the_bigger_threat_on_the_first_turn():
    v = view(
        mon("a", {"fakeout", "tackle"}, first_turn=True),
        mon("b", {"tackle"}),
        field=Field(weather="sun"),
        foes=(Foe("small", 70), Foe("big", 130)),
    )
    a, _ = plan("sun", v)
    assert first(a) == ("fakeout", 1)


def test_fake_out_never_targets_a_ghost():
    v = view(
        mon("a", {"fakeout", "tackle"}, first_turn=True),
        None,
        field=Field(weather="sun"),
        foes=(Foe("ghost", 140, ghost=True), Foe("other", 80)),
    )
    a, _ = plan("sun", v)
    assert first(a) == ("fakeout", 1)


def test_weather_preview_leads_the_setter_then_the_hardest_hitter():
    team = [
        ("tank", frozenset({"tackle"}), "", 50, 80),
        ("sweeper", frozenset({"tackle"}), "", 100, 140),
        ("setter", frozenset({"tackle"}), "drought", 60, 90),
        ("other", frozenset({"tackle"}), "", 70, 100),
    ]
    got = preview_order("sun", team)
    assert got.startswith("/team 32")  # setter, then the hardest hitter's slot
    assert sorted(got.split()[1]) == ["1", "2", "3", "4"][: len(got.split()[1])]


def test_weather_preview_matches_the_move_for_its_own_weather_only():
    team = [
        ("a", frozenset({"raindance"}), "", 60, 90),
        ("b", frozenset({"sunnyday"}), "", 60, 90),
        ("c", frozenset({"tackle"}), "", 60, 90),
        ("d", frozenset({"tackle"}), "", 60, 90),
        ("e", frozenset({"tackle"}), "", 60, 90),
        ("f", frozenset({"tackle"}), "", 60, 90),
    ]
    assert preview_order("sun", team).split()[1][0] == "2"
    assert preview_order("rain", team).split()[1][0] == "1"


# ---- Trick Room ------------------------------------------------------------


def test_trick_room_goes_up_when_it_is_down():
    v = view(mon("a", {"trickroom", "tackle"}), mon("b", {"tackle"}))
    a, _ = plan("room", v)
    assert first(a) == ("move", "trickroom")


def test_trick_room_is_never_used_while_it_is_up():
    v = view(
        mon("a", {"trickroom", "tackle"}),
        mon("b", {"trickroom", "tackle"}),
        field=Field(room=True),
    )
    for prefs in plan("room", v):
        assert ("move", "trickroom") not in prefs
        assert first(prefs) == ("attack", False)


def test_only_one_pokemon_sets_the_room():
    v = view(mon("a", {"trickroom"}), mon("b", {"trickroom"}))
    a, b = plan("room", v)
    assert first(a) == ("move", "trickroom")
    assert ("move", "trickroom") not in b


def test_the_partner_covers_the_setter_with_fake_out_then_a_redirect():
    v = view(
        mon("setter", {"trickroom"}, first_turn=True),
        mon("fo", {"fakeout", "followme"}, first_turn=True),
        foes=(Foe("a", 90), Foe("b", 120)),
    )
    _, b = plan("room", v)
    assert first(b) == ("fakeout", 1)
    v = view(mon("setter", {"trickroom"}), mon("fm", {"followme", "tackle"}))
    _, b = plan("room", v)
    assert first(b) == ("move", "followme")


def test_a_fast_pokemon_swaps_for_a_slow_one_while_the_room_runs():
    v = view(
        mon("quick", {"tackle"}, speed=120),
        mon("slow", {"tackle"}, speed=40),
        spares=(Spare("snail", speed=30), Spare("also_quick", speed=130)),
        field=Field(room=True),
    )
    a, b = plan("room", v)
    assert first(a) == ("switch", "snail")
    assert first(b) == ("attack", False)  # slow already; nothing to swap


def test_no_swap_when_the_bench_is_not_slower():
    v = view(
        mon("quick", {"tackle"}, speed=120),
        None,
        spares=(Spare("also_quick", speed=130),),
        field=Field(room=True),
    )
    a, _ = plan("room", v)
    assert first(a) == ("attack", False)


def test_room_preview_leads_the_setter_and_a_supporter_then_the_slowest():
    team = [
        ("fast", frozenset({"tackle"}), "", 130, 100),
        ("slowest", frozenset({"tackle"}), "", 20, 130),
        ("setter", frozenset({"trickroom"}), "", 50, 90),
        ("support", frozenset({"fakeout"}), "", 80, 80),
        ("slow", frozenset({"tackle"}), "", 30, 120),
        ("mid", frozenset({"tackle"}), "", 70, 100),
    ]
    assert preview_order("room", team) == "/team 3425"


# ---- balance ---------------------------------------------------------------


def test_balance_fake_outs_on_the_first_turn():
    v = view(mon("a", {"fakeout", "tackle"}, first_turn=True), mon("b", {"tackle"}))
    a, _ = plan("balance", v)
    assert first(a) == ("fakeout", 0)


def test_a_hurt_pokemon_pivots_out_with_a_pivot_move():
    v = view(
        mon("a", {"uturn", "tackle"}, hp=0.3),
        mon("b", {"tackle"}),
        spares=(Spare("c"),),
    )
    a, _ = plan("balance", v)
    assert first(a) == ("move", "uturn")


def test_a_hurt_pokemon_without_a_pivot_move_leaves_for_the_bench():
    v = view(
        mon("a", {"tackle"}, hp=0.3),
        mon("b", {"tackle"}, hp=0.9),
        spares=(Spare("c", hp=1.0), Spare("d", hp=0.2)),
    )
    a, b = plan("balance", v)
    assert first(a) == ("switch", "c")  # the healthier of the bench first
    assert first(b) == ("attack", False)


def test_nothing_to_swap_to_means_it_stays_and_attacks():
    v = view(mon("a", {"tackle"}, hp=0.2), None)
    a, _ = plan("balance", v)
    assert first(a) == ("attack", False)


def test_the_bench_pokemon_with_intimidate_comes_in_first():
    v = view(
        mon("a", {"tackle"}, hp=0.3),
        None,
        spares=(Spare("plain"), Spare("incin", ability="intimidate")),
    )
    a, _ = plan("balance", v)
    assert first(a) == ("switch", "incin")


def test_balance_preview_leads_fake_out_and_a_pivot():
    team = [
        ("a", frozenset({"tackle"}), "", 60, 90),
        ("pivot", frozenset({"uturn"}), "", 60, 90),
        ("fo", frozenset({"fakeout"}), "", 60, 90),
        ("d", frozenset({"tackle"}), "", 60, 90),
        ("e", frozenset({"tackle"}), "", 60, 90),
        ("f", frozenset({"tackle"}), "", 60, 90),
    ]
    assert preview_order("balance", team).startswith("/team 32")


# ---- hyper offense ---------------------------------------------------------


def test_offense_puts_tailwind_up_first():
    v = view(mon("a", {"tailwind", "tackle"}), mon("b", {"tackle"}))
    a, _ = plan("offense", v)
    assert first(a) == ("move", "tailwind")


def test_offense_does_not_use_tailwind_twice():
    v = view(mon("a", {"tailwind", "tackle"}), None, field=Field(tailwind=True))
    a, _ = plan("offense", v)
    assert ("move", "tailwind") not in a


def test_without_dice_the_strongest_attack_decides_spread_or_not():
    # 20 Dec recalibration: hyper offense players at 1300+ use spread moves in
    # 18% of their attacks, so the plan no longer forces one
    v = view(
        mon("a", {"heatwave", "tackle"}, spreads=frozenset({"heatwave"})),
        mon("b", {"tackle"}),
    )
    a, _ = plan("offense", v)
    assert first(a) == ("attack", False)


def test_offense_uses_the_single_target_attack_with_one_foe_up():
    v = view(
        mon("a", {"heatwave", "tackle"}, spreads=frozenset({"heatwave"})),
        None,
        foes=(Foe("f", 100), None),
    )
    a, _ = plan("offense", v)
    assert first(a) == ("attack", False)


def test_offense_never_protects_or_switches_when_it_does_not_have_to():
    v = view(
        mon("a", {"protect", "tackle"}, hp=0.1, protected_last=False),
        mon("b", {"protect", "tackle"}, hp=0.2),
        spares=(Spare("c"),),
    )
    for prefs in plan("offense", v):
        assert all(i[0] not in ("protect", "switch") for i in prefs)


def test_offense_switches_when_the_game_asks_for_it():
    v = view(
        None,
        mon("b", {"tackle"}),
        spares=(Spare("c"), Spare("d")),
        forced=(True, False),
    )
    a, _ = plan("offense", v)
    assert a == [("switch", "c"), ("switch", "d")]


def test_offense_preview_leads_the_fastest_with_tailwind_first():
    team = [
        ("slow", frozenset({"tackle"}), "", 40, 150),
        ("fast", frozenset({"tackle"}), "", 140, 100),
        ("tw", frozenset({"tailwind"}), "", 100, 80),
        ("mid", frozenset({"tackle"}), "", 90, 100),
    ]
    assert preview_order("offense", team) == "/team 3214"


# ---- setup (protect the queen) --------------------------------------------


def test_the_redirector_covers_the_partner_while_it_sets_up():
    v = view(
        mon("redir", {"followme", "tackle"}), mon("queen", {"swordsdance", "tackle"})
    )
    a, b = plan("setup", v)
    assert first(a) == ("move", "followme")
    assert first(b) == ("move", "swordsdance")


def test_rage_powder_works_as_the_redirect():
    v = view(mon("redir", {"ragepowder"}), mon("queen", {"nastyplot", "tackle"}))
    a, _ = plan("setup", v)
    assert first(a) == ("move", "ragepowder")


def test_once_boosted_both_attack():
    v = view(
        mon("redir", {"followme", "tackle"}),
        mon("queen", {"swordsdance", "tackle"}, boost=2),
    )
    a, b = plan("setup", v)
    assert first(a) == ("attack", False)
    assert first(b) == ("attack", False)


def test_without_the_redirector_the_setup_attacker_still_sets_up_while_healthy():
    v = view(None, mon("queen", {"swordsdance", "tackle"}, hp=0.9))
    _, b = plan("setup", v)
    assert first(b) == ("move", "swordsdance")


def test_a_hurt_setup_attacker_alone_just_attacks():
    v = view(None, mon("queen", {"swordsdance", "tackle"}, hp=0.4))
    _, b = plan("setup", v)
    assert first(b) == ("attack", False)


def test_setup_preview_leads_the_redirector_and_the_setup_attacker():
    team = [
        ("a", frozenset({"tackle"}), "", 60, 90),
        ("queen", frozenset({"swordsdance"}), "", 60, 120),
        ("b", frozenset({"tackle"}), "", 60, 90),
        ("redir", frozenset({"followme"}), "", 60, 70),
        ("c", frozenset({"tackle"}), "", 60, 90),
        ("d", frozenset({"tackle"}), "", 60, 90),
    ]
    assert preview_order("setup", team).startswith("/team 42")


# ---- every style ------------------------------------------------------------


@pytest.mark.parametrize("style", sorted(STYLES))
def test_every_style_has_an_attack_or_a_switch_to_end_each_list(style):
    v = view(mon("a", {"tackle"}), mon("b", {"tackle"}))
    for prefs in plan(style, v):
        assert prefs and prefs[-1][0] in ("attack", "switch")


@pytest.mark.parametrize("style", sorted(STYLES))
def test_an_empty_place_has_no_intents(style):
    a, b = plan(style, view(None, mon("b", {"tackle"})))
    assert a == []
    assert b


@pytest.mark.parametrize("style", sorted(STYLES))
def test_preview_always_names_four_different_slots(style):
    team = [(f"m{i}", frozenset({"tackle"}), "", 50 + i, 80 + i) for i in range(6)]
    got = preview_order(style, team)
    slots = got.removeprefix("/team ")
    assert len(slots) == 4 and len(set(slots)) == 4


def test_every_style_can_be_chosen_with_vs_and_has_its_own_code():
    from wpa.matches import OPPONENTS, VS_CODE

    for style in STYLES:
        assert style in OPPONENTS and style in VS_CODE
    assert len(set(VS_CODE.values())) == len(VS_CODE)


# ---- a Pokemon with no attacking move (smoke run, 19 Dec: Audino, at full
# health, switched out on turn 1 because "the strongest attack" found nothing
# and the first legal choice was a switch) ----------------------------------


@pytest.mark.parametrize("style", sorted(STYLES))
def test_a_pokemon_with_no_attack_uses_a_support_move_not_a_switch(style):
    audino = mon(
        "audino", {"encore", "lifedew", "protect", "trickroom"}, attacks=frozenset()
    )
    v = view(audino, mon("b", {"tackle"}), field=Field(room=True))
    a, _ = plan(style, v)
    assert a, style
    assert all(i[0] != "switch" for i in a), (style, a)
    moves = [i[1] for i in a if i[0] == "move"]
    assert moves and moves[0] == "lifedew", (style, a)  # a heal before Encore
    assert "trickroom" not in moves  # it would end the room
    assert ("protect",) in a and a.index(("protect",)) > a.index(("move", "lifedew"))


def test_helping_hand_comes_first_for_a_support_pokemon():
    v = view(
        mon("a", {"helpinghand", "lifedew", "protect"}, attacks=frozenset()),
        mon("b", {"tackle"}),
    )
    a, _ = plan("balance", v)
    assert a[0] == ("move", "helpinghand")


def test_no_protect_twice_in_a_row_for_a_support_pokemon():
    v = view(
        mon("a", {"protect"}, attacks=frozenset(), protected_last=True),
        mon("b", {"tackle"}),
    )
    a, _ = plan("balance", v)
    assert ("protect",) not in a


def test_unknown_attacks_still_end_in_an_attack():
    a, _ = plan("balance", view(mon("a", {"tackle"}), None))
    assert a[-1] == ("attack", False)


# ---- mixing the plan as people do (fidelity run, 19 Dec: people of every
# archetype Protect in 12-20% of their choices, lead the weather setter in
# 25-49% of games and play the turn-1 move of the plan in 4-68%; the scripted
# players never Protected and always opened the same way) -------------------


class Dice:
    """A stand-in for random.Random that always rolls the same number."""

    def __init__(self, x: float) -> None:
        self.x = x

    def random(self) -> float:
        return self.x


HIGH, LOW = Dice(0.99), Dice(0.0)


def test_every_style_has_people_rates():
    from wpa.sparring_players import MIX

    assert sorted(MIX) == sorted(STYLES)
    for mix in MIX.values():
        for q in (
            mix.lead,
            mix.key,
            mix.setup,
            mix.fakeout,
            mix.protect,
            mix.spread,
            mix.single,
            mix.switch,
            mix.back,
        ):
            assert 0.0 <= q <= 1.0


def test_with_no_dice_the_plan_is_the_same_every_time():
    v = view(mon("a", {"trickroom", "protect"}, first_turn=True), None)
    assert plan("room", v) == plan("room", v, None)
    assert first(plan("room", v)[0]) == ("move", "trickroom")


def test_a_high_roll_skips_the_first_turn_move_and_fake_out():
    v = view(
        mon("setter", {"trickroom", "tackle"}, first_turn=True),
        mon("fo", {"fakeout", "tackle"}, first_turn=True),
    )
    a, b = plan("room", v, HIGH)
    assert ("move", "trickroom") not in a
    assert all(i[0] != "fakeout" for i in b)


def test_after_its_first_turn_the_plan_move_is_always_played():
    v = view(mon("setter", {"trickroom", "tackle"}), None)
    a, _ = plan("room", v, HIGH)
    assert first(a) == ("move", "trickroom")


def test_a_low_roll_protects_first():
    v = view(mon("a", {"protect", "tackle"}), mon("b", {"tackle"}))
    a, b = plan("balance", v, LOW)
    assert first(a) == ("protect",)
    assert ("protect",) not in b  # it has no Protect


def test_no_protect_twice_in_a_row_even_on_a_low_roll():
    v = view(mon("a", {"protect", "tackle"}, protected_last=True), None)
    a, _ = plan("offense", v, LOW)
    assert ("protect",) not in a


def test_a_spread_move_first_on_a_low_roll_where_people_use_more():
    # sun, rain, room and balance players used spread moves in 0-2% of their
    # attacks; people at 1300+ in 13-20%
    v = view(
        mon("a", {"heatwave", "tackle"}, spreads=frozenset({"heatwave"})),
        mon("b", {"tackle"}),
    )
    for style in ("sun", "rain", "room", "balance"):
        assert first(plan(style, v, LOW)[0]) == ("spread", False), style
        assert ("spread", False) not in plan(style, v, HIGH)[0], style


def test_no_spread_move_with_one_foe_up_even_on_a_low_roll():
    v = view(
        mon("a", {"heatwave", "tackle"}, spreads=frozenset({"heatwave"})),
        None,
        foes=(Foe("f", 100), None),
    )
    assert ("spread", False) not in plan("sun", v, LOW)[0]


def test_offense_prefers_a_single_target_attack_on_a_low_roll():
    # the hyper offense player used spread moves in 48% of its attacks;
    # people at 1300+ in 18%
    v = view(
        mon("a", {"heatwave", "tackle"}, spreads=frozenset({"heatwave"})),
        mon("b", {"tackle"}),
    )
    a, _ = plan("offense", v, LOW)
    assert first(a) == ("single", False)
    assert ("single", False) not in plan("offense", v, HIGH)[0]


def test_a_low_roll_switches_out_to_a_healthy_bench_pokemon():
    # setup, offense and balance players switched in 0-2% of their choices;
    # people at 1300+ in 8-11%
    v = view(
        mon("a", {"tackle"}),
        mon("b", {"tackle"}),
        spares=(Spare("hurt", hp=0.2), Spare("fresh")),
    )
    a, _ = plan("setup", v, LOW)
    assert first(a) == ("switch", "fresh")
    assert ("switch", "hurt") not in a
    assert all(i[0] != "switch" for i in plan("setup", v, HIGH)[0])


def test_no_mixed_switch_on_a_pokemon_s_first_turn():
    v = view(mon("a", {"tackle"}, first_turn=True), None, spares=(Spare("c"),))
    assert all(i[0] != "switch" for i in plan("setup", v, LOW)[0])


def test_the_weather_setter_leaves_to_come_back_when_its_weather_is_replaced():
    # people put their weather back after it was replaced in 41-59% of such
    # games at 1300+; the scripted sun and rain players never did
    v = view(
        mon("pelipper", {"tackle"}, ability="drizzle"),
        mon("b", {"tackle"}),
        spares=(Spare("c"),),
        field=Field(weather="snow"),
    )
    a, b = plan("rain", v, LOW)
    assert first(a) == ("switch", "c")
    assert all(i[0] != "switch" for i in b)
    assert all(i[0] != "switch" for i in plan("rain", v, HIGH)[0])
    assert all(i[0] != "switch" for i in plan("rain", v)[0])  # no dice: stays


def test_setup_mixes_the_redirect_and_the_setup_move_on_their_first_turn():
    v = view(
        mon("redir", {"followme", "tackle"}, first_turn=True),
        mon("queen", {"nastyplot", "tackle"}, first_turn=True),
    )
    a, b = plan("setup", v, HIGH)
    assert ("move", "followme") not in a
    assert ("move", "nastyplot") not in b


def test_weather_preview_leads_two_hitters_on_a_high_roll():
    team = [
        ("tank", frozenset({"tackle"}), "", 50, 80),
        ("sweeper", frozenset({"tackle"}), "", 100, 140),
        ("setter", frozenset({"tackle"}), "drought", 60, 90),
        ("other", frozenset({"tackle"}), "", 70, 100),
    ]
    got = preview_order("sun", team, HIGH).removeprefix("/team ")
    assert got[:2] == "24"  # the two hardest hitters lead
    assert "3" in got  # the setter is still brought
    assert preview_order("sun", team, LOW).startswith("/team 32")
