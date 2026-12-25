"""Issue 46: the capture check's page, served to this computer only."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest

from wpa import capture_page as P

GOOD = {
    "device": "USB Video",
    "picture": {"w": 1920, "h": 1080, "shape": "16:9"},
    "sharp": 0.9,
    "frames": {"fps": 60, "missed": 1, "share": 0.001, "longest": 33, "seconds": 30},
    "delay": {"typical": 80, "slow": 120, "readings": 200},
    "losses": {"times": 0, "longest": 0},
    "crop": {"x": 0, "y": 0, "w": 1, "h": 1},
}


@pytest.fixture
def served(tmp_path):
    server = P.serve(tmp_path / "devices.json", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", tmp_path / "devices.json"
    server.shutdown()
    server.server_close()


def ask(url, body=None, **headers):
    data = None if body is None else json.dumps(body).encode()
    if data:
        headers = {"Content-Type": "application/json", **headers}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers)) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def test_the_page_and_nothing_else(served):
    url, _ = served
    status, body, headers = ask(url + "/")
    assert status == 200 and b"Check your capture card" in body
    assert headers["Cache-Control"] == "no-store"
    assert ask(url + "/measure.js")[0] == 200 and ask(url + "/clock.html")[0] == 200
    for path in ("/../pyproject.toml", "/check.cjs", "/%2e%2e/README.md", "/x"):
        assert ask(url + path)[0] == 404


def test_only_this_computer_may_ask(served):
    url, kept = served
    # a page on the internet that finds the port can neither read nor write
    assert ask(url + "/kept", Host="evil.example")[0] == 403
    assert ask(url + "/kept", GOOD, Origin="https://evil.example")[0] == 403
    assert not kept.exists()


def test_a_result_is_kept_by_device(served):
    url, kept = served
    assert json.loads(ask(url + "/kept")[1]) == []
    status, body, _ = ask(url + "/kept", GOOD)
    assert status == 200 and [k["device"] for k in json.loads(body)] == ["USB Video"]
    ask(url + "/kept", {**GOOD, "device": "OBS Virtual Camera"})
    ask(url + "/kept", {**GOOD, "sharp": 0.5})  # measured again: the newer one
    got = json.loads(ask(url + "/kept")[1])
    assert [(k["device"], k["sharp"]) for k in got] == [
        ("OBS Virtual Camera", 0.9),
        ("USB Video", 0.5),
    ]
    assert json.loads(kept.read_text("utf-8")) == got


def test_what_is_not_a_result_is_refused(served):
    url, kept = served
    for bad in ([], {}, {"device": 3}, {**GOOD, "picture": "<img>"}, {**GOOD, "x": 1}):
        assert ask(url + "/kept", bad)[0] == 400
    assert ask(url + "/kept", {**GOOD, "device": "a" * 300})[0] == 400
    assert not kept.exists()
