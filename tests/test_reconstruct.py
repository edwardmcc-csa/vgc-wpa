from copy import deepcopy

import pytest

from wpa.reconstruct import errors, reconstruct
from wpa.video_import import capture


def test_fragments_and_order():
    raw = capture(
        [
            "Alpha used Protect",
            "Alpha used Protect!",
            "Beta used Protect!",
            "Beta fainted!",
        ],
        "g",
        "test",
    )
    before = deepcopy(raw)
    events = reconstruct(raw, {"game_id": "g"})["events"]
    assert raw == before
    assert len(events) == 3 and events[0]["refs"] == ["ocr-0", "ocr-1"]
    assert events[0]["turn"] == 0 and events[0]["targets"] is None
    scores = errors(events, {"move": [[0, "Protect"]], "faint": [[1500, "faint"]]})
    assert scores["move"]["false_positives"] == 1
    assert scores["faint"]["matches"] == 1


def test_hud():
    raw = capture(["Alpha used Surf!", "", "", "", "Alpha fainted!"], "g", "test")
    for e in raw["events"]:
        e["evidence"]["ref"] = f"ms:{int(e['evidence']['ref'][3:]) + 500}"
    notes = dict(
        game_id="g",
        turns=[[1, 0, 2000], [2, 2000, 3000], [3, 3000, 4000], [5, 5000, 6000]],
        aliases={"Alpha": "p1:1"},
        links={"ocr-0": {"target_positions": ["p2a", "p2b"]}},
        hud=[
            dict(ms=0, kind="switch", actor="p1:1", data=dict(position="p1a")),
            dict(ms=5, kind="switch", actor="p2:1", data=dict(position="p2a")),
            dict(
                ms=10,
                kind="move",
                position="p1a",
                data=dict(move="Protect", phase="selected"),
            ),
            dict(
                ms=200,
                kind="field",
                data=dict(key="p1-tailwind", value="on", duration=2),
            ),
            dict(ms=600, kind="hp", position="p2a", data=dict(lower=0.4, upper=0.5)),
            dict(ms=700, kind="status", position="p2a", data=dict(status="burn")),
            dict(
                ms=2600,
                kind="switch",
                actor="p1:3",
                data=dict(position="p1a", forced=True),
            ),
            dict(ms=3100, kind="field", data=dict(key="terrain", value="grass")),
            dict(ms=5100, kind="move", position="p1a", data=dict(move="Protect")),
        ],
    )
    result = reconstruct(raw, notes)
    rows = result["events"]
    assert rows[2]["data"]["phase"] == "selected"
    assert rows[4]["data"]["phase"] == "executed" and rows[4]["targets"] is None
    assert rows[7]["state"]["mons"]["p2:1"] == {"hp": [0.4, 0.5], "status": "burn"}
    assert "p1a" not in rows[7]["state"]["active"]
    assert rows[8]["state"]["active"]["p1a"] == "p1:3"
    assert "p1-tailwind" in rows[8]["state"]["field"]
    assert "p1-tailwind" not in rows[9]["state"]["field"]
    assert result["missing_turns"] == [4] and rows[-1]["actor"] is None


@pytest.mark.parametrize("turns", [[[1, 0, 20], [2, 10, 30]], [[2, 0, 1], [1, 1, 2]]])
def test_reject_windows(turns):
    with pytest.raises(ValueError):
        reconstruct(capture(["text"], "g", "test"), dict(game_id="g", turns=turns))


def test_same_move_distinct_actors():
    raw = capture(
        ["The opposing Alpha used Protect!", "The opposing Bravo used Protect!"],
        "g",
        "test",
    )
    assert len(reconstruct(raw, {"game_id": "g"})["events"]) == 2


def test_demo():
    from wpa.reconstruct_demo import demo

    result = demo()
    assert result["events"][1]["targets"] == ["p2:1"]
    assert result["events"][-1]["state"]["active"] == {"p2a": "p2:2"}
    assert result["missing_turns"] == [2]


def test_separate_linked_slots():
    raw = capture(
        ["The opposing used Protect!", "The opposing X used Protect!"], "g", "test"
    )
    notes = {
        "game_id": "g",
        "links": {"ocr-0": {"actor": "p2:1"}, "ocr-1": {"actor": "p2:2"}},
    }
    assert len(reconstruct(raw, notes)["events"]) == 2
