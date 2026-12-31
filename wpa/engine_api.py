"""One local door to the engine: a request and every answer are plain JSON.

    python -m wpa.engine_api GAME.json --player NAME --out review.json
    python -m wpa.engine_api GAME.json --player NAME --turn 3 --out advice.json

`Engine` takes a request, gives a job back at once, and works on one job at a time in
the background: the models are loaded once for the whole process, so two jobs side by
side would share them. It wraps `wpa.review_jobs`, which wraps the replay report and
the advice; the numbers are theirs, unchanged. docs/ENGINE-API.md has the contract.

It is a Python object in this process. It opens no port and sends nothing anywhere. A
web page or phone app would need a server in front of it, which is another ticket.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import re
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wpa import replay as RP
from wpa.baseline_manifest import INPUTS, changed_files, folder_digest

SCHEMA = "vgc-engine-1"
KINDS = ("replay", "advice")
FIELDS = {"kind", "replay", "player", "turn", "team", "hidden", "recording"}
LARGEST = 4_000_000  # characters of a replay; the longest seen has under 200,000
LOG = logging.getLogger(__name__)

# Every code an answer's error can have, and what it means.
CODES = {
    "bad_request": "a field is missing, unknown or of the wrong type",
    "too_large": "the replay is longer than any game",
    "bad_replay": "this is not a Showdown replay or log",
    "unfinished_game": "the game has no result: only finished games are reviewed",
    "unsupported_format": "the models do not know this format",
    "player_not_in_game": "nobody of that name played in it",
    "no_such_turn": "the game has no such turn",
    "busy": "enough jobs are waiting already",
    "no_such_job": "no job of that name here: jobs are forgotten when it stops",
    "cannot_review": "the game itself lacks something, said in the message",
    "engine_error": "the engine stopped; the details are in its own log",
    "engine_changed": "code or models changed during the work, so no answer",
}


class EngineError(Exception):
    """Something the caller can be told: a code of CODES and words."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# --------------------------------------------------------------------------
# What answered
# --------------------------------------------------------------------------

_KNOWN: dict[Path, tuple[tuple, str]] = {}


def _stamp(path: Path) -> tuple:
    files = [path] if path.is_file() else sorted(p for p in path.rglob("*"))
    return tuple(
        (p.as_posix(), s.st_size, s.st_mtime_ns)
        for p in files
        if p.is_file() and not p.name.endswith(".cache.pkl")
        for s in [p.stat()]
    )


def model_version(root: Path = Path(".")) -> dict[str, Any]:
    """The code and the models as they are on disk now: never a name somebody
    typed. A folder is read again only when a file's size or date changed."""
    whole = hashlib.sha256()
    for name in INPUTS:
        path = root / name
        if not path.exists():
            continue
        stamp = _stamp(path)
        if _KNOWN.get(path, (None, ""))[0] != stamp:
            _KNOWN[path] = (stamp, folder_digest(path))
        whole.update(f"{name}={_KNOWN[path][1]}\n".encode())
    from wpa.baseline_manifest import _git

    changed = changed_files()
    if changed:
        whole_code = hashlib.sha256(json.dumps(changed).encode()).hexdigest()[:12]
    else:
        whole_code = None
    return {
        "models": whole.hexdigest()[:16],
        "commit": _git("rev-parse", "HEAD").strip()[:12],
        "changed_code": whole_code,
    }


# --------------------------------------------------------------------------
# The request
# --------------------------------------------------------------------------


def checked(request: Any) -> dict[str, Any]:
    """The request with every field there and what the game says of it, or an
    EngineError. Nothing is loaded for it."""

    def bad(words: str) -> EngineError:
        return EngineError("bad_request", words)

    if not isinstance(request, Mapping):
        raise bad("a request is a JSON object")
    unknown = sorted(set(map(str, request)) - FIELDS)
    if unknown:
        raise bad(f"unknown field: {', '.join(unknown)}")
    kind, text, player = (request.get(k) for k in ("kind", "replay", "player"))
    turn, team, hidden = request.get("turn"), request.get("team"), False
    if kind not in KINDS:
        raise bad(f"kind is one of {', '.join(KINDS)}")
    if not isinstance(text, str) or not isinstance(player, str) or not player.strip():
        raise bad("replay (its text) and player are needed, both as text")
    if team is not None and not isinstance(team, str):
        raise bad("team is a team paste, as text")
    if team is None:
        from wpa.team_check import default_team

        path = default_team(None)
        team = path.read_text(encoding="utf-8") if path else None
    recording = request.get("recording")
    if recording is not None and (
        not isinstance(recording, dict) or not isinstance(recording.get("events"), list)
    ):
        raise bad("recording is a reconstructed capture JSON object")
    if "hidden" in request:
        hidden = request["hidden"]
        if type(hidden) is not bool:
            raise bad("hidden is true or false")
    if kind == "advice" and (type(turn) is not int or turn < 1):
        raise bad("advice needs a turn, from 1 on")
    if kind == "replay" and turn is not None:
        raise bad("a replay review is of the whole game: leave turn out")
    if len(text) > LARGEST:
        raise EngineError("too_large", f"more than {LARGEST:,} characters")
    try:
        tag, log = RP.from_text(text, "local.log")
        if not re.fullmatch(r"[a-z0-9-]{1,160}", tag):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise EngineError("bad_replay", CODES["bad_replay"]) from None
    if recording is not None and recording.get("game_id") != tag:
        raise bad("recording HP belongs to a different game")
    lines = log.split("\n")
    if not any(x.startswith(("|win|", "|tie|")) for x in lines) and "|tie" not in lines:
        raise EngineError("unfinished_game", CODES["unfinished_game"])
    try:
        fmt = RP.format_for(tag, log)
    except RP.ReplayError as e:
        raise EngineError("unsupported_format", str(e)) from None
    try:
        side = RP.side_of(log, player)
    except RP.ReplayError as e:
        raise EngineError("player_not_in_game", str(e)) from None
    if turn is not None and f"|turn|{turn}" not in lines:
        raise EngineError("no_such_turn", f"the game has no turn {turn}")
    return {
        "kind": kind,
        "replay": text,
        "player": player,
        "turn": turn,
        "team": team,
        "recording": recording,
        "hidden": hidden,
        "game": tag,
        "format": fmt,
        "side": side,
    }


# --------------------------------------------------------------------------
# The work
# --------------------------------------------------------------------------


class _Here(Executor):
    """`review_jobs` hands its work to an executor. The engine's worker is already
    in the background, so this one does it on the spot."""

    def submit(self, fn, /, *args, **kwargs):  # type: ignore[override]
        done: Future = Future()
        try:
            done.set_result(fn(*args, **kwargs))
        except Exception as e:
            done.set_exception(e)
        return done


_TOOLS: dict[tuple, Any] = {}


def _tools(hidden: bool):  # pragma: no cover - loads the models
    """The advice's models, loaded once and again after they changed."""
    from wpa import attribution as A

    key = (hidden, model_version()["models"])
    if key not in _TOOLS:
        _TOOLS.clear()
        a = argparse.Namespace(
            models=None, dex_tables=None, moves_dir=None, hidden=hidden
        )
        A._init(RP._options(a))
        _TOOLS[key] = A._W["tools"]
    return _TOOLS[key]


def in_words(adv: Any, log: str) -> dict[str, Any]:  # pragma: no cover - its input
    """An `Advice` as JSON: every choice with its win chance, best first."""
    from wpa.advise import shown_names
    from wpa.attribution import joint_json

    sheets, names = shown_names(log), RP.move_names(log, None)
    other = "p2" if adv.role == "p1" else "p1"

    def say(joint, side: str) -> str:
        return RP.say_choice(joint_json(joint), adv.kind, side, sheets, names)

    return {
        "turn": adv.turn,
        "side": adv.role,
        "win_chance": adv.wp,
        "after_a_typical_choice": adv.typical,
        "their_sheet_hidden": adv.hidden,
        "note": adv.note,
        "plan_disruptors": adv.plan_disruptors,
        "choices_the_rules_allow": adv.compared,
        "choices": [
            {"choice": say(j, adv.role), "win_chance": v, "how_often_chosen": p}
            for j, v, p in adv.choices
        ],
        "their_replies": [
            {"choice": say(j, other), "chance": q} for j, q in adv.replies
        ],
    }


def run_request(request: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover
    """The engine's answer to a checked request (runs the models)."""
    from wpa.review_jobs import submit_advice, submit_replay

    text, player, team = request["replay"], request["player"], request["team"]
    try:
        if request["kind"] == "replay":
            job = submit_replay(
                _Here(),
                text,
                player,
                SCHEMA,
                team=team,
                hidden=request["hidden"],
                recording=request.get("recording"),
            )
            return job.future.result()
        tag, log = RP.from_text(text, "local.log")
        games, hidden = RP.prepare(
            [(tag, log, request["format"])],
            player,
            team,
            request["hidden"],
            recording=request.get("recording"),
        )
        job = submit_advice(
            _Here(),
            text,
            player,
            request["turn"],
            _tools(hidden),
            SCHEMA,
            team=team,
            recording=request.get("recording"),
        )
        advice = job.future.result()["advice"]
        result = in_words(advice, games[0][1])
        from wpa.own_stats import notes

        stat_notes = notes(games[0][1], request["side"], advice.own_stats_warnings)
        if stat_notes:
            result["own_stats_notes"] = stat_notes
        return result
    except RP.ReplayError as e:
        raise EngineError("cannot_review", str(e)) from e


def as_json(value: Any) -> Any:
    """The value in what JSON has: a number that is none becomes null."""
    if isinstance(value, Mapping):
        return {str(k): as_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [as_json(v) for v in value]
    if isinstance(value, float):
        return float(value) if math.isfinite(value) else None
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if hasattr(value, "item"):  # numpy
        return as_json(value.item())
    raise TypeError(f"no JSON for {type(value).__name__}")


# --------------------------------------------------------------------------
# The jobs
# --------------------------------------------------------------------------


@dataclass
class _Job:
    request: dict[str, Any]
    engine: dict[str, Any]
    future: Future


class Engine:
    def __init__(
        self,
        *,
        work: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        version: Callable[[], dict[str, Any]] | None = None,
        waiting: int = 20,
    ):
        self._work = work or run_request
        self._version = version or model_version
        self._waiting = waiting
        self._pool = ThreadPoolExecutor(1, thread_name_prefix="engine")
        self._jobs: dict[str, _Job] = {}
        self._lock = threading.Lock()

    def close(self) -> None:
        """Drop what waits; let what runs finish."""
        self._pool.shutdown(wait=True, cancel_futures=True)

    def _run(self, request: dict[str, Any], engine: dict[str, Any]) -> Any:
        try:
            answer = as_json(self._work(request))
        except EngineError:
            raise
        except Exception as e:
            LOG.exception("a %s job stopped", request["kind"])
            raise EngineError(
                "engine_error", f"the engine stopped ({type(e).__name__})"
            ) from e
        if self._version() != engine:
            raise EngineError("engine_changed", CODES["engine_changed"])
        return answer

    def submit(self, request: Any) -> dict[str, Any]:
        """Take a request. The answer has the job's name, or why it was refused.
        The same request to the same engine is the same job, unless it failed."""
        try:
            good = checked(request)
            engine = self._version()
            name = hashlib.sha256(
                json.dumps([good, engine], sort_keys=True).encode()
            ).hexdigest()[:16]
            with self._lock:
                old = self._jobs.get(name)
                if old is None or self._state(old) in ("failed", "cancelled"):
                    waits = [
                        j for j in self._jobs.values() if self._state(j) == "queued"
                    ]
                    if len(waits) >= self._waiting:
                        raise EngineError("busy", f"{len(waits)} jobs are waiting")
                    future = self._pool.submit(self._run, good, engine)
                    self._jobs[name] = _Job(good, engine, future)
        except EngineError as e:
            return self._refused(e)
        return self.status(name)

    def status(self, name: str) -> dict[str, Any]:
        """Where a job is; its result once it is complete."""
        job = self._jobs.get(name)
        if job is None:
            return self._refused(EngineError("no_such_job", CODES["no_such_job"]))
        state = self._state(job)
        error = job.future.exception() if state == "failed" else None
        return {
            "schema": SCHEMA,
            "job": name,
            "kind": job.request["kind"],
            "game": job.request["game"],
            "status": state,
            "engine": job.engine,
            "error": {"code": error.code, "message": error.message}
            if isinstance(error, EngineError)
            else None,
            "result": job.future.result() if state == "complete" else None,
        }

    def cancel(self, name: str) -> dict[str, Any]:
        """Drop a job that still waits. One that runs goes on to its end."""
        if name in self._jobs:
            self._jobs[name].future.cancel()
        return self.status(name)

    def wait(self, name: str, seconds: float | None = None) -> dict[str, Any]:
        """The job's answer when it is done, or as it is after `seconds`."""
        from concurrent.futures import wait

        if name in self._jobs:
            wait([self._jobs[name].future], seconds)
        return self.status(name)

    @staticmethod
    def _state(job: _Job) -> str:
        if job.future.cancelled():
            return "cancelled"
        if job.future.done():
            return "failed" if job.future.exception() is not None else "complete"
        return "running" if job.future.running() else "queued"

    @staticmethod
    def _refused(e: EngineError) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "job": None,
            "status": "refused",
            "error": {"code": e.code, "message": e.message},
            "result": None,
        }


def main(argv: Sequence[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Review one game through the engine's door")
    p.add_argument("game", type=Path, help="a saved replay (.json) or log")
    p.add_argument("--player", required=True, help="whose game it is")
    p.add_argument("--turn", type=int, help="advice for this turn only")
    p.add_argument("--team", type=Path, help="your team paste, including open sheets")
    p.add_argument(
        "--recording-hp", type=Path, help="local reconstructed recording JSON"
    )
    p.add_argument("--hidden", action="store_true", help="the other sheet hidden")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    request: dict[str, Any] = {
        "kind": "replay" if a.turn is None else "advice",
        "replay": a.game.read_text(encoding="utf-8"),
        "player": a.player,
        "hidden": a.hidden,
    }
    if a.turn is not None:
        request["turn"] = a.turn
    if a.team:
        request["team"] = a.team.read_text(encoding="utf-8")
    if a.recording_hp:
        request["recording"] = json.loads(a.recording_hp.read_text(encoding="utf-8"))
    engine = Engine()
    try:
        got = engine.submit(request)
        while got["status"] in ("queued", "running"):
            print(f"{got['status']} ...", flush=True)
            got = engine.wait(got["job"], 30)
    finally:
        engine.close()
    if got["error"]:
        sys.exit(f"{got['status']}: {got['error']['message']} ({got['error']['code']})")
    a.out.write_text(json.dumps(got, indent=2, allow_nan=False) + "\n", "utf-8")
    print(f"complete: {a.out}")


if __name__ == "__main__":
    main()
