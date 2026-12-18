"""Local practice capture only. No official event assistance or recommendations."""

import subprocess
import time
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from wpa.battle_events import validate_capture


def hdmi(index: int) -> Iterator[bytes]:
    """Read a Linux HDMI capture card as sampled grayscale PGM frames."""
    if type(index) is not int or index < 0:
        raise ValueError("Expected a local device index")
    args = [
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-f",
        "v4l2",
        "-i",
        f"/dev/video{index}",
        "-vf",
        "fps=4,scale=960:540",
        "-pix_fmt",
        "gray",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    with subprocess.Popen(args, stdout=subprocess.PIPE) as process:
        assert process.stdout is not None
        try:
            while raw := process.stdout.read(960 * 540):
                if len(raw) != 960 * 540:
                    raise OSError("Truncated frame")
                yield b"P5\n960 540\n255\n" + raw
            raise OSError("Capture disconnected")
        finally:
            if process.poll() is None:
                process.kill()


class Session:
    def __init__(
        self,
        game_id: str,
        regulation: str,
        *,
        season: str | None = None,
        match_format: str | None = None,
    ):
        self.events: list[dict[str, Any]] = []
        self.record = {
            "version": 1,
            "source": "switch",
            "platform": "champions",
            "season": season,
            "match_format": match_format,
            "game_id": game_id,
            "format": regulation,
            "events": self.events,
        }
        validate_capture(self.record)
        self.start = time.monotonic_ns()
        self.previous = ""

    def observe(self, text: str, timestamp: int) -> None:
        line = " ".join(text.split())
        if line and line != self.previous:
            self._append(line, timestamp, None)
        self.previous = line

    def correct(self, event_id: str, move: str) -> None:
        self._append(move, time.monotonic_ns(), event_id)

    def _append(self, text: str, timestamp: int, prior: str | None) -> None:
        manual = prior is not None
        event: dict[str, Any] = {
            "id": f"frame-{len(self.events)}",
            "turn": 0,
            "actor": None,
            "targets": None,
            "kind": "move" if manual else "unknown",
            "data": {"move": text} if manual else {"text": text},
            "evidence": {
                "method": "manual" if manual else "ocr",
                "confidence": float(manual),
                "ref": f"ns:{timestamp - self.start}",
            },
        }
        if manual:
            event["supersedes"] = prior
        validate_capture({**self.record, "events": [*self.events, event]})
        self.events.append(event)


def collect(
    session: Session,
    connect: Callable[[], Iterable[Any]],
    recognize: Callable[[Any], str],
    *,
    reconnects: int = 2,
    delay: float = 1.0,
) -> None:
    """Timestamp on receipt, before recognition. Retain partial history on failure."""
    for attempt in range(reconnects + 1):
        try:
            frames = iter(connect())
        except OSError:
            if attempt == reconnects:
                raise
        else:
            while True:
                try:
                    frame = next(frames)
                except StopIteration:
                    break
                except OSError:
                    if attempt == reconnects:
                        raise
                    break
                timestamp = time.monotonic_ns()
                session.observe(recognize(frame), timestamp)
        if attempt < reconnects:
            time.sleep(delay)
