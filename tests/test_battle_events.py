import copy
import json

import pytest

from wpa.battle_events import validate_capture


def capture():
    return {
        "version": 1,
        "game_id": "practice-1",
        "format": "regmd",
        "source": "iphone",
        "events": [
            {
                "id": "e1",
                "turn": 1,
                "kind": "move",
                "actor": "p1:1",
                "targets": None,
                "data": {"move": "protect"},
                "evidence": {"method": "ocr", "confidence": 0.9, "ref": "frame:10"},
            },
            {
                "id": "e2",
                "turn": 1,
                "kind": "hp",
                "actor": "p2:2",
                "targets": [],
                "data": {"lower": 0.49, "upper": 0.51},
                "evidence": {
                    "method": "vision",
                    "confidence": 0.8,
                    "ref": "frame:20",
                },
            },
        ],
    }


def test_round_trip_and_unknown_target():
    record = capture()
    original = copy.deepcopy(record)
    assert validate_capture(json.loads(json.dumps(record))) is None
    assert record == original
    assert record["events"][0]["targets"] is None


@pytest.mark.parametrize("change", ["duplicate", "turn", "hp", "confidence", "kind"])
def test_invalid_capture(change):
    record = capture()
    event = record["events"][1]
    if change == "duplicate":
        event["id"] = "e1"
    elif change == "turn":
        event["turn"] = 0
    elif change == "hp":
        event["data"]["upper"] = 0.2
    elif change == "confidence":
        event["evidence"]["confidence"] = float("nan")
    else:
        event["kind"] = "made-up"
    with pytest.raises(ValueError):
        validate_capture(record)
