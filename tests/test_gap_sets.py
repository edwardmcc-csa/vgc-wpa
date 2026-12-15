"""Week 20 (the PO, 10 Dec: "Yes", the Charizard review): M-D's games start
from M-C's October statistics until M-D's own come out (the PO, 4 Dec), but
22 of M-D's 23 new Pokemon are not in them, so the engine knew none of their
moves until they used one: Regieleki could only switch out on turn 1, a
Heatran that had used Protect could only use Protect. The statistics file for
M-D: M-C's as it is, with the Pokemon it lacks added from what M-D's own
training games showed of them. CHARIZARD-LOSSES.md."""

from __future__ import annotations

import pytest

from wpa import gap_sets as G

LOG = "\n".join(
    [
        "|player|p1|alice|",
        "|player|p2|bob|",
        "|switch|p1a: Tran|Heatran, L50, M|100/100",
        "|switch|p1b: Leki|Regieleki, L50|100/100",
        "|switch|p2a: Zard|Charizard, L50, F|100/100",
        "|switch|p2b: Snarl|Grimmsnarl, L50, M|100/100",
        "|turn|1",
        "|detailschange|p1a: Tran|Heatran-Mega, L50, M",
        "|-mega|p1a: Tran|Heatran|Heatranite",
        "|-weather|SunnyDay|[from] ability: Drought|[of] p2a: Zard",
        "|move|p1a: Tran|Heat Wave|p2a: Zard|[spread] p2a,p2b",
        "|-damage|p1a: Tran|80/100|[from] item: Life Orb",
        "|move|p1b: Leki|Electroweb|p2a: Zard|[spread] p2a,p2b",
        "|-enditem|p1b: Leki|Focus Sash",
        "|-damage|p2b: Snarl|70/100|[from] item: Rocky Helmet|[of] p1b: Leki",
        "|-item|p1b: Leki|Choice Scarf|[from] move: Trick",
        "|-ability|p1a: Tran|Flash Fire|boost",
        "|move|p1b: Leki|Struggle|p2a: Zard",
        "|move|p1b: Leki|Thunderbolt|p2a: Zard|[from]lockedmove",
        "|turn|2",
        "|move|p1a: Tran|Protect|p1a: Tran",
        "|win|alice",
    ]
)


def test_what_a_game_showed_of_each_pokemon():
    got = G.revealed(LOG)
    tran, leki = got["p1: Tran"], got["p1: Leki"]
    assert (tran["species"], tran["mega"]) == ("Heatran", "Heatran-Mega")
    assert tran["moves"] == {"heatwave", "protect"}
    assert tran["items"] == {"heatranite", "lifeorb"}
    assert tran["abilities"] == {"flashfire"}
    assert leki["mega"] == ""
    assert leki["moves"] == {"electroweb"}  # not Struggle, not a locked repeat
    # the sash it ate and the helmet that hurt Grimmsnarl; not the item Tricked
    assert leki["items"] == {"focussash", "rockyhelmet"}
    assert got["p2: Zard"]["abilities"] == {"drought"}


def test_the_missing_pokemon_are_added_and_the_rest_left_out():
    covered = {"charizard", "grimmsnarl"}.__contains__
    got = G.added_entries([LOG, LOG], covered)
    assert set(got) == {"Heatran-Mega", "Regieleki"}  # a Mega under its own form
    tran = got["Heatran-Mega"]
    assert tran["Raw count"] == 2
    assert tran["Moves"] == {"heatwave": 2, "protect": 2}
    assert tran["Items"] == {"heatranite": 2, "lifeorb": 2}
    assert tran["Spreads"] == {}  # the games show none: the default spreads
    assert sum(got["Heatran-Mega"]["Abilities"].values()) == pytest.approx(2)
    assert got["Regieleki"]["Abilities"] == {}  # none shown


def test_the_abilities_shown_stand_for_every_game():
    """An ability shows in some games only; its weight is shared out over all
    of them, so a move's chance (its weight over the abilities' sum, as
    `hidden.set_usage` reads it) is over every game the Pokemon was in."""
    other = LOG.replace("|-ability|p1a: Tran|Flash Fire|boost\n", "")
    got = G.added_entries([LOG, other, other, other], lambda s: False)
    assert sum(got["Heatran-Mega"]["Abilities"].values()) == pytest.approx(4)


def test_the_base_file_is_kept_as_it_is():
    base = {
        "info": {"metagame": "gen9championsvgc2026regmc", "cutoff": 1500},
        "data": {"Charizard": {"Raw count": 9, "Moves": {"heatwave": 9.0}}},
    }
    added = {"Regieleki": {"Raw count": 2, "Moves": {"electroweb": 2}}}
    got = G.with_gaps(base, added, "gen9championsvgc2026regmd")
    assert got["data"]["Charizard"] == base["data"]["Charizard"]
    assert got["data"]["Regieleki"] == added["Regieleki"]
    assert got["info"]["metagame"] == "gen9championsvgc2026regmd"
    assert got["info"]["cutoff"] == 1500
    assert base["info"]["metagame"] == "gen9championsvgc2026regmc"  # not changed
    with pytest.raises(ValueError):
        G.with_gaps(base, {"Charizard": {}}, "gen9championsvgc2026regmd")


def test_trace_is_the_tracer_s_and_what_it_copied_is_the_other_s():
    """Week 21 (14 Dec): '-ability|Alakazam|Dragon's Maw|[from] ability:
    Trace|[of] Regidrago' was read as Regidrago having Trace and Alakazam
    Dragon's Maw, so every Regidrago in the added statistics had Trace."""
    log = "\n".join(
        [
            "|switch|p1a: Kaz|Alakazam, L50, M|100/100",
            "|switch|p2a: Drago|Regidrago, L50|100/100",
            "|-ability|p1a: Kaz|Dragon's Maw|[from] ability: Trace|[of] p2a: Drago",
        ]
    )
    got = G.revealed(log)
    assert got["p1: Kaz"]["abilities"] == {"trace"}
    assert got["p2: Drago"]["abilities"] == {"dragonsmaw"}
