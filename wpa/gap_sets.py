"""Usage statistics for the Pokemon a format's borrowed statistics lack.

Week 20 (the PO, 10 Dec: "Yes", the Charizard review). Until a format's own
usage statistics come out, its games start from the format before it (the
PO, 4 Dec: M-D from M-C's October file, `spreads.USAGE_BEFORE`). The Pokemon
new to the format are not in that file, so the engine knew none of their
moves or items until the game showed them: a Regieleki that had not moved
could only switch out, a Heatran that had used Protect could only use it.

This builds the format's own file: the borrowed file exactly as it is, with
each Pokemon it cannot answer for (its own entry or its species', as
`hidden.own_set` falls back) added from what the format's training games
showed: the moves it used (each game counts once), the items and abilities
the log revealed, and how many games it was in. A Mega is counted under its
Mega form, as the statistics count them. The games show no spreads, so the
added Pokemon have none and keep the default spreads (`spreads.prior`).

    python -m wpa.gap_sets --format regmd \\
        --base usage_stats/2026-10-gen9championsvgc2026regmc-1500.json \\
        --logs battle_logs_md/logs_gen9championsvgc2026regmd.jsonl \\
               battle_logs_md/logs_gen9championsvgc2026regmdbo3.jsonl \\
        --out usage_stats/2026-11-gen9championsvgc2026regmd-1500.json

Only training games are read (`splits.json`); the test split stays closed.
The file is named for a month before the format's own first file, so that
file replaces it when it comes (`spreads.usage_key` takes the latest month on
file up to the game's)."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

from wpa.decisions import to_id

_SIDE = re.compile(r"^(p[12])[ab]: (.*)$")
_TRICKED = ("move: Trick", "move: Switcheroo", "move: Bestow")


def _who(ident: str | None) -> str | None:
    """'p1a: Nick' -> 'p1: Nick' (the Pokemon, whichever slot it is in)."""
    m = _SIDE.match(ident or "")
    return f"{m.group(1)}: {m.group(2)}" if m else None


def _holder(f: list[str]) -> str | None:
    """Whose item or ability a '[from] ...' line shows: the '[of]' Pokemon's,
    else the line's own."""
    for x in f:
        if x.startswith("[of] "):
            return x[5:]
    return f[2] if len(f) > 2 else None


def revealed(log: str) -> dict[str, dict]:
    """What one game showed of each Pokemon ('p1: Nick'): its species as it
    came in, its Mega form ('' when it did not Mega Evolve), and the moves it
    used (not Struggle, not a move called or repeated by another), the items
    and the abilities the log revealed (not an item Tricked onto it)."""
    out: dict[str, dict] = {}

    def mon(k: str) -> dict:
        return out.setdefault(
            k,
            {
                "species": "",
                "mega": "",
                "moves": set(),
                "items": set(),
                "abilities": set(),
            },
        )

    for raw in log.split("\n"):
        f = raw.split("|")
        if len(f) < 3:
            continue
        kind = f[1]
        k = _who(f[2])
        if kind in ("switch", "drag", "replace") and k and len(f) > 3:
            m = mon(k)
            m["species"] = m["species"] or f[3].split(",")[0]
        elif kind == "detailschange" and k and len(f) > 3 and "-Mega" in f[3]:
            mon(k)["mega"] = f[3].split(",")[0]
        elif kind == "-mega" and k and len(f) > 4:
            mon(k)["items"].add(to_id(f[4]))
        elif kind == "move" and k and len(f) > 3:
            if f[3] != "Struggle" and not any(x.startswith("[from]") for x in f[4:]):
                mon(k)["moves"].add(to_id(f[3]))
        elif kind in ("-enditem", "-item") and k and len(f) > 3:
            if not any(t in x for x in f for t in _TRICKED):
                mon(k)["items"].add(to_id(f[3]))
        elif kind == "-ability" and k and len(f) > 3:
            if "[from] ability: Trace" in f[4:]:
                # Week 21: the tracer has Trace; what it copied is the [of] one's
                mon(k)["abilities"].add("trace")
                h = _who(_holder(f))
                if h and h != k:
                    mon(h)["abilities"].add(to_id(f[3]))
                continue
            mon(k)["abilities"].add(to_id(f[3]))
        if kind == "-activate" and k and len(f) > 3 and f[3].startswith("ability: "):
            mon(k)["abilities"].add(to_id(f[3][9:]))
        for x in f[3:]:
            if x.startswith("[from] item: "):
                h = _who(_holder(f))
                if h:
                    mon(h)["items"].add(to_id(x[13:]))
            elif x.startswith("[from] ability: "):
                h = _who(_holder(f))
                if h:
                    mon(h)["abilities"].add(to_id(x[16:]))
    return {k: v for k, v in out.items() if v["species"]}


def added_entries(
    games: Iterable[str], covered: Callable[[str], bool]
) -> dict[str, dict]:
    """The entries to add, in the statistics' own form, for each Pokemon
    (or Mega form) the games had that `covered` (given a species id) says the
    borrowed file cannot answer for, most played first. Abilities: the ones
    shown, shared out over every game the Pokemon was in, so that they add up
    to its games as the statistics' do (`hidden.set_usage` reads a move's
    chance as its weight over that sum)."""
    games_in: Counter = Counter()
    moves: dict[str, Counter] = defaultdict(Counter)
    items: dict[str, Counter] = defaultdict(Counter)
    abilities: dict[str, Counter] = defaultdict(Counter)
    for log in games:
        for m in revealed(log).values():
            name = m["mega"] or m["species"]
            if covered(to_id(name)):
                continue
            games_in[name] += 1
            moves[name].update(m["moves"])
            items[name].update(m["items"])
            abilities[name].update(m["abilities"])
    out: dict[str, dict] = {}
    for name, n in sorted(games_in.items(), key=lambda kv: (-kv[1], kv[0])):
        shown = sum(abilities[name].values())
        out[name] = {
            "Raw count": n,
            "Abilities": {a: w * n / shown for a, w in abilities[name].items()}
            if shown
            else {},
            "Items": dict(items[name]),
            "Spreads": {},
            "Moves": dict(moves[name]),
            "Teammates": {},
            "Checks and Counters": {},
            "usage": 0.0,
        }
    return out


def with_gaps(base: Mapping, added: Mapping[str, dict], metagame: str) -> dict:
    """The borrowed file (`base`, a chaos JSON file) as it is, with `added`
    after its own entries, under the format's name. An added Pokemon that the
    file already has is a mistake, not a replacement."""
    have = {to_id(k) for k in base["data"]}
    clash = [k for k in added if to_id(k) in have]
    if clash:
        raise ValueError(f"already in the statistics: {', '.join(clash)}")
    info = dict(
        base["info"],
        metagame=metagame,
        note="the borrowed file as it is, plus the Pokemon it lacks from the "
        "format's own training games (wpa.gap_sets)",
    )
    return {"info": info, "data": {**base["data"], **added}}


def covered_by(base: Mapping, dex) -> Callable[[str], bool]:
    """Whether the borrowed file answers for a species id: its own entry, or
    its species' (`hidden.own_set`)."""
    have = {to_id(k) for k in base["data"]}

    def covered(sid: str) -> bool:
        if sid in have:
            return True
        b = to_id(dex.species.get(sid, {}).get("baseSpecies", ""))
        return bool(b) and b != sid and b in have

    return covered


def training_games(paths: Iterable[Path], tags: set[str]) -> Iterable[str]:
    """The logs of the games in `tags`, from downloaded game files (one JSON
    game per line, as `battle_logs_*` keeps them)."""
    for p in paths:
        for line in Path(p).read_text(encoding="utf-8").splitlines():
            if line.strip():
                g = json.loads(line)
                if g["id"].removeprefix("battle-") in tags:
                    yield g["log"]


def main() -> None:
    from wpa.team_sheets import FORMAT_MODS, load_dex, showdown_for

    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--format", required=True, help="e.g. regmd")
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--logs", type=Path, nargs="+", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--splits", type=Path, default=Path("splits.json"))
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    a = p.parse_args()
    tag = f"gen9championsvgc2026{a.format}"
    splits = json.loads(a.splits.read_text(encoding="utf-8"))["games"]
    train = {
        t
        for t, s in splits.items()
        if s == "train" and t.split("-")[0] in (tag, tag + "bo3")
    }
    base = json.loads(a.base.read_text(encoding="utf-8"))
    dex = load_dex(showdown_for(a.format, a.showdown), FORMAT_MODS[a.format])
    added = added_entries(training_games(a.logs, train), covered_by(base, dex))
    a.out.write_text(json.dumps(with_gaps(base, added, tag)), encoding="utf-8")
    print(f"{len(train)} training games; {len(added)} Pokemon added to {a.out}")
    for name, e in list(added.items())[:12]:
        n = e["Raw count"]
        top = sorted(e["Moves"].items(), key=lambda kv: -kv[1])[:4]
        print(f"  {name}: {n} games; {', '.join(f'{m} {c / n:.0%}' for m, c in top)}")


if __name__ == "__main__":
    main()
