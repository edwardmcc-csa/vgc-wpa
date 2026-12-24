"""Issue 5: what each event may hold, who it belongs to, and the round trip:
a Showdown game turned into events and back is the same game, with nothing
added and nothing lost."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wpa.battle_events import payload_problems, validate_capture
from wpa.event_board import boards
from wpa.showdown_events import battle_lines, convert, main, protocol_lines

GAME = "gen9championsvgc2026regmdbo3-1"
FIXTURES = sorted((Path(__file__).parent / "fixtures/md_games").glob("gen9*.json"))

START = """|player|p1|Secret Name|1|1500
|player|p2|Other Name|2|1400
|poke|p1|Froslass, L50, F|
|poke|p1|Zoroark-Hisui, L50|
|poke|p1|Kingambit, L50|
|poke|p2|Salamence, L50, M|
|poke|p2|Palafin, L50|
|switch|p1a: Frosty|Froslass, L50, F|100/100
|switch|p1b: King|Kingambit, L50|100/100
|switch|p2a: Salamence|Salamence, L50, M|100/100
|turn|1
"""


def events(log, kind=None):
    got = convert(START + log, GAME)["events"]
    return [e for e in got if kind is None or e["kind"] == kind]


def same(capture):
    """The events without the line numbers they came from: an event that points at
    another one points at its place in the list."""
    place = {e["id"]: i for i, e in enumerate(capture["events"])}
    return [
        {
            **{k: v for k, v in e.items() if k not in ("id", "evidence")},
            "since": place.get(e["data"].get("mistaken_since")),
            "data": {k: v for k, v in e["data"].items() if k != "mistaken_since"},
        }
        for e in capture["events"]
    ]


# ---- whose event it is ----------------------------------------------------


def test_a_mega_that_comes_back_in_is_the_same_pokemon():
    got = events(
        "|detailschange|p1a: Frosty|Froslass-Mega, L50, F\n"
        "|switch|p1a: King|Kingambit, L50|100/100\n"
        "|switch|p1a: Frosty|Froslass-Mega, L50, F|80/100\n"
        "|move|p1a: Frosty|Blizzard|p2a: Salamence\n"
        "|switch|p2a: Fin|Palafin-Hero, L50|100/100"
    )
    assert [e["actor"] for e in got if e["kind"] == "move"] == ["p1:1"]
    assert [e["actor"] for e in got if e["kind"] == "switch"][-1] == "p2:2"


def test_two_pokemon_that_could_both_be_it_stay_unknown():
    log = START.replace("Zoroark-Hisui", "Froslass-Mega") + (
        "|switch|p1a: X|Froslass-Mega-Z, L50|100/100"
    )
    last = [e for e in convert(log, GAME)["events"] if e["kind"] == "switch"][-1]
    assert last["actor"] is None


def test_a_cure_on_the_bench_belongs_to_the_pokemon_with_that_name():
    got = events("|-curestatus|p1: Frosty|brn|[silent]", "status")
    assert got[-1]["actor"] == "p1:1"


def test_illusion_is_flagged_before_and_put_right_after():
    got = events(
        "|switch|p1b: Frosty|Froslass, L50, F|100/100\n"
        "|move|p1b: Frosty|Night Daze|p2a: Salamence\n"
        "|replace|p1b: Zoro|Zoroark-Hisui, L50\n"
        "|move|p1b: Zoro|Protect|p1b: Zoro"
    )
    first, revealed = [e for e in got if e["kind"] == "switch"][-2:]
    assert first["data"]["illusion_possible"] is True  # the team has one
    assert revealed["actor"] == "p1:2"
    assert revealed["data"]["mistaken_since"] == first["id"]
    assert [e["actor"] for e in got if e["kind"] == "move"] == ["p1:1", "p1:2"]
    # the first move is left as it was seen; no later knowledge is written back
    assert (
        events("|switch|p2a: Fin|Palafin, L50|100/100")[-2]["data"]["illusion_possible"]
        is False
    )


# ---- what it holds --------------------------------------------------------


@pytest.mark.parametrize(
    "line, kind, holds",
    [
        ("|-status|p2a: Salamence|brn", "status", {"status": "brn", "state": "set"}),
        ("|-boost|p1a: Frosty|spa|2", "boost", {"stat": "spa", "change": 2}),
        ("|-unboost|p1a: Frosty|atk|1", "boost", {"stat": "atk", "change": -1}),
        ("|-setboost|p1a: Frosty|atk|6", "boost", {"stat": "atk", "to": 6}),
        ("|-clearallboost", "boost", {"cleared": "all"}),
        (
            "|-weather|Snowscape|[from] ability: Snow Warning|[of] p1a: Frosty",
            "field",
            {"field": "weather", "name": "Snowscape", "state": "start"},
        ),
        ("|-weather|none", "field", {"field": "weather", "name": None, "state": "end"}),
        (
            "|-weather|Snowscape|[upkeep]",
            "field",
            {"field": "weather", "name": "Snowscape", "state": "goes on"},
        ),
        (
            "|-fieldstart|move: Trick Room|[of] p1a: Frosty",
            "field",
            {"field": "room", "name": "Trick Room", "state": "start"},
        ),
        (
            "|-sidestart|p2: Other Name|move: Tailwind",
            "field",
            {"field": "side", "side": "p2", "name": "Tailwind", "state": "start"},
        ),
        (
            "|-enditem|p1b: King|Chople Berry|[eat]",
            "item",
            {"item": "Chople Berry", "state": "gone"},
        ),
        (
            "|-ability|p2a: Salamence|Intimidate|boost",
            "ability",
            {"ability": "Intimidate", "state": "shown"},
        ),
        (
            "|detailschange|p1a: Frosty|Froslass-Mega, L50, F",
            "forme",
            {"forme": "Froslass-Mega", "lasts": True},
        ),
        ("|-miss|p1a: Frosty|p2a: Salamence", "effect", {"effect": "miss"}),
        ("|cant|p1a: Frosty|flinch", "effect", {"effect": "cannot move"}),
        ("|-neverseen|p1a: Frosty|x", "unknown", {}),
    ],
)
def test_each_kind_says_what_happened_in_named_fields(line, kind, holds):
    got = events(line)[-1]
    assert got["kind"] == kind
    assert {k: got["data"].get(k) for k in holds} == holds


def test_no_players_name_is_in_the_events():
    got = convert(
        START + "|-sidestart|p1: Secret Name|move: Tailwind\n"
        "|-message|Other Name forfeited.\n|win|Secret Name",
        GAME,
    )
    text = json.dumps(got)
    assert "Secret Name" not in text and "Other Name" not in text
    assert got["events"][-1]["data"]["winner"] == "p1"


def test_the_set_and_the_game_in_it_are_read_from_the_game_itself():
    line = (
        '|uhtml|bestof|<h2><strong>Game 2</strong> of <a href="/game-bestof3-'
        'gen9championsvgc2026regmdbo3-9">a best-of-3</a></h2>\n'
    )
    got = convert(line + START, GAME)
    assert got["set"] == {
        "set_id": "gen9championsvgc2026regmdbo3-9",
        "game": 2,
        "score_entering": None,  # only an earlier game says that
    }
    assert convert(START, GAME)["set"] is None


def test_wrong_contents_are_named():
    capture = convert(START + "|-boost|p1a: Frosty|spa|2", GAME)
    assert payload_problems(capture) == []
    bad = json.loads(json.dumps(capture))
    bad["events"][-1]["data"]["change"] = "two"
    assert "change" in payload_problems(bad)[0]
    bad = json.loads(json.dumps(capture))
    bad["events"][-1]["actor"] = "p1:6"  # never shown at preview
    assert "p1:6" in payload_problems(bad)[0]


def test_what_a_camera_could_not_read_is_not_a_problem():
    record = {
        "version": 1,
        "game_id": "g",
        "format": "regmd",
        "source": "iphone",
        "events": [
            {
                "id": "1",
                "turn": 1,
                "kind": "status",
                "actor": None,
                "targets": None,
                "data": {},
                "evidence": {"method": "ocr", "confidence": 0.4, "ref": "frame:1"},
            }
        ],
    }
    validate_capture(record)
    assert payload_problems(record) == ["event 1 (status): status is not known"]


# ---- the round trip, on real games ----------------------------------------


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem[-10:])
def test_a_real_game_comes_back_the_same_line_for_line(path):
    replay = json.loads(path.read_text(encoding="utf-8"))
    capture = json.loads(json.dumps(convert(replay["log"], replay["id"])))
    lines = protocol_lines(capture)
    # nothing added, nothing lost: its battle lines, in order
    assert lines == battle_lines(replay["log"])
    again = convert("\n".join(lines), replay["id"])
    assert same(again) == same(capture)
    assert payload_problems(capture) == []


# ---- the board the events add up to ----------------------------------------


def test_the_board_follows_the_pokemon_not_the_place():
    got = boards(
        convert(
            START + "|-damage|p1a: Frosty|40/100 brn\n"
            "|switch|p1a: Zoro|Zoroark-Hisui, L50|100/100\n"
            "|turn|2\n|-damage|p1a: Zoro|0 fnt\n|faint|p1a: Zoro\n|turn|3\n",
            GAME,
        )
    )
    frosty = got[2]["p1:1"]
    assert (frosty.lower, frosty.upper, frosty.place) == (0.39, 0.41, None)
    assert got[2]["p1:2"].place == "p1a"
    assert got[3]["p1:2"].fainted and not got[2]["p1:2"].fainted


def test_the_board_moves_the_damage_to_the_pokemon_behind_the_illusion():
    got = boards(
        convert(
            START + "|switch|p1b: Frosty|Froslass, L50, F|100/100\n"
            "|-damage|p1b: Frosty|30/100\n"
            "|replace|p1b: Zoro|Zoroark-Hisui, L50\n|turn|2\n",
            GAME,
        )
    )
    assert got[2]["p1:1"].upper == 1.0  # the real Froslass was never hit
    assert got[2]["p1:2"].upper == 0.31 and got[2]["p1:2"].place == "p1b"


def test_a_revived_pokemon_is_back_on_the_board():
    got = boards(
        convert(
            START + "|-damage|p1a: Frosty|0 fnt\n|faint|p1a: Frosty\n|turn|2\n"
            "|-heal|p1: Frosty|50/100|[silent]\n|turn|3\n",
            GAME,
        )
    )
    assert got[2]["p1:1"].fainted
    assert not got[3]["p1:1"].fainted and got[3]["p1:1"].upper == 0.51


def test_a_folder_of_games_can_be_checked_in_one_go(tmp_path, capsys):
    replay = json.loads(FIXTURES[0].read_text(encoding="utf-8"))
    logs = {replay["id"]: [0, replay["log"]]}
    (tmp_path / "logs_x.json").write_text(json.dumps(logs), encoding="utf-8")
    main(["--check", str(tmp_path)])
    said = capsys.readouterr().out
    assert "1 games" in said and "came back different: 0" in said
