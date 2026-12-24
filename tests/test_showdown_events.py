import json
from pathlib import Path

from wpa.showdown_events import convert, hp_bounds

GAME = "gen9championsvgc2026regmdbo3-1"


def test_duplicate_nicknames_are_resolved_by_active_slot():
    log = """|poke|p1|Garchomp|
|poke|p1|Kingambit|
|switch|p1a: Same|Garchomp|100/100
|switch|p1b: Same|Kingambit|100/100
|move|p1a: Same|Protect|p1a: Same
|swap|p1a: Same|1
|move|p1a: Same|Protect|p1a: Same"""
    events = convert(log, GAME)["events"]
    assert [e["actor"] for e in events if e["kind"] == "move"] == ["p1:1", "p1:2"]


LOG = """|poke|p1|Sneasler, L50|
|poke|p2|Primarina, L50|
|switch|p1a: Fast|Sneasler, L50|100/100
|switch|p2a: Song|Primarina, L50|100/100
|turn|1
|move|p1a: Fast|Poison Jab|p2a: Song
|split|p2
|-damage|p2a: Song|89/173
|-damage|p2a: Song|51/100
|-crit|p2a: Song
|-neverseen|p2a: Song
|turn|2
"""


def test_split_privacy_and_stable_identity():
    events = convert(LOG, GAME)["events"]
    moves = [event for event in events if event["kind"] == "move"]
    assert moves[0]["actor"] == "p1:1"
    assert moves[0]["targets"] == ["p2:1"]
    assert "89/173" not in json.dumps(events)
    hp = [event for event in events if event["kind"] == "hp"]
    assert hp[-1]["data"]["lower"] == 0.5
    assert hp[-1]["data"]["upper"] == 0.52
    assert any(event["kind"] == "unknown" for event in events)


def test_prefix_no_future_events():
    short = LOG.split("|turn|2")[0]
    events = convert(short, GAME)["events"]
    assert events == convert(LOG, GAME)["events"][: len(events)]


def test_unknown_actor_and_target():
    log = "|turn|1\n|move|p1a: Unknown|Protect|p2a: Unknown"
    event = convert(log, GAME)["events"][-1]
    assert event["actor"] is None
    assert event["targets"] is None


def test_truncated_split_and_invalid_hp():
    assert convert(LOG + "|split|p1\n|-damage|x|1/7", GAME) == convert(LOG, GAME)
    assert hp_bounds("0 fnt") == {"lower": 0.0, "upper": 0.0, "display": "0 fnt"}
    assert hp_bounds("10/0") is None


def test_real_md_replay():
    path = (
        Path(__file__).parent
        / "fixtures/md_games/gen9championsvgc2026regmdbo3-2723356241.json"
    )
    replay = json.loads(path.read_text(encoding="utf-8"))
    events = convert(replay["log"], replay["id"])["events"]
    assert sum(e["kind"] == "preview" for e in events) == 12
    assert any(e["kind"] == "move" for e in events)
    assert any(e["kind"] == "result" for e in events)
