"""Team preview's "bring for" switch (off unless a run asks for it): against a
team with Regidrago, the four holds one of our Pokemon that Dragon Energy
cannot touch, behind the leads the advice chose.

Why: against the scripted hyper offense player the bot never brought
Primarina and won 17 of 40; with Primarina behind the same leads, 68 of 80
(20-21 Dec). In the answers test (15 Dec, 400 games against a ladder player's
Regidrago team) the fours with Primarina won 81 of 200, those without 17."""

from __future__ import annotations

import json
from types import SimpleNamespace

from wpa.advise import Pick
from wpa.bring_for import answers, bring_for, differ, played_most
from wpa.matches import parser, run_name

FROSLASS, SALAMENCE, HEATRAN, RILLABOOM, PRIMARINA, SNEASLER = range(6)
SIX = ["Froslass", "Salamence", "Heatran", "Rillaboom", "Primarina", "Sneasler"]
TYPES = {
    "froslass": ["Ice", "Ghost"],
    "salamence": ["Dragon", "Flying"],
    "heatran": ["Fire", "Steel"],
    "rillaboom": ["Grass"],
    "primarina": ["Water", "Fairy"],
    "sneasler": ["Fighting", "Poison"],
}
DEX = SimpleNamespace(species={k: {"types": v} for k, v in TYPES.items()})
ODDS = [2.48, 1.08, 2.72, 2.11, 1.94, 1.91]  # the bring model's, 23 Dec
STONES = {FROSLASS, SALAMENCE}
DRAGO = ["Regidrago", "Whimsicott", "Gholdengo"]


def one(leads, back, value=0.6):
    return (Pick(leads, back), value, 0.0)


def test_our_answers_are_the_pokemon_dragon_energy_cannot_touch():
    assert answers(DRAGO, SIX, DEX) == {PRIMARINA}
    assert answers(["Torkoal", "Pelipper"], SIX, DEX) == set()  # no Regidrago
    assert answers(DRAGO, SIX[:4], DEX) == set()  # we have none


def test_primarina_takes_the_place_of_the_second_mega_stone_holder():
    # one Pokemon a game Mega Evolves, so the second stone is the least use:
    # the four that won 68 of 80
    got = bring_for(
        [one((SALAMENCE, HEATRAN), (FROSLASS, RILLABOOM))], {PRIMARINA}, ODDS, STONES
    )
    assert got[0][0] == Pick((SALAMENCE, HEATRAN), (RILLABOOM, PRIMARINA))


def test_otherwise_the_less_usual_of_the_back_two_makes_way():
    got = bring_for(
        [one((SALAMENCE, SNEASLER), (HEATRAN, RILLABOOM))], {PRIMARINA}, ODDS, STONES
    )
    assert got[0][0] == Pick((SALAMENCE, SNEASLER), (HEATRAN, PRIMARINA))


def test_never_the_last_mega_stone_holder():
    got = bring_for(
        [one((SNEASLER, HEATRAN), (SALAMENCE, RILLABOOM))], {PRIMARINA}, ODDS, STONES
    )
    assert got[0][0] == Pick((SNEASLER, HEATRAN), (SALAMENCE, PRIMARINA))


def test_the_leads_their_order_and_their_values_never_change():
    # the answers rule put a worse lead first to keep an answer: 17 of 200
    choices = [
        one((SALAMENCE, HEATRAN), (FROSLASS, RILLABOOM), 0.665),
        one((SALAMENCE, PRIMARINA), (FROSLASS, HEATRAN), 0.589),
        one((FROSLASS, HEATRAN), (SALAMENCE, RILLABOOM), 0.587),
    ]
    got = bring_for(choices, {PRIMARINA}, ODDS, STONES)
    assert [c[0].leads for c in got] == [c[0].leads for c in choices]
    assert [c[1:] for c in got] == [c[1:] for c in choices]
    assert got[1] == choices[1]  # it leads already: that four is left alone
    assert all(PRIMARINA in {*c[0].leads, *c[0].back} for c in got)


def test_nothing_changes_without_an_answer_or_a_back_two():
    choices = [one((SALAMENCE, HEATRAN), (FROSLASS, RILLABOOM))]
    assert bring_for(choices, set(), ODDS, STONES) == choices
    bare = [one((SALAMENCE, HEATRAN), ())]
    assert bring_for(bare, {PRIMARINA}, ODDS, STONES) == bare


def test_the_run_has_its_own_folder_only_when_asked():
    plain = parser().parse_args(["--vs", "engine"])
    asked = parser().parse_args(["--vs", "engine", "--bring-for"])
    assert not plain.bring_for
    assert run_name(asked) == run_name(plain) + "-bringfor"


# ---- the look at the pool that chooses the test's opponents ---------------


def row(team, count, own, ruled):
    return {"team": team, "count": count, "own": own, "ruled": ruled}


def test_only_teams_where_the_switch_changes_the_four_are_played():
    same = row(1, 57, [1, 2, 3, 4], [2, 1, 4, 3])  # the same four, another order
    rows = [same, row(8, 5, [1, 2, 0, 3], [1, 2, 3, 4]), row(3, 12, [1], [2])]
    assert [r["team"] for r in differ(rows)] == [3, 8]  # the most played first


def test_the_most_played_are_written_for_the_click_script(tmp_path):
    rows = [row(n, 10 - n, [1], [2]) for n in range(1, 6)]
    (tmp_path / "probe.json").write_text(json.dumps(rows))
    assert played_most(tmp_path / "probe.json", 3) == [1, 2, 3]
