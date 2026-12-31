"""Read a recorded Champions game into battle events (docs/BATTLE-EVENTS.md).

    python -m wpa.read_recording Capture.mp4 --out capture-review.json

The game writes everything it does in the same few places, in white: the message
strip, the ability and item pop-ups and the four HP boxes. Each place is cut out by
itself, everything but the white lettering is dropped, and the text
reader sees only that. What it reads becomes events; what it can't place stays out or
stays unknown. For finished games only. The video never leaves this computer.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import Any

from wpa.battle_events import validate_capture

NAMES = Path(__file__).resolve().parent.parent / "data" / "battle_names.json"
HIGH = 592  # the frame height the places below were measured at, 1280 wide
PLACES = {  # left, top, right, bottom, and how white its lettering is
    "message": (262, 398, 1012, 452, 165),
    "pop-up p1": (150, 200, 400, 250, 165),
    "pop-up p2": (960, 200, 1240, 250, 165),
    "name p1a": (130, 494, 268, 521, 165),
    "name p1b": (348, 494, 482, 521, 165),
    "name p2a": (822, 20, 962, 47, 165),
    "name p2b": (1040, 20, 1180, 47, 165),
    **{f"team {n + 1}": (188, 77 + 69 * n, 350, 101 + 69 * n, 165) for n in range(6)},
    **{f"kit {n + 1}": (212, 102 + 69 * n, 350, 126 + 69 * n, 165) for n in range(6)},
}
# The HP numbers are slanted, which text readers get wrong (18 as 78), but they are
# always the same ten shapes in the same spots, so they are compared with samples.
DIGITS = NAMES.with_name("hp_digits.json")
UNITS = {  # where the last digit is, its size, the step to the next, how white it is
    "hp p1a": (219, 536, 1.0, 13.3, 205),
    "hp p1b": (437, 536, 1.0, 13.3, 205),
    "hp p2a": (931, 63, 1.0, 13.3, 205),
    "hp p2b": (1149, 63, 1.0, 13.3, 205),
    "of p1a": (260.5, 544, 0.6, 9.0, 170),
    "of p1b": (478.5, 544, 0.6, 9.0, 170),
}
TOGETHER = 1700  # ms between two readings of one message that is still showing
OPPOSING = r"\b[Tt]he \S?pposing "
Say = Callable[[int], None]  # told how far into the video the reader is, in ms


class RecordingError(ValueError):
    """Says in plain words why a recording could not be read."""


@dataclass
class Line:
    ms: int
    place: str
    text: str


@dataclass
class Box:
    """One HP box while it shows: whose it is and the last value it settled on."""

    ms: int
    end: int
    place: str
    names: list[str]
    values: list[tuple[int, int]] = field(default_factory=list)  # ms, HP
    full: list[int] = field(default_factory=list)  # the number after it


# ---------------------------------------------------------------- the picture


def cut(frame: Any, place: str) -> Any | None:
    """A place's white lettering as black on white, or None when it holds none."""
    left, top, right, bottom, white = PLACES[place]
    scale = frame.height / HIGH
    middle = frame.width / 2
    box = [
        round(middle + (left - 640) * scale),
        round(top * scale),
        round(middle + (right - 640) * scale),
        round(bottom * scale),
    ]
    box[0], box[2] = max(0, box[0]), min(frame.width, box[2])
    image = frame.convert("L").crop(tuple(box))
    ramp = 255 - white
    image = image.point(
        [255 - max(0, min(255, (v - white) * 340 // ramp)) for v in range(256)]
    )
    ink = sum(image.histogram()[:128]) / (image.width * image.height)
    if not 0.004 < ink < 0.35:
        return None
    grown = image.resize(
        (round(image.width * 3 / scale), round(image.height * 3 / scale))
    )
    # The text readers want a margin around the letters.
    from PIL import Image

    out = Image.new("L", (grown.width + 60, grown.height + 60), 255)
    out.paste(grown, (30, 30))
    return out


@lru_cache(1)
def digits() -> tuple[int, int, dict[str, list[float]]]:
    saved = json.loads(DIGITS.read_text(encoding="utf-8"))
    shapes = {
        d: even(list(base64.b64decode(shape))) for d, shape in saved["digits"].items()
    }
    return saved["width"], saved["height"], shapes


def even(cell: list[int]) -> list[float]:
    """So that two cells can be compared whatever their brightness."""
    mean = sum(cell) / len(cell)
    size = sum((v - mean) ** 2 for v in cell) ** 0.5
    return [(v - mean) / size for v in cell] if size > 300 else []


def number(frame: Any, place: str) -> str | None:
    """The HP number at a place, or None when there is none to be sure of."""
    wide, high, shapes = digits()
    left, top, size, step, white = UNITS[place]
    scale = frame.height / HIGH
    grey = frame.convert("L")
    ramp = [max(0, min(255, (v - white) * 255 // (250 - white))) for v in range(256)]
    out = ""
    for back in range(3):
        x = frame.width / 2 + (left - back * step - 2 * size - 640) * scale
        y = (top - 2 * size) * scale
        box = (x, y, x + (wide + 4) * size * scale, y + (high + 4) * size * scale)
        if box[0] < 0 or box[2] > frame.width or box[3] > frame.height:
            return None
        spot = grey.resize((wide + 4, high + 4), box=box).point(ramp)
        best = (0.0, "")
        for dx in range(5):
            for dy in range(5):
                cell = even(list(spot.crop((dx, dy, dx + wide, dy + high)).tobytes()))
                for digit, shape in shapes.items() if cell else ():
                    fit = sum(a * b for a, b in zip(cell, shape, strict=True))
                    best = max(best, (fit, digit))
        if best[0] < 0.72:
            break
        out = best[1] + out
    return out or None


def alike(a: Any, b: Any) -> bool:
    """The same lettering as half a second ago need not be read again."""
    if a is None or b is None or a.size != b.size:
        return False
    from PIL import ImageChops

    spots = ImageChops.difference(a, b).histogram()
    return sum(spots[96:]) < 0.002 * a.width * a.height


def lines(
    frames: Iterable[tuple[int, Any]], read: Callable[[Any], str], say: Say
) -> Iterator[Line]:
    """Every place's text in every frame."""
    before: dict[str, tuple[Any, str, int]] = {}
    fighting = False
    for ms, frame in frames:
        say(ms)
        for place in PLACES:
            if place.startswith(("team", "kit")) and fighting:
                continue
            image = cut(frame, place)
            if image is None:
                before.pop(place, None)
                continue
            # The first reading can be of half-faded letters, so take a second.
            last = before.get(place)
            same = last is not None and alike(last[0], image)
            if last and same and last[2] > 1:
                text, times = last[1], last[2]
            else:
                text, times = read(image), last[2] + 1 if last and same else 1
            before[place] = (image, text, times)
            text = " ".join(text.replace("|", " | ").split())
            if place == "message" and re.match(r"Go!|.{2,20} sent out ", text):
                fighting = True
            if text:
                yield Line(ms, place, text)
        for place in UNITS:
            if f"name {place[3:]}" in before and (hp := number(frame, place)):
                yield Line(ms, place, hp)


# ------------------------------------------------------------------- the words


def key(text: str) -> str:
    """Letters only, with the ones the text readers mix up made the same."""
    text = text.casefold().replace("|", "i").replace("0", "o").replace("1", "i")
    return re.sub(r"[^a-z2-9]", "", text.replace("l", "i"))


def near(a: str, b: str) -> float:
    return SequenceMatcher(None, key(a), key(b), autojunk=False).ratio()


@lru_cache(1)
def book() -> dict[str, dict[str, str]]:  # kind -> letters only -> name
    names = json.loads(NAMES.read_text(encoding="utf-8"))
    return {kind: {key(n): n for n in names[kind]} for kind in names}


@lru_cache(20000)
def known(text: str, kind: str, least: float = 0.8) -> str | None:
    """The move, item, ability or species this must be, or None."""
    names = book()[kind]
    wanted = key(text)
    if wanted in names:
        return names[wanted]
    if len(wanted) < 3:
        return None
    best = max(names, key=lambda k: SequenceMatcher(None, wanted, k).ratio())
    return names[best] if SequenceMatcher(None, wanted, best).ratio() >= least else None


def clean(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("`", "'")
    return re.sub(r"^[^A-Za-z|]+", "", " ".join(text.split()))


@dataclass
class Shown:
    """One message or pop-up, from all its readings."""

    ms: int
    end: int
    place: str
    readings: list[str]


def wordy(text: str) -> bool:
    letters = sum(len(w) for w in re.findall(r"[A-Za-z]{2,}", text))
    return letters >= 6 and letters / max(1, len(text.replace(" ", ""))) > 0.62


def shown(rows: Iterable[Line], places: tuple[str, ...]) -> list[Shown]:
    """Readings of one message put together. A message that shows again after a gap
    is a new one."""
    out: list[Shown] = []
    for row in rows:
        text = clean(row.text)
        if not row.place.startswith(places) or not wordy(text):
            continue
        same = [
            s
            for s in out[-4:]
            if s.place == row.place
            and row.ms - s.end <= TOGETHER
            and max(near(text, r) for r in s.readings) >= 0.8
        ]
        if same:
            same[-1].end = row.ms
            same[-1].readings.append(text)
        else:
            out.append(Shown(row.ms, row.ms, row.place, [text]))
    return out


# --------------------------------------------------------------- the HP boxes


def boxes(rows: Iterable[Line]) -> list[Box]:
    """Each showing of an HP box, with every value it had."""
    seen: dict[tuple[int, str], dict[str, str]] = {}
    for row in rows:
        what, _, place = row.place.partition(" ")
        if what in ("name", "hp", "of"):
            seen.setdefault((row.ms, place), {})[what] = row.text
    out: list[Box] = []
    now: dict[str, Box] = {}
    for (ms, place), got in sorted(seen.items()):
        name = re.sub(r"[^A-Za-z0-9'.\- |]", "", got.get("name", "")).strip()
        most = 999 if place.startswith("p1") else 100
        if len(key(name)) < 2 or not got.get("hp") or int(got["hp"]) > most:
            continue
        box = now.get(place)
        if (
            box is None
            or ms - box.end > 1100
            or max(near(name, n) for n in box.names) < 0.5
        ):
            box = now[place] = Box(ms, ms, place, [])
            out.append(box)
        box.names.append(name)
        box.end = ms
        box.values.append((ms, int(got["hp"])))
        if len(got.get("of", "")) == 3:
            box.full.append(int(got["of"]))
    return out


def settled(box: Box) -> list[tuple[int, int]]:
    """The values the box came to rest on, and when. The number runs down for a
    moment, so only one that stayed for two readings counts, and the last."""
    runs: list[list[int]] = []  # first seen, value, readings
    for ms, hp in box.values:
        if runs and runs[-1][1] == hp:
            runs[-1][2] += 1
        else:
            runs.append([ms, hp, 1])
    return [
        (ms, hp) for n, (ms, hp, times) in enumerate(runs, 1)
        if times > 1 or n == len(runs)
    ]  # fmt: skip


# -------------------------------------------------------------------- the teams


@dataclass
class Member:
    slot: str
    name: str
    species: str | None = None
    item: str | None = None


class Teams:
    """Who is who. Yours keep their place in the team list, read at team preview.
    Theirs has pictures only, so they are numbered as they first come in."""

    def __init__(self, yours: list[str], theirs: list[str]):
        self.members = [
            Member(f"p1:{n + 1}", name, known(name, "species", 0.93))
            for n, name in enumerate(yours)
            if name
        ] + [
            Member(f"p2:{n + 1}", name, known(name, "species", 0.8))
            for n, name in enumerate(theirs)
        ]

    def of(self, side: str) -> list[Member]:
        return [m for m in self.members if m.slot.startswith(side)]

    def find(self, text: str, side: str | None = None) -> Member | None:
        """The Pokemon a message names. "The opposing" decides the side."""
        text = clean(text)
        other = re.match(r"\S{1,4}\s+\S{0,3}pposing\s+(.+)", text, re.I)
        if other:
            side, text = "p2", other[1]
        pool = self.of(side) if side else self.of("p1")
        best = max(pool, key=lambda m: near(text, m.name), default=None)
        return best if best and near(text, best.name) >= 0.7 else None

    def seated(self, box: Box) -> Member | None:
        """Whose HP box this is, by most readings of its name."""
        votes = Counter(m.slot for n in box.names if (m := self.find(n, box.place[:2])))
        best = votes.most_common(1)
        return next((m for m in self.members if best and m.slot == best[0][0]), None)

    def inside(self, text: str, side: str) -> list[Member]:
        """Everyone named somewhere in a longer text, in order: "Go! Rex the Mighty
        and Ann's Dot!" names Rex and Dot."""
        found = []
        whole = key(text)
        for m in self.of(side):
            name = key(m.name)
            spots = [
                (SequenceMatcher(None, name, whole[i : i + len(name)]).ratio(), -i)
                for i in range(max(1, len(whole) - len(name) + 1))
            ]
            score, at = max(spots)
            if score >= (0.8 if len(name) > 4 else 0.99):
                found.append((-at, m))
        return [m for _, m in sorted(found, key=lambda f: f[0])]


def usual(names: Iterable[str]) -> list[str]:
    """Different names among many readings, each in its commonest spelling, in the
    order they first came. A name read only once is not trusted."""
    groups: list[Counter[str]] = []
    for name in names:
        for g in groups:
            if near(name, g.most_common(1)[0][0]) >= 0.72:
                g[name] += 1
                break
        else:
            groups.append(Counter([name]))
    return [g.most_common(1)[0][0] for g in groups if g.total() >= 2]


def teams(rows: list[Line], hp: list[Box]) -> Teams:
    listed = []
    for n in range(6):
        read = [
            " ".join(re.findall(r"[A-Za-z0-9'.\-|]+", clean(r.text)))
            for r in rows
            if r.place == f"team {n + 1}"
        ]
        best = usual(t for t in read if len(key(t)) >= 2)
        listed.append(best[0] if best else "")
    boxed = usual(n for b in hp if b.place[:2] == "p1" for n in b.names)
    for name in boxed:
        if any(best and near(name, best) >= 0.6 for best in listed):
            continue
        if "" in listed:  # the team list wasn't in the recording
            listed[listed.index("")] = name
    listed = [re.sub(r"(^|\s)[|l](?=\s)", r"\1I", n) for n in listed]
    # Theirs are species, in the messages and on their boxes. Anything a list of
    # species doesn't hold is the crowd or the scenery.
    held = [
        Counter(
            item
            for r in rows
            if r.place == f"kit {n + 1}" and (item := known(r.text, "items", 0.85))
        ).most_common(1)
        for n in range(6)
    ]
    votes: Counter[str] = Counter()
    told: set[str] = set()  # named in a message
    for r in rows:
        named = []
        if r.place == "message":
            text = clean(r.text)
            named = re.findall(OPPOSING + r"(\S+(?: \S+)?)", text)
            if got := re.search(r" sent out (.+?)[!.]*$", text):
                named += got[1].split(" and ")
        elif r.place.startswith("name p2"):
            named = [r.text]
        for name in named:
            name = re.sub(r"['’]s?\b.*", "", name).rstrip("!. ")
            found = known(name, "species", 0.85) or known(
                name.split()[0] if name.split() else "", "species", 0.85
            )
            if found:
                votes[found] += 1
                if r.place == "message":
                    told.add(found)
    theirs = [n for n in votes if votes[n] >= (3 if n in told else 12)][:6]
    team = Teams(listed, theirs)
    for m in team.of("p1"):
        item = held[int(m.slot[3:]) - 1]
        m.item = item[0][0] if item else None
    return team


# ------------------------------------------------------------------ the events

STATS = {
    "attack": "atk",
    "defense": "def",
    "sp. atk": "spa",
    "sp. def": "spd",
    "speed": "spe",
    "accuracy": "accuracy",
    "evasiveness": "evasion",
}
STATUS = [  # what the message says, the status, and whether it starts or ends
    (r"is paralyzed|was paralyzed", "par", "set"),
    (r"was burned", "brn", "set"),
    (r"was badly poisoned", "tox", "set"),
    (r"was poisoned", "psn", "set"),
    (r"fell asleep|went to sleep", "slp", "set"),
    (r"was frozen", "frz", "set"),
    (r"woke up", "slp", "cured"),
    (r"thawed out", "frz", "cured"),
    (r"was cured of (?:its )?paralysis", "par", "cured"),
    (r"was cured of (?:its )?poison", "psn", "cured"),
    (r"burn was healed", "brn", "cured"),
]
FIELD = [
    (r"started to rain", "weather", "rain", "start"),
    (r"rain stopped", "weather", "rain", "end"),
    (r"started to snow", "weather", "snow", "start"),
    (r"snow stopped", "weather", "snow", "end"),
    (r"sunlight turned harsh|sunlight got bright", "weather", "sun", "start"),
    (r"sunlight faded", "weather", "sun", "end"),
    (r"sandstorm kicked up", "weather", "sand", "start"),
    (r"sandstorm subsided", "weather", "sand", "end"),
    (r"grass grew to cover", "terrain", "grassy terrain", "start"),
    (r"grass disappeared", "terrain", "grassy terrain", "end"),
    (r"electric current ran", "terrain", "electric terrain", "start"),
    (r"electricity disappeared", "terrain", "electric terrain", "end"),
    (r"mist swirled", "terrain", "misty terrain", "start"),
    (r"mist disappeared", "terrain", "misty terrain", "end"),
    (r"battlefield got weird", "terrain", "psychic terrain", "start"),
    (r"weirdness disappeared", "terrain", "psychic terrain", "end"),
    (r"twisted the dimensions", "room", "trick room", "start"),
    (r"dimensions returned to normal", "room", "trick room", "end"),
]
SIDES = [
    (r"tailwind blew", "tailwind", "start"),
    (r"tailwind petered out", "tailwind", "end"),
    (r"aurora veil made", "aurora veil", "start"),
    (r"aurora veil wore off", "aurora veil", "end"),
    (r"reflect made", "reflect", "start"),
    (r"reflect wore off", "reflect", "end"),
    (r"light screen made", "light screen", "start"),
    (r"light screen wore off", "light screen", "end"),
]
WHOM = [  # what a message after a move says about the one it was aimed at
    (r"It'?s super \S+ on\s*(.+?)[!.]*$", "super effective"),
    (r"It'?s not very \S+ on\s*(.+?)[!.]*$", "not very effective"),
    (r"It'?s extremely \S+ on\s*(.+?)[!.]*$", "extremely effective"),
    (r"It'?s mostly \S+ on\s*(.+?)[!.]*$", "mostly ineffective"),
    (r"It doesn'?t affect (.+?)[!.]*$", "immune"),
    (r"(.+?) protected itself", "protected"),
    (r"(.+?) avoided the attack", "miss"),
    (r"(?:It'?s )?a critical hit on (.+?)[!.]*$", "critical hit"),
    (r"(?:The )?attack missed (.+?)[!.]*$", "miss"),
    (r"(.+?) flinched and couldn'?t move", "cannot move"),
]
SELF = {
    "Protect", "Detect", "Spiky Shield", "King's Shield", "Baneful Bunker",
    "Silk Trap", "Burning Bulwark", "Obstruct", "Endure",
}  # fmt: skip


def parse(text: str, side: str | None = None) -> dict[str, Any] | None:
    """What one message says, with its Pokemon still as text."""
    text = clean(text)
    if side:
        got = re.match(r"(.+?)['\s]*s['\s;:.,]+(.+)$", text)
        what = got and (known(got[2], "abilities", 0.75), known(got[2], "items", 0.75))
        if not got or not what or not any(what):
            return None
        kind = "ability" if what[0] else "item"
        return {"kind": kind, "who": got[1], "data": {kind: what[0] or what[1]}}
    got = re.search(r"^(.+?)\s+used\s+(.+?)[!lI1]?$", text)
    if got:
        move = known(got[2].rstrip("!. "), "moves", 0.75)
        if move:
            return {"kind": "move", "who": got[1], "data": {"move": move}}
    got = re.search(r"^(.+?)\s+fainted", text)
    if got:
        return {"kind": "faint", "who": got[1], "data": {}}
    got = re.search(r"^(.+?)['\s]+s\s+(.+?)\s+\S{1,3} reacting to\s", text)
    if got:
        stone = known(got[2], "items", 0.75)
        if stone:
            return {"kind": "item", "who": got[1], "data": {"item": stone}}
    got = re.search(r"^(.+?)\s+has Mega Evolved into Mega\s+(.+?)[!.]*$", text)
    if got:
        plain = known(got[2], "species", 0.75) or got[2]
        return {"kind": "forme", "who": got[1], "data": {"forme": "Mega " + plain}}
    for pattern, status, state in STATUS:
        got = re.search(r"^(.+?)(?:'s)?\s+(?:" + pattern + ")", text, re.I)
        if got:
            data = {"status": status, "state": state}
            return {"kind": "status", "who": got[1], "data": data}
    for pattern, sort, name, state in FIELD:
        if re.search(pattern, text, re.I):
            data = {"field": sort, "name": name, "state": state}
            return {"kind": "field", "who": None, "data": data}
    for pattern, name, state in SIDES:
        if re.search(pattern, text, re.I):
            data = {"field": "side", "name": name, "state": state}
            data["side"] = "p2" if re.search("opposing", text) else "p1"
            return {"kind": "field", "who": None, "data": data}
    got = re.search(
        r"^(.+?)['\s]+s\s+((?:(?:Attack|Defense|Sp\. ?Atk|Sp\. ?Def|Speed|accuracy|"
        r"evasiveness)(?:, | and )?)+)\s+(rose|fell)\s*(sharply|harshly|drastically)?",
        text,
        re.I,
    )
    if got:
        size = {None: 1, "sharply": 2, "harshly": 2}.get(got[4], 3)
        change = size if got[3].lower() == "rose" else -size
        stats = re.findall("|".join(map(re.escape, STATS)), got[2].lower())
        return {
            "kind": "boost",
            "who": got[1],
            "data": [{"stat": STATS[s], "change": change} for s in stats],
        }
    for pattern, effect in WHOM:
        got = re.search(pattern, text, re.I)
        if got:
            return {"kind": "effect", "who": got[1], "data": {"effect": effect}}
    for pattern, effect in [
        (r"^(.+?) was damaged by the recoil", "recoil"),
        (r"^(.+?) had its HP restored", "healed"),
        (r"^(.+?)['\s]+s\s+(?:.+?) (?:was|were) not lowered", "not lowered"),
        (r"^(.+?) can'?t move", "cannot move"),
    ]:
        got = re.search(pattern, text)
        if got:
            return {"kind": "effect", "who": got[1], "data": {"effect": effect}}
    if re.search(r"ended due to a forfeit", text):
        return {"kind": "effect", "who": None, "data": {"effect": "forfeit"}}
    if re.search(r"^You defeated ", text):
        return {"kind": "result", "who": None, "data": {"winner": "p1"}}
    if re.search(r"^You (?:lost to|were defeated by) ", text):
        return {"kind": "result", "who": None, "data": {"winner": "p2"}}
    if re.search(r"^Go!\s", text):
        return {"kind": "in", "who": text[3:], "side": "p1", "data": {}}
    got = re.search(r"^.+? sent out (.+?)[!.]*$", text)
    if got:
        return {"kind": "in", "who": got[1], "side": "p2", "data": {}}
    got = re.search(
        r"^(.+?), come back|^(.+?) went back to |^.+? withdrew (.+?)[!.]*$", text
    )
    if got:
        side = "p2" if got[3] or "pposing" in text else "p1"
        who = got[1] or got[2] or got[3]
        return {"kind": "out", "who": who, "side": side, "data": {}}
    return None


def tidy(readings: list[str]) -> str:
    """The commonest reading, with the letter I where a bar or an l was seen."""
    text = Counter(readings).most_common(1)[0][0]
    text = re.sub(r"(^|\s)[|l/](?=\s)", r"\1I", text)
    return re.sub(r"^[l|]t(?='|\s)", "It", text)


def understand(item: Shown) -> tuple[dict[str, Any] | None, str]:
    """The meaning most readings of a message agree on, and its best reading."""
    side = item.place[-2:] if item.place.startswith("pop-up") else None
    votes: Counter[str] = Counter()
    meant: dict[str, tuple[dict[str, Any], list[str]]] = {}
    for text in item.readings:
        got = parse(text, side)
        if got:
            sign = json.dumps([got["kind"], got["data"]], sort_keys=True)
            votes[sign] += 1
            meant.setdefault(sign, (got, []))[1].append(text)
    if votes:
        sign = votes.most_common(1)[0][0]
        return meant[sign][0], tidy(meant[sign][1])
    return None, tidy(item.readings)


def turn_starts(hp: list[Box], said: list[tuple[int, dict[str, Any]]]) -> list[int]:
    """Both sides' HP boxes show together only while you choose. The first time they
    do after something has happened starts a turn, unless someone of yours has left
    and you are only choosing who comes in."""
    seen: dict[int, set[str]] = {}
    for box in hp:
        for ms, _ in box.values:
            seen.setdefault(ms, set()).add(box.place)
    both = sorted(ms for ms, at in seen.items() if len({p[:2] for p in at}) == 2)
    starts: list[int] = []
    for n, ms in enumerate(both):
        # A hit and its recoil also show one box on each side, but only for a moment.
        steady = [t for t in both[n : n + 5] if t - ms <= 2200]
        if len(steady) < (2 if len(seen[ms]) > 2 else 4):
            continue
        before = [(t, s) for t, s in said if t <= ms]
        acted = [t for t, s in before if s["kind"] in ("move", "faint", "in", "out")]
        if starts and not any(t > starts[-1] for t in acted):
            continue
        waiting = False
        for _, s in before:
            if s["kind"] == "out" and s["side"] == "p1":
                waiting = True
            if s["kind"] == "faint" and "pposing" not in s["who"]:
                waiting = True
            if s["kind"] == "in" and s["side"] == "p1":
                waiting = False
        if not waiting:
            starts.append(ms)
    return starts


def game(rows: list[Line], game_id: str, regulation: str) -> dict[str, Any]:
    """The whole recording as one capture. Every event says when in the video it was
    seen and that a person has yet to look at it."""
    hp = boxes(rows)
    team = teams(rows, hp)
    talk = []
    for item in shown(rows, ("message", "pop-up")):
        meaning, text = understand(item)
        talk.append((item.ms, len(item.readings), meaning, text, item.place))
    starts = turn_starts(hp, [(t, m) for t, _, m, _, _ in talk if m])
    found: list[tuple[int, int, str, str | None, Any, dict[str, Any]]] = []

    for _, _, meaning, _, _ in talk:
        if meaning and meaning["kind"] == "forme":
            m = team.find(meaning["who"])
            if m and m.species is None:
                m.species = known(meaning["data"]["forme"][5:], "species", 0.8)

    def add(
        ms: int, kind: str, actor: Any, targets: Any, **data: Any
    ) -> dict[str, Any]:
        found.append((ms, len(found), kind, actor, targets, data))
        return data

    first = talk[0][0] if talk else 0
    listed = [r.ms for r in rows if r.place.startswith("team")]
    for m in team.members:
        ms = min(listed[0] if listed else first, first)
        add(ms, "preview", m.slot, [], details=m.species, name=m.name, item=m.item)
    for n, ms in enumerate(starts):
        add(ms, "turn", None, [], number=n + 1)

    on: dict[str, str] = {}  # place -> who stands there
    seats = [(b.ms, b.place, team.seated(b)) for b in hp]

    def seat(m: Member, ms: int) -> str | None:
        """Where someone who has just come in stands: where their box next shows."""
        return next((p for t, p, who in seats if who is m and t >= ms), None)

    last_move: tuple[int, str | None, str] | None = None
    popped = False  # an ability or item has shown since the last move
    hits: dict[int, set[str]] = {}
    moves: dict[int, int] = {}
    for ms, count, meaning, text, place in talk:
        if meaning is None:
            if place == "message" and count >= 2 and text[-1:] in "!.":
                add(ms, "unknown", None, None, text=text)
            continue
        kind, who, data = meaning["kind"], meaning["who"], meaning["data"]
        side = place[-2:] if place.startswith("pop-up") else meaning.get("side")
        if kind == "in":
            for m in team.inside(who, side):
                at = seat(m, ms)
                if at:
                    on = {p: s for p, s in on.items() if s != m.slot}
                    on[at] = m.slot
                there = {"display_actor": f"{at}: {m.name}"} if at else {}
                add(ms, "switch", m.slot, [], details=m.species, text=text,
                    name=m.name, **there)  # fmt: skip
            continue
        if kind == "out":
            m = team.find(who, side)
            add(
                ms,
                "effect",
                m.slot if m else None,
                [],
                effect="left the field",
                text=text,
            )
            continue
        names = [who]
        if who and kind == "boost" and " and " in who:
            names = who.split(" and ")
        for name in names:
            m = team.find(name, side) if name else None
            slot = m.slot if m else None
            extra = {} if m or not name else {"actor_text": name}
            if kind == "boost":
                if slot and last_move and ms - last_move[0] < 9000 and last_move[1]:
                    lowered = any(c["change"] < 0 for c in data)
                    if lowered and slot[:2] != last_move[1][:2] and not popped:
                        hits[last_move[0]].add(slot)
                for change in data:
                    add(ms, kind, slot, [], text=text, **change, **extra)
                continue
            if place.startswith("pop-up"):
                if slot is None or count < 2:
                    continue
                popped = True
            if kind == "move":
                last_move = (ms, slot, data["move"])
                popped = False
                moves[ms] = len(found)
                hits[ms] = set()
                add(ms, kind, slot, None, text=text, name=m.name if m else name,
                    **data, **extra)  # fmt: skip
                continue
            if kind == "faint":
                on = {p: s for p, s in on.items() if s != slot}
            if (
                kind == "effect"
                and last_move
                and slot
                and ms - last_move[0] < 15000
                and data["effect"]
                in (
                    "super effective",
                    "not very effective",
                    "immune",
                    "protected",
                    "miss",
                    "critical hit",
                )  # fmt: skip
                and not (last_move[1] == slot and last_move[2] in SELF)
            ) or (
                kind == "status"
                and data["state"] == "set"
                and last_move
                and slot
                and last_move[1] != slot
                and ms - last_move[0] < 9000
                and not popped
            ):
                hits[last_move[0]].add(slot)
            add(ms, kind, slot, [], text=text, **data, **extra)

    # HP: each box that settled on a new value.
    level: dict[str, int] = {}
    whole: dict[str, Counter[int]] = {}
    for box, (_, _, m) in zip(hp, seats, strict=True):
        if m:
            whole.setdefault(m.slot, Counter()).update(box.full)
    spoken = [(t, m) for t, _, m, _, _ in talk if m]
    rests = [
        (ms, now, box.place, m)
        for box, (_, _, m) in zip(hp, seats, strict=True)
        if m
        for ms, now in settled(box)
    ]
    for ms, now, place, m in sorted(rests, key=lambda r: r[0]):
        ours = place.startswith("p1")
        if ours and not whole[m.slot]:
            continue
        full = whole[m.slot].most_common(1)[0][0] if ours else 100
        old = level.get(m.slot, full)
        if now > full or level.get(m.slot) == now:
            continue
        level[m.slot] = now
        spread = 0 if ours or now in (0, 100) else 1
        add(ms, "hp", m.slot, [],
            lower=round(max(0, now - spread) / full, 4),
            upper=round(min(full, now + spread) / full, 4),
            display=f"{now}/{full}" if ours else f"{now}%",
            display_actor=f"{place}: {m.name}")  # fmt: skip
        # A drop after a move, with no recoil said in between, is that move's hit.
        past = [t for t in hits if t < ms]
        if now < old and past and ms - past[-1] < 15000:
            t = past[-1]
            between = [s for u, s in spoken if t < u <= ms]
            own = any(s["data"] == {"effect": "recoil"} for s in between)
            if not own and found[moves[t]][3] != m.slot:
                hits[t].add(m.slot)

    at_nobody = book()["moves_at_nobody"]
    events = []
    for ms, order, kind, actor, targets, data in sorted(found, key=lambda f: f[:2]):
        turn = sum(s <= ms for s in starts)
        if kind == "move":
            if key(data["move"]) in at_nobody:
                targets = []
            elif hits.get(ms):
                targets = sorted(hits[ms])
        events.append(
            {
                "id": f"read-{len(events)}",
                "turn": turn,
                "kind": kind,
                "actor": actor,
                "targets": targets,
                "data": {k: v for k, v in data.items() if v is not None}
                | {"needs_review": True},
                "evidence": {"method": "ocr", "confidence": 0.0, "ref": f"ms:{ms}"},
            }
        )
    if not any(e["kind"] == "move" for e in events):
        raise RecordingError(
            "No moves could be read. The recording has to show the whole game screen, "
            "in English, on its side (landscape)."
        )
    record = {
        "version": 1,
        "game_id": game_id,
        "format": regulation,
        "source": "iphone",
        "platform": "champions",
        "events": events,
    }
    validate_capture(record)
    return record


def summary(record: dict[str, Any]) -> dict[str, int]:
    kinds = Counter(e["kind"] for e in record["events"])
    moves = [e for e in record["events"] if e["kind"] == "move"]
    return {
        "turns": kinds["turn"],
        "moves": len(moves),
        "moves_without_user": sum(e["actor"] is None for e in moves),
        "moves_without_target": sum(e["targets"] is None for e in moves),
        "hp": kinds["hp"],
        "unplaced": kinds["unknown"],
    }


# ---------------------------------------------------- the two ways to run it


@contextmanager
def windows_reader() -> Iterator[Callable[[Any], str]]:
    """Windows' own text reader, kept open for the whole video."""
    script = Path(__file__).with_name("windows_ocr.ps1").read_text(encoding="utf8")
    command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:
        assert proc.stdin and proc.stdout
        send, receive = proc.stdin, proc.stdout

        def read(image: Any) -> str:
            buffer = io.BytesIO()
            image.save(buffer, format="PNG", compress_level=1)
            send.write(base64.b64encode(buffer.getvalue()) + b"\n")
            send.flush()
            line = receive.readline()
            if not line:
                raise RecordingError(
                    "Windows' text reader stopped. In Settings, Time and language, "
                    "check that English is installed with its text recognition."
                )
            return line.decode("utf8").strip()

        try:
            yield read
        finally:
            send.close()


@contextmanager
def tesseract_reader() -> Iterator[Callable[[Any], str]]:
    def read(image: Any) -> str:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", compress_level=1)
        got = subprocess.run(
            ["tesseract", "stdin", "stdout", "--psm", "6"],
            input=buffer.getvalue(),
            capture_output=True,
            check=True,
            timeout=30,
        )
        return " ".join(got.stdout.decode("utf8", "replace").split())

    yield read


def ffmpeg_frames(path: Path) -> Iterator[tuple[int, Any]]:
    """Two frames a second in grey, 1280 wide, like wpa.windows_frames."""
    from PIL import Image

    size = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height", "-of", "csv=p=0:s=x", str(path)],
        capture_output=True, check=True, text=True,
    ).stdout.strip()  # fmt: skip
    wide, high = (int(n) for n in size.split("x")[:2])
    if wide <= high:
        raise RecordingError("Use a landscape recording of the whole game screen.")
    high = round(high * 1280 / wide)
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-vf",
               f"fps=2,scale=1280:{high}", "-pix_fmt", "gray", "-f", "rawvideo",
               "pipe:1"]  # fmt: skip
    with subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
        assert proc.stdout
        n = 0
        while len(raw := proc.stdout.read(1280 * high)) == 1280 * high:
            yield n * 500, Image.frombytes("L", (1280, high), raw)
            n += 1


def read_video(
    path: Path, game_id: str, regulation: str = "regmd", say: Say = lambda _: None
) -> dict[str, Any]:
    if path.suffix.lower() not in {".mp4", ".mov"} or not path.is_file():
        raise RecordingError("Choose an MP4 or MOV recording.")
    if sys.platform == "win32":
        from wpa.windows_frames import frames

        with windows_reader() as read:
            rows = list(lines(frames(path, full=True), read, say))
    elif shutil.which("ffmpeg") and shutil.which("tesseract"):
        with tesseract_reader() as read:
            rows = list(lines(ffmpeg_frames(path), read, say))
    else:
        raise RecordingError("Off Windows this needs ffmpeg and tesseract.")
    return game(rows, game_id, regulation)


def tell(ms: int) -> None:
    if ms % 15000 < 500:
        print(f"Reading {ms // 60000}:{ms // 1000 % 60:02}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--game-id")
    parser.add_argument("--regulation", default="regmd")
    a = parser.parse_args()
    if a.out.exists():
        parser.error(f"{a.out} exists already; choose a new name")
    try:
        record = read_video(a.video, a.game_id or a.video.stem, a.regulation, tell)
    except (RecordingError, OSError) as e:
        sys.exit(f"Not read: {e}")
    a.out.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary(record)))


if __name__ == "__main__":
    main()
