"""The review page's data, and ways to open it on a computer or a phone (#8).

    python -m wpa.review_page GAME.json --player NAME      review a game, open the page
    python -m wpa.review_page --phone                      open the page on a phone

The first runs the engine through its one door (`wpa.engine_api`): the whole game, then
the other choices on the turns that cost most. It keeps one small file a game in
reports/review_page and builds page.html there: one file with the page and every game
in it, which opens by a double click and needs no connection.

The second gives a phone on the same Wi-Fi that page, at an address nobody can guess,
until the window is closed. Nothing goes to the internet.

`document` is the one place that turns the engine's answer into what the page shows, in
the words of the written report (`wpa.replay`): "you" and "they", no player's name."""

from __future__ import annotations

import argparse
import json
import re
import secrets
import socket
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from wpa import replay as RP

SCHEMA = "vgc-review-2"
PAGE = Path(__file__).resolve().parent.parent / "review"
OUT = Path("reports/review_page")
# DEFINITIONS 10.2: differences under 3 points are not reported one by one
THRESHOLD = 0.03
ALTERNATIVES = 6  # choices listed for a turn, best first
PARTS = ("choice", "position", "theirs", "dice")


class PageError(ValueError):
    """What the engine's answer and the replay do not let the page show, in words."""


def _result(answer: Mapping, kind: str) -> Mapping:
    if answer.get("schema") != "vgc-engine-1" or answer.get("kind") != kind:
        raise PageError(f"expected the engine's {kind} answer")
    if answer.get("status") != "complete" or not isinstance(
        answer.get("result"), Mapping
    ):
        raise PageError("the engine has not finished this one")
    return answer["result"]


def _teams(log: str) -> dict[str, list[dict[str, Any]]]:
    from wpa.sheets import parse_showteam_message

    out: dict[str, list[dict[str, Any]]] = {}
    for line in log.split("\n"):
        if line.startswith("|showteam|"):
            side, mons = parse_showteam_message(line)
            out[side] = [
                {
                    "species": m.species,
                    "item": RP._words(m.item or ""),
                    "ability": RP._words(m.ability or ""),
                    "moves": [RP._words(x) for x in m.moves],
                }
                for m in mons
            ]
    return out


def doubts(r: Mapping) -> list[str]:
    """Why a decision's numbers are less sure than others, in words."""
    out = []
    if r.get("skipped"):
        out.append(
            f"This change could not be split into choices and luck: {r['skipped']}."
        )
    if r.get("found") is False:
        out.append(
            "The engine did not have what really happened among its outcomes, so how "
            "much of this was luck is a rough figure."
        )
    if r.get("partial"):
        out.append("Not fully modelled: " + ", ".join(map(str, r["partial"])) + ".")
    if r.get("unknown"):
        n = int(r["unknown"])
        out.append(
            f"{n} of their Pokemon had not been seen yet, so the engine went by what "
            "players usually bring."
        )
    if r.get("best_rare"):
        out.append("The best choice is one that players rarely make here.")
    return out


def _decision(
    r: Mapping, role: str, sheets: Mapping, names: Mapping, happened: Any
) -> dict[str, Any]:
    split = not r.get("skipped") and all(r.get(k) is not None for k in PARTS)
    best = None
    if r.get("best") and r.get("vs_best") is not None:
        try:
            best = RP.say_choice(r["best"], r["kind"], role, sheets, names)
        except (IndexError, KeyError, ValueError):
            best = None  # a Pokemon the sheets do not have
    return {
        "label": RP.label(r),
        "kind": r["kind"],
        "turn": r["turn"],
        "before": r["before"],
        "after": r["after"],
        "parts": {k: r[k] for k in PARTS} if split else None,
        "vs_best": r.get("vs_best"),
        "compared": r.get("compared"),
        "best": best,
        "happened": RP.describe(happened, role) if happened is not None else [],
        "doubts": doubts(r),
        "plan_disruptors": r.get("plan_disruptors", ""),
        "alternatives": None,
    }


def _alternatives(adv: Mapping) -> dict[str, Any]:
    choices = [c for c in adv["choices"] if c.get("win_chance") is not None]
    return {
        "typical": adv.get("after_a_typical_choice"),
        "allowed": adv.get("choices_the_rules_allow"),
        "choices": [
            {
                "text": c["choice"],
                "win": c["win_chance"],
                "often": c.get("how_often_chosen"),
            }
            for c in choices[:ALTERNATIVES]
        ],
        "replies": [
            {"text": x["choice"], "chance": x["chance"]}
            for x in (adv.get("their_replies") or [])[:3]
        ],
        "note": adv.get("note") or "",
    }


def document(
    review: Mapping, text: str, player: str, advice: Sequence[Mapping] = ()
) -> dict[str, Any]:
    """One game as the page reads it: the engine's review of the replay `text` for
    `player`, with the other choices of the turns in `advice`."""
    result = _result(review, "replay")
    tag, log = RP.from_text(text, "local.log")
    if review.get("game") != tag:
        raise PageError("the review is of another game than the replay")
    role = RP.side_of(log, player)
    teams = _teams(log)
    if set(teams) != {"p1", "p2"}:
        raise PageError("the replay shows no team sheets")
    other = "p2" if role == "p1" else "p1"
    sheets = {r: [m["species"] for m in teams[r]] for r in teams}
    names = RP.move_names(log)
    ms = RP.moments(log)
    mine = RP._mine(result["records"], role)
    if not mine:
        raise PageError("the review has no decision of this player's")
    rows = [
        _decision(r, role, sheets, names, ms.get((r["kind"], r["turn"]))) for r in mine
    ]
    for answer in advice:
        adv = _result(answer, "advice")
        if answer.get("game") != tag or adv.get("side") != role:
            raise PageError("this advice is of another game or side")
        for row in rows:
            if row["kind"] == "turn" and row["turn"] == adv["turn"]:
                row["alternatives"] = _alternatives(adv)
    winner = next(
        (x.split("|")[2] for x in log.split("\n") if x.startswith("|win|")), None
    )
    said = RP.players(log)
    won = None if winner is None else RP.to_id(winner) == RP.to_id(said.get(role, ""))
    return {
        "schema": SCHEMA,
        "game": tag,
        "format": RP.FORMAT_NAMES.get(str(mine[0].get("format")), ""),
        "played": next(
            (int(x[4:]) for x in log.split("\n") if re.fullmatch(r"\|t:\|\d+", x)), None
        ),
        "won": won,
        "turns": max(r["turn"] for r in rows),
        "side": role,
        "you": teams[role],
        "they": teams[other],
        "engine": review.get("engine"),
        "own_stats_notes": result.get("own_stats_notes", []),
        "threshold": THRESHOLD,
        "decisions": rows,
    }


def single_file(docs: Sequence[Mapping], page: Path = PAGE) -> str:
    """The page as one file, with `docs` in it: scripts and styles inside, nothing to
    fetch."""
    html = (page / "index.html").read_text(encoding="utf-8")

    def inside(m: re.Match) -> str:
        code = (page / m.group(1)).read_text(encoding="utf-8")
        return "<script>\n" + code.replace("</script", "<\\/script") + "\n</script>"

    html = re.sub(r'<script src="([\w.-]+)"></script>', inside, html)
    html = re.sub(
        r'<link rel="stylesheet" href="([\w.-]+)">',
        lambda m: "<style>\n"
        + (page / m.group(1)).read_text(encoding="utf-8")
        + "\n</style>",
        html,
    )
    html = re.sub(r'<link rel="(?:manifest|apple-touch-icon|icon)"[^>]*>\n?', "", html)
    # the recordings page is a page of its own, which this one file can't hold
    html = re.sub(r'\s*<p id="recordings">.*?</p>', "", html)
    # "<" can't close the script tag or open a comment inside it
    data = json.dumps(list(docs), allow_nan=False).replace("<", "\\u003c")
    spot = "<!-- games -->"
    if html.count(spot) != 1:
        raise PageError("the page has no place for the games")
    return html.replace(
        spot, f'<script id="games" type="application/json">{data}</script>'
    )


def kept(folder: Path) -> list[dict[str, Any]]:
    """The games kept in `folder`, the latest played first."""
    docs = []
    for f in sorted(folder.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("schema") == SCHEMA:
            docs.append(d)
    return sorted(docs, key=lambda d: -(d.get("played") or 0))


def build(folder: Path) -> Path:
    out = folder / "page.html"
    out.write_text(single_file(kept(folder)), encoding="utf-8")
    return out


def costly_turns(review: Mapping, role: str, top: int) -> list[int]:
    """The turns whose choice cost `role` most, for a look at the others."""
    rows = [r for r in _result(review, "replay")["records"] if r["kind"] == "turn"]
    return [r["turn"] for r in RP.costliest(rows, role, top)]


def review(
    game: Path, player: str, lines: int, folder: Path, engine: Any = None
) -> Path:
    """Reviews one game through the engine's door and rebuilds the page."""
    from wpa.engine_api import Engine

    text = game.read_text(encoding="utf-8")
    door = engine or Engine()

    def ask(request: dict[str, Any], what: str) -> dict[str, Any]:
        got = door.submit(request)
        while got["status"] in ("queued", "running"):
            print(f"{what} ...", flush=True)
            got = door.wait(got["job"], 30)
        if got["error"]:
            raise PageError(got["error"]["message"])
        return got

    try:
        whole = ask({"kind": "replay", "replay": text, "player": player}, "The game")
        role = RP.side_of(RP.from_text(text, game.name)[1], player)
        advice = [
            ask(
                {"kind": "advice", "replay": text, "player": player, "turn": t},
                f"Turn {t}",
            )
            for t in costly_turns(whole, role, lines)
        ]
    finally:
        if engine is None:
            door.close()
    doc = document(whole, text, player, advice)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{doc['game']}-{role}.json").write_text(
        json.dumps(doc, indent=1, allow_nan=False), encoding="utf-8"
    )
    return build(folder)


def server(page: Path, host: str = "0.0.0.0", port: int = 0):
    """A server that answers one secret address with the page, and nothing else.
    Returns it with that path."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    path = "/" + secrets.token_urlsafe(9) + "/"

    class Page(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if not secrets.compare_digest(self.path.encode(), path.encode()):
                self.send_error(404)
                return
            body = page.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    return ThreadingHTTPServer((host, port), Page), path


def home_address() -> str:  # pragma: no cover - this computer's network
    """This computer's address on the home network (nothing is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main(argv: Sequence[str] | None = None) -> None:
    p = argparse.ArgumentParser(
        description="Review a game, or open the page on a phone"
    )
    p.add_argument("game", type=Path, nargs="?", help="a saved replay (.json) or log")
    p.add_argument("--player", help="whose game it is, by Showdown name")
    p.add_argument("--lines", type=int, default=3, help="turns to list choices for")
    p.add_argument("--folder", type=Path, default=OUT)
    p.add_argument("--phone", action="store_true", help="for a phone on this Wi-Fi")
    p.add_argument("--no-open", action="store_true")
    a = p.parse_args(argv)
    if a.game is None and not a.phone:
        p.error("give a saved game, or --phone")
    if a.game is not None:
        if not a.player:
            p.error("--player is needed: whose game it is")
        try:
            page = review(a.game, a.player, a.lines, a.folder)
        except (OSError, ValueError) as e:
            sys.exit(f"Not reviewed: {e}")
        print(f"Ready: {page}")
        if not a.no_open:  # pragma: no cover - opens the browser
            import webbrowser

            webbrowser.open(page.resolve().as_uri())
    if a.phone:
        a.folder.mkdir(parents=True, exist_ok=True)
        web, path = server(build(a.folder))
        print("On your phone, on the same Wi-Fi, open this address in Safari:\n")
        print(f"    http://{home_address()}:{web.server_address[1]}{path}\n")
        print("Leave this window open while you read. Close it to stop.", flush=True)
        try:
            web.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            web.server_close()


if __name__ == "__main__":
    main()
