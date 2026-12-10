"""Week 20 (PO, 10 Dec, after the M-D pilot's Perish Trap losses): the timers
on a board the search values come from the turn as it played out, not only the
decision's timers counted down. A Pokemon that switched out or fainted takes
its own timers with it (Perish Song, Taunt, Encore, Yawn and the like), and a
Perish Song sung this turn counts on the board it leaves. Before, the bot
could not see a switch escaping Perish Song, nor a song landing."""

from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np

from wpa import attribution as A
from wpa import features as F
from wpa import resolver as R
from wpa.timer_join import JoinedTimers


def _mon(species, slot=None, perish=0, fainted=False):
    m = {
        "species": species,
        "hp_fraction": 0.0 if fainted else 1.0,
        "fainted": fainted,
        "active": slot is not None and not fainted,
        "item": "",
        "rev_item": "",
        "rev_moves": [],
        "rev_ability": "",
    }
    if slot is not None and not fainted:
        m["slot"] = slot
    if perish:
        m["perish"] = perish
    return m


def _timers_seen(monkeypatch, before, s0_ours, s0_theirs, after_ours, after_theirs):
    """The JoinedTimers the board after the turn is valued with (p1's side)."""
    seen = []

    def features(rows, i, role, j, sheets, dex, table, groups, ctx):
        seen.append(j)
        return {"x": 1.0}

    monkeypatch.setattr(F, "state_features", features)
    monkeypatch.setattr(F, "columns", lambda groups: ["x"])
    s0 = {
        "turn": 4,
        "moment": "turn_start",
        "decision_index": 0,
        "our_pokemon": s0_ours,
        "opp_pokemon": s0_theirs,
        "observations": [],
    }
    bw = A.BoardWP(
        lambda X: np.full(len(X), 0.5), [s0], 0, before, None, None, None, "x", None
    )
    bw([NS(sides={"p1": after_ours, "p2": after_theirs}, field=R.Field())])
    return seen[0]


def _left(spans, effect):
    return sorted(lo for e, _t, lo, _hi in spans if e == effect)


def test_a_pokemon_that_switches_out_leaves_perish_song_behind(monkeypatch):
    # turn 4: everyone heard the song two turns ago (2 left counting this turn)
    before = JoinedTimers(
        ours=(
            ("perishsong", "p1a: Sneasler", 2, 2),
            ("perishsong", "p1b: Heatran", 2, 2),
        ),
        theirs=(("perishsong", "p2a: Gengar", 2, 2),),
    )
    s0_ours = [_mon("sneasler", 0, 2), _mon("heatran", 1, 2), _mon("froslass")]
    s0_theirs = [_mon("gengarmega", 0, 2), _mon("politoed", 1)]
    # Sneasler switched out to Froslass; Heatran stayed in
    after_ours = [_mon("sneasler"), _mon("heatran", 1, 1), _mon("froslass", 0)]
    after_theirs = [_mon("gengarmega", 0, 1), _mon("politoed", 1)]
    j = _timers_seen(monkeypatch, before, s0_ours, s0_theirs, after_ours, after_theirs)
    assert _left(j.ours, "perishsong") == [1]  # Heatran's alone
    assert _left(j.theirs, "perishsong") == [1]


def test_a_perish_song_sung_this_turn_counts_on_the_board(monkeypatch):
    before = JoinedTimers()
    s0_ours = [_mon("rillaboom", 0), _mon("sneasler", 1)]
    s0_theirs = [_mon("gengarmega", 0), _mon("incineroar", 1)]
    # Gengar sang: all four heard it (3 left at the next turn's start)
    after_ours = [_mon("rillaboom", 0, 3), _mon("sneasler", 1, 3)]
    after_theirs = [_mon("gengarmega", 0, 3), _mon("incineroar", 1, 3)]
    j = _timers_seen(monkeypatch, before, s0_ours, s0_theirs, after_ours, after_theirs)
    assert _left(j.ours, "perishsong") == [3, 3]
    assert _left(j.theirs, "perishsong") == [3, 3]


def test_taunt_ends_when_its_pokemon_switches_out_or_faints(monkeypatch):
    before = JoinedTimers(
        ours=(("taunt", "p1a: Froslass", 2, 3), ("encore", "p1b: Rillaboom", 3, 3))
    )
    s0_ours = [_mon("froslass", 0), _mon("rillaboom", 1), _mon("heatran")]
    s0_theirs = [_mon("gengarmega", 0), _mon("politoed", 1)]
    after_ours = [_mon("froslass"), _mon("rillaboom", fainted=True), _mon("heatran", 0)]
    j = _timers_seen(monkeypatch, before, s0_ours, s0_theirs, after_ours, s0_theirs)
    assert _left(j.ours, "taunt") == []
    assert _left(j.ours, "encore") == []


def test_a_pokemon_that_stays_keeps_its_timers_counted_down(monkeypatch):
    before = JoinedTimers(ours=(("taunt", "p1a: Froslass", 2, 3),))
    s0_ours = [_mon("froslass", 0), _mon("rillaboom", 1)]
    s0_theirs = [_mon("gengarmega", 0), _mon("politoed", 1)]
    j = _timers_seen(monkeypatch, before, s0_ours, s0_theirs, s0_ours, s0_theirs)
    assert [(e, lo, hi) for e, _t, lo, hi in j.ours] == [("taunt", 1, 2)]


def test_a_wish_stays_on_its_place_when_the_pokemon_leaves(monkeypatch):
    # Wish and Future Sight are on the place, not the Pokemon
    before = JoinedTimers(ours=(("wish", "p1a: Froslass", 2, 2),))
    s0_ours = [_mon("froslass", 0), _mon("rillaboom", 1), _mon("heatran")]
    s0_theirs = [_mon("gengarmega", 0), _mon("politoed", 1)]
    after_ours = [_mon("froslass"), _mon("rillaboom", 1), _mon("heatran", 0)]
    j = _timers_seen(monkeypatch, before, s0_ours, s0_theirs, after_ours, s0_theirs)
    assert _left(j.ours, "wish") == [1]


def test_the_old_timers_can_be_asked_for_to_measure_the_change(monkeypatch):
    # the bot side of a measuring run (`wpa.matches --old-timers`)
    monkeypatch.setenv("WPA_OLD_TIMERS", "1")
    before = JoinedTimers(ours=(("perishsong", "p1a: Sneasler", 2, 2),))
    s0_ours = [_mon("sneasler", 0, 2), _mon("heatran", 1), _mon("froslass")]
    s0_theirs = [_mon("gengarmega", 0, 2), _mon("politoed", 1)]
    after_ours = [_mon("sneasler"), _mon("heatran", 1), _mon("froslass", 0)]
    j = _timers_seen(monkeypatch, before, s0_ours, s0_theirs, after_ours, s0_theirs)
    assert _left(j.ours, "perishsong") == [1]  # counted down, as before
