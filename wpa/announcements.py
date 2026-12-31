"""Issue 43: what the game's messages say, read from OCR text.

The wording is the games' own English text, as Showdown keeps it
(`pokemon-showdown-md/data/text`). A line may have a few misread letters; one
that is close to two different messages, or close to none, is not guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Any

ALIKE = 0.8  # how much of a message has to be there
CLEAR = 0.06  # and how much closer than the next different one
OPPOSING = "The opposing "

# turns each lasts: the usual, and with the item that makes it longer
LENGTHS = {
    "weather": (5, 8),
    "terrain": (5, 8),
    "reflect": (5, 8),
    "lightscreen": (5, 8),
    "auroraveil": (5, 8),
    "tailwind": (4, 4),
    "trickroom": (5, 5),
}
WEATHER = {
    "sun": ("The sunlight turned harsh!", "The harsh sunlight faded."),
    "rain": ("It started to rain!", "The rain stopped."),
    "sand": ("A sandstorm kicked up!", "The sandstorm subsided."),
    "snow": ("It started to snow!", "The snow stopped."),
    "hail": ("It started to hail!", "The hail stopped."),
}
TERRAIN = {
    "electric": (
        "An electric current ran across the battlefield!",
        "The electricity disappeared from the battlefield.",
    ),
    "grassy": (
        "Grass grew to cover the battlefield!",
        "The grass disappeared from the battlefield.",
    ),
    "misty": (
        "Mist swirled around the battlefield!",
        "The mist disappeared from the battlefield.",
    ),
    "psychic": (
        "The battlefield got weird!",
        "The weirdness disappeared from the battlefield!",
    ),
}
STATUS = {
    "{P} was burned!": "brn",
    "{P} is paralyzed, so it may be unable to move!": "par",
    "{P} fell asleep!": "slp",
    "{P} was frozen solid!": "frz",
    "{P} was poisoned!": "psn",
    "{P} was badly poisoned!": "tox",
    "{P}'s burn was healed!": None,
    "{P} was cured of paralysis!": None,
    "{P} woke up!": None,
    "{P} thawed out!": None,
    "{P} was cured of its poisoning!": None,
}
CANT = {
    "{P} flinched and couldn't move!": "flinch",
    "{P} is paralyzed! It can't move!": "par",
    "{P} is fast asleep.": "slp",
    "{P} is frozen solid!": "frz",
    "{P} must recharge!": "recharge",
}
SIDES = {"your team": "p1", "the opposing team": "p2"}
TEAM = {
    "The Tailwind blew from behind {S}!": ("tailwind", "on"),
    "{S}'s Tailwind petered out!": ("tailwind", None),
    "Reflect made {S} stronger against physical moves!": ("reflect", "on"),
    "{S}'s Reflect wore off!": ("reflect", None),
    "Light Screen made {S} stronger against special moves!": ("lightscreen", "on"),
    "{S}'s Light Screen wore off!": ("lightscreen", None),
    "Aurora Veil made {S} stronger against physical and special moves!": (
        "auroraveil",
        "on",
    ),
    "{S}'s Aurora Veil wore off!": ("auroraveil", None),
}


@dataclass(frozen=True)
class Reading:
    kind: str  # "status", "field", "cant", "switch" (in) or "leave" (out)
    actor: str = ""  # as the screen names it: "The opposing X" for the other side
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class _Message:
    before: str  # the words before the Pokemon's name
    after: str
    named: bool
    kind: str
    data: tuple


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", "", text.lower().replace("|", " ")).split())


def _messages() -> list[_Message]:
    def one(text: str, kind: str, **data) -> _Message:
        before, name, after = text.partition("{P}")
        return _Message(
            _plain(before), _plain(after), bool(name), kind, tuple(data.items())
        )

    out = [one(t, "status", status=s) for t, s in STATUS.items()]
    out += [one(t, "cant", why=w) for t, w in CANT.items()]
    for key, table in (("weather", WEATHER), ("terrain", TERRAIN)):
        for value, (start, end) in table.items():
            out.append(one(start, "field", key=key, value=value))
            out.append(one(end, "field", key=key, value=None))
    out.append(one("{P} twisted the dimensions!", "field", key="trickroom", value="on"))
    out.append(
        one(
            "The twisted dimensions returned to normal!",
            "field",
            key="trickroom",
            value=None,
        )
    )
    for text, (key, value) in TEAM.items():
        for side, role in SIDES.items():
            said = text.replace("{S}", side)
            out.append(one(said, "field", key=f"{role}-{key}", value=value))
    return out


MESSAGES = _messages()


def _closeness(m: _Message, words: list[str]) -> tuple[float, int, int]:
    """How much of the message is in the line, and where the name in it is."""
    a, b = len(m.before.split()), len(m.after.split())
    if len(words) < a + b + m.named:
        return 0.0, 0, 0
    if not m.named:
        return SequenceMatcher(None, m.before, " ".join(words)).ratio(), 0, 0
    said = " ".join(words[:a] + words[len(words) - b :] if b else words[:a])
    want = f"{m.before} {m.after}".strip()
    return SequenceMatcher(None, want, said).ratio(), a, len(words) - b


def _switch(text: str) -> Reading | None:
    own = re.fullmatch(r"Go[!l1.]? (.+?)[!l1.]?", text)
    if own:
        return Reading("switch", own[1].strip())
    foe = re.fullmatch(r".+? (sent out|withdrew) (.+?)[!l1.]?", text)
    if foe:
        kind = "switch" if foe[1] == "sent out" else "leave"
        return Reading(kind, OPPOSING + foe[2].strip())
    back = re.fullmatch(r"(.+?)[,.] come back[!l1.]?", text)
    return Reading("leave", back[1].strip()) if back else None


@lru_cache(maxsize=4096)
def read(text: str) -> Reading | None:
    """What a line of text says, or None: no such message, or not clear which."""
    line = text.split("|")[0].strip()
    words = [w for w in line.split() if _plain(w)]
    plain = [_plain(w) for w in words]
    if not words or " used " in f" {line} ":
        return None
    got = _switch(line)
    if got:
        return got
    best: list[tuple[float, _Message, int, int]] = []
    for m in MESSAGES:
        close, i, j = _closeness(m, plain)
        best.append((close, m, i, j))
    best.sort(key=lambda x: -x[0])
    close, m, i, j = best[0]
    if close < ALIKE:
        return None
    for other, n, _i, _j in best[1:]:
        if close - other >= CLEAR:
            break
        if (n.kind, n.data) != (m.kind, m.data):
            # "was poisoned" is most of "was badly poisoned": exact words decide
            if close == 1.0 and other < 1.0:
                break
            return None
    actor = ""
    if m.named:
        actor = re.sub(r"['’]s$", "", " ".join(words[i:j])).strip()
        if _plain(actor).startswith("the opp"):
            actor = OPPOSING + " ".join(actor.split()[2:])
    data = dict(m.data)
    if m.kind == "field" and data["value"] is not None:
        data["lasts"] = list(LENGTHS[data["key"].split("-")[-1]])
    return Reading(m.kind, actor, data)
