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


def test_named_hud_hp_without_known_maximum_can_be_used():
    from wpa.hud import hp_rows

    samples = [(0, "a", "Gholdengo 170/170"), (500, "b", "Gholdengo 170/170")]
    rows = hp_rows(samples, {}, names={"Gholdengo": "p1:3"})
    assert rows[0]["actor"] == "p1:3"
    assert rows[0]["data"]["maximum"] == 170
    log = prepared(None, recording=dict(game_id=TAG, events=rows))
    from wpa import own_stats as O

    assert O.read(log)["hp"] == {"2": 170}
    assert not hp_rows(samples[:1], {}, names={"Gholdengo": "p1:3"})
    from wpa.reconstruct import reconstruct
    from wpa.video_import import capture

    raw = capture(["Gholdengo 170/170"] * 3, TAG, "regma")
    got = reconstruct(
        raw, {"game_id": TAG, "hp_names": {"Gholdengo": "p1:3"}}, auto_hud=True
    )
    assert O.read(prepared(None, recording=got))["hp"] == {"2": 170}


def test_default_my_team_is_used_in_open_sheet_review(tmp_path, monkeypatch):
    from wpa import own_stats as O

    (tmp_path / "my_team.txt").write_text(TEAM)
    monkeypatch.chdir(tmp_path)
    log = prepared(None)
    assert O.sheets_for(log, "p1", sheets_from_log(log))["p1"][2].sps == (
        2,
        0,
        0,
        32,
        0,
        32,
    )


def test_matching_private_sneasler_speed_gives_a_real_coin_flip():
    from dataclasses import replace

    from tests.test_resolver import board
    from wpa import own_stats as O
    from wpa import resolver as R
    from wpa.choices import Action
    from wpa.damage import Calc
    from wpa.spreads import priors_for
    from wpa.team_sheets import load_dexes

    showdown = Path("pokemon-showdown")
    if not (showdown / "dist").exists() or not Path("calc/node_modules").exists():
        pytest.skip("requires pinned Showdown and calculator")
    team = TEAM.replace(
        "Ability: Unburden",
        "Ability: Unburden\nEVs: 2 HP / 32 Atk / 32 Spe\nJolly Nature",
    )
    log = prepared(team)
    public = sheets_from_log(log)
    mon = O.sheets_for(log, "p1", public)["p1"][3]
    foe = replace(mon, sps=None)
    sheets = {"p1": (mon,), "p2": (foe,)}
    dex = load_dexes(showdown)["regma"]
    usage = {"sneasler": [Spread("jolly", (0, 32, 2, 0, 0, 32), 1.0)]}
    pri = priors_for(sheets, usage, dex)
    b = board()
    sides = {
        r: [dict(b[r][0], species="sneasler", ability="unburden", item="whiteherb")]
        for r in ("p1", "p2")
    }
    actions = {
        r: (Action(0, "move", move="closecombat", target=("foe", 0)),) for r in sides
    }
    calc = Calc()
    try:
        rv = R.Resolver(
            dex,
            R.load_moves(showdown, "championsregma"),
            calc,
            sheets,
            {k: v[0] for k, v in pri.items()},
        )
        first = {order[0][0]: p for order, p in rv.orders(sides, R.Field(), actions)}
        assert first == pytest.approx({"p1": 0.5, "p2": 0.5})
    finally:
        calc.close()


def test_engine_request_tracks_default_team_and_recording(tmp_path, monkeypatch):
    from tests.test_engine_api import GAME, ask
    from wpa.engine_api import EngineError, checked

    monkeypatch.chdir(tmp_path)
    (tmp_path / "my_team.txt").write_text(TEAM)
    recording = dict(game_id=GAME, events=[])
    got = checked(ask(recording=recording))
    assert got["team"] == TEAM and got["recording"] == recording
    with pytest.raises(EngineError, match="different game"):
        checked(ask(recording={**recording, "game_id": "another"}))


IGNORED = "Gholdengo: recording HP impossible; inferred"


def hp_log(tmp_path, monkeypatch, **slots):
    """The game with recorded HP and no team paste (none is lying around)."""
    monkeypatch.chdir(tmp_path)
    events = [
        dict(
            kind="hp",
            source="hud",
            actor=f"p1:{slot[1:]}",
            data=dict(current=hp, maximum=hp),
        )
        for slot, hp in slots.items()
    ]
    return prepared(None, recording=dict(game_id=TAG, events=events))


def test_an_impossible_hp_is_not_also_called_evidence(tmp_path, monkeypatch):
    from wpa import own_stats as O

    log = hp_log(tmp_path, monkeypatch, s3=300, s1=170)
    records = [dict(r, own_stats_warnings=[IGNORED]) for r in RECORDS]
    text = RP.game_report(TAG, log, records, "p1")
    assert text.count(IGNORED) == 1
    assert "Gholdengo 300 HP" not in text
    assert "Kingambit 170 HP" in text  # the reading that fits stays
    # nothing left to call evidence: no such line at all
    alone = hp_log(tmp_path, monkeypatch, s3=300)
    assert O.notes(alone, "p1", [IGNORED, IGNORED]) == [IGNORED]
    assert O.notes(alone, "p2", [IGNORED]) == []


def test_the_review_page_says_it_once_too(tmp_path, monkeypatch):
    from wpa import review_jobs as J

    log = hp_log(tmp_path, monkeypatch, s3=300)
    rows = [dict(r, own_stats_warnings=[IGNORED]) for r in RECORDS]
    monkeypatch.setattr(RP, "analyse", lambda games, options: (rows,))
    got = J._analyse_local([(TAG, log, "regma")], "p1", False, None)
    assert got["own_stats_notes"] == [IGNORED]


def test_advice_for_a_turn_says_when_the_hp_was_ignored(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from tests.test_engine_api import ask
    from wpa import advise as AD
    from wpa import engine_api as E

    log = hp_log(tmp_path, monkeypatch, s3=300)
    pt = SimpleNamespace(wp=0.5, hidden=False, own_stats_warnings=[IGNORED])
    tv = SimpleNamespace(for_role=lambda _r: lambda *_: 0.5, prepare=lambda _p: None)
    even = [((), 1.0)]
    adv = AD._advice(TAG, 1, "p1", pt, tv, even, even, even, 1.0)
    assert adv.own_stats_warnings == [IGNORED]
    assert "300 HP" not in AD.advice_text(adv, log, {})
    job = SimpleNamespace(future=SimpleNamespace(result=lambda: {"advice": adv}))
    monkeypatch.setattr("wpa.review_jobs.submit_advice", lambda *_a, **_k: job)
    monkeypatch.setattr(RP, "from_text", lambda *_: (TAG, log))
    monkeypatch.setattr(RP, "prepare", lambda *_a, **_k: ([(TAG, log, "regma")], False))
    monkeypatch.setattr(E, "_tools", lambda _hidden: None)
    monkeypatch.setattr(E, "in_words", lambda *_: {})
    request = {**ask(), "kind": "advice", "turn": 1, "format": "regma", "side": "p1"}
    request.setdefault("team", None)
    request.setdefault("hidden", False)
    assert E.run_request(request)["own_stats_notes"] == [IGNORED]


def test_a_real_turn_reports_the_hp_it_could_not_use(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import numpy as np

    from wpa import advise as AD
    from wpa import attribution as A
    from wpa.damage import Calc
    from wpa.durations import load_all
    from wpa.resolver import load_moves
    from wpa.team_sheets import load_dexes

    showdown = Path("pokemon-showdown").resolve()
    if not (showdown / "dist").exists() or not Path("calc/node_modules").exists():
        pytest.skip("requires pinned Showdown and calculator")
    calc = Calc()
    try:
        tools = A.Tools(
            load_dexes(showdown),
            load_all(showdown),
            {"regma": load_moves(showdown, "championsregma")},
            calc,
            SimpleNamespace(for_game=lambda *_: {}),
            None,
            SimpleNamespace(rates={}, chances=lambda X: np.full(len(X), 1 / len(X))),
            {"regma": lambda X: np.full(len(X), 0.5)},
        )
        for hp, said in ((300, [IGNORED]), (170, [])):
            log = hp_log(tmp_path, monkeypatch, s3=hp)
            pt = AD._point(TAG, log, "regma", tools, "p1", "turn")
            assert list(pt.own_stats_warnings) == said
    finally:
        calc.close()


def usage_file(folder, spreads, name="2026-06-gen9championsvgc2026regma-1500.json"):
    """A month's usage file with these real spreads."""
    import json

    data = {"data": {k: {"Spreads": v} for k, v in spreads.items()}}
    (folder / name).write_text(json.dumps(data), encoding="utf-8")


class PlainCalc:
    """HP is 150 and one for each point."""

    def run(self, requests):
        return [
            dict(stats=dict(hp=150 + r["mon"]["sps"].get("hp", 0))) for r in requests
        ]


def test_known_hp_takes_the_real_spreads_that_have_it():
    """The candidates are averages, and none has his HP. Players who train that HP
    are in the usage file: theirs are used, not a stretched average."""
    from dataclasses import replace

    from wpa import own_stats as O

    unsaid = sheets_from_log(LOG)["p1"][2]
    mon = replace(unsaid, nature="Timid")
    low = Spread("timid", (2, 0, 0, 32, 0, 32), 1.0)
    real = {
        "Timid:20/0/0/14/0/32": 30.0,
        "Timid:20/0/14/16/0/16": 10.0,
        "Modest:20/0/0/32/0/14": 900.0,  # his sheet says Timid
        "Timid:2/0/0/32/0/32": 5000.0,  # not his HP
        "Timid:20/0/0/40/0/32": 70.0,  # not legal
    }
    got = O.hp_candidates(mon, [low], 170, None, PlainCalc(), real)
    assert [(s.sps, round(s.weight, 2)) for s in got] == [
        ((20, 0, 0, 14, 0, 32), 0.75),
        ((20, 0, 14, 16, 0, 16), 0.25),
    ]
    assert {s.nature for s in got} == {"timid"}
    # a sheet that shows no nature leaves them all open
    got = O.hp_candidates(unsaid, [low], 170, None, PlainCalc(), real)
    assert (got[0].nature, got[0].sps) == ("modest", (20, 0, 0, 32, 0, 14))


def test_a_few_real_spreads_do_not_push_out_a_candidate_with_that_hp():
    from wpa import own_stats as O

    mon = sheets_from_log(LOG)["p1"][2]
    fits = Spread("timid", (20, 0, 0, 24, 0, 22), 0.2)
    low = Spread("timid", (2, 0, 0, 32, 0, 32), 0.8)
    rare = {"Timid:20/0/32/14/0/0": 2.0}
    assert O.hp_candidates(mon, [low, fits], 170, None, PlainCalc(), rare) == [
        Spread("timid", fits.sps, 1.0)
    ]
    # but they beat a stretched average
    got = O.hp_candidates(mon, [low], 170, None, PlainCalc(), rare)
    assert [s.sps for s in got] == [(20, 0, 32, 14, 0, 0)]
    # and without any the average is stretched as before
    old = O.hp_candidates(mon, [low], 170, None, PlainCalc())
    assert O.hp_candidates(mon, [low], 170, None, PlainCalc(), {}) == old


def test_the_store_gives_a_pokemons_real_spreads(tmp_path):
    from types import SimpleNamespace

    from wpa.spreads import UsageStore

    usage_file(
        tmp_path,
        {
            "Charizard": {"Timid:2/0/0/32/0/32": 5.0},
            "Charizard-Mega-Y": {"Timid:17/0/16/9/0/24": 7.0},
        },
    )
    store = UsageStore(tmp_path)
    mon = SimpleNamespace(species="charizard", nature="Timid", sps=None)
    mega = "gen9championsvgc2026regma-1"
    assert store.real_spreads(mega, "|t:|1782000000\n", mon, None) == {
        "Timid:2/0/0/32/0/32": 5.0
    }
    unknown = SimpleNamespace(species="toxapex", nature="Bold", sps=None)
    assert store.real_spreads(mega, "|t:|1782000000\n", unknown, None) == {}


def test_a_review_with_only_the_hp_asks_the_store(tmp_path, monkeypatch):
    """Every caller goes through `review_priors`: the real spreads reach it, for the
    Pokemon with a known HP only, and a store without them changes nothing."""
    from types import SimpleNamespace

    from wpa import own_stats as O

    log = hp_log(tmp_path, monkeypatch, s3=170)
    sheets = sheets_from_log(LOG)
    asked = []

    class Store:
        def for_game(self, _tag, _log):
            return {}

        def real_spreads(self, tag, _log, mon, _dex):
            asked.append((tag, mon.species))
            return {f"{mon.nature or 'Timid'}:20/0/0/14/0/32": 50.0}

    usage = Store().for_game(TAG, log)
    got, said = O.review_priors(
        log, "p1", sheets, usage, None, PlainCalc(), O.real_from(Store(), TAG, log)
    )
    assert asked == [(TAG, sheets["p1"][2].species)] and said == []
    assert [s.sps for s in got["p1", 2]] == [(20, 0, 0, 14, 0, 32)]
    plain, _ = O.review_priors(log, "p1", sheets, usage, None, PlainCalc())
    without = SimpleNamespace(for_game=lambda *_: {})
    same, _ = O.review_priors(
        log, "p1", sheets, usage, None, PlainCalc(), O.real_from(without, TAG, log)
    )
    assert same == plain


def test_reviews_made_with_the_old_guess_are_not_reused(tmp_path, monkeypatch):
    from wpa import own_stats as O

    recorded = hp_log(tmp_path, monkeypatch, s3=170)
    assert O.cache_suffix(recorded).startswith("-own2-")
    # exact stat points are read as before, so those reviews stay good
    assert O.cache_suffix(prepared()).startswith("-own-")
