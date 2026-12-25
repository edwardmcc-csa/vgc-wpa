"""Issue 46: the capture check, on this computer only.

    python -m wpa.capture_page

Opens `capture/index.html`, which shows a capture card (or OBS, or a webcam) and
measures its picture, text, frames and delay. The page runs in Chrome or Edge, which
ask before they let it use the device. Nothing is sent anywhere: this only hands the
page to the browser and keeps the numbers, no pictures, in `reports/capture`."""

from __future__ import annotations

import argparse
import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).resolve().parents[1] / "capture"
KEPT = Path("reports/capture/devices.json")
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/clock.html": ("clock.html", "text/html; charset=utf-8"),
    "/measure.js": ("measure.js", "text/javascript; charset=utf-8"),
    "/capture.js": ("capture.js", "text/javascript; charset=utf-8"),
}
# the measurements a result may hold, each a small table of numbers and words
LOCAL = ("127.0.0.1", "localhost")
PARTS = {"picture", "frames", "delay", "losses", "crop"}


def checked(got: Any) -> dict[str, Any]:
    """The result as the page sends it, or ValueError."""
    if not isinstance(got, dict) or not isinstance(got.get("device"), str):
        raise ValueError("Expected a result with the device's name")
    if len(got["device"]) > 200 or set(got) - PARTS - {"device", "sharp"}:
        raise ValueError("Expected only what the page measures")
    for k in PARTS & set(got):
        part = got[k]
        if part is None:
            continue
        if not isinstance(part, dict) or not all(
            isinstance(v, (int, float)) or (isinstance(v, str) and len(v) < 100)
            for v in part.values()
        ):
            raise ValueError(f"Expected numbers in {k}")
    if not isinstance(got.get("sharp", 0), (int, float, type(None))):
        raise ValueError("Expected a number")
    return got


def read(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def keep(path: Path, result: dict[str, Any]) -> list[dict[str, Any]]:
    """The newest result of each device, the latest last."""
    rows = [r for r in read(path) if r["device"] != result["device"]] + [result]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return rows


class Local(BaseHTTPRequestHandler):
    """Answers this computer's own page, and nobody else."""

    files = FILES

    def mine(self) -> bool:
        """Whether it is this page that asks, and not one on the internet."""
        port = self.server.server_address[1]  # type: ignore[index]
        here = {f"{h}:{port}" for h in LOCAL}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in here and (
            origin is None or origin.removeprefix("http://") in here
        )

    def answer(self, status: int, body: bytes, kind: str = "text/plain") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def json(self, value: Any) -> None:
        self.answer(200, json.dumps(value).encode(), "application/json")

    def body(self, most: int = 100_000) -> bytes:
        size = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(min(size, most))

    def page(self) -> None:
        """One of the page's own files, or 404."""
        path = self.path.split("?")[0]
        if path not in self.files:
            self.answer(404, b"Not here")
            return
        name, kind = self.files[path]
        self.answer(200, (FOLDER / name).read_bytes(), kind)

    def log_message(self, format: str, *args: Any) -> None:
        pass


def serve(kept: Path = KEPT, port: int = 0) -> ThreadingHTTPServer:
    class Handler(Local):
        def do_GET(self) -> None:
            if not self.mine():
                self.answer(403, b"Only this computer")
            elif self.path == "/kept":
                self.json(read(kept))
            else:
                self.page()

        def do_POST(self) -> None:
            body = self.body()
            if not self.mine() or self.path != "/kept":
                self.answer(403, b"Only this page")
                return
            try:
                self.json(keep(kept, checked(json.loads(body))))
            except ValueError as e:
                self.answer(400, str(e).encode())

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> None:  # pragma: no cover - waits for the browser
    p = argparse.ArgumentParser(description="Check a capture card on this computer")
    p.add_argument("--port", type=int, default=8046)
    p.add_argument("--no-open", action="store_true", help="only serve the page")
    a = p.parse_args()
    server = serve(port=a.port)
    # "localhost" and always the same port: the browser remembers the permission
    url = f"http://localhost:{server.server_address[1]}/"
    print(f"The page is open at {url}. Close this window when you are done.")
    if not a.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
