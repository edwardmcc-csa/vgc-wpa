"""Issue 16: exercises from a player's own games, seen as they were at the time.

    python -m wpa.exercises GAME.json --player NAME [--n 3]

It has the engine review the game (`wpa.engine_api`), takes the turns whose choice cost
most, and a good one for every two of those, and asks the engine for every choice on
each. Each turn becomes an exercise in reports/exercises, and practice.html there is one
page with all of them, which opens by a double click and needs no connection.

**No hindsight.** The position is read from the log cut off at the start of that turn,
so nothing that came later can be in it. The exercise doesn't say which game it is, what
you did or how it went; the page shows that after you answer. Which four you brought is
the one thing taken from the whole game, because you knew it.

**More than one right answer.** Every choice within 3 points of the best (DEFINITIONS
10.2) counts as right. A turn where all the likely choices are about as good makes no
exercise.

The win chances are the engine's, with its limits: a choice it calls wrong is wrong in
its opinion."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
import webbrowser
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from wpa import replay as RP
from wpa.blind_review import Puzzle, grade

SCHEMA = "vgc-exercise-1"
KEPT = Path("reports/exercises")
PAGE = Path(__file__).resolve().parent.parent / "practice"
MARGIN = 0.03  # DEFINITIONS 10.2
OPTIONS = 6
FEWEST = 4
REPLIES = 3
STATS = {
    "atk": "Attack",
    "def": "Defense",
    "spa": "Special Attack",
    "spd": "Special Defense",
    "spe": "Speed",
    "accuracy": "accuracy",
    "evasion": "evasion",
}
STATUS = {
    "brn": "burned",
    "par": "paralysed",
    "psn": "poisoned",
    "tox": "badly poisoned",
    "slp": "asleep",
    "frz": "frozen",
}
FIELD = {
    "raindance": "Rain",
    "sunnyday": "Sun",
    "sandstorm": "Sandstorm",
    "snowscape": "Snow",
    "electricterrain": "Electric Terrain",
    "grassyterrain": "Grassy Terrain",
    "mistyterrain": "Misty Terrain",
    "psychicterrain": "Psychic Terrain",
}
SIDE = {
    "tailwind": "Tailwind",
    "reflect": "Reflect",
    "lightscreen": "Light Screen",
    "auroraveil": "Aurora Veil",
    "safeguard": "Safeguard",
    "mist": "Mist",
}


# moves a team sheet writes without their marks
WRITTEN = {
    "babydolleyes": "Baby-Doll Eyes",
    "doubleedge": "Double-Edge",
    "forestscurse": "Forest's Curse",
    "freezedry": "Freeze-Dry",
    "kingsshield": "King's Shield",
    "selfdestruct": "Self-Destruct",
    "softboiled": "Soft-Boiled",
    "topsyturvy": "Topsy-Turvy",
    "trickortreat": "Trick-or-Treat",
    "uturn": "U-turn",
    "willowisp": "Will-O-Wisp",
    "xscissor": "X-Scissor",
}


class ExerciseError(ValueError):
    """Why there is no exercise, in words."""


# --------------------------------------------------------------------------
# The position, as it was
# --------------------------------------------------------------------------


def _mon(m: Mapping, name: str, sheet: Any, where: str) -> dict[str, Any]:
    out: dict[str, Any] = {"name": name, "where": where}
    if m["fainted"]:
        out["hp"] = 0
    elif where == "in play" or m["hp_fraction"] > 0:
        out["hp"] = round(100 * m["hp_fraction"])
    else:
        out["hp"] = 100  # not in yet
    notes = []
    if m["status"]:
        notes.append(STATUS.get(m["status"], m["status"]))
    if m.get("mega"):
        notes.append("Mega Evolved")
    for k, v in (m.get("boosts") or {}).items():
        notes.append(f"{STATS.get(k, k)} {v:+d}")
    if m.get("sub_up"):
        notes.append("behind a substitute")
    if m.get("perish"):
        notes.append(f"Perish count {m['perish']}")
    out["notes"] = notes
    out["item"] = RP._words(sheet.item or "") if m["item"] else "no item"
    out["ability"] = RP._words(sheet.ability or "")
    out["moves"] = [WRITTEN.get(RP.to_id(x), RP._words(x)) for x in sheet.moves]
    return out


@lru_cache
def _durations(fmt: str) -> Any:
    from wpa.durations import load_all

    return load_all(Path("pokemon-showdown"))[fmt]


def _left(n: int) -> str:
    return f"{n} turn{'' if n == 1 else 's'} left"


def prompt(text: str, player: str, turn: int, four: Iterable[int]) -> dict[str, Any]:
    """The position at the start of `turn` as `player` saw it. `four`: the sheet
    positions of the Pokemon the player brought."""
    from wpa.advise import up_to_turn
    from wpa.decisions import build_game
    from wpa.resolver import field_from_timers
    from wpa.sheets import parse_showteam_message

    _tag, whole = RP.from_text(text, "local.log")
    role = RP.side_of(whole, player)
    other = "p2" if role == "p1" else "p1"
    log = up_to_turn(whole, turn)  # everything after is gone from here on
    fmt = RP.format_for(_tag, whole)
    game = build_game(log + "|t:|0", _durations(fmt))
    k = max(i for i, s in enumerate(game.states[role]) if s["moment"] == "turn_start")
    state = game.states[role][k]
    fld = field_from_timers(game.joined[role][k], role)
    sheets = {}
    for line in log.split("\n"):
        if line.startswith("|showteam|"):
            side, mons = parse_showteam_message(line)
            sheets[side] = mons
    if set(sheets) != {"p1", "p2"}:
        raise ExerciseError("the replay shows no team sheets")

    def where(m: Mapping, brought: bool) -> str:
        if m["fainted"]:
            return "fainted"
        if m["active"]:
            return "in play"
        if m["hp_fraction"] > 0 or brought:
            return "on your bench" if brought else "on their bench"
        return "not seen yet"

    mine = set(four)
    you = [
        _mon(m, s.species, s, where(m, True))
        for i, (m, s) in enumerate(zip(state["our_pokemon"], sheets[role]))
        if i in mine
    ]
    they = [
        _mon(m, s.species, s, where(m, False))
        for m, s in zip(state["opp_pokemon"], sheets[other])
    ]
    if sum(m["where"] != "not seen yet" for m in they) == 4:  # all four are known
        they = [m for m in they if m["where"] != "not seen yet"]
    order = {"in play": 0, "on your bench": 1, "on their bench": 1, "not seen yet": 2}
    for team in (you, they):
        team.sort(key=lambda m: order.get(m["where"], 3))
    around = []
    if fld.weather:
        around.append(
            f"{FIELD.get(fld.weather, fld.weather)}, {_left(fld.weather_left)}"
        )
    if fld.terrain:
        around.append(
            f"{FIELD.get(fld.terrain, fld.terrain)}, {_left(fld.terrain_left)}"
        )
    if fld.trickroom:
        around.append(f"Trick Room, {_left(fld.trickroom)}")
    if fld.gravity:
        around.append(f"Gravity, {_left(fld.gravity)}")
    for r, whose in ((role, "your"), (other, "their")):
        for name, n in fld.sides[r].items():
            if name in SIDE:
                around.append(f"{SIDE[name]} on {whose} side, {_left(n)}")
            else:
                around.append(f"{RP._words(name).capitalize()} on {whose} side")
    earlier = RP.moments(log).get(("turn", turn - 1))
    return {
        "turn": turn,
        "you": you,
        "they": they,
        "field": around,
        "before": RP.describe(earlier, role) if earlier is not None else [],
    }


# --------------------------------------------------------------------------
# The choices
# --------------------------------------------------------------------------


def _same(a: str, b: str) -> bool:
    return sorted(a.split("; ")) == sorted(b.split("; "))


def _did(whole: str, role: str, turn: int, choices: Iterable[str]) -> str | None:
    """What the player chose then, if the log shows all of it, in the engine's words."""
    from wpa import choices as C
    from wpa.attribution import joint_json

    t = next((t for t in C.turns(whole) if (t.turn, t.role) == (turn, role)), None)
    if t is None or any(not isinstance(a, C.Action) for a in t.taken.values()):
        return None
    said = RP.say_choice(
        joint_json(tuple(t.taken.values())),  # type: ignore[arg-type]
        "turn",
        role,
        RP.sheet_names(whole),
        RP.move_names(whole),
    )
    return next((c for c in choices if _same(c, said)), None)


def pick_options(
    choices: Sequence[tuple[str, float, float]], did: str | None, seed: str
) -> list[str]:
    """Up to OPTIONS choices to offer: the best, what the player did, and those that
    players make most, in an order that says nothing."""
    ranked = sorted(choices, key=lambda c: -c[1])
    if len(ranked) < FEWEST:
        raise ExerciseError("there were too few choices to compare")
    best = ranked[0][1]
    wrong = [c for c in ranked if best - c[1] > MARGIN]
    if len(wrong) < 2:
        raise ExerciseError("all the likely choices were about as good")
    take = [ranked[0][0]]
    if did is not None and did not in take:
        take.append(did)
    common = [c[0] for c in sorted(choices, key=lambda c: (-c[2], c[0]))]
    good = {c[0] for c in ranked if best - c[1] <= MARGIN}
    second = next((c[0] for c in ranked[1:] if c[0] in good and c[0] not in take), None)
    if second is not None:
        take.append(second)  # another right answer, where there is one
    # the rest wrong ones first, or most of the list would be right
    for c in [x for x in common if x not in good] + [x for x in common if x in good]:
        if len(take) >= OPTIONS:
            break
        if c not in take:
            take.append(c)
    # by the text first, so that the order does not follow the engine's list
    take.sort()
    random.Random(f"order {seed}").shuffle(take)
    return take


def puzzle(text: str, player: str, advice: Mapping[str, Any]) -> dict[str, Any]:
    """One exercise from the engine's advice for one turn of the replay `text`."""
    from wpa.bring import brought_from_log

    if advice.get("schema") != "vgc-engine-1" or advice.get("kind") != "advice":
        raise ExerciseError("this is not the engine's advice for a turn")
    if advice.get("status") != "complete":
        raise ExerciseError("the engine has not finished this one")
    tag, whole = RP.from_text(text, "local.log")
    if advice.get("game") != tag:
        raise ExerciseError("the advice is about another game than the replay")
    role = RP.side_of(whole, player)
    got = advice["result"]
    if got["side"] != role:
        raise ExerciseError("the advice is for the other side")
    turn = int(got["turn"])
    choices = [
        (c["choice"], float(c["win_chance"]), float(c.get("how_often_chosen") or 0))
        for c in got["choices"]
        if c.get("win_chance") is not None
    ]
    name = hashlib.sha256(f"{tag}|{role}|{turn}".encode()).hexdigest()[:12]
    did = _did(whole, role, turn, [c[0] for c in choices])
    options = pick_options(choices, did, name)
    value = {c: v for c, v, _p in choices}
    often = {c: p for c, _v, p in choices}
    best = max(value, key=lambda c: value[c])
    return {
        "schema": SCHEMA,
        "id": name,
        "prompt": {
            **prompt(text, player, turn, brought_from_log(whole).get(role, set())),
            "options": options,
        },
        "answer": {
            "game": tag,
            "turn": turn,
            "did": did,
            "best": best,
            "allowed": got.get("choices_the_rules_allow"),
            "choices": {
                c: {
                    "win": value[c],
                    "behind": round(value[best] - value[c], 6),
                    "often": often[c],
                    "accepted": value[best] - value[c] <= MARGIN,
                }
                for c in options
            },
            "replies": [
                {"text": x["choice"], "chance": x["chance"]}
                for x in (got.get("their_replies") or [])[:REPLIES]
            ],
            "note": got.get("note") or "",
        },
    }


# --------------------------------------------------------------------------
# Which turns, and the page
# --------------------------------------------------------------------------


def turns_for(records: Iterable[Mapping[str, Any]], role: str, n: int) -> list[int]:
    """The turns that cost most, and a good one for every two of them: with only
    mistakes, "not what I did" would always be right."""
    mine = [
        r
        for r in records
        if r["role"] == role
        and r["kind"] == "turn"
        and r.get("vs_best") is not None
        and not r.get("partial")
        and not r.get("skipped")
    ]
    bad = sorted(
        (r for r in mine if -r["vs_best"] >= MARGIN), key=lambda r: r["vs_best"]
    )
    # good ones from the latest turns: more has happened by then
    good = sorted((r for r in mine if -r["vs_best"] < MARGIN), key=lambda r: -r["turn"])
    most = n // 3
    return sorted(r["turn"] for r in [*bad[: n - most], *good[:most]])


def days_between() -> dict[str, Any]:
    """The days until the next try, from the grader's own rule (`blind_review`)."""
    today = date(2026, 1, 1)
    p = Puzzle({}, {"right": 1.0, "wrong": 0.0})
    right: list[int] = []
    for streak in range(20):
        days = (grade(p, "right", today, streak).due - today).days
        if right and days == right[-1]:
            break
        right.append(days)
    return {"wrong": (grade(p, "wrong", today, 0).due - today).days, "right": right}


def keep(p: Mapping[str, Any], folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{p['id']}.json"
    out.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def build(folder: Path, page: Path = PAGE) -> Path:
    """The page with every exercise in `folder` inside it."""
    kept = []
    for f in sorted(folder.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("schema") == SCHEMA:
            kept.append(d)
    html = (page / "index.html").read_text(encoding="utf-8")
    code = (page / "practice.js").read_text(encoding="utf-8")
    html = html.replace(
        '<script src="practice.js"></script>',
        "<script>\n" + code.replace("</script", "<\\/script") + "\n</script>",
    )
    data = json.dumps(
        {"exercises": kept, "days": days_between(), "own": True},
        ensure_ascii=False,
        allow_nan=False,
    ).replace("<", "\\u003c")
    spot = re.compile(r'(<script id="exercises"[^>]*>).*?(</script>)', re.S)
    if len(spot.findall(html)) != 1:
        raise ExerciseError("the page has no place for the exercises")
    html = spot.sub(lambda m: m[1] + data + m[2], html)
    out = folder / "practice.html"
    out.write_text(html, encoding="utf-8")
    return out


# --------------------------------------------------------------------------


def _ask(engine: Any, request: Mapping[str, Any]) -> dict[str, Any]:  # pragma: no cover
    job = engine.submit(dict(request))
    got = engine.wait(job["job"]) if job["status"] != "refused" else job
    if got["status"] != "complete":
        raise ExerciseError(
            (got.get("error") or {}).get("message", "the engine stopped")
        )
    return got


def _advice(text: str, player: str, n: int) -> list[dict[str, Any]]:  # pragma: no cover
    from wpa.engine_api import Engine

    _tag, log = RP.from_text(text, "local.log")
    role = RP.side_of(log, player)
    engine = Engine()
    try:
        print("Reviewing the game...", flush=True)
        review = _ask(engine, {"kind": "replay", "replay": text, "player": player})
        turns = turns_for(review["result"]["records"], role, n)
        if not turns:
            raise ExerciseError("no turn of this game could be judged")
        out = []
        for t in turns:
            print(f"An exercise ({len(out) + 1} of {len(turns)})...", flush=True)
            ask = {"kind": "advice", "replay": text, "player": player, "turn": t}
            out.append(_ask(engine, ask))
        return out
    finally:
        engine.close()


def main(argv: Sequence[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Exercises from your own games")
    p.add_argument("game", type=Path, help="a saved Showdown replay")
    p.add_argument("--player", required=True, help="your Showdown name in that game")
    p.add_argument("--n", type=int, default=3, help="exercises from this game")
    p.add_argument("--advice", type=Path, action="append", help="made before")
    p.add_argument("--out", type=Path, default=KEPT, help=f"default {KEPT}")
    p.add_argument("--no-open", action="store_true", help="don't open the page")
    a = p.parse_args(argv)
    try:
        text = a.game.read_text(encoding="utf-8")
        if a.advice:
            answers = [json.loads(f.read_text(encoding="utf-8")) for f in a.advice]
        else:  # pragma: no cover - the engine, about 12 minutes
            answers = _advice(text, a.player, a.n)
        made, without = 0, []
        for x in answers:
            try:
                keep(puzzle(text, a.player, x), a.out)
                made += 1
            except ExerciseError as e:
                if len(answers) == 1:
                    raise
                without.append(f"One turn made no exercise: {e}.")
        out = build(a.out)
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"Not made: {e}")
    for line in without:
        print(line)
    print(f"{made} exercise{'' if made == 1 else 's'} added. The page: {out}")
    if not a.no_open:  # pragma: no cover
        webbrowser.open(out.resolve().as_uri())


if __name__ == "__main__":
    main()
