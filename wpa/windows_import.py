"""Offline Windows recording import and optional timed raw OCR benchmark."""

import argparse
import base64
import io
import json
import subprocess
import time
from contextlib import closing
from pathlib import Path

from wpa.video_import import capture
from wpa.windows_frames import frames


def messages(path, *, samples=frames):
    script = Path(__file__).with_name("windows_ocr.ps1").read_text(encoding="utf8")
    command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:
        assert proc.stdin and proc.stdout
        with closing(samples(path)) as samples:
            for ms, image in samples:
                buffer = io.BytesIO()
                image.save(buffer, format="PNG", compress_level=1)
                proc.stdin.write(base64.b64encode(buffer.getvalue()) + b"\n")
                proc.stdin.flush()
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError("Windows OCR stopped. Check language packs.")
                yield ms, line.decode("utf8").strip()
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Windows OCR failed")


def extract(samples, game_id, regulation):
    stamps = []
    readable = 0

    def lines():
        nonlocal readable
        for ms, line in samples:
            stamps.append(ms)
            readable += bool(line.strip())
            yield line

    raw = capture(lines(), game_id, regulation)
    for event in raw["events"]:
        index = int(event["id"].removeprefix("ocr-"))
        event["evidence"]["ref"] = f"ms:{stamps[index]}"
    return raw, {
        "samples": len(stamps),
        "readable": readable,
        "text_coverage": readable / len(stamps),
        "last_sample_ms": stamps[-1],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--game-id", default="local")
    parser.add_argument("--regulation", default="unknown")
    args = parser.parse_args()
    path = args.video.resolve()
    if not path.is_file() or path.suffix.lower() not in {".mov", ".mp4"}:
        parser.error("Choose an existing MOV or MP4 file")
    if args.output.exists():
        parser.error("Choose a new output filename")
    start = time.monotonic()
    raw, stats = extract(messages(path), args.game_id, args.regulation)
    stats["runtime_seconds"] = round(time.monotonic() - start, 3)
    with args.output.open("x", encoding="utf8") as file:
        json.dump({"capture": raw, "stats": stats}, file, ensure_ascii=False)
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
