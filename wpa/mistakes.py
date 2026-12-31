"""Issue 15: which mistakes a player makes, how often, and whether it gets better.

    python -m wpa.mistakes add GAME.json --player NAME     review a game and file it
    python -m wpa.mistakes report                          add up the games filed
    python -m wpa.mistakes sheet label.csv --n 40          decisions for a strong player
    python -m wpa.mistakes check label.csv                 how often the two agree

`add` runs the engine's review (`wpa.engine_api`; `--review` takes one already made)
and keeps one small file a game in reports/mistakes: no names, only what is needed here.

For each decision it compares what the player did with the best of the likely choices:

- **cost**: how much win chance the best one had more (`vs_best`). Under 3 points
  (DEFINITIONS 10.2) the choice counts as fine.
- **verdict**: a mistake, fine, unsure (the better choice is one players rarely make, or
  a rule on that turn is not fully modelled) or not judged. Unsure ones are shown and
  not counted as mistakes.
- **kind**: what the best choice would have done differently, for each of the two
  Pokemon (switching, protecting, targeting, speed control and so on).
- **phase**: opening (the first two turns, nobody down), endgame (a side with two or
  fewer left), else middle.
- **against**: the other team's type, by `wpa.playstyles`.
- **luck** is added up by itself. No part of it is in the cost.

A habit is a kind of mistake seen in at least three games. Progress compares the first
half of the games with the second; it is claimed only when the interval, which draws
whole games, says so. Games judged by other models are left out, because their costs are
not on one scale."""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from wpa import choices as C
from wpa import replay as RP
from wpa.playstyles import DISRUPTION_MOVES, REDIRECTION, SETUP_MOVES, TRAPPING_MOVES
from wpa.progress_review import classify

SCHEMA = "vgc-mistakes-1"
KEPT = Path("reports/mistakes")
MARGIN = 0.03  # DEFINITIONS 10.2
HABIT = 3  # games
HALF = 5  # games on each side of a claim about progress
ENOUGH = 50  # labels, before agreement with an expert says much
DRAWS = 2000

SHIELDS = {
    "protect",
    "detect",
    "spikyshield",
    "kingsshield",
    "banefulbunker",
    "silktrap",
    "burningbulwark",
    "obstruct",
    "wideguard",
    "quickguard",
}
SPEED = {"tailwind", "trickroom", "icywind", "electroweb", "thunderwave", "stringshot"}
SUPPORT = (
    set(DISRUPTION_MOVES - {"fakeout"})
    | REDIRECTION
    | SETUP_MOVES
    | TRAPPING_MOVES
    | {
        "allyswitch",
        "aromatherapy",
        "auroraveil",
        "coaching",
        "decorate",
        "destinybond",
        "entrainment",
        "haze",
        "healpulse",
        "helpinghand",
        "irondefense",
        "leechseed",
        "lifedew",
        "lightscreen",
        "perishsong",
        "raindance",
        "recover",
        "reflect",
        "roost",
        "skillswap",
        "slackoff",
        "strengthsap",
        "substitute",
        "sunnyday",
        "trick",
        "whirlwind",
        "wish",
    }
)
GROUPS = {"kind": "What", "phase": "When", "against": "Against"}
TYPES = {
    "hyperoffense": "hyper offense",
    "hardtrickroom": "Trick Room",
    "protectthequeen": "setup with redirection",
    "perishtrap": "Perish Trap",
}


class MistakesError(ValueError):
    """Something given that cannot be used, in words."""


# --------------------------------------------------------------------------
# One decision
# --------------------------------------------------------------------------


def _is_shield(a: C.Action) -> bool:
    return a.kind == "move" and a.move in SHIELDS


def _one(mine: C.Action, best: C.Action) -> tuple[str, str] | None:
    """What the best action would have done differently: the kind, and what the player
    did, in words."""
    if best.kind == "switch" or mine.kind == "switch":
        if mine.kind != "switch":
            return "switching", "stayed in"
        if best.kind != "switch":
            return "switching", "switched out"
        if mine.switch_to != best.switch_to:
            return "switching", "brought in another Pokemon"
        return None
    if _is_shield(mine) != _is_shield(best):
        return "protecting", "protected" if _is_shield(mine) else "did not protect"
    if (mine.move in SPEED) != (best.move in SPEED):
        return "speed control", "used it" if mine.move in SPEED else "left it out"
    if mine.move != best.move:
        if (mine.move in SUPPORT) != (best.move in SUPPORT):
            used = "used a support move" if mine.move in SUPPORT else "attacked"
            return "attack or support", used
        if mine.move in SUPPORT:
            return "which support move", "used another"
        if _is_shield(mine):
            return "protecting", "used another"
        return "which attack", "used another attack"
    if mine.target and best.target and mine.target != best.target:
        return "targeting", "aimed at the other one"
    if mine.mega != best.mega:
        return "Mega Evolution", "used it" if mine.mega else "held it back"
    if mine.switch_to is not None and best.switch_to not in (None, mine.switch_to):
        return "switching", "brought in another Pokemon"
    return None


def kinds(
    taken: Mapping[int, C.Action | str], best: Iterable[C.Action]
) -> list[tuple[str, str]]:
    """The kinds of difference between what the log shows and the best choice. A
    Pokemon whose choice the log does not show (it fainted first, flinched) says
    nothing."""
    out = []
    for b in best:
        mine = taken.get(b.user)
        if not isinstance(mine, C.Action):
            continue
        got = _one(mine, b)
        if got and got not in out:
            out.append(got)
    return out


def phase(
    kind: str, turn: int, ours: Sequence[Mapping], theirs: Sequence[Mapping]
) -> str:
    if kind == "preview":
        return "team preview"
    # of the six on the sheet, four came: those down count from there
    down = [sum(bool(m["fainted"]) for m in s) for s in (ours, theirs)]
    if max(down) >= 2:
        return "endgame"
    return "opening" if turn <= 2 and not any(down) else "middle"


def _action(d: Mapping[str, Any]) -> C.Action:
    t = d.get("target")
    return C.Action(
        int(d["user"]) if d.get("user") is not None else -1,
        d["kind"],
        move=d.get("move") or "",
        target=(t[0], int(t[1])) if t else None,
        switch_to=d.get("switch_to"),
        mega=bool(d.get("mega")),
    )


def _verdict(r: Mapping[str, Any], cost: float | None) -> tuple[str, str]:
    if r.get("skipped"):
        return "not judged", str(r["skipped"])
    if cost is None:
        return "not judged", "no comparison with other choices"
    if cost < MARGIN:
        return "fine", ""
    if r.get("partial"):
        what = ", ".join(map(str, r["partial"]))
        return "unsure", f"not fully modelled: {what}"
    usual = r.get("vs_best_usual")
    if usual is not None and -usual < MARGIN:
        return "unsure", "the better choice is one that players rarely make"
    return "mistake", ""


def _against(log: str, other: str) -> list[str]:
    """The other team's types. Needs the built simulator's data; without it, none."""
    from wpa.playstyles import team_tags
    from wpa.team_sheets import load_dexes, sheets_from_log

    try:
        dex = load_dexes(Path("pokemon-showdown"))["regmd"]
        team = sheets_from_log(log)[other]
    except Exception:  # noqa: BLE001 - a team without a type is no reason to stop
        return []
    return sorted(TYPES.get(t, t) for t in team_tags(team, dex))


def entry(review: Mapping[str, Any], text: str, role: str) -> dict[str, Any]:
    """One game for the file: the engine's review of the replay `text`, seen from
    `role`. No player is named."""
    if review.get("schema") != "vgc-engine-1" or review.get("kind") != "replay":
        raise MistakesError("this is not the engine's review of a game")
    if review.get("status") != "complete":
        raise MistakesError("the engine has not finished this review")
    tag, log = RP.from_text(text, "local.log")
    if review.get("game") != tag:
        raise MistakesError("the review is of another game than the replay")
    records = [r for r in review["result"]["records"] if r["role"] == role]
    if not records:
        raise MistakesError("the review has no decision of this player's")
    turns = {t.turn: t for t in C.turns(log) if t.role == role}
    sheets, names = RP.sheet_names(log), RP.move_names(log)
    moments = RP.moments(log)
    out = []
    for r in sorted(records, key=lambda r: (r["turn"], r["kind"] != "turn")):
        note = classify(r, r["kind"], "all", "all", MARGIN)
        m = moments.get((r["kind"], r["turn"]))
        if r["kind"] == "replacement" and (m is None or not m.actions[role]):
            continue  # only the other side sent somebody in
        verdict, why = _verdict(r, note.regret)
        t = turns.get(r["turn"])
        best = [_action(d) for d in r.get("best") or ()]
        found: list[tuple[str, str]] = []
        if verdict in ("mistake", "unsure") and best:
            if r["kind"] == "preview":
                found = [("team preview", "led with others")]
            elif r["kind"] == "replacement":
                found = [("who to send in", "sent in another")]
            elif t is not None:
                found = kinds(t.taken, best)
        said = ""
        if best:
            try:
                said = RP.say_choice(r["best"], r["kind"], role, sheets, names)
            except (IndexError, KeyError, ValueError):
                said = ""  # a Pokemon the sheets do not have
        out.append(
            {
                "kind": r["kind"],
                "turn": r["turn"],
                "phase": phase(r["kind"], r["turn"], t.ours, t.theirs)
                if t is not None
                else phase(r["kind"], r["turn"], [], []),
                "kinds": [list(k) for k in found],
                "cost": note.regret,
                "verdict": verdict,
                "why": why,
                "luck": note.luck,
                "did": RP.describe(m, role)[0] if m is not None else "",
                "best": said,
            }
        )
    winner = next((x[5:] for x in log.split("\n") if x.startswith("|win|")), None)
    mine = RP.players(log).get(role, "")
    played = next(
        (int(x[4:]) for x in log.split("\n") if re.fullmatch(r"\|t:\|\d+", x)), 0
    )
    return {
        "schema": SCHEMA,
        "game": tag,
        "played": played,
        "won": None if winner is None else RP.to_id(winner) == RP.to_id(mine),
        "engine": (review.get("engine") or {}).get("models"),
        "against": _against(log, "p2" if role == "p1" else "p1"),
        "decisions": out,
    }


# --------------------------------------------------------------------------
# Many games
# --------------------------------------------------------------------------


def _interval(
    per_game: Sequence[tuple[float, int]], seed: int = 0
) -> tuple[float, float] | None:
    """The mean over decisions, for games drawn again: a game's decisions hang
    together."""
    if len(per_game) < 2:
        return None
    rng = random.Random(seed)
    drawn = []
    for _ in range(DRAWS):
        got = rng.choices(per_game, k=len(per_game))
        n = sum(k for _x, k in got)
        drawn.append(math.fsum(x for x, _k in got) / n if n else 0.0)
    drawn.sort()
    return drawn[int(0.025 * DRAWS)], drawn[int(0.975 * DRAWS)]


def _costs(g: Mapping[str, Any]) -> tuple[float, int]:
    judged = [d for d in g["decisions"] if d["verdict"] in ("mistake", "fine")]
    return math.fsum(d["cost"] for d in judged if d["verdict"] == "mistake"), len(
        judged
    )


def _progress(games: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    half = len(games) // 2
    if half < HALF:
        return {
            "says": f"too few games: {2 * HALF} are needed to compare two halves",
            "interval": None,
            "change": None,
        }
    first = [_costs(g) for g in games[:half]]
    last = [_costs(g) for g in games[-half:]]

    def mean(rows: Sequence[tuple[float, int]]) -> float:
        n = sum(k for _x, k in rows)
        return math.fsum(x for x, _k in rows) / n if n else 0.0

    rng = random.Random(0)
    drawn = sorted(
        mean(rng.choices(last, k=half)) - mean(rng.choices(first, k=half))
        for _ in range(DRAWS)
    )
    low, high = drawn[int(0.025 * DRAWS)], drawn[int(0.975 * DRAWS)]
    says = "not told apart: the difference could be chance"
    if high < 0:
        says = "better: mistakes cost less in the later games"
    elif low > 0:
        says = "worse: mistakes cost more in the later games"
    return {"says": says, "interval": [low, high], "change": mean(last) - mean(first)}


def _grouped(games: Sequence[Mapping[str, Any]], what: str) -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for g in games:
        for d in g["decisions"]:
            if d["verdict"] != "mistake":
                continue
            if what == "kind":
                names = [tuple(k) for k in d["kinds"]] or [("not shown", "")]
            elif what == "phase":
                names = [(d["phase"], "")]
            else:
                names = [(t, "") for t in g["against"]] or [("no clear type", "")]
            for name, how in names:
                row = rows.setdefault(
                    name, {"n": 0, "games": set(), "cost": 0.0, "how": Counter()}
                )
                row["n"] += 1
                row["games"].add(g["game"])
                row["cost"] += d["cost"]
                row["how"][how] += 1
    out = [
        {
            "what": name,
            "mistakes": x["n"],
            "games": len(x["games"]),
            "repeated": len(x["games"]) >= HABIT,
            "cost_a_game": x["cost"] / len(games),
            "mostly": x["how"].most_common(1)[0][0],
            "mostly_times": x["how"].most_common(1)[0][1],
        }
        for name, x in rows.items()
    ]
    return sorted(out, key=lambda x: (-x["cost_a_game"], x["what"]))


def report(filed: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Everything the games filed add up to, in the order they were played."""
    everything = sorted(filed, key=lambda g: (g["played"], g["game"]))
    if not everything:
        return {"games": 0}
    engine = everything[-1]["engine"]  # the latest game's
    games = [g for g in everything if g["engine"] == engine]
    all_d = [d for g in games for d in g["decisions"]]
    count = Counter(d["verdict"] for d in all_d)
    per_game = [_costs(g) for g in games]
    judged = sum(n for _x, n in per_game)
    lucks = [
        math.fsum(d["luck"] for d in g["decisions"] if d["luck"] is not None)
        for g in games
    ]
    interval = _interval(per_game)
    return {
        "games": len(games),
        "other_engine": len(everything) - len(games),
        "won": sum(bool(g["won"]) for g in games),
        "judged": judged,
        "mistakes": count["mistake"],
        "unsure": count["unsure"],
        "not_judged": count["not judged"],
        "cost_a_decision": math.fsum(x for x, _n in per_game) / judged if judged else 0,
        "cost_a_decision_interval": list(interval) if interval else None,
        "cost_a_game": math.fsum(x for x, _n in per_game) / len(games),
        "luck_a_game": math.fsum(lucks) / len(games),
        "by": {what: _grouped(games, what) for what in GROUPS},
        "progress": _progress(games),
        "costliest": sorted(
            (
                {"game": g["game"], **d}
                for g in games
                for d in g["decisions"]
                if d["verdict"] == "mistake"
            ),
            key=lambda d: -d["cost"],
        )[:5],
    }


def _n(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def _points(x: float) -> str:
    return f"{100 * x:.1f}"


def in_words(r: Mapping[str, Any]) -> str:
    if not r["games"]:
        return "Nothing to add up: file a game first (python -m wpa.mistakes add)."
    low_high = r["cost_a_decision_interval"]
    about = (
        f" (95% interval {_points(low_high[0])} to {_points(low_high[1])})"
        if low_high
        else ""
    )
    lines = [
        f"{_n(r['games'], 'game')}, {r['won']} won. {_n(r['judged'], 'decision')} "
        f"judged, {_n(r['mistakes'], 'mistake')} of 3 points or more.",
        f"A decision costs {_points(r['cost_a_decision'])} points on average{about}, a "
        f"game {_points(r['cost_a_game'])}.",
        f"Left out: {r['unsure']} unsure, {r['not_judged']} not judged.",
    ]
    if r["other_engine"]:
        lines.append(
            f"Also left out: {_n(r['other_engine'], 'game')} that other models judged. "
            "Their costs are not on the same scale; file them again to count them."
        )
    lines.append(
        f"Luck: {100 * r['luck_a_game']:+.1f} points a game, not counted in the rest."
    )
    for what, title in GROUPS.items():
        rows = r["by"][what]
        if not rows:
            continue
        lines += ["", f"{title}:"]
        for x in rows:
            text = (
                f"  {x['what']}: {_n(x['mistakes'], 'mistake')} in {x['games']} of "
                f"{_n(r['games'], 'game')}, {_points(x['cost_a_game'])} points a game"
            )
            if x["mostly"]:
                k = x["mostly_times"]
                often = {1: "once", 2: "twice"}.get(k, f"{k} times")
                text += f"; {often} you {x['mostly']}"
            lines.append(text + (". A habit." if x["repeated"] else "."))
    p = r["progress"]
    lines += ["", f"Progress: {p['says']}."]
    if p["interval"]:
        lines.append(
            f"  The later half costs {100 * p['change']:+.1f} points a decision "
            f"({100 * p['interval'][0]:+.1f} to {100 * p['interval'][1]:+.1f})."
        )
    if r["costliest"]:
        lines += ["", "The costliest:"]
        for d in r["costliest"]:
            did = d["did"].removeprefix("You: ")
            lines.append(
                f"  {d['game']}, turn {d['turn']}: {_points(d['cost'])} points. You: "
                f"{did}. Better: {d['best'] or 'not known'}."
            )
    lines += [
        "",
        "These are the engine's judgements. No strong player has checked them for you "
        "unless you made a sheet and ran the check.",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Against a strong player's own judgement
# --------------------------------------------------------------------------

COLUMNS = ("game", "row", "turn", "you did", "verdict", "what kind")
SAID = ("mistake", "fine", "unsure")


def sheet(games: Sequence[Mapping[str, Any]], out: Path, n: int, seed: int = 0) -> int:
    """A table for a strong player to fill in: half decisions the engine calls
    mistakes, half it calls fine, mixed, and nothing that gives away which."""
    if out.exists():
        raise MistakesError(f"{out.name} is already there, maybe filled in")
    rng = random.Random(seed)
    pick: list[tuple[str, int, Mapping[str, Any]]] = []
    for verdict in ("mistake", "fine"):
        rows = [
            (g["game"], i, d)
            for g in games
            for i, d in enumerate(g["decisions"])
            if d["verdict"] == verdict and d["did"]
        ]
        pick += rng.sample(rows, min(len(rows), (n + (verdict == "mistake")) // 2))
    if not pick:
        raise MistakesError("no decision to label: file a game first")
    rng.shuffle(pick)
    out.parent.mkdir(parents=True, exist_ok=True)
    # (utf-8-sig, so that Excel reads it rightly)
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for game, i, d in pick:
            # what came of it (missed, protected) would give the answer away
            did = re.sub(r" \((?!ally\))[^)]*\)", "", d["did"].removeprefix("You: "))
            w.writerow([game, i, d["turn"], did, "", ""])
    return len(pick)


def check(games: Sequence[Mapping[str, Any]], path: Path) -> dict[str, Any]:
    """How often the engine and the expert agree on what was a mistake. The expert's
    "unsure" and empty rows are left out."""
    known = {(g["game"], i): d for g in games for i, d in enumerate(g["decisions"])}
    pairs, kinds_said, kinds_same = [], 0, 0
    with path.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            said = (row.get("verdict") or "").strip().lower()
            if not said:
                continue
            if said not in SAID:
                raise MistakesError(
                    f"a verdict is mistake, fine or unsure, not {said!r}"
                )
            d = known.get((row["game"], int(row["row"])))
            if d is None:
                raise MistakesError(
                    f"no such decision: {row['game']}, row {row['row']}"
                )
            if said == "unsure" or d["verdict"] not in ("mistake", "fine"):
                continue
            pairs.append((d["verdict"] == "mistake", said == "mistake"))
            what = (row.get("what kind") or "").strip().lower()
            if what and said == "mistake" and d["verdict"] == "mistake":
                kinds_said += 1
                kinds_same += what in {k[0].lower() for k in d["kinds"]}
    if not pairs:
        raise MistakesError("nothing is labelled yet")
    n = len(pairs)
    agreed = sum(a == b for a, b in pairs)
    engine, expert = sum(a for a, _ in pairs), sum(b for _, b in pairs)
    both = sum(a and b for a, b in pairs)
    chance = (engine * expert + (n - engine) * (n - expert)) / (n * n)
    z = 1.96
    mid = (agreed + z * z / 2) / (n + z * z)
    wide = z * math.sqrt(agreed * (n - agreed) / n + z * z / 4) / (n + z * z)
    return {
        "labelled": n,
        "agreed": agreed,
        "interval": [mid - wide, mid + wide],
        "of_the_engines_mistakes": [both, engine],
        "of_the_experts_mistakes": [both, expert],
        "kappa": (agreed / n - chance) / (1 - chance) if chance < 1 else None,
        "kinds": [kinds_same, kinds_said],
    }


def check_in_words(c: Mapping[str, Any]) -> str:
    low, high = c["interval"]
    a, b = c["of_the_engines_mistakes"]
    x, y = c["of_the_experts_mistakes"]
    lines = [
        f"{c['labelled']} decisions labelled. The two agree on {c['agreed']} "
        f"({100 * c['agreed'] / c['labelled']:.0f}%, 95% interval {100 * low:.0f}% to "
        f"{100 * high:.0f}%).",
        f"Of {b} the engine calls mistakes, the expert calls {a} mistakes.",
        f"Of {y} the expert calls mistakes, the engine calls {x} mistakes.",
    ]
    if c["kappa"] is not None:
        lines.append(
            f"Agreement beyond chance (kappa): {c['kappa']:.2f}. 0 is chance, 1 is "
            "always."
        )
    if c["kinds"][1]:
        lines.append(f"The same kind of mistake: {c['kinds'][0]} of {c['kinds'][1]}.")
    if c["labelled"] < ENOUGH:
        lines.append(f"That is too few to rely on: label at least {ENOUGH}.")
    return "\n".join(lines)


# --------------------------------------------------------------------------


def read(kept: Path) -> list[dict[str, Any]]:
    out = []
    for f in sorted(kept.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("schema") == SCHEMA:
            out.append(d)
    return out


def _review(text: str, player: str) -> dict[str, Any]:  # pragma: no cover - the engine
    from wpa.engine_api import Engine

    engine = Engine()
    try:
        job = engine.submit({"kind": "replay", "replay": text, "player": player})
        return engine.wait(job["job"]) if job["status"] != "refused" else job
    finally:
        engine.close()


def _add(a: argparse.Namespace) -> str:
    text = a.game.read_text(encoding="utf-8")
    _tag, log = RP.from_text(text, "local.log")
    role = RP.side_of(log, a.player)
    if a.review:
        review = json.loads(a.review.read_text(encoding="utf-8"))
    else:  # pragma: no cover - the engine, about 10 minutes
        review = _review(text, a.player)
        if review["status"] != "complete":
            raise MistakesError(
                (review.get("error") or {}).get("message", "it stopped")
            )
    got = entry(review, text, role)
    a.kept.mkdir(parents=True, exist_ok=True)
    out = a.kept / f"{got['game']}.{role}.json"
    out.write_text(json.dumps(got, indent=1), encoding="utf-8")
    n = sum(d["verdict"] == "mistake" for d in got["decisions"])
    return f"Filed: {_n(len(got['decisions']), 'decision')}, {_n(n, 'mistake')}."


def main(argv: Sequence[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Which mistakes you make, and progress")
    sub = p.add_subparsers(dest="do", required=True)
    add = sub.add_parser("add", help="review a game and file it")
    add.add_argument("game", type=Path)
    add.add_argument("--player", required=True)
    add.add_argument("--review", type=Path, help="a review the engine made before")
    rep = sub.add_parser("report", help="add up the games filed")
    make = sub.add_parser("sheet", help="decisions for a strong player to label")
    make.add_argument("out", type=Path)
    make.add_argument("--n", type=int, default=40)
    against = sub.add_parser("check", help="how often the engine and the labels agree")
    against.add_argument("labels", type=Path)
    for x in (add, rep, make, against):
        x.add_argument("--kept", type=Path, default=KEPT, help=f"default {KEPT}")
    a = p.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")
    try:
        if a.do == "add":
            print(_add(a))
        elif a.do == "report":
            print(in_words(report(read(a.kept))))
        elif a.do == "sheet":
            n = sheet(read(a.kept), a.out, a.n)
            print(f"{_n(n, 'decision')} in {a.out}. Fill in the verdict column.")
        else:
            print(check_in_words(check(read(a.kept), a.labels)))
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"Not done: {e}")


if __name__ == "__main__":
    main()
