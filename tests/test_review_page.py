"""#8: what the review page is given (`wpa.review_page`), and the two ways to open it.
The page itself is checked in a browser by review/check.cjs."""

from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request
from copy import deepcopy
from pathlib import Path

import pytest

from wpa import replay as RP
from wpa import review_page as P

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "tests/fixtures/md_games/gen9championsvgc2026regmdbo3-2723356241.json"
TEXT = GAME.read_text(encoding="utf-8")
TAG, LOG = RP.from_text(TEXT, GAME.name)
YOU, THEY = RP.players(LOG)["p1"], RP.players(LOG)["p2"]


def row(turn, **more):
    act = {"user": 1, "kind": "switch", "move": "", "switch_to": 5, "target": None}
    return {
        "tag": TAG,
        "format": "regmd",
        "turn": turn,
        "kind": "turn",
        "point": turn,
        "role": "p1",
        "before": 0.6,
        "after": 0.5,
        "choice": -0.02,
        "position": 0.0,
        "theirs": 0.02,
        "dice": -0.1,
        "vs_best": -0.05 * turn,
        "compared": 40,
        "best": [{**act, "mega": False}],
        "found": True,
        "partial": [],
        "unknown": 0,
        **more,
    }


def answer(kind, result, **more):
    return {
        "schema": "vgc-engine-1",
        "job": "j",
        "kind": kind,
        "game": TAG,
        "status": "complete",
        "engine": {"models": "abc", "commit": "def", "changed_code": None},
        "error": None,
        "result": result,
        **more,
    }


WHOLE = answer("replay", {"records": [row(1), row(2), row(3), row(1, role="p2")]})
ADVICE = answer(
    "advice",
    {
        "turn": 2,
        "side": "p1",
        "win_chance": 0.6,
        "after_a_typical_choice": 0.5,
        "choices_the_rules_allow": 118,
        "note": "",
        "choices": [
            {
                "choice": f"choice {i}",
                "win_chance": 0.7 - i / 100,
                "how_often_chosen": 0,
            }
            for i in range(20)
        ],
        "their_replies": [{"choice": "reply", "chance": 0.4}],
    },
)


def test_a_game_as_the_page_reads_it():
    d = P.document(WHOLE, TEXT, YOU, [ADVICE])
    assert (d["schema"], d["side"], d["won"]) == ("vgc-review-2", "p1", True)
    assert d["format"] == "Reg M-D"
    assert [m["species"] for m in d["you"]][:2] == ["Regigigas", "Alcremie"]
    assert len(d["they"]) == 6 and d["they"][0]["moves"]
    first, second, third = d["decisions"]
    assert second["best"] == "Alcremie switch to Rillaboom"
    assert second["happened"][0].startswith("You: Alcremie Entrainment")
    assert second["parts"] == {
        "choice": -0.02,
        "position": 0.0,
        "theirs": 0.02,
        "dice": -0.1,
    }
    assert first["alternatives"] is None and third["alternatives"] is None
    assert len(second["alternatives"]["choices"]) == P.ALTERNATIVES
    assert second["alternatives"]["choices"][0]["text"] == "choice 0"


def test_no_player_is_named():
    said = json.dumps(P.document(WHOLE, TEXT, YOU, [ADVICE]), ensure_ascii=False)
    for who in (YOU, THEY):
        assert who.lower() not in said.lower()


def test_what_is_less_sure_is_said():
    assert P.doubts(row(1)) == []
    r = row(1, found=False, partial=["move:x"], unknown=2, best_rare=True)
    said = " ".join(P.doubts(r))
    for words in ("rough figure", "move:x", "2 of their Pokemon", "rarely make"):
        assert words in said
    whole = deepcopy(WHOLE)
    whole["result"]["records"] = [row(1, skipped="too slow", choice=None)]
    (only,) = P.document(whole, TEXT, YOU)["decisions"]
    assert only["parts"] is None  # not shown as nought
    assert "too slow" in only["doubts"][0]


@pytest.mark.parametrize(
    "change, words",
    [
        ({"status": "running"}, "has not finished"),
        ({"kind": "advice"}, "expected the engine's replay"),
        ({"schema": "other"}, "expected the engine's replay"),
        ({"game": "another-1"}, "another game"),
    ],
)
def test_an_answer_that_is_not_this_games_review_is_refused(change, words):
    with pytest.raises(P.PageError, match=words):
        P.document({**WHOLE, **change}, TEXT, YOU)


def test_advice_for_the_other_side_is_refused():
    other = deepcopy(ADVICE)
    other["result"]["side"] = "p2"
    with pytest.raises(P.PageError, match="another game or side"):
        P.document(WHOLE, TEXT, YOU, [other])


def test_one_file_holds_the_page_and_the_games():
    doc = P.document(WHOLE, TEXT, YOU)
    doc["you"][0]["item"] = "</script><script>boom()</script><!--"
    html = P.single_file([doc])
    assert not re.search(r"<(?:script|img|iframe)[^>]*\bsrc=|<link", html)
    assert "url(" not in html and "@import" not in html
    inside = re.search(
        r'<script id="games" type="application/json">(.*?)</script>', html, re.S
    )
    assert inside is not None and json.loads(inside.group(1)) == [doc]
    assert "boom()</script>" not in html
    assert html.count("function readGames") == 1


def test_the_games_kept_are_listed_latest_first(tmp_path):
    for name, when in (("a", 1), ("b", 3), ("c", 2)):
        d = {"schema": P.SCHEMA, "game": name, "played": when}
        (tmp_path / f"{name}.json").write_text(json.dumps(d), encoding="utf-8")
    (tmp_path / "other.json").write_text('{"schema": "vgc-engine-1"}', encoding="utf-8")
    assert [d["game"] for d in P.kept(tmp_path)] == ["b", "c", "a"]


class Door:
    """The engine's door, with answers ready."""

    def __init__(self, broken=False):
        self.asked, self.broken = [], broken

    def submit(self, request):
        self.asked.append((request["kind"], request.get("turn")))
        if self.broken:
            error = {"code": "cannot_review", "message": "no team sheets"}
            return {"status": "failed", "job": "j", "error": error}
        if request["kind"] == "replay":
            return {**WHOLE, "status": "running"}
        advice = deepcopy(ADVICE)
        advice["result"]["turn"] = request["turn"]
        return advice

    def wait(self, job, seconds):
        return WHOLE


def test_a_review_looks_closer_at_the_turns_that_cost_most(tmp_path, capsys):
    door = Door()
    page = P.review(GAME, YOU, 2, tmp_path, door)
    assert door.asked == [("replay", None), ("advice", 3), ("advice", 2)]
    (doc,) = P.kept(tmp_path)
    listed = [d["turn"] for d in doc["decisions"] if d["alternatives"]]
    assert listed == [2, 3]
    assert page == tmp_path / "page.html" and TAG in page.read_text(encoding="utf-8")


def test_what_the_engine_refuses_is_said_and_nothing_is_kept(tmp_path):
    with pytest.raises(P.PageError, match="no team sheets"):
        P.review(GAME, YOU, 2, tmp_path, Door(broken=True))
    assert list(tmp_path.iterdir()) == []


def test_the_phone_gets_the_page_at_its_secret_address_only(tmp_path):
    page = tmp_path / "page.html"
    page.write_text("<p>hello</p>", encoding="utf-8")
    web, path = P.server(page, "127.0.0.1")
    again, other = P.server(page, "127.0.0.1")
    again.server_close()
    assert path != other and len(path) > 12
    threading.Thread(target=web.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{web.server_address[1]}"
    try:
        with urllib.request.urlopen(base + path, timeout=5) as got:
            assert got.read() == b"<p>hello</p>"
            assert got.headers["Cache-Control"] == "no-store"
        for wrong in ("/", "/page.html", path + "x", "/../page.html"):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(base + wrong, timeout=5)
            assert e.value.code == 404
    finally:
        web.shutdown()
        web.server_close()
