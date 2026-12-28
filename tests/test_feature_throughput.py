"""Deterministic feature parity and reuse on a complete doubles board."""

from __future__ import annotations

import hashlib
import json

from tests.test_damage_features import SHEETS, spreads, state
from wpa import features as F
from wpa.team_sheets import Dex
from wpa.timer_join import JoinedTimers


class FixtureCalc:
    def run(self, requests):
        return [
            {"speed": 100 + r["mon"]["sps"].get("spe", 0)}
            if r.get("op") == "speed"
            else {"rolls": [30, 35, 40], "max_hp": 100}
            for r in requests
        ]


def feature_rows():
    dex = Dex(
        species={m.species: {} for team in SHEETS.values() for m in team},
        moves={
            move: {"category": "Status" if move == "protect" else "Physical"}
            for team in SHEETS.values()
            for m in team
            for move in m.moves
        },
        items={},
    )
    ctx = F.DamageContext(FixtureCalc(), spreads())
    for hp in (1.0, 0.75, 0.35, 0.1):
        s = state((hp, 1.0), {"atk": 2})
        yield F.state_features(
            [s], 0, "p1", JoinedTimers(), SHEETS, dex, None, "ABCDEFGHIJ", ctx
        )


def test_feature_rows_match_original_values():
    digest = hashlib.sha256(json.dumps(list(feature_rows())).encode()).hexdigest()
    assert digest == "5943bc56d5478f6d01fd8c1b102bfccce9de259412165235822ed972e9fb48d1"


def test_rosters_are_prepared_once_per_feature_row(monkeypatch):
    original = F._roster
    calls = []

    def count(*args):
        calls.append(args[2])
        return original(*args)

    monkeypatch.setattr(F, "_roster", count)
    list(feature_rows())
    assert calls == ["p1", "p2"] * 4
