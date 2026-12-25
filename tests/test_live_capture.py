"""Issue 9: messages read live from a capture card, each once, with when it came."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest

from wpa import live_capture as L
from wpa.battle_events import project_capture, validate_capture

NAMES = {"latias", "latios", "protect"}


def said(*readings, names=NAMES):
    """Texts, or (text, ms), as the reader gives them; what became events."""
    live = L.Live("practice", "regmd", names)
    for i, r in enumerate(readings):
        text, ms = r if isinstance(r, tuple) else (r, 500 * i)
        live.reading(text, ms)
    return live


def texts(live):
    return [e["data"]["text"] for e in live.record["events"]]


def test_a_message_that_stays_is_one_event():
    live = said("Garchomp used Protect!", "Garchomp used Protect!", "Garchomp used")
    assert texts(live) == ["Garchomp used Protect!"]
    event = live.record["events"][0]
    # when it was on the screen, not when it was read
    assert event["evidence"] == {"method": "ocr", "confidence": 0.0, "ref": "ms:0"}
    validate_capture(live.record)


def test_a_message_that_is_still_being_written_waits():
    live = said("The opposing Whim", "The opposing Whimsicott us")
    assert texts(live) == []
    live.reading("The opposing Whimsicott used Tailwind!", 900)
    assert texts(live) == ["The opposing Whimsicott used Tailwind!"]
    # the time is when it began to appear
    assert live.record["events"][0]["evidence"]["ref"] == "ms:0"


def test_a_cut_message_is_kept_when_another_takes_its_place():
    live = said("Garchomp used Earthqu", "The opposing Latias fainted!")
    assert texts(live) == ["Garchomp used Earthqu", "The opposing Latias fainted!"]


def test_the_same_words_again_after_a_pause_are_a_second_event():
    live = said("Garchomp used Protect!", "", "Garchomp used Protect!")
    assert len(texts(live)) == 2


def test_a_misread_letter_is_not_a_second_message():
    live = said("The opposing Whimsicott fainted!", "The opposing Whirnsicott fainted!")
    assert len(texts(live)) == 1
    assert live.record["events"][0]["data"]["readings"] == [
        "The opposing Whimsicott fainted!",
        "The opposing Whirnsicott fainted!",
    ]


def test_two_names_that_look_alike_are_two_messages():
    assert len(texts(said("Latias used Protect!", "Latios used Protect!"))) == 2
    assert len(texts(said("Garchomp used Surf!", "Incineroar used Surf!"))) == 2


def test_late_readings_are_put_where_they_were_seen():
    live = said(("A used Surf!", 1000), ("", 2000), ("B used Surf!", 1500))
    assert texts(live) == ["A used Surf!"]  # an old picture: too late to place
    assert live.dropped == 1


def test_corrections_keep_what_was_read():
    live = said("Garchomp used Protecl!")
    first = live.record["events"][0]["id"]
    live.correct(first, "Protect", "Garchomp")
    raw = live.record["events"]
    assert raw[0]["data"]["text"] == "Garchomp used Protecl!"
    now = project_capture(live.record)["events"]
    assert [e["data"]["move"] for e in now] == ["Protect"]
    live.correct(raw[-1]["id"], "Detect", "Garchomp")  # and a correction corrected
    assert [e["data"]["move"] for e in project_capture(live.record)["events"]] == [
        "Detect"
    ]
    with pytest.raises(ValueError):
        live.correct("no such", "Surf", "")


def test_a_lost_source_is_a_marked_hole():
    live = said("Garchomp used Protect!")
    live.lost(4000, 9000)
    hole = live.record["events"][-1]
    assert hole["kind"] == "unknown" and hole["data"] == {"lost_ms": 5000}
    # what is on the screen when it comes back is a new event
    live.reading("Garchomp used Protect!", 9100)
    assert len(live.record["events"]) == 3


def test_turns_are_marked_by_hand():
    live = said("Garchomp used Protect!")
    live.turn(3000)
    live.reading("Garchomp used Earthquake!", 3500)
    assert [e["turn"] for e in live.record["events"]] == [0, 1, 1]
    # a correction stays in the turn of what it corrects
    live.correct(live.record["events"][0]["id"], "Detect", "Garchomp")
    assert live.record["events"][-1]["turn"] == 0
    validate_capture(live.record)


def test_how_fast_and_how_right():
    truth = [(0, "A used Surf!"), (1000, "B fainted!"), (2000, "C used Protect!")]
    rows = [(0, 120, "A used Surf!"), (1010, 1300, "B fainted!"), (5000, 5100, "x")]
    got = L.score(truth, rows)
    assert (got["shown"], got["right"], got["missed"], got["extra"]) == (3, 2, 1, 1)
    assert got["typical_ms"] == 120 and got["slow_ms"] == 300
    assert L.score(truth, [])["typical_ms"] is None


# ---- the server ----


@pytest.fixture
def served(tmp_path):
    seen = []

    def reader(image: bytes) -> str:
        seen.append(image)
        return image.decode()

    server = L.serve(reader, tmp_path / "live", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", tmp_path / "live", seen
    server.shutdown()
    server.server_close()


def ask(url, body=None, kind="application/json", **headers):
    data = None if body is None else body
    if data is not None and not isinstance(data, bytes):
        data = json.dumps(data).encode()
    headers = {"Content-Type": kind, **headers}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers)) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_nothing_is_read_before_it_is_called_practice(served):
    url, folder, seen = served
    assert ask(url + "/live.html")[0] == 200
    assert ask(url + "/frame?at=1", b"A used Surf!", "image/jpeg")[0] == 409
    for no in ({}, {"practice": False}, {"practice": "yes"}):
        assert ask(url + "/start", no)[0] == 400
    assert not seen and not folder.exists()


def test_a_practice_game_from_start_to_file(served):
    url, folder, _ = served
    assert ask(url + "/start", {"practice": True, "regulation": "regmd"})[0] == 200
    status, body = ask(url + "/frame?at=100", b"A used Surf!", "image/jpeg")
    events = json.loads(body)["events"]
    assert status == 200 and events[0]["data"]["text"] == "A used Surf!"
    ask(url + "/turn", {"at": 200})
    ask(url + "/frame?at=250", b"", "image/png")  # nothing there: not sent to be read
    ask(url + "/correct", {"id": events[0]["id"], "move": "Dive", "actor": "A"})
    ask(url + "/lost", {"from": 300, "to": 900})
    file = next(folder.glob("*.json"))
    record = json.loads(file.read_text("utf-8"))
    validate_capture(record)
    assert len(record["events"]) == 4
    # no picture is kept, and no win chance or advice is given
    assert [f.suffix for f in folder.iterdir()] == [".json"]
    assert not {"advice", "win_chance"} & set(json.loads(body))
    # a second game gets its own file
    ask(url + "/start", {"practice": True})
    ask(url + "/frame?at=5", b"B fainted!", "image/jpeg")
    assert len(list(folder.glob("*.json"))) == 2


def test_other_pages_are_kept_out(served):
    url, _, seen = served
    ask(url + "/start", {"practice": True})
    evil = {"Origin": "https://evil.example"}
    assert ask(url + "/frame?at=1", b"x", "image/jpeg", **evil)[0] == 403
    assert ask(url + "/start", {"practice": True}, Host="evil.example")[0] == 403
    assert ask(url + "/frame?at=x", b"x", "image/jpeg")[0] == 400
    assert not seen
