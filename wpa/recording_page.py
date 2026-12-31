"""The recording review page, with this computer reading the videos for it.

    python -m wpa.recording_page

Opens review/capture.html from a small server that only this computer can reach. The
page hands it the chosen video; it reads the battle (wpa.read_recording) and hands
back the events. The copy of the video is deleted as soon as it has been read.
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import tempfile
import threading
from collections.abc import Callable
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from wpa.read_recording import read_video, summary

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "review"
OUT = ROOT / "reports" / "recordings"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".webmanifest": "application/manifest+json",
}
Read = Callable[..., dict[str, Any]]


class Reading:
    """The one video being read, and what became of it."""

    def __init__(self, read: Read, folder: Path):
        self.read, self.folder = read, folder
        self.lock = threading.Lock()
        self.now: dict[str, Any] = {"state": "ready"}

    def start(self, video: Path, name: str) -> None:
        threading.Thread(target=self.run, args=(video, name), daemon=True).start()

    def run(self, video: Path, name: str) -> None:
        try:
            title = re.sub(r"[^A-Za-z0-9 ._-]", "", Path(name).stem).strip() or "video"
            record = self.read(video, title, say=self.at)
            self.folder.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y-%m-%d %H%M%S")
            kept = self.folder / f"{title} {stamp}.json"
            kept.write_text(
                json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8"
            )
            done = {"state": "done", "record": record, "summary": summary(record)}
            self.now = {**done, "kept": str(kept)}
        except Exception as e:  # the page shows it; the window shows the rest
            self.now = {"state": "failed", "why": str(e) or type(e).__name__}
            raise
        finally:
            video.unlink(missing_ok=True)
            self.lock.release()

    def at(self, ms: int) -> None:
        self.now = {"state": "reading", "ms": ms}


def server(
    read: Read = read_video, folder: Path = OUT, port: int = 0
) -> tuple[ThreadingHTTPServer, str]:
    """A server for this computer only, at an address no other page can guess."""
    path = "/" + secrets.token_urlsafe(9) + "/"
    job = Reading(read, folder)

    class Page(BaseHTTPRequestHandler):
        def asked(self) -> str | None:
            there = self.path.split("?")[0]
            head, name = there[: len(path)], there[len(path) :]
            if secrets.compare_digest(head.encode(), path.encode()):
                return unquote(name)
            self.send_error(404)
            return None

        def send(self, body: bytes, kind: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def answer(self, said: dict[str, Any], status: int = 200) -> None:
            body = json.dumps(said, ensure_ascii=False).encode()
            self.send(body, "application/json; charset=utf-8", status)

        def do_GET(self) -> None:
            name = self.asked()
            if name is None:
                return
            if name == "reading":
                self.answer(job.now)
                return
            file = PAGE / (name or "capture.html")
            if file.parent != PAGE or file.suffix not in TYPES or not file.is_file():
                self.send_error(404)
                return
            self.send(file.read_bytes(), TYPES[file.suffix])

        def do_POST(self) -> None:
            name = self.asked()
            if name is None:
                return
            size = int(self.headers.get("Content-Length") or 0)
            title = unquote(self.headers.get("X-Name") or "video.mp4")
            ending = Path(title).suffix.lower()
            if name != "read" or size <= 0 or ending not in (".mp4", ".mov"):
                self.close_connection = True
                self.answer({"why": "Choose an MP4 or MOV recording."}, 400)
                return
            if not job.lock.acquire(blocking=False):
                self.close_connection = True
                self.answer({"why": "Still reading the last video."}, 409)
                return
            video = None
            try:
                with tempfile.NamedTemporaryFile(suffix=ending, delete=False) as out:
                    video = Path(out.name)
                    left = size
                    while left and (part := self.rfile.read(min(left, 1 << 20))):
                        out.write(part)
                        left -= len(part)
                if left:
                    raise ConnectionError("The video did not arrive whole.")
            except OSError:
                if video:
                    video.unlink(missing_ok=True)
                job.lock.release()
                raise
            job.now = {"state": "reading", "ms": 0}
            job.start(video, title)
            self.answer(job.now, 202)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Page), path


def main() -> None:  # pragma: no cover - opens a browser and waits
    import webbrowser

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-open", action="store_true")
    a = parser.parse_args()
    web, path = server()
    address = f"http://127.0.0.1:{web.server_address[1]}{path}"
    print(f"The page is open in your browser:\n\n    {address}\n")
    print("Leave this window open while you use it. Close it to stop.", flush=True)
    if not a.no_open:
        webbrowser.open(address)
    try:
        web.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        web.server_close()


if __name__ == "__main__":
    main()
