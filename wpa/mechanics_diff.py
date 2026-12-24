"""Issue 3, stage B: the resolver against Showdown itself, turn by turn, exactly.

    python -m wpa.mechanics_diff --pool reports/bot/pool_regmd.json --turns 1000
        --out reports/mechanics
    python -m wpa.mechanics_diff --report --out reports/mechanics
    python -m wpa.mechanics_diff --replay 4050 4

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
    apart = 0
    for b in boards:
        if any(m and m.get("leaving") for r in ROLES for m in b["board"]["sides"][r]):
            apart += b["n"]  # who comes in is chosen after the turn: not compared
            continue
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
    if apart:
        rec["not_compared"] = apart
        odds = False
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
            if any(m.get("sub_up") == "hit" for r in ROLES for m in sides[r]):
                rec["unknown"] = ["what is left of a substitute that was hit"]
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
        rec["log"] = now["log"]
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


# --------------------------------------------------------------------------
# What it adds up to
# --------------------------------------------------------------------------


def verdict(rec: Mapping) -> str:
    """`exact`; `marked` (the engine says itself that part is not modelled, or the
    log does not show what it would need: `unknown`); `silent` (a board Showdown
    reached is not among the engine's, and nothing says so); or `left out` (too slow,
    or an error)."""
    if "left_out" in rec:
        return "left out"
    if rec.get("partial"):
        return "marked"
    if not rec.get("missing"):
        return "exact"
    return "marked" if rec.get("unknown") else "silent"


def by_game(records: Iterable[Mapping]) -> dict[int, list[Mapping]]:
    out: dict[int, list[Mapping]] = {}
    for r in records:
        out.setdefault(int(r["seed"]), []).append(r)
    return out


def game_interval(
    records: Iterable[Mapping], good: Any, draws: int = 2000
) -> list[float] | None:
    """A 95% interval for the share of turns that pass, drawing whole games: turns
    of one game share its teams, so they are not separate evidence."""
    games = [
        (sum(bool(good(r)) for r in rows), len(rows))
        for rows in by_game(records).values()
    ]
    if not games:
        return None
    rng = random.Random(0)
    shares = []
    for _ in range(draws):
        got = rng.choices(games, k=len(games))
        shares.append(sum(a for a, _n in got) / sum(n for _a, n in got))
    shares.sort()
    return [round(shares[int(draws * q)], 5) for q in (0.025, 0.975 - 1 / draws)]


def usage_of(teams: Iterable[Mapping]) -> dict[str, float]:
    """The share of teams that have each move, ability and item: `teams` as
    `wpa.team_pool` writes them (`packed`, `count`)."""
    n, out = 0, Counter()
    for t in teams:
        k = int(t.get("count") or 1)
        n += k
        have = set()
        for entry in t["packed"].split("]"):
            f = entry.split("|")
            have |= {f"move:{D.to_id(m)}" for m in f[4].split(",") if m}
            have |= {f"ability:{D.to_id(f[3])}", f"item:{D.to_id(f[2])}"}
        out.update({x: k for x in have})
    return {k: v / n for k, v in out.items()} if n else {}


ENOUGH = 20  # turns before an interaction counts as tried


def report(
    records: Sequence[Mapping], usage: Mapping[str, float] | None = None
) -> dict[str, Any]:
    """The run in numbers: every turn counts, passed or not."""
    from wpa.matches import wilson

    n = len(records)
    kinds = Counter(verdict(r) for r in records)
    choices = [
        (r, side, not r["legal"][side])
        for r in records
        if "legal" in r
        for side in ROLES
    ]
    read = [r for r in records if "reading" in r]
    judged = [r for r in records if r.get("odds") is not None and verdict(r) == "exact"]
    families: dict[str, Counter] = {}
    for r in records:
        for x in r.get("on", ()):
            families.setdefault(x, Counter())[verdict(r)] += 1
    out: dict[str, Any] = {
        "games": len(by_game(records)),
        "turns": n,
        "exact": kinds["exact"],
        "marked": kinds["marked"],
        "silent": kinds["silent"],
        "left_out": kinds["left out"],
        "exact_rate": kinds["exact"] / n if n else None,
        "exact_interval": game_interval(records, lambda r: verdict(r) == "exact"),
        "not_silent_interval": game_interval(
            records, lambda r: verdict(r) in ("exact", "marked")
        ),
        "choices": len(choices),
        "choices_agree": sum(ok for *_x, ok in choices),
        "choices_interval": [
            round(x, 5) for x in wilson(sum(ok for *_x, ok in choices), len(choices))
        ]
        if choices
        else None,
        "positions_read": len(read),
        "positions_agree": sum(not r["reading"] for r in read),
        "chances_judged": len(judged),
        # as many as this are expected by luck when every chance is right
        "chances_off": sum(r["odds"] < 0.001 for r in judged),
        "chances_expected": round(len(judged) * 0.001, 1),
        "unsupported": dict(
            Counter(
                x
                for r in records
                if verdict(r) == "marked"
                for x in r.get("partial") or r.get("unknown", ())
            ).most_common()
        ),
        "failures": [
            {
                "seed": r["seed"],
                "turn": r["turn"],
                "what": r.get("differs") or r.get("left_out"),
                "moves": sorted(x for x in r.get("on", ()) if x.startswith("move:")),
            }
            for r in records
            if verdict(r) in ("silent", "left out")
        ],
        "families": {
            k: dict(v)
            for k, v in sorted(
                families.items(),
                key=lambda kv: (-kv[1]["silent"], -sum(kv[1].values())),
            )
        },
    }
    if usage:
        tried = {k: sum(v.values()) for k, v in families.items()}
        carried = sum(usage.values())
        out["inventory"] = {
            "known": len(usage),
            "tried": sum(tried.get(k, 0) >= ENOUGH for k in usage),
            "share_tried": round(
                sum(u for k, u in usage.items() if tried.get(k, 0) >= ENOUGH) / carried,
                4,
            ),
            "least_tried": [
                {"what": k, "teams": round(u, 4), "turns": tried.get(k, 0)}
                for k, u in sorted(usage.items(), key=lambda ku: -ku[1])
                if tried.get(k, 0) < ENOUGH
            ][:60],
        }
    return out


def as_text(s: Mapping) -> str:
    """The report for a reader: what passed, what did not, what was not tried."""

    def pct(x: float | None) -> str:
        return "-" if x is None else f"{100 * x:.2f}%"

    def between(x: Sequence[float] | None) -> str:
        return "" if not x else f" (95% interval {pct(x[0])} to {pct(x[1])})"

    n = s["turns"] or 1
    lines = [
        "The engine against Showdown's own battle, Reg M-D",
        "",
        f"Games {s['games']}, turns {s['turns']}.",
        f"Every board Showdown reached, exact:  {s['exact']} of {s['turns']} turns, "
        f"{pct(s['exact_rate'])}{between(s['exact_interval'])}",
        f"Marked by the engine as not modelled: {s['marked']} ({pct(s['marked'] / n)})",
        f"Wrong without saying so:              {s['silent']} ({pct(s['silent'] / n)})",
        f"Too slow or an error:                 {s['left_out']}",
        f"Legal choices, same list:             {s['choices_agree']} of {s['choices']}"
        f"{between(s['choices_interval'])}",
        f"Position read rightly from the log:   {s['positions_agree']} of "
        f"{s['positions_read']}",
        f"Chances off by more than luck:        {s['chances_off']} of "
        f"{s['chances_judged']} turns ({s['chances_expected']} expected by luck)",
        "",
        "Not modelled, and marked:",
        *([f"  {k}: {v} turns" for k, v in s["unsupported"].items()] or ["  none"]),
        "",
        "Turns that failed (replay one with --replay SEED TURN):",
        *(
            [
                f"  {f['seed']} {f['turn']}: "
                + ("; ".join(f["what"]) if isinstance(f["what"], list) else f["what"])
                for f in s["failures"][:40]
            ]
            or ["  none"]
        ),
    ]
    inv = s.get("inventory")
    if inv:
        lines += [
            "",
            f"Moves, abilities and items people bring: {inv['known']}; tried on at "
            f"least {ENOUGH} turns: {inv['tried']}, {pct(inv['share_tried'])} of what "
            "teams carry.",
            "Most used of those tried less (share of teams, turns tried):",
            *[
                f"  {x['what']}: {pct(x['teams'])}, {x['turns']}"
                for x in inv["least_tried"][:25]
            ],
        ]
    return "\n".join(lines) + "\n"


def pins(fmt: str, pool: Path) -> dict[str, Any]:
    """What the run was made with, so another run can be the same."""
    import hashlib

    def commit(where: Path) -> str | None:
        got = subprocess.run(
            ["git", "-C", str(where), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        return got.stdout.strip() or None

    return {
        "format": fmt,
        "engine": commit(Path()),
        "showdown": commit(SHOWDOWN),
        "pool": hashlib.sha256(pool.read_bytes()).hexdigest(),
    }


def two_teams(teams: Sequence[Mapping], seed: int) -> dict[str, str]:
    """Two different teams, each as likely as it is common (its `count`)."""
    rng = random.Random(seed)
    weights = [int(t.get("count") or 1) for t in teams]
    a = b = rng.choices(range(len(teams)), weights)[0]
    while b == a:
        b = rng.choices(range(len(teams)), weights)[0]
    return {"p1": teams[a]["packed"], "p2": teams[b]["packed"]}


def main(argv: Sequence[str] | None = None) -> None:
    import argparse

    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--pool", type=Path, default=Path("reports/bot/pool_regmd.json"))
    p.add_argument("--out", type=Path, default=Path("reports/mechanics"))
    p.add_argument("--turns", type=int, default=1000, help="play until this many")
    p.add_argument("--first", type=int, default=1, help="the first game's seed")
    p.add_argument("--plays", type=int, default=60, help="replays of each turn")
    p.add_argument("--free-rolls", action="store_true")
    p.add_argument("--report", action="store_true", help="only add up what is there")
    p.add_argument(
        "--teams", type=Path, help="teams with their counts, for the inventory"
    )
    p.add_argument("--replay", nargs=2, type=int, metavar=("SEED", "TURN"))
    args = p.parse_args(argv)
    done = args.out / "turns.jsonl"
    if args.replay:
        seed, turn = args.replay
        rules, oracle = Rules(), Oracle()
        teams = two_teams(json.loads(args.pool.read_text("utf-8")), seed)
        got = play_game(
            oracle, rules, teams, seed, turn, args.plays, free_rolls=args.free_rolls
        )
        print("\n".join(got[-1].pop("log")[-60:]))
        print(json.dumps(got[-1], indent=1))
        return
    if not args.report:
        args.out.mkdir(parents=True, exist_ok=True)
        now = pins("regmd", args.pool)
        manifest = args.out / "manifest.json"
        if manifest.exists() and json.loads(manifest.read_text("utf-8")) != now:
            raise SystemExit(
                f"{args.out} holds a run with other code, rules or teams. Use another "
                "--out."
            )
        manifest.write_text(json.dumps(now, indent=1), encoding="utf-8")
        have = (
            [json.loads(x) for x in done.read_text("utf-8").splitlines()]
            if done.exists()
            else []
        )
        seen, n = {r["seed"] for r in have}, len(have)
        teams = json.loads(args.pool.read_text("utf-8"))
        rules, oracle, seed = Rules(), Oracle(), args.first
        with done.open("a", encoding="utf-8") as f:
            while n < args.turns:
                if seed in seen:
                    seed += 1
                    continue
                both = two_teams(teams, seed)
                try:
                    rows = play_game(
                        oracle,
                        rules,
                        both,
                        seed,
                        plays=args.plays,
                        free_rolls=args.free_rolls,
                    )
                except RuntimeError as e:  # Showdown refused: counted, not hidden
                    rows = [{"seed": seed, "turn": 0, "left_out": f"error: {e}"[:200]}]
                    oracle = Oracle()
                for r in rows:
                    r.pop("log", None)
                    f.write(json.dumps(r) + "\n")
                f.flush()
                n, seed = n + len(rows), seed + 1
                print(f"game {seed - args.first}, turns {n}", flush=True)
    records = [json.loads(x) for x in done.read_text("utf-8").splitlines()]
    usage = usage_of(json.loads(args.teams.read_text("utf-8"))) if args.teams else None
    got = report(records, usage)
    (args.out / "report.json").write_text(json.dumps(got, indent=1), encoding="utf-8")
    text = as_text(got)
    (args.out / "summary.txt").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":  # pragma: no cover
    main()
