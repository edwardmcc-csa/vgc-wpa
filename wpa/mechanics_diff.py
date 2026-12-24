"""Issue 3, stage B: the resolver against Showdown itself, turn by turn, exactly.

    python -m wpa.mechanics_diff --pool reports/bot/pool_regmd.json --turns 2000
        --out reports/mechanics
    python -m wpa.mechanics_diff --report --out reports/mechanics

It plays games between real teams with random legal choices. At the start of each turn
it asks two questions:

1. **What is legal?** The choices `wpa.choices.options` lists for each Pokemon, against
   those Showdown offers.
2. **What can happen?** Showdown plays the same turn many times over from the same
   position (scripts/mechanics_oracle.cjs). Every board it ends on must be among the
   resolver's, to the last hit point, and as often as the resolver says.

The engine reads the position as it does in a game, from the log (`wpa.decisions`), so a
mistake in reading counts too. The damage roll and critical hits are fixed for a turn,
another roll each turn, so that a turn with four attackers can be listed in full; every
other chance (accuracy, secondary effects, Speed ties, Protect in a row, who comes in
after U-turn) stays free. With --free-rolls they are free as well.

A turn passes only if nothing in it is marked as partly modelled. A turn that was too
slow, or stopped with an error, does not pass."""

from __future__ import annotations

import json
import random
import subprocess
import time
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from wpa import choices as C
from wpa import decisions as D
from wpa import resolver as R
from wpa.spreads import Spread
from wpa.team_sheets import sheets_from_log

ROLES = ("p1", "p2")
ORACLE = Path("scripts/mechanics_oracle.cjs")
SHOWDOWN = Path("pokemon-showdown-md")
# rolled when the effect begins and hidden after that: Showdown's replays of one
# position share it, so how often a board comes up says nothing on such turns
HIDDEN = ("slp", "frz")
HIDDEN_VOLATILES = {"confusion", "lockedmove", "uproar", "partiallytrapped"}


class Oracle:
    """The Node process with Showdown's battle in it."""

    def __init__(self, showdown: Path = SHOWDOWN, script: Path = ORACLE):
        self.p = subprocess.Popen(
            ["node", str(script), str(showdown)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )

    def ask(self, **q: Any) -> dict[str, Any]:
        assert self.p.stdin is not None and self.p.stdout is not None
        self.p.stdin.write(json.dumps(q) + "\n")
        self.p.stdin.flush()
        answer = json.loads(self.p.stdout.readline())
        if "error" in answer:
            raise RuntimeError(answer["error"])
        return answer

    def close(self) -> None:
        if self.p.stdin is not None:
            self.p.stdin.close()
        self.p.wait(10)


class FixedRolls(R.Resolver):
    """The resolver with the damage roll and critical hits fixed, as the oracle
    fixes them; `roll` is what Showdown takes off 100 (0 is the highest)."""

    roll: int | None = None
    crit: bool | None = None

    def _crit_chance(self, role, a, m, w, tgt):
        real = super()._crit_chance(role, a, m, w, tgt)
        if self.crit is None or m.get("willCrit") or not self.crit:
            return real if self.crit is None or m.get("willCrit") else 0.0
        return 1.0 if real else 0.0

    def _damage(self, *args, **kwargs):
        got = super()._damage(*args, **kwargs)
        if self.roll is None:
            return got
        got = dict(got)
        for key in ("rolls", "first_hit"):
            rolls = got.get(key)
            if rolls and len(rolls) == 16:
                got[key] = [sorted(rolls)[15 - self.roll]]
        if got.get("each"):
            got["each"] = [[sorted(h)[15 - self.roll]] for h in got["each"]]
        return got


# --------------------------------------------------------------------------
# One position, as the engine reads it
# --------------------------------------------------------------------------


def with_sheets(log: Sequence[str], teams: Mapping[str, str]) -> str:
    """The log with both team sheets in it, and a block after its last turn line,
    as a game that goes on would have."""
    lines = list(log)
    at = next(i for i, x in enumerate(lines) if x.startswith("|teampreview")) + 1
    lines[at:at] = [f"|showteam|{r}|{teams[r]}" for r in ROLES]
    return "\n".join([*lines, "|", "|t:|0"])


def named(packed: str) -> str:
    """The team with a short name of its own for each Pokemon (m1 to m6): some
    species' names are longer than Showdown lets a name be."""
    out = []
    for i, entry in enumerate(packed.split("]"), 1):
        name, species, *rest = entry.split("|")
        out.append("|".join([f"m{i}", species or name, *rest]))
    return "]".join(out)


def spreads_of(teams: Mapping[str, str]) -> dict[tuple[str, int], Spread]:
    out = {}
    for r in ROLES:
        for i, entry in enumerate(teams[r].split("]")):
            f = entry.split("|")
            points = [int(x or 0) for x in (f[6] or "0,0,0,0,0,0").split(",")]
            out[(r, i)] = Spread(D.to_id(f[5]) or "serious", tuple(points), 1.0)  # type: ignore[arg-type]
    return out


def position(text: str, table, four: Mapping[str, Iterable[int]]):
    """Both sides and the field at the last turn's start."""
    game = D.build_game(text, table)
    k = max(i for i, s in enumerate(game.states["p1"]) if s["moment"] == "turn_start")
    s = game.states["p1"][k]
    sides = {
        "p1": [dict(m) for m in s["our_pokemon"]],
        "p2": [dict(m) for m in s["opp_pokemon"]],
    }
    for r in ROLES:
        for i in four[r]:
            sides[r][i]["_brought"] = True
    return sides, R.field_from_timers(game.joined["p1"][k], "p1")


# --------------------------------------------------------------------------
# What is legal
# --------------------------------------------------------------------------


def showdown_options(legal: Mapping, role: str, dex) -> dict[int, set[C.Action]]:
    """Showdown's request as the actions `wpa.choices.options` would list."""
    other = "p2" if role == "p1" else "p1"
    # (Tatsugiri inside Dondozo chooses nothing, but can be aimed at)
    foes = [x["idx"] for x in legal[other] if x] + legal["inside"][other]
    mine = [x["idx"] for x in legal[role] if x] + legal["inside"][role]
    out: dict[int, set[C.Action]] = {}
    for x in legal[role]:
        if not x:
            continue
        i = x["idx"]
        ally = next((k for k in mine if k != i), None)
        acts: set[C.Action] = set()
        if x.get("locked"):  # a charged move goes where it was aimed
            aimed = tuple(x["locked"]["target"]) if x["locked"]["target"] else None
            out[i] = {C.Action(i, "move", x["locked"]["move"], aimed)}
            continue
        for m in x["moves"]:
            if m["disabled"]:
                continue
            if m["id"] == "recharge":
                acts.add(C.Action(i, "move", "recharge"))
                continue
            for target in C._targets(m["id"], dex, foes, ally, m["target"] != "self"):
                acts.add(C.Action(i, "move", move=m["id"], target=target))
                if x["mega"]:
                    acts.add(
                        C.Action(i, "move", move=m["id"], target=target, mega=True)
                    )
        if not x["trapped"]:
            acts |= {C.Action(i, "switch", switch_to=j) for j in legal["bench"][role]}
        out[i] = acts
    return out


def legal_gaps(
    ours: Mapping[int, Iterable], theirs: Mapping[int, set], charged: bool = False
) -> list[dict]:
    """Per Pokemon, what only one of the two allows; empty when they agree."""
    gaps = []
    for i in sorted(set(ours) | set(theirs)):
        # Tatsugiri inside Dondozo chooses nothing
        a = {x for x in ours.get(i, ()) if x.move != "commanding"}
        b = theirs.get(i, set())
        if charged:
            # the log does not show where a charged move is aimed
            a = {replace(x, target=None) for x in a}
            b = {replace(x, target=None) for x in b}
        if a != b:
            gaps.append(
                {
                    "idx": i,
                    "only_ours": sorted({x.move or "switch" for x in a - b}),
                    "only_showdown": sorted({x.move or "switch" for x in b - a}),
                }
            )
    return gaps


# --------------------------------------------------------------------------
# What can happen
# --------------------------------------------------------------------------

FIELD = ("weather", "weather_left", "terrain", "terrain_left", "trickroom", "gravity")


def _nonzero(boosts: Mapping[str, int]) -> tuple:
    return tuple(sorted((k, v) for k, v in boosts.items() if v))


def _over(sides: Mapping[str, Sequence], four: Mapping[str, Iterable[int]]) -> bool:
    return any(all(sides[r][i]["fainted"] for i in four[r]) for r in ROLES)


def _final(sides, four) -> tuple:
    """A finished game: only who is left; nothing else is played out."""
    return tuple(
        (f"{r} {i} fainted", bool(sides[r][i]["fainted"]))
        for r in ROLES
        for i in sorted(four[r])
    )


def showdown_key(board: Mapping) -> tuple:
    """A board of the oracle as a tuple of (what, value), the same names and order
    as `our_key`."""
    four = {r: [i for i, m in enumerate(board["sides"][r]) if m] for r in ROLES}
    if _over(board["sides"], four):
        return _final(board["sides"], four)
    out: list[tuple[str, Any]] = []
    for r in ROLES:
        for i, m in enumerate(board["sides"][r]):
            if m is None:
                continue
            at = f"{r} {i} "
            out.append((at + "hp", 0 if m["fainted"] else m["hp"]))
            if m["fainted"]:
                continue
            out += [
                (at + "active", m["active"]),
                (at + "status", m["status"]),
                (at + "item", m["item"]),
                (at + "mega", m["mega"]),
            ]
            if m["active"]:
                out += [
                    (at + "boosts", _nonzero(m["boosts"])),
                    (at + "substitute", m["sub"]),
                ]
    f = board["field"]
    out += [(k, f[k]) for k in FIELD]
    out += [(f"{r} side", tuple(sorted(f["sides"][r].items()))) for r in ROLES]
    return tuple(out)


def our_key(o: R.Outcome, rv: R.Resolver, four: Mapping[str, Iterable[int]]) -> tuple:
    if _over(o.sides, four):
        return _final(o.sides, four)
    out: list[tuple[str, Any]] = []
    for r in ROLES:
        for i in sorted(four[r]):
            m = o.sides[r][i]
            at = f"{r} {i} "
            full = rv.max_hp(r, i)
            hp = 0 if m["fainted"] else round(m["hp_fraction"] * full)
            if not hp and not m["fainted"] and not m["active"]:
                hp = full  # not seen yet: the log gives no hit points for it
            out.append((at + "hp", hp))
            if not hp:
                continue
            out += [
                (at + "active", bool(m["active"])),
                (at + "status", m["status"]),
                (at + "item", m["item"]),
                (at + "mega", bool(m["mega"])),
            ]
            if m["active"]:
                out += [
                    (at + "boosts", _nonzero(m["boosts"])),
                    (at + "substitute", int(m.get("sub") or 0)),
                ]
    f = o.field
    out += [(k, getattr(f, k)) for k in FIELD]
    out += [(f"{r} side", tuple(sorted(f.sides[r].items()))) for r in ROLES]
    return tuple(out)


def differences(ours: tuple, theirs: tuple) -> list[str]:
    """What differs between two boards: 'what: ours, Showdown's'."""
    a, b = dict(ours), dict(theirs)
    return [
        f"{k}: {a.get(k, '-')}, Showdown {b.get(k, '-')}"
        for k in dict.fromkeys([*a, *b])
        if a.get(k) != b.get(k)
    ]


def odds_gap(chances: Mapping[tuple, float], seen: Mapping[tuple, int]) -> float:
    """How far what was seen is from the chances, as a chi-square chance value:
    small when the chances are wrong. Boards expected under five times are taken
    together."""
    from scipy.stats import chi2  # type: ignore[import-untyped]

    n = sum(seen.values())
    stat, cells, rest_e, rest_o = 0.0, 0, 0.0, 0
    for k, p in chances.items():
        e, o = p * n, seen.get(k, 0)
        if e < 5:
            rest_e, rest_o = rest_e + e, rest_o + o
            continue
        stat, cells = stat + (o - e) ** 2 / e, cells + 1
    if rest_e >= 1:
        stat, cells = stat + (rest_o - rest_e) ** 2 / rest_e, cells + 1
    return float(chi2.sf(stat, cells - 1)) if cells > 1 else 1.0


def compare(
    outcomes: Sequence[R.Outcome],
    rv: R.Resolver,
    four: Mapping[str, Iterable[int]],
    boards: Sequence[Mapping],
    odds: bool = True,
) -> dict[str, Any]:
    """The resolver's boards against those Showdown ended on."""
    chances: dict[tuple, float] = {}
    for o in outcomes:
        k = our_key(o, rv, four)
        chances[k] = chances.get(k, 0.0) + o.prob
    seen: Counter = Counter()
    for b in boards:
        seen[showdown_key(b["board"])] += b["n"]
    missing = [k for k in seen if k not in chances]
    rec: dict[str, Any] = {
        "partial": sorted({x for o in outcomes for x in o.partial}),
        "boards": len(chances),
        "seen": len(seen),
        "played": sum(seen.values()),
        "missing": sum(seen[k] for k in missing),
        "mass": round(sum(o.prob for o in outcomes), 9),
    }
    if missing:
        worst = max(missing, key=lambda k: seen[k])
        near = min(chances, key=lambda k: (len(differences(k, worst)), -chances[k]))
        rec["differs"] = differences(near, worst)[:12]
    elif odds:
        rec["odds"] = round(odds_gap(chances, seen), 8)
    return rec


# --------------------------------------------------------------------------
# Games
# --------------------------------------------------------------------------


def pick(rng: random.Random, options: Mapping[int, set[C.Action]]) -> list[C.Action]:
    """Random legal choices: mostly moves, a Mega Evolution every other time."""
    keys = sorted(options)
    for _ in range(200):
        got: list[C.Action] = []
        for i in keys:
            moves = [a for a in options[i] if a.kind == "move"]
            switches = [a for a in options[i] if a.kind == "switch"]
            some = (
                switches if switches and (not moves or rng.random() < 0.12) else moves
            )
            if not some:
                continue
            some = sorted(some, key=repr)
            move = rng.choice(sorted({a.move for a in some}))
            some = [a for a in some if a.move == move]
            foes = [a for a in some if not a.target or a.target[0] == "foe"]
            if foes and rng.random() < 0.9:  # its own partner only now and then
                some = foes
            mega = [a for a in some if a.mega]
            if mega:
                some = mega if rng.random() < 0.5 else [a for a in some if not a.mega]
            got.append(rng.choice(some))
        to = [a.switch_to for a in got if a.switch_to is not None]
        if len(to) == len(set(to)) and sum(a.mega for a in got) <= 1:
            return got
    raise RuntimeError("no legal pair of choices found")


def _sent(acts: Iterable[C.Action]) -> list[dict]:
    return [
        {
            "idx": a.user,
            "kind": a.kind,
            "move": a.move,
            "target": list(a.target) if a.target else None,
            "to": a.switch_to,
            "mega": a.mega,
        }
        for a in acts
    ]


def alike(_sides, _fld, _role, bench: Sequence[int]) -> list[float]:
    """Who comes in after a pivot move: the oracle draws each alike."""
    return [1 / len(bench)] * len(bench)


class Rules:
    """What a comparison needs of the format, loaded once."""

    def __init__(self, fmt: str = "regmd", root: Path = Path(".")):
        from wpa import damage
        from wpa.durations import calc_for, load_all, showdown_for
        from wpa.team_sheets import load_dexes

        showdown = root / "pokemon-showdown"
        self.fmt = fmt
        self.dex = load_dexes(showdown)[fmt]
        self.table = load_all(showdown)[fmt]
        self.moves = R.load_moves(showdown_for(fmt, showdown), "champions")
        package = calc_for(fmt, root)
        self.calc = damage.Calc(package=package) if package else damage.Calc()

    def close(self) -> None:
        self.calc.close()


def play_game(
    oracle: Oracle,
    rules: Rules,
    teams: Mapping[str, str],
    seed: int,
    turns: int = 8,
    plays: int = 60,
    free_rolls: bool = False,
    seconds: float = 20.0,
) -> list[dict]:
    """One game's turns, each compared."""
    rng = random.Random(seed)
    teams = {r: named(teams[r]) for r in ROLES}
    lead = {}
    for r in ROLES:
        n = len(teams[r].split("]"))
        lead[r] = "".join(str(i + 1) for i in rng.sample(range(n), min(4, n)))
    four = {r: sorted(int(c) - 1 for c in lead[r]) for r in ROLES}
    sheets = {r: sheets_from_log(f"|showteam|{r}|{teams[r]}")[r] for r in ROLES}
    spreads = spreads_of(teams)
    now = oracle.ask(cmd="new", **teams, lead=lead, seed=seed)
    out = []
    for turn in range(1, turns + 1):
        rec: dict[str, Any] = {"seed": seed, "turn": turn}
        roll = None if free_rolls else rng.randrange(16)
        crit = None if free_rolls else rng.random() < 0.1
        legal = now["legal"]
        theirs = {r: showdown_options(legal, r, rules.dex) for r in ROLES}
        acts = {r: pick(rng, theirs[r]) for r in ROLES}
        rec["acts"] = {r: _sent(acts[r]) for r in ROLES}
        rec["roll"], rec["crit"] = roll, crit
        rec["on"] = on_the_board(now["board"], sheets, acts)
        seeds = [rng.randrange(1 << 30) for _ in range(plays)]
        sent = rec["acts"]
        began = time.time()
        try:
            sides, fld = position(with_sheets(now["log"], teams), rules.table, four)
            rec["reading"] = reading_gaps(sides, fld, now["board"], four)
            rec["legal"] = {
                r: legal_gaps(
                    C.options(
                        sides[r],
                        sides["p2" if r == "p1" else "p1"],
                        sheets[r],
                        rules.dex,
                        set(four[r]),
                        sheets["p2" if r == "p1" else "p1"],
                    ),
                    theirs[r],
                    any(x and x.get("locked") for x in legal[r]),
                )
                for r in ROLES
            }
            tried = oracle.ask(
                cmd="try", actions=sent, seeds=seeds, roll=roll, crit=crit
            )
            rv = FixedRolls(
                rules.dex, rules.moves, rules.calc, sheets, spreads, switch_in=alike
            )
            rv.roll, rv.crit = roll, crit
            began = time.time()
            limit = began + seconds
            outcomes = rv.resolve(
                sides,
                fld,
                {r: tuple(acts[r]) for r in ROLES},
                lambda: time.time() > limit,
            )
            rec.update(compare(outcomes, rv, four, tried["boards"], not hidden(now)))
        except R.Stopped:
            rec["left_out"] = "too slow to list every board"
        except Exception as e:  # kept as a turn that did not pass
            rec["left_out"] = f"error: {type(e).__name__}: {str(e)[:160]}"
        rec["seconds"] = round(time.time() - began, 2)
        out.append(rec)
        now = oracle.ask(
            cmd="go", actions=sent, seed=rng.randrange(1 << 30), roll=roll, crit=crit
        )
        if now["board"]["ended"] or not now["legal"]:
            break
    return out


def hidden(now: Mapping) -> bool:
    """A count on the board that was drawn before this turn."""
    return any(
        m and (m["status"] in HIDDEN or HIDDEN_VOLATILES & set(m["volatiles"]))
        for r in ROLES
        for m in now["board"]["sides"][r]
    )


def reading_gaps(sides, fld: R.Field, board: Mapping, four: Mapping) -> list[str]:
    """What the engine reads wrongly from the log at the start of the turn."""
    gaps = []
    for r in ROLES:
        for i in four[r]:
            m, s = sides[r][i], board["sides"][r][i]
            seen = m.get("seen", True) and (m["hp_fraction"] > 0 or m["fainted"])
            if not seen or s["fainted"] or m["fainted"]:
                if seen and bool(s["fainted"]) != bool(m["fainted"]):
                    gaps.append(f"{r} {i} fainted")
                continue
            pairs = [
                ("hp", round(m["hp_fraction"] * s["maxhp"]), s["hp"]),
                ("active", bool(m["active"]), s["active"]),
                ("status", m["status"], s["status"]),
                ("item", m["item"], s["item"]),
                ("mega", bool(m["mega"]), s["mega"]),
            ]
            if s["active"]:
                pairs.append(("boosts", _nonzero(m["boosts"]), _nonzero(s["boosts"])))
            gaps += [f"{r} {i} {k}: {a}, Showdown {b}" for k, a, b in pairs if a != b]
    f = board["field"]
    gaps += [
        f"{k}: {getattr(fld, k)}, Showdown {f[k]}"
        for k in FIELD
        if getattr(fld, k) != f[k]
    ]
    for r in ROLES:
        if dict(fld.sides[r]) != dict(f["sides"][r]):
            gaps.append(f"{r} side: {fld.sides[r]}, Showdown {f['sides'][r]}")
    return gaps


def on_the_board(board: Mapping, sheets, acts) -> list[str]:
    """The moves chosen and the abilities and items in play: what a turn is
    evidence for."""
    out = set()
    for r in ROLES:
        for a in acts[r]:
            out.add(f"move:{a.move}" if a.kind == "move" else "switch")
            if a.mega:
                out.add("mega")
        for m in board["sides"][r]:
            if m and m["active"]:
                out.add(f"ability:{m['ability']}")
                if m["item"]:
                    out.add(f"item:{m['item']}")
    return sorted(out)
