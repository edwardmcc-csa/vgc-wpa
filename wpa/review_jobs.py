"""Local postgame review of existing attribution records. Caller owns the executor."""

import argparse
import json
import re
import threading
from collections.abc import Sequence
from concurrent.futures import Executor, Future
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from wpa import replay


@dataclass(frozen=True)
class ReviewJob:
    model_version: str
    future: Future[dict]

    @property
    def status(self) -> str:
        if self.future.cancelled():
            return "cancelled"
        if self.future.done():
            return "failed" if self.future.exception() is not None else "complete"
        return "running" if self.future.running() else "queued"


def _review(rows: list[dict], role: str) -> dict:
    return {
        "records": rows,
        "totals": replay.totals(rows, role),
        "biggest": replay.biggest(rows, role),
        "costliest": replay.costliest(rows, role),
    }


def submit_review(
    executor: Executor, records: Sequence[dict], role: str, model_version: str
) -> ReviewJob:
    """Validate now. Retrieve worker errors via future.result()."""
    if role not in ("p1", "p2") or not model_version.strip():
        raise ValueError("Expected a player side and model version")
    rows = deepcopy([row for row in records if row.get("role") == role])
    if not rows:
        raise ValueError("No decisions for requested player")
    for row in rows:
        for key in ("before", "after"):
            value = row.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"Invalid probability for {key}")
            if not 0 <= value <= 1:
                raise ValueError(f"Invalid probability for {key}")
    return ReviewJob(model_version, executor.submit(_review, rows, role))


_MODEL_LOCK = threading.Lock()


def _analyse_local(
    games: list[tuple[str, str, str]], role: str, hidden: bool, models: Path | None
) -> dict:
    # Attribution has process-global model state. Serialize threaded requests.
    with _MODEL_LOCK, TemporaryDirectory() as folder:
        options = argparse.Namespace(
            out=Path(folder),
            hidden=hidden,
            fresh=True,
            models=models,
            dex_tables=None,
            moves_dir=None,
            workers=1,
        )
        (rows,) = replay.analyse(games, options)
    if not replay.biggest(rows, role):
        raise ValueError("No scored decisions for player")
    result = _review(rows, role)
    from wpa.own_stats import notes

    stat_notes = notes(games[0][1], role)
    stat_notes.extend(
        dict.fromkeys(
            w
            for r in rows
            if r.get("role") == role
            for w in r.get("own_stats_warnings", ())
        )
    )
    if stat_notes:
        result["own_stats_notes"] = stat_notes
        first = next((r for r in rows if r.get("role") == role), None)
        if first is not None:
            first["own_stats_notes"] = stat_notes
    return result


def submit_replay(
    executor: Executor,
    text: str,
    player: str,
    model_version: str,
    *,
    team: str | None = None,
    models: Path | None = None,
    hidden: bool = False,
    recording: dict | None = None,
) -> ReviewJob:
    """Prepare a completed local replay and queue the existing model analysis."""
    tag, log, role = _completed(text, player, model_version)
    games, closed = replay.prepare(
        [(tag, log, replay.format_for(tag, log))],
        player,
        team,
        hidden,
        recording=recording,
    )
    future = executor.submit(_analyse_local, games, role, closed, models)
    return ReviewJob(model_version, future)


def _completed(text: str, player: str, model_version: str) -> tuple[str, str, str]:
    if not player.strip() or not model_version.strip():
        raise ValueError("Player and model version required")
    tag, log = replay.from_text(text, "local.log")
    if not isinstance(tag, str) or not re.fullmatch(r"[a-z0-9-]{1,160}", tag):
        raise ValueError("Invalid replay ID")
    if not any(line.startswith(("|win|", "|tie|")) for line in log.splitlines()):
        raise ValueError("Expected a finished replay")
    role = replay.side_of(log, player)
    return tag, log, role


def _recommend(
    tag: str, log: str, fmt: str, tools: object, role: str, own: set[int] | None
) -> dict:
    from wpa.advise import advise

    with _MODEL_LOCK:
        return {"advice": advise(tag, log, fmt, tools, role, own_four=own)}


def submit_advice(
    executor: Executor,
    text: str,
    player: str,
    turn: int,
    tools: object,
    model_version: str,
    *,
    team: str | None = None,
    recording: dict | None = None,
) -> ReviewJob:
    """Review a past turn using caller-initialized tools for the sheet format."""
    from wpa.advise import up_to_turn
    from wpa.bring import brought_from_log

    if type(turn) is not int or turn < 1:
        raise ValueError("Expected a positive turn")
    tag, log, role = _completed(text, player, model_version)
    prefix = up_to_turn(log, turn)
    fmt = replay.format_for(tag, prefix)
    games, _ = replay.prepare([(tag, prefix, fmt)], player, team, recording=recording)
    # the four the player brought, when the whole game shows them: they knew them
    # at every turn. The opponent's are not passed on.
    whole, _ = replay.prepare([(tag, log, fmt)], player, team)
    seen = brought_from_log(whole[0][1]).get(role, set())
    own = seen if len(seen) >= 4 else None
    future = executor.submit(_recommend, tag, games[0][1], fmt, tools, role, own)
    return ReviewJob(model_version, future)


def export_review(job: ReviewJob) -> str:
    """Wait for a replay job and return a local, versioned dashboard document."""
    result = job.future.result()
    rows = result.get("records")
    if not rows:
        raise ValueError("Expected a replay or attribution review")
    keys = (
        "role",
        "kind",
        "turn",
        "point",
        "before",
        "after",
        "choice",
        "dice",
        "position",
        "theirs",
        "vs_best",
        "best",
        "uncertainty",
        "own_stats_notes",
        "skipped",
    )
    decisions = [
        {key: row[key] for key in keys if key in row}
        for row in rows
        if row.get("before") is not None and row.get("after") is not None
    ]
    if not decisions:
        raise ValueError("No scored decisions")
    return json.dumps(
        {
            "schema": "vgc-review-1",
            "model": job.model_version,
            "records": decisions,
            **(
                {"own_stats_notes": result["own_stats_notes"]}
                if result.get("own_stats_notes")
                else {}
            ),
        },
        allow_nan=False,
    )
