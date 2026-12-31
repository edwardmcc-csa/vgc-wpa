"""VGC-100: player-only stat points and recording HP for postgame reviews."""

from pathlib import Path

import pytest

from tests.test_replay import LOG, RECORDS, TAG
from tests.test_replay_hidden import TEAM
from wpa import replay as RP
from wpa.spreads import Spread
from wpa.team_sheets import sheets_from_log


def prepared(team=TEAM, **kwargs):
    games, hidden = RP.prepare([(TAG, LOG, "regma")], "Ann", team, **kwargs)
    assert not hidden
    return games[0][1]


def test_open_sheet_review_uses_own_paste_in_sheet_order_only():
    log = prepared()
    assert "team paste" in RP.game_report(TAG, log, RECORDS, "p1")
    from wpa import own_stats as O

    public = sheets_from_log(log)
    assert public == sheets_from_log(LOG)
    mine = O.sheets_for(log, "p1", public)
    assert mine["p1"][2].species == "gholdengo"
    assert mine["p1"][2].sps == (2, 0, 0, 32, 0, 32)
    assert mine["p1"][2].nature.lower() == "timid"
    assert mine["p2"] == public["p2"]
    assert O.sheets_for(log, "p2", public) == public
    assert "Gholdengo" in RP.game_report(TAG, log, RECORDS, "p1")
    assert "team paste" in RP.game_report(TAG, log, RECORDS, "p1")
    assert "team paste" not in RP.game_report(TAG, log, RECORDS, "p2")


def test_mismatching_set_is_not_used_but_other_pokemon_still_match():
    from wpa import own_stats as O

    log = prepared(
        TEAM.replace("Choice Specs", "Life Orb").replace(
            "Adamant Nature", "EVs: 32 HP / 32 Atk / 2 Spe\nAdamant Nature"
        )
    )
    public = sheets_from_log(log)
    mine = O.sheets_for(log, "p1", public)
    assert mine["p1"][2] == public["p1"][2]
    assert mine["p1"][1].sps == (32, 32, 0, 0, 0, 2)
    report = RP.game_report(TAG, log, RECORDS, "p1")
    assert "Gholdengo" in report and "mismatch" in report.lower()


def test_recording_uses_only_identified_consistent_own_hp():
    from wpa import own_stats as O

    def hp(actor, maximum, refs=("ocr-1", "ocr-2")):
        return dict(
            kind="hp",
            actor=actor,
            source="ocr",
            refs=list(refs),
            data=dict(current=maximum, maximum=maximum, lower=1, upper=1),
        )

    recording = dict(
        game_id=TAG,
        events=[
            hp("p1:3", 170),
            hp("p2:1", 170),
            hp(None, 180),
            hp("p1:2", 180),
            hp("p1:2", 181),
            hp("p1:4", 190, ("ocr-3",)),
        ],
    )
    log = prepared(None, recording=recording)
    assert O.read(log)["hp"] == {"2": 170}
    assert "recording HP" in RP.game_report(TAG, log, RECORDS, "p1")
    assert O.read(prepared(None)) is None  # Showdown percentages aren't max HP.
    with pytest.raises(ValueError, match="different game"):
        prepared(None, recording={**recording, "game_id": "other"})


def test_recording_hp_filters_spreads_and_falls_back_to_legal_matching_hp():
    from wpa import own_stats as O

    class Calc:
        def run(self, requests):
            return [
                dict(stats=dict(hp=150 + r["mon"]["sps"].get("hp", 0)))
                for r in requests
            ]

    mon = sheets_from_log(LOG)["p1"][2]
    low = Spread("timid", (0, 0, 2, 32, 0, 32), 0.8)
    bulk = Spread("timid", (20, 0, 0, 24, 0, 22), 0.2)
    assert O.hp_candidates(mon, [low, bulk], 170, None, Calc()) == [
        Spread(bulk.nature, bulk.sps, 1.0)
    ]
    got = O.hp_candidates(mon, [low], 170, None, Calc())
    assert got and all(s.sps[0] == 20 and sum(s.sps) <= 66 for s in got)
    assert O.hp_candidates(mon, [low], 999, None, Calc()) == []


def test_new_team_evidence_changes_cache_identity():
    from wpa import own_stats as O

    one = prepared()
    two = prepared(TEAM.replace("2 HP / 32 SpA / 32 Spe", "32 HP / 32 SpA / 2 Spe"))
    assert O.cache_suffix(one) != O.cache_suffix(two)
    assert O.cache_suffix(LOG) == ""
    assert O.cache_suffix(one) == O.cache_suffix(prepared())


def test_real_calculator_filters_charizard_to_170_hp():
    from wpa import own_stats as O
    from wpa.damage import Calc
    from wpa.team_sheets import SheetMon

    if not (Path("calc") / "node_modules").exists():
        pytest.skip("requires pinned damage calculator")
    calc = Calc()
    try:
        mon = SheetMon(1, "charizard", "", "blaze", ("heatwave",), "Timid")
        poor = Spread("timid", (0, 0, 2, 32, 0, 32), 1)
        got = O.hp_candidates(mon, [poor], 170, None, calc)
        assert got
        for s in got:
            result = calc.run(
                [
                    dict(
                        op="stats",
                        mon=dict(species="charizard", nature=s.nature, sps=s.as_dict()),
                    )
                ]
            )[0]
            assert result["stats"]["hp"] == 170
    finally:
        calc.close()


def test_real_turn_resolver_gets_private_stats_but_reply_model_inputs_do_not():
    from types import SimpleNamespace

    import numpy as np

    from wpa import attribution as A
    from wpa.damage import Calc
    from wpa.durations import load_all
    from wpa.resolver import load_moves
    from wpa.team_sheets import load_dexes

    showdown = Path("pokemon-showdown")
    if not (showdown / "dist").exists() or not Path("calc/node_modules").exists():
        pytest.skip("requires pinned Showdown and calculator")
    calls = []

    def chances(X):
        calls.append(np.array(X))
        return np.full(len(X), 1 / len(X))

    calc = Calc()
    try:
        tools = A.Tools(
            load_dexes(showdown),
            load_all(showdown),
            {"regma": load_moves(showdown, "championsregma")},
            calc,
            SimpleNamespace(for_game=lambda *_: {}),
            None,
            SimpleNamespace(rates={}, chances=chances),
            {"regma": lambda X: np.full(len(X), 0.5)},
        )
        log = prepared(
            TEAM.replace(
                "Adamant Nature", "EVs: 2 HP / 32 Atk / 32 Spe\nAdamant Nature"
            )
        )
        plain = next(
            s
            for s in A.turn_setups(TAG, log, "regma", tools)
            if isinstance(s, A.TurnSetup)
        )
        before = list(calls)
        calls.clear()
        private = next(
            s
            for s in A.turn_setups(TAG, log, "regma", tools, private_role="p1")
            if isinstance(s, A.TurnSetup)
        )
        assert private.tv.resolver.spread("p1", 1).sps == (2, 32, 0, 0, 0, 32)
        assert plain.tv.resolver.spread("p1", 1).sps != (2, 32, 0, 0, 0, 32)
        assert len(before) == len(calls)
        for a, b in zip(before, calls):
            np.testing.assert_array_equal(a, b)
        assert private.reply_tv.resolver.spread("p1", 1) == plain.tv.resolver.spread(
            "p1", 1
        )
    finally:
        calc.close()
