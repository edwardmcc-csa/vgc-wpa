"""The page's helper: the video goes in, the events come out, the copy goes."""

import json
import threading
import time
from http.client import HTTPConnection

import pytest

from wpa.recording_page import server

RECORD = {
    "version": 1,
    "game_id": "g",
    "events": [{"kind": "turn"}, {"kind": "move", "actor": "p1:1", "targets": None}],
}


@pytest.fixture
def helper(tmp_path):
    seen = {}

    def read(video, title, say):
        seen.update(path=video, bytes=video.read_bytes(), title=title)
        say(1500)
        if title == "bad":
            raise ValueError("No moves could be read.")
        return RECORD

    web, path = server(read, tmp_path)
    threading.Thread(target=web.serve_forever, daemon=True).start()

    def ask(method, name, body=None, headers=None):
        there = HTTPConnection("127.0.0.1", web.server_address[1], timeout=10)
        there.request(method, name, body, headers or {})
        got = there.getresponse()
        return got.status, got.read()

    yield ask, path, seen, tmp_path
    web.shutdown()
    web.server_close()


def finished(ask, path):
    for _ in range(100):
        now = json.loads(ask("GET", path + "reading")[1])
        if now["state"] in ("done", "failed"):
            return now
        time.sleep(0.05)
    raise AssertionError("never finished")


def test_a_video_becomes_a_saved_capture_and_its_copy_is_deleted(helper):
    ask, path, seen, folder = helper
    status, _ = ask("POST", path + "read", b"film", {"X-Name": "My%20game.mp4"})
    assert status == 202
    now = finished(ask, path)
    assert now["record"] == RECORD
    assert now["summary"]["moves"] == 1
    assert seen["bytes"] == b"film" and seen["title"] == "My game"
    assert not seen["path"].exists()
    [kept] = folder.glob("My game *.json")
    assert json.loads(kept.read_text(encoding="utf-8")) == RECORD


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_a_failure_is_told_and_the_next_video_can_be_read(helper):
    ask, path, seen, _ = helper
    ask("POST", path + "read", b"film", {"X-Name": "bad.mov"})
    assert finished(ask, path) == {"state": "failed", "why": "No moves could be read."}
    assert not seen["path"].exists()
    for _ in range(50):
        if ask("POST", path + "read", b"film", {"X-Name": "good.mov"})[0] == 202:
            break
        time.sleep(0.05)
    assert finished(ask, path)["state"] == "done"


def test_only_the_page_is_served_and_only_at_its_address(helper):
    ask, path, *_ = helper
    status, body = ask("GET", path)
    assert status == 200 and b"Read this video" in body
    assert ask("GET", path + "capture.js")[0] == 200
    assert ask("GET", "/")[0] == 404
    assert ask("GET", "/capture.html")[0] == 404
    assert ask("GET", path + "..%2FREADME.md")[0] == 404
    assert ask("GET", path + "check.cjs")[0] == 404
    assert ask("POST", "/read", b"film", {"X-Name": "a.mp4"})[0] == 404
    assert ask("POST", path + "read", b"x", {"X-Name": "a.exe"})[0] == 400
