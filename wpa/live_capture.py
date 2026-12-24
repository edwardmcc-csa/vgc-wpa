"""Issue 9: a practice game read live from a capture card, on this computer.

    python -m wpa.live_capture

Opens `capture/live.html`. The page watches the card (or OBS), cuts out the message
area each time it changes, and sends that small picture here with the time it was on
the screen. Here it is read, each message is kept once, and the list goes back to the
page, where it can be corrected.

For practice only. It records what happened and gives no advice, so there is nothing to
use in an event, and it starts only after "this is a practice game" was ticked. No
picture is kept. The game is a capture as in docs/BATTLE-EVENTS.md, one file a game in
`reports/live`, with what was read, every correction beside it, and the times when
nothing came in."""

from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import threading
import webbrowser
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from difflib import SequenceMatcher
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from wpa.battle_events import project_capture, validate_capture
from wpa.capture_page import FILES, KEPT, Local, read

ROOT = Path(__file__).resolve().parents[1]
FOLDER = Path("reports/live")
ENDS = ("!", ".", "?")
ALIKE = 0.75  # two readings of one word have this much in common
NEAR = 3000  # in the speed test, a message belongs to what was shown this many ms ago


def known_names(folder: Path = ROOT / "pokemon-showdown-md/data") -> set[str]:
    """Names of Pokemon and moves, in small letters, from Showdown's data; empty
    without it. Two of them that look alike are never taken for one misread word."""
    out: set[str] = set()
    for f in ("pokedex.ts", "moves.ts"):
        if (folder / f).exists():
            text = (folder / f).read_text(encoding="utf-8")
            found = re.findall(r'^\t\tname: "([^"]+)"', text, re.M)
            out |= {w.lower() for name in found for w in name.split()}
    return out


# --------------------------------------------------------------------------
# From readings to messages
# --------------------------------------------------------------------------


def _words(text: str) -> list[str]:
    return [w.strip("!.?,'|").lower() for w in text.split()]


class Live:
    """One game. Readings come in with the time they were on the screen; every message
    becomes one event, however often it was read."""

    def __init__(self, game_id: str, regulation: str, names: Collection[str] = ()):
        self.names = names
        self.events: list[dict[str, Any]] = []
        self.record: dict[str, Any] = {
            "version": 1,
            "source": "switch",
            "game_id": game_id,
            "format": regulation,
            "events": self.events,
        }
        validate_capture(self.record)
        self.dropped = 0  # pictures that came too late to be put in their place
        self._last = -1
        self._turn = 0
        self._now: dict[str, Any] | None = None  # the message on the screen

    def same(self, a: str, b: str) -> bool:
        """Two readings of one message: a part of it (it is written out letter by
        letter, and fades), or the same words with misread letters."""
        x, y = " ".join(_words(a)), " ".join(_words(b))
        if min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x)):
            return True
        v, w = _words(a), _words(b)
        if len(v) != len(w):
            return False
        for p, q in zip(v, w):
            if p != q and (
                (p in self.names and q in self.names)
                or SequenceMatcher(None, p, q).ratio() < ALIKE
            ):
                return False
        return True

    def reading(self, text: str, at: int) -> list[dict[str, Any]]:
        """What the message area said at `at` ms. Returns the new events."""
        if at < self._last:
            self.dropped += 1
            return []
        self._last = at
        line = " ".join(text.split())
        before = len(self.events)
        now = self._now
        if now is not None and (not line or not self.same(now["text"], line)):
            self._emit()  # cut short, but gone: kept as it was read
            now = self._now = None
        if line and now is None:
            now = self._now = {"text": line, "at": at, "readings": [], "event": None}
        if line and now is not None:
            twice = line in now["readings"]
            if line not in now["readings"]:
                now["readings"].append(line)
            if now["event"] is None:
                if len(line) >= len(now["text"]) or line.endswith(ENDS):
                    now["text"] = line
                if twice or line.endswith(ENDS):
                    self._emit()
            elif len(now["readings"]) > 1:
                now["event"]["data"]["readings"] = list(now["readings"])
        return self.events[before:]

    def _emit(self) -> None:
        now = self._now
        if now is None or now["event"] is not None:
            return
        now["event"] = self._add("unknown", {"text": now["text"]}, "ocr", now["at"])

    def _add(
        self, kind: str, data: dict[str, Any], method: str, at: int, **more: Any
    ) -> dict[str, Any]:
        event = {
            "id": f"live-{len(self.events)}",
            "turn": self._turn,
            "actor": None,
            "targets": None,
            "kind": kind,
            "data": data,
            "evidence": {
                "method": method,
                "confidence": 1.0 if method == "manual" else 0.0,
                "ref": f"ms:{at}",
            },
            **more,
        }
        validate_capture({**self.record, "events": [*self.events, event]})
        self.events.append(event)
        return event

    def correct(self, event_id: str, move: str, actor: str) -> dict[str, Any]:
        """The right move and who used it. What was read stays in the record."""
        prior = next((e for e in self.events if e["id"] == event_id), None)
        if prior is None or not move.strip():
            raise ValueError("Expected an event of this game, and a move")
        data = {"move": move.strip(), "actor_text": actor.strip()}
        at = int(prior["evidence"]["ref"].removeprefix("ms:"))
        was, self._turn = self._turn, prior["turn"]
        try:
            return self._add("move", data, "manual", at, supersedes=event_id)
        finally:
            self._turn = was

    def lost(self, since: int, until: int) -> None:
        """Nothing came in for a while: a hole that the record shows."""
        self._emit()
        self._now = None
        self._add("unknown", {"lost_ms": until - since}, "vision", since)
        self._last = max(self._last, until)

    def turn(self, at: int) -> None:
        """The next turn starts, marked by hand."""
        self._emit()
        self._now = None
        self._turn += 1
        self._add("turn", {}, "manual", at)

    def view(self) -> list[dict[str, Any]]:
        """The events with the corrections in their places."""
        return project_capture(self.record)["events"]


# --------------------------------------------------------------------------
# How fast and how right (the page's own speed test)
# --------------------------------------------------------------------------


def score(
    truth: Sequence[tuple[int, str]], rows: Sequence[tuple[int, int, str]]
) -> dict[str, Any]:
    """`truth`: when each message was shown, and its text. `rows`: when a picture was
    taken, when it was read and what it said. In order, each used once."""

    def key(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", text.lower())

    delays, at = [], 0
    for shown, text in truth:
        for i in range(at, len(rows)):
            seen, ready, got = rows[i]
            if key(got) == key(text) and 0 <= seen - shown <= NEAR:
                delays.append(ready - shown)
                at = i + 1
                break
    delays.sort()
    n = len(delays)
    return {
        "shown": len(truth),
        "right": n,
        "missed": len(truth) - n,
        "extra": len(rows) - n,
        "typical_ms": delays[(n - 1) // 2] if n else None,
        "slow_ms": delays[-(-95 * n // 100) - 1] if n else None,
    }


# --------------------------------------------------------------------------
# Reading a picture
# --------------------------------------------------------------------------


@contextmanager
def windows_reader() -> Iterator[Callable[[bytes], str]]:  # pragma: no cover
    """Windows' own text reader, kept open: starting it takes a second."""
    script = Path(__file__).with_name("windows_ocr.ps1").read_text(encoding="utf-8")
    command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:

        def one(image: bytes) -> str:
            assert proc.stdin and proc.stdout
            proc.stdin.write(base64.b64encode(image) + b"\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            if not line:
                raise OSError("Windows' text reader stopped. Is English installed?")
            return line.decode("utf-8").replace("|", " ").strip()

        try:
            yield one
        finally:
            proc.kill()


@contextmanager
def tesseract_reader() -> Iterator[Callable[[bytes], str]]:
    """Where there is no Windows: the automatic checks."""

    def one(image: bytes) -> str:
        got = subprocess.run(
            ["tesseract", "stdin", "stdout", "--psm", "6"],
            input=image,
            capture_output=True,
            check=True,
            timeout=15,
        )
        return " ".join(got.stdout.decode("utf-8").split())

    yield one


# --------------------------------------------------------------------------
# The page's server
# --------------------------------------------------------------------------


def _ms(value: Any) -> int:
    n = int(value)
    if not 0 <= n < 10**9:
        raise ValueError("Expected a time in this game")
    return n


class Game:
    """The game being recorded, and its file."""

    def __init__(self, folder: Path, names: Collection[str]) -> None:
        self.folder, self.names = folder, names
        self.live: Live | None = None
        self.path = folder
        self.lock = threading.Lock()  # one picture at a time, in the order they came

    def start(self, got: dict[str, Any]) -> None:
        if got.get("practice") is not True:
            raise ValueError("Only for practice games. Tick the box first.")
        stem = datetime.now().strftime("%Y-%m-%d %H%M%S")
        path, n = self.folder / f"{stem}.json", 1
        while path.exists():
            n += 1
            path = self.folder / f"{stem} {n}.json"
        self.live = Live(f"practice {path.stem}", got.get("regulation") or "regmd")
        self.live.names = self.names
        self.path = path
        self.save()

    def save(self) -> None:
        assert self.live is not None
        self.folder.mkdir(parents=True, exist_ok=True)
        part = self.path.with_suffix(".part")
        part.write_text(json.dumps(self.live.record, indent=1), encoding="utf-8")
        part.replace(self.path)

    def state(self) -> dict[str, Any]:
        assert self.live is not None
        return {
            "events": self.live.view(),
            "dropped": self.live.dropped,
            "file": str(self.path),
        }


def serve(
    reader: Callable[[bytes], str],
    folder: Path = FOLDER,
    port: int = 0,
    names: Collection[str] = (),
) -> ThreadingHTTPServer:
    game = Game(folder, names)

    class Handler(Local):
        files = {
            **FILES,
            "/": ("live.html", "text/html; charset=utf-8"),
            "/live.html": ("live.html", "text/html; charset=utf-8"),
            "/live.js": ("live.js", "text/javascript; charset=utf-8"),
            "/watch.js": ("watch.js", "text/javascript; charset=utf-8"),
        }

        def do_GET(self) -> None:
            if not self.mine():
                self.answer(403, b"Only this computer")
            elif self.path == "/kept":
                self.json(read(KEPT))
            else:
                self.page()

        def do_POST(self) -> None:
            raw = self.body(4_000_000)
            if not self.mine():
                self.answer(403, b"Only this page")
                return
            url = urlsplit(self.path)
            try:
                with game.lock:
                    self.json(self.act(url.path, parse_qs(url.query), raw))
            except LookupError as e:
                self.answer(409, str(e).encode())
            except ValueError as e:
                self.answer(400, str(e).encode())
            except (OSError, subprocess.SubprocessError) as e:
                self.answer(500, str(e).encode())

        def act(self, path: str, ask: dict[str, list[str]], raw: bytes) -> Any:
            if path == "/read":  # the speed test: read, and forgotten
                return {"text": reader(raw)}
            if path == "/score":
                got = json.loads(raw)
                return score(got["truth"], got["rows"])
            if path == "/start":
                got = json.loads(raw)
                if not isinstance(got, dict):
                    raise ValueError("Expected a table")
                game.start(got)
                return game.state()
            live = game.live
            if live is None:
                raise LookupError("Start a practice game first")
            if path == "/frame":
                at = _ms((ask.get("at") or [""])[0])
                live.reading(reader(raw) if raw else "", at)
            else:
                got = json.loads(raw)
                if path == "/correct":
                    live.correct(got["id"], got["move"], got.get("actor") or "")
                elif path == "/lost":
                    live.lost(_ms(got["from"]), _ms(got["to"]))
                elif path == "/turn":
                    live.turn(_ms(got["at"]))
                else:
                    raise ValueError("Not here")
            game.save()
            return game.state()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> None:  # pragma: no cover - waits for the browser
    import os

    p = argparse.ArgumentParser(description="Record a practice game from a card")
    p.add_argument("--port", type=int, default=8046)
    p.add_argument("--no-open", action="store_true", help="only serve the page")
    a = p.parse_args()
    opened = windows_reader if os.name == "nt" else tesseract_reader
    with opened() as reader:
        server = serve(reader, port=a.port, names=known_names())
        url = f"http://localhost:{server.server_address[1]}/live.html"
        print(f"The page is open at {url}. Close this window when you are done.")
        if not a.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
