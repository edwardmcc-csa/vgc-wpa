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


def fingerprint(rows):
    """Twelve digits of every value. The sixteenth depends on the Python version:
    3.12 and later add up floats more exactly than 3.10 and 3.11."""
    text = json.dumps([{k: f"{v:.12g}" for k, v in row.items()} for row in rows])
    return hashlib.sha256(text.encode()).hexdigest()


def test_feature_rows_match_original_values():
    """The fingerprint was taken from the code before the reuse (de4ed04)."""
    assert (
        fingerprint(feature_rows())
        == "c173e7dc2390ff5a18708c9c684f4fc4e66910f55a98e0890e8412308c5cde1e"
    )


def test_the_fingerprint_sees_a_small_change():
    rows = list(feature_rows())
    before = fingerprint(rows)
    key = next(k for k, v in rows[0].items() if v)
    rows[0][key] *= 1 + 1e-9
    assert fingerprint(rows) != before


def test_rosters_are_prepared_once_per_feature_row(monkeypatch):
    original = F._roster
    calls = []

    def count(*args):
        calls.append(args[2])
        return original(*args)

    monkeypatch.setattr(F, "_roster", count)
    list(feature_rows())
    assert calls == ["p1", "p2"] * 4
