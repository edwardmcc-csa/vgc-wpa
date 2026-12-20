"""Issue 13's acceptance check: does each scripted sparring player
(`sparring_players.py`) behave like the people who play its archetype?

People: every side of the Reg M-D ladder games (train and validation splits;
the test split stays closed) whose team `playstyles.team_tags` puts in the
archetype, rated at least `--min-rating`. Scripted: the sparring player's side
(named wpaopp...) of the local games in `--scripted <folder>/<style>/`.

Each side of a game gets a profile of what it chose (`profile`): how often it
Protected, switched out, used a status or a spread move, and whether it played
its archetype's opening (the weather up, Trick Room, Tailwind, Follow Me, a
setup move, Fake Out on turn 1) when its leads could. A group's profiles are
added up with a 95% interval that treats each game as one draw (`rates`), and
the scripted rate is set beside the people's (`verdict`):

- like people: the scripted rate is inside the people's interval;
- differs: the two intervals do not overlap;
- unclear: in between;
- too few human games (under 20) or too few scripted games (under 10).

The people are ladder players, not elite ones: above 1300 there are too few
games of most archetypes (13 sand sides, 9 hyper offense). A scripted player
that plays "like people" here plays like ladder players of that archetype in
these measures, nothing more.

    python -m wpa.sparring_fidelity --scripted battle_logs_bot\\sparring_w21
        [--logs logs_md] [--min-rating 1100] [--out reports\\sparring_w21\\fidelity.txt]
        [--fresh reports\\md_fresh]

`--fresh` adds the games downloaded after the corpus (`wpa.fetch_replays`):
they are in no split and independent of everything the models learnt from.
In a best-of-three the same two players meet two or three times, so those
games are not quite independent draws and the intervals are a little narrow.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from wpa.sparring_players import ABILITY_WEATHER, MOVE_WEATHER, PROTECTS, STYLES
from wpa.team_sheets import SheetMon

MIN_HUMAN_GAMES = 20
MIN_SCRIPTED_GAMES = 10
Z = 1.96
SPLITS = ("train", "validation")  # the test split needs the PO's approval

REDIRECTS = frozenset({"followme", "ragepowder"})
SETUP = frozenset(
    {
        "swordsdance",
        "nastyplot",
        "dragondance",
        "calmmind",
        "quiverdance",
        "bulkup",
        "shellsmash",
        "tailglow",
        "bellydrum",
        "victorydance",
        "coil",
        "workup",
        "growth",
        "geomancy",
        "irondefense",
    }
)
# Mega Stones whose Mega Evolution sets the weather
MEGA_WEATHER = {"charizarditey": "sun", "froslassite": "snow", "abomasite": "snow"}
WEATHER_OF = {
    "sunnyday": "sun",
    "desolateland": "sun",
    "raindance": "rain",
    "primordialsea": "rain",
    "sandstorm": "sand",
    "snowscape": "snow",
    "snow": "snow",
    "hail": "snow",
}

METRICS = (
    "fakeout_t1",
    "weather_lead",
    "weather_t1",
    "weather_back",
    "room_t1",
    "room_reuse",
    "tailwind_t1",
    "redirect_t1",
    "setup_t1",
    "protect",
    "switch",
    "status",
    "spread",
)
LABELS = {
    "fakeout_t1": "Fake Out on turn 1, when a lead has it",
    "weather_lead": "a weather setter leads, when the team has one",
    "weather_t1": "its weather up by its own doing on turn 1, when a setter leads",
    "weather_back": "its weather put back after another replaced it",
    "room_t1": "Trick Room on turn 1, when a lead has it",
    "room_reuse": "Trick Room used while its own room was up (ends it)",
    "tailwind_t1": "Tailwind on turn 1, when a lead has it",
    "redirect_t1": "Follow Me or Rage Powder on turn 1, when a lead has it",
    "setup_t1": "a setup move on turn 1, when a lead has one",
    "protect": "Protect, of all choices",
    "switch": "switching out, of all choices",
    "status": "other status moves, of all choices",
    "spread": "spread moves, of attacking moves",
}

_ROLE = re.compile(r"^(p[12])[ab]?")
_SPREAD = {"allAdjacentFoes", "allAdjacent"}


def _id(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _role(who: str) -> str:
    m = _ROLE.match(who.strip())
    return m.group(1) if m else ""


def _sheet_mon(team: Sequence[SheetMon], species: str) -> SheetMon | None:
    """The sheet entry for a Pokemon on the field (a forme or a Mega shows a
    name that starts its sheet name, or the other way round)."""
    sp = _id(species)
    for m in team:
        if m.species == sp:
            return m
    for m in team:
        if m.species.startswith(sp) or sp.startswith(m.species):
            return m
    return None


def _setter(m: SheetMon, weather: str) -> bool:
    return (
        ABILITY_WEATHER.get(m.ability) == weather
        or MEGA_WEATHER.get(m.item) == weather
        or any(MOVE_WEATHER.get(x) == weather for x in m.moves)
    )


def profile(
    log: str,
    role: str,
    team: Sequence[SheetMon],
    moves: Mapping[str, Mapping],
    weather: str = "",
) -> dict[str, tuple[int, int]]:
    """What one side chose in one game, as (count, out of) per measure
    (`METRICS`, and "actions": its choices). `team` is its sheet (empty when
    not known), `moves` Showdown's move data, `weather` its archetype's
    weather ("" for none)."""
    leads: list[SheetMon | None] = []
    turn = 0
    in_turn = False  # between |turn| and |upkeep|
    moved = False  # a move has been made this turn (switches come first)
    last_mover = ""
    now = ""  # the weather up now
    set_by_us = False  # we have put our weather up at least once
    replaced = False  # ... and another weather replaced it
    back = False
    t1_weather = False
    room_owner = ""  # who set the Trick Room that is up ("" if none)
    n = dict.fromkeys(
        ("actions", "protect", "switch", "status", "attacks", "spread"), 0
    )
    t1: set[str] = set()  # our moves on turn 1
    room_uses = room_reuse = 0

    for line in log.split("\n"):
        f = line.split("|")
        if len(f) < 2:
            continue
        kind = f[1]
        if kind == "turn":
            turn = int(f[2])
            in_turn, moved = True, False
        elif kind == "upkeep":
            in_turn = False
        elif kind == "switch" and len(f) > 3:
            who = _role(f[2])
            if turn == 0 and who == role:
                leads.append(_sheet_mon(team, f[3].split(",")[0]))
            elif who == role and in_turn and not moved:
                n["actions"] += 1
                n["switch"] += 1
        elif kind == "move" and len(f) > 3:
            moved = True
            who = _role(f[2])
            last_mover = who
            if who != role or any(x.startswith("[from]") for x in f[4:]):
                continue
            mv = _id(f[3])
            n["actions"] += 1
            data = moves.get(mv, {})
            if mv in PROTECTS:
                n["protect"] += 1
            elif data.get("category") == "Status":
                n["status"] += 1
            elif data:
                n["attacks"] += 1
                n["spread"] += data.get("target") in _SPREAD
            if turn == 1:
                t1.add(mv)
            if mv == "trickroom":
                room_uses += 1
                room_reuse += room_owner == role
        elif kind == "-weather" and len(f) > 2:
            if "[upkeep]" in f:
                continue
            new = WEATHER_OF.get(_id(f[2]), "")
            of = next((x[len("[of] ") :] for x in f if x.startswith("[of] ")), "")
            by = _role(of) if of else ("" if not new else last_mover)
            if weather and new == weather and by == role:
                if turn <= 1:
                    t1_weather = True
                if replaced:
                    back = True
                set_by_us = True
            elif weather and new and new != weather and set_by_us and now == weather:
                replaced = True
            now = new
        elif kind == "-fieldstart" and "Trick Room" in line:
            of = next((x[len("[of] ") :] for x in f if x.startswith("[of] ")), "")
            room_owner = _role(of)
        elif kind == "-fieldend" and "Trick Room" in line:
            room_owner = ""

    have = [m for m in leads if m is not None]

    def lead_has(ok) -> bool:
        return any(ok(m) for m in have)

    def t1_rate(ok, used: Iterable[str]) -> tuple[int, int]:
        if not lead_has(ok):
            return (0, 0)
        return (int(any(x in t1 for x in used)), 1)

    acts = n["actions"]
    team_setter = bool(weather) and any(_setter(m, weather) for m in team)
    lead_setter = bool(weather) and lead_has(lambda m: _setter(m, weather))
    return {
        "actions": (acts, acts),
        "protect": (n["protect"], acts),
        "switch": (n["switch"], acts),
        "status": (n["status"], acts),
        "spread": (n["spread"], n["attacks"]),
        "fakeout_t1": t1_rate(lambda m: "fakeout" in m.moves, ["fakeout"]),
        "weather_lead": (int(lead_setter), 1) if team_setter else (0, 0),
        "weather_t1": (int(t1_weather), 1) if lead_setter else (0, 0),
        "weather_back": (int(back), 1) if replaced else (0, 0),
        "room_t1": t1_rate(lambda m: "trickroom" in m.moves, ["trickroom"]),
        "room_reuse": (room_reuse, room_uses),
        "tailwind_t1": t1_rate(lambda m: "tailwind" in m.moves, ["tailwind"]),
        "redirect_t1": t1_rate(lambda m: bool(REDIRECTS & set(m.moves)), REDIRECTS),
        "setup_t1": t1_rate(lambda m: bool(SETUP & set(m.moves)), SETUP),
    }


# --------------------------------------------------------------------------
# Adding up, and the verdict
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Rate:
    num: int
    den: int
    games: int  # games that had something to count
    rate: float | None
    lo: float | None
    hi: float | None


def _rate(pairs: Sequence[tuple[int, int]]) -> Rate:
    """The rate over games with a 95% interval treating each game as one
    draw (the ratio estimator's cluster standard error)."""
    got = [(a, b) for a, b in pairs if b > 0]
    num, den, k = sum(a for a, _ in got), sum(b for _, b in got), len(got)
    if den == 0:
        return Rate(0, 0, 0, None, None, None)
    r = num / den
    if k < 2:
        return Rate(num, den, k, r, r, r)
    mean = den / k
    var = sum((a - r * b) ** 2 for a, b in got) / (k - 1)
    se = math.sqrt(var / k) / mean
    return Rate(num, den, k, r, max(0.0, r - Z * se), min(1.0, r + Z * se))


def rates(profiles: Iterable[Mapping[str, tuple[int, int]]]) -> dict[str, Rate]:
    ps = list(profiles)
    return {m: _rate([p.get(m, (0, 0)) for p in ps]) for m in (*METRICS, "actions")}


def verdict(people: Rate, bot: Rate) -> str:
    if people.den == 0 or bot.den == 0:
        return "not seen"
    if people.games < MIN_HUMAN_GAMES:
        return "too few human games"
    if bot.games < MIN_SCRIPTED_GAMES:
        return "too few scripted games"
    assert people.lo is not None and people.hi is not None
    assert bot.rate is not None and bot.lo is not None and bot.hi is not None
    if people.lo <= bot.rate <= people.hi:
        return "like people"
    if bot.hi < people.lo or bot.lo > people.hi:
        return "differs"
    return "unclear"


def compare(
    people: Iterable[Mapping[str, tuple[int, int]]],
    bot: Iterable[Mapping[str, tuple[int, int]]],
) -> list[tuple[str, Rate, Rate, str]]:
    a, b = rates(people), rates(bot)
    return [(m, a[m], b[m], verdict(a[m], b[m])) for m in METRICS]


def human_style(style: str, tags: frozenset[str]) -> bool:
    """Whether a human team with these play-style tags counts for a style."""
    kind = STYLES[style].kind
    if kind == "weather":
        return style in tags
    if kind == "room":
        return bool(tags & {"hardtrickroom", "tailroom"})
    if kind == "setup":
        return "protectthequeen" in tags
    if kind == "offense":
        return "hyperoffense" in tags
    return tags == frozenset({"balance"})  # balance: pure balance only


# --------------------------------------------------------------------------
# The report
# --------------------------------------------------------------------------


def _pct(r: Rate) -> str:
    if r.rate is None:
        return "-"
    lo, hi = 100 * (r.lo or 0), 100 * (r.hi or 0)
    return f"{100 * r.rate:3.0f}% ({lo:.0f}-{hi:.0f}) n={r.games}"


def report(
    people: Mapping[str, list[dict]],
    bot: Mapping[str, list[dict]],
    min_rating: int,
    fresh: bool = False,
) -> str:
    out = [
        "DO THE SCRIPTED SPARRING PLAYERS PLAY LIKE PEOPLE? (issue 13)",
        f"People: Reg M-D ladder sides rated {min_rating}+ whose team has the "
        "archetype (train and validation games; the test split stays closed"
        + ("; and games downloaded after the corpus)." if fresh else ")."),
        "Scripted: the sparring player's side of the local games.",
        "Each row: rate (95% interval) n=games counted. like people = scripted "
        "rate inside the people's interval; differs = no overlap.",
    ]
    for style in STYLES:
        h, s = people.get(style, []), bot.get(style, [])
        out += ["", f"===== {style}: {len(h)} human games, {len(s)} scripted games"]
        rows = compare(h, s)
        for m, a, b, v in rows:
            if a.den == 0 and b.den == 0:
                continue
            out.append(f"  {LABELS[m]}")
            out.append(f"      people {_pct(a):24s} scripted {_pct(b):24s} {v}")
        tally: dict[str, int] = {}
        for *_, v in rows:
            tally[v] = tally.get(v, 0) + 1
        out.append(
            "  "
            + ", ".join(
                f"{tally[k]} {k}"
                for k in ("like people", "unclear", "differs")
                if tally.get(k)
            )
        )
    return "\n".join(out) + "\n"


def fresh_games(folder: Path, skip: set[str]) -> list[tuple[str, str]]:
    """Games downloaded after the corpus (`wpa.fetch_replays --out <folder>`:
    its logs_<format>.jsonl files), less any already in the corpus. Every one
    is independent of the models and of the splits. A line cut off by a
    stopped download is left out."""
    out = []
    for path in sorted(Path(folder).glob("logs_*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("id") and r["id"] not in skip and r.get("log"):
                out.append((r["id"], r["log"]))
    return out


def _human(
    logs: Path, splits_path: Path, dex, min_rating: int, fresh: Path | None = None
) -> dict[str, list]:
    from wpa import playstyles
    from wpa.team_pool import read_logs, sides
    from wpa.team_sheets import sheets_from_log

    split_of = json.loads(splits_path.read_text(encoding="utf-8"))["games"]
    corpus = read_logs(logs)
    games = [(t, g) for t, g in corpus if split_of.get(t) in SPLITS]
    if fresh is not None:
        games += fresh_games(fresh, {t for t, _ in corpus})
    out: dict[str, list] = {s: [] for s in STYLES}
    for _tag, log in games:
        sheets = sheets_from_log(log)
        for side in sides(log):
            if (side["rating"] or 0) < min_rating:
                continue
            team = sheets.get(side["role"], ())
            tags = playstyles.team_tags(team, dex)
            for style in STYLES:
                if human_style(style, tags):
                    w = STYLES[style].weather
                    out[style].append(profile(log, side["role"], team, dex.moves, w))
    return out


def _scripted(root: Path, dex) -> dict[str, list]:
    from wpa.team_sheets import sheets_from_log

    out: dict[str, list] = {s: [] for s in STYLES}
    for style in STYLES:
        for path in sorted((root / style).glob("**/*.log")):
            log = path.read_text(encoding="utf-8")
            m = re.search(r"^\|player\|(p[12])\|wpaopp", log, re.M)
            if not m:
                continue
            role = m.group(1)
            team = sheets_from_log(log).get(role, ())
            out[style].append(
                profile(log, role, team, dex.moves, STYLES[style].weather)
            )
    return out


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--scripted", type=Path, required=True)
    p.add_argument("--logs", type=Path, default=Path("logs_md"))
    p.add_argument("--splits", type=Path, default=Path("splits.json"))
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    p.add_argument("--min-rating", type=int, default=1100)
    p.add_argument(
        "--fresh",
        type=Path,
        help="also games downloaded after the corpus (wpa.fetch_replays --out)",
    )
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    from wpa.team_sheets import load_dexes

    dex = load_dexes(a.showdown)["regmd"]
    text = report(
        _human(a.logs, a.splits, dex, a.min_rating, a.fresh),
        _scripted(a.scripted, dex),
        a.min_rating,
        a.fresh is not None,
    )
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":  # pragma: no cover
    main()
