"""Offline postgame OCR. Run python -m wpa.video_import recording.mov ID FORMAT."""

import argparse
import json
import re
import subprocess
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from wpa.capture_context import reconcile
from wpa.hud import HP


def messages(path: Path) -> Iterator[str]:
    """Sample the lower third twice per second, with bounded frame storage."""
    if not path.is_file() or path.suffix.lower() not in {".mp4", ".mov"}:
        raise ValueError("Expected a local MOV or MP4 recording")
    command = [
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-protocol_whitelist",
        "file",
        "-f",
        "mov",
        "-i",
        str(path.resolve()),
        "-vf",
        "fps=2,crop=iw:ih/3:0:ih-oh,scale=960:180",
        "-pix_fmt",
        "gray",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        assert process.stdout is not None
        while frame := process.stdout.read(960 * 180):
            if len(frame) != 960 * 180:
                raise ValueError("Incomplete video frame")
            result = subprocess.run(
                ["tesseract", "stdin", "stdout", "--psm", "6"],
                input=b"P5\n960 180\n255\n" + frame,
                stdout=subprocess.PIPE,
                check=True,
                timeout=15,
            )
            yield result.stdout.decode()
        if process.wait():
            raise ValueError("Could not decode recording")


def capture(
    frames: Iterable[str],
    game_id: str,
    regulation: str,
    *,
    season: str | None = None,
    match_format: str | None = None,
    preview: dict[str, Any] | None = None,
    corrections: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Emit provisional events. Turn zero means the turn is unresolved."""
    if not game_id.strip() or not regulation.strip():
        raise ValueError("Game ID and regulation are required")
    previous = ""
    repeated_hp = False
    events = []
    for index, raw in enumerate(frames):
        line = " ".join(raw.split())
        # Save one repeated HP frame as corroboration. Battle messages
        # retain their original consecutive deduplication behaviour.
        repeat = line == previous and not repeated_hp and bool(HP.search(line))
        if line and (line != previous or repeat):
            move = re.fullmatch(r"(.+?) used (.+?)!", line)
            data: dict[str, Any] = {"text": line, "needs_review": True}
            if move:
                data.update(actor_text=move[1], move=move[2])
            events.append(
                {
                    "id": f"ocr-{index}",
                    "turn": 0,
                    "kind": "move" if move else "unknown",
                    "actor": None,
                    "targets": None,
                    "data": data,
                    "evidence": {
                        "ref": f"ms:{index * 500}",
                        "method": "ocr",
                        "confidence": 0.0,
                    },
                }
            )
        repeated_hp = (repeated_hp or repeat) if line == previous else False
        previous = line
    if not events:
        raise ValueError("No readable battle messages")
    record: dict[str, Any] = {
        "platform": "champions",
        "season": season,
        "match_format": match_format,
        "version": 1,
        "game_id": game_id,
        "format": regulation,
        "source": "iphone",
        "events": events,
    }
    reconcile(record, preview or {}, corrections or {})
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("game_id")
    parser.add_argument("regulation")
    parser.add_argument("--season")
    parser.add_argument("--match-format")
    parser.add_argument(
        "--roster", type=Path, help="JSON with preview and optional corrections"
    )
    args = parser.parse_args()
    roster = json.loads(args.roster.read_text(encoding="utf8")) if args.roster else {}
    print(
        json.dumps(
            capture(
                messages(args.video),
                args.game_id,
                args.regulation,
                season=args.season,
                match_format=args.match_format,
                preview=roster.get("preview"),
                corrections=roster.get("corrections"),
            )
        )
    )
