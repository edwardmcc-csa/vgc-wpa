"""Issue 6: one local door to the engine. A request and every answer are plain JSON;
a bad request is refused with a code before any work; work runs one at a time in the
background; and every answer names the models that gave it."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from wpa import engine_api
from wpa.engine_api import Engine, EngineError, main, model_version

GAME = "gen9championsvgc2026regmdbo3-1"
LOG = """|player|p1|Alpha|1|1500
|player|p2|Beta|2|1400
|tier|[Gen 9 Champions] VGC 2026 Reg M-D (Bo3)
|showteam|p1|Froslass||||Protect|Timid||||||
|showteam|p2|Salamence||||Protect|Timid||||||
|turn|1
|turn|2
|win|Alpha"""
VERSION = {"models": "abc", "commit": "123", "changed_code": 0}


def ask(**more):
    game = json.dumps({"id": GAME, "log": more.pop("log", LOG)})
    return {"kind": "replay", "replay": game, "player": "alpha", **more}


@pytest.fixture
def engine():
    made = []

    def make(work=lambda r: {"records": []}, **more):
        more.setdefault("version", lambda: dict(VERSION))
        made.append(Engine(work=work, **more))
        return made[-1]

    yield make
    for e in made:
        e.close()


def test_a_request_is_answered_in_the_background(engine):
    go = threading.Event()

    def work(request):
        go.wait(5)
        return {"side": request["side"], "nan": float("nan")}

    e = engine(work)
    first = e.submit(ask())
    assert first["status"] in ("queued", "running") and first["result"] is None
    assert first["schema"] == "vgc-engine-1"
    go.set()
    last = e.wait(first["job"], 5)
    assert last["status"] == "complete" and last["error"] is None
    assert last["result"] == {"side": "p1", "nan": None}  # JSON has no NaN
    assert last["engine"] == VERSION
    json.dumps(last, allow_nan=False)


@pytest.mark.parametrize(
    "request_, code",
    [
        ("words", "bad_request"),
        ({**ask(), "kind": "both"}, "bad_request"),
        ({**ask(), "surprise": 1}, "bad_request"),
        ({**ask(), "player": " "}, "bad_request"),
        ({**ask(), "turn": 1}, "bad_request"),  # a replay review has no turn
        ({**ask(), "kind": "advice"}, "bad_request"),  # advice needs one
        ({**ask(), "kind": "advice", "turn": True}, "bad_request"),
        ({**ask(), "kind": "advice", "turn": 9}, "no_such_turn"),
        ({**ask(), "hidden": "yes"}, "bad_request"),
        ({**ask(), "replay": "{"}, "bad_replay"),
        ({**ask(), "replay": "x" * 5_000_000}, "too_large"),
        (ask(log=LOG.replace("|win|Alpha", "")), "unfinished_game"),
        ({**ask(), "player": "Gamma"}, "player_not_in_game"),
        (
            {
                **ask(),
                "replay": json.dumps(
                    {"id": "gen9ou-1", "log": LOG.replace("Champions", "OU")}
                ),
            },
            "unsupported_format",
        ),
        ({**ask(), "replay": json.dumps({"id": "../x", "log": LOG})}, "bad_replay"),
    ],
)
def test_a_bad_request_is_refused_before_any_work(engine, request_, code):
    ran = []
    answer = engine(ran.append).submit(request_)
    assert answer["status"] == "refused" and answer["error"]["code"] == code
    assert answer["job"] is None and answer["error"]["message"] and not ran


def test_what_the_engine_says_about_a_game_reaches_the_caller(engine):
    def work(_):
        raise EngineError("cannot_review", "this game shows no team sheets")

    e = engine(work)
    got = e.wait(e.submit(ask())["job"], 5)
    assert got["status"] == "failed"
    assert got["error"] == {
        "code": "cannot_review",
        "message": "this game shows no team sheets",
    }


def test_a_crash_gives_a_code_and_no_private_path(engine):
    def work(_):
        raise FileNotFoundError("C:\\Users\\someone\\secret.txt")

    e = engine(work)
    got = e.wait(e.submit(ask())["job"], 5)
    assert got["error"]["code"] == "engine_error"
    assert "secret" not in json.dumps(got) and "FileNotFoundError" in json.dumps(got)


def test_the_same_request_is_the_same_job_until_the_models_change(engine):
    ran, now = [], dict(VERSION)
    e = engine(lambda r: ran.append(1) or {}, version=lambda: dict(now))
    one = e.submit(ask())
    e.wait(one["job"], 5)
    assert e.submit(ask())["job"] == one["job"] and len(ran) == 1
    now["models"] = "other"
    two = e.submit(ask())
    assert e.wait(two["job"], 5)["engine"]["models"] == "other"
    assert two["job"] != one["job"] and len(ran) == 2
    assert e.status(one["job"])["engine"]["models"] == "abc"


def test_models_that_change_during_the_work_spoil_the_answer(engine):
    now = dict(VERSION)

    def work(_):
        now["models"] = "other"
        return {}

    e = engine(work, version=lambda: dict(now))
    got = e.wait(e.submit(ask())["job"], 5)
    assert got["status"] == "failed" and got["result"] is None
    assert got["error"]["code"] == "engine_changed"


def test_a_failed_job_can_be_asked_again(engine):
    tries = []

    def work(_):
        tries.append(1)
        if len(tries) == 1:
            raise RuntimeError
        return {"ok": True}

    e = engine(work)
    first = e.submit(ask())
    assert e.wait(first["job"], 5)["status"] == "failed"
    again = e.submit(ask())
    assert e.wait(again["job"], 5)["status"] == "complete"


def test_one_at_a_time_a_full_queue_and_a_cancelled_job(engine):
    go, most, now = threading.Event(), [0], [0]

    def work(_):
        now[0] += 1
        most[0] = max(most[0], now[0])
        go.wait(5)
        now[0] -= 1
        return {}

    e = engine(work, waiting=1)
    a = e.submit(ask())
    while e.status(a["job"])["status"] != "running":
        pass
    b = e.submit(ask(hidden=True))
    assert b["status"] == "queued"
    full = e.submit(ask(kind="advice", turn=1))
    assert full["status"] == "refused" and full["error"]["code"] == "busy"
    assert e.cancel(a["job"])["status"] == "running"  # too late for that one
    assert e.cancel(b["job"])["status"] == "cancelled"
    go.set()
    assert e.wait(a["job"], 5)["status"] == "complete" and most[0] == 1


def test_an_unknown_job_is_said_to_be_unknown(engine):
    got = engine().status("nope")
    assert got["status"] == "refused" and got["error"]["code"] == "no_such_job"


def test_the_version_comes_from_the_files_themselves(tmp_path):
    folder = tmp_path / "models_v4"
    folder.mkdir()
    (folder / "a.json").write_text("1", encoding="utf-8")
    one = model_version(tmp_path)
    assert one == model_version(tmp_path)
    (folder / "a.json").write_text("2", encoding="utf-8")
    assert model_version(tmp_path)["models"] != one["models"]


def test_from_the_command_line(tmp_path, monkeypatch, capsys):
    game = tmp_path / "game.json"
    game.write_text(json.dumps({"id": GAME, "log": LOG}), encoding="utf-8")
    monkeypatch.setattr(engine_api, "run_request", lambda r: {"kind": r["kind"]})
    monkeypatch.setattr(engine_api, "model_version", lambda: dict(VERSION))
    out = tmp_path / "answer.json"
    main([str(game), "--player", "Beta", "--turn", "2", "--out", str(out)])
    got = json.loads(out.read_text(encoding="utf-8"))
    assert got["result"] == {"kind": "advice"} and "complete" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main([str(game), "--player", "Nobody", "--out", str(out)])


MODELS = [Path("models_v4_avg/regmd"), Path("models_v4/policy.json")]


@pytest.mark.skipif(
    not all(p.exists() for p in MODELS), reason="needs the models, which git lacks"
)
def test_a_real_game_through_the_real_engine():
    path = "tests/fixtures/md_games/gen9championsvgc2026regmdbo3-2723356241.json"
    text = Path(path).read_text(encoding="utf-8")
    log = json.loads(text)["log"]
    player = next(x.split("|")[3] for x in log.split("\n") if x[:10] == "|player|p1")
    e = Engine()
    try:
        job = e.submit({"kind": "advice", "replay": text, "player": player, "turn": 2})
        got = e.wait(job["job"], 900)
    finally:
        e.close()
    assert got["status"] == "complete", got["error"]
    assert got["result"]["turn"] == 2 and got["result"]["choices"]
    assert 0 <= got["result"]["win_chance"] <= 1
