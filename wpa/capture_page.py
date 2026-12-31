"""Issue 46: the capture check, on this computer only.

    python -m wpa.capture_page
    python -m wpa.capture_page --phone     and a clock for a phone (issue 18)

Opens `capture/index.html`, which shows a capture card (or OBS, or a webcam) and
measures its picture, text, frames and delay. The page runs in Chrome or Edge, which
ask before they let it use the device. Nothing is sent anywhere: this only hands the
page to the browser and keeps the numbers, no pictures, in `reports/capture`.

With `--phone`, a phone on the same Wi-Fi can open a clock, and only that: a page that
draws this computer's time as squares. When the phone's screen then arrives through a
card or by AirPlay, the whole delay can be read off, the phone's own part included."""

from __future__ import annotations

import argparse
import json
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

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


class PhoneClock(ThreadingHTTPServer):
    """What the phone may open. The address has a key in it that changes every time."""

    def __init__(self, host: str, port: int) -> None:
        self.key = secrets.token_hex(3)
        self.size: dict[str, float] | None = None  # the page's share of its screen
        super().__init__((host, port), _Clock)


class _Clock(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        clock = self.server
        assert isinstance(clock, PhoneClock)
        url = urlsplit(self.path)
        name = url.path.removeprefix(f"/{clock.key}/")
        files = {"": "phone_clock.html", "measure.js": "measure.js"}
        if name == "time":
            self.learn(clock, parse_qs(url.query))
            now = json.dumps({"now": time.time() * 1000}).encode()
            self.answer(200, now, "application/json")
        elif name in files:
            kind = "text/html" if name == "" else "text/javascript"
            body = (FOLDER / files[name]).read_bytes()
            self.answer(200, body, f"{kind}; charset=utf-8")
        else:
            self.answer(404, b"Not here", "text/plain")

    def learn(self, clock: PhoneClock, ask: dict[str, list[str]]) -> None:
        """How much of the phone's screen its page has, to find it in the picture."""
        try:
            w, h, sw, sh = (float(ask[k][0]) for k in ("w", "h", "sw", "sh"))
        except (KeyError, ValueError):
            return
        if 0 < w <= sw < 10_000 and 0 < h <= sh < 10_000:
            clock.size = {"w": w / sw, "h": h / sh}

    answer = Local.answer

    def log_message(self, format: str, *args: Any) -> None:
        pass


def phone_clock(host: str = "0.0.0.0", port: int = 0) -> PhoneClock:
    return PhoneClock(host, port)


def serve(
    kept: Path = KEPT, port: int = 0, phone: PhoneClock | None = None
) -> ThreadingHTTPServer:
    from wpa.review_page import home_address

    def where() -> dict[str, Any]:
        if phone is None:
            return {"url": None, "size": None}
        at = f"http://{home_address()}:{phone.server_address[1]}/{phone.key}/"
        return {"url": at, "size": phone.size}

    class Handler(Local):
        def do_GET(self) -> None:
            if not self.mine():
                self.answer(403, b"Only this computer")
            elif self.path == "/kept":
                self.json(read(kept))
            elif self.path == "/phone":
                self.json(where())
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
    p.add_argument("--phone", action="store_true", help="a clock for a phone too")
    a = p.parse_args()
    phone = phone_clock(port=a.port + 1) if a.phone else None
    if phone is not None:
        threading.Thread(target=phone.serve_forever, daemon=True).start()
    server = serve(port=a.port, phone=phone)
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
