"""Team preview's "bring for" switch: a run asks for it with `--bring-for`,
and without it nothing changes.

The bot's back two are the two that players most often bring with the leads it
chose (`advise.usual_back`); the opponent's team has little say. Against the
scripted hyper offense player that never once brought Primarina, the one
Pokemon on our team that Regidrago's Dragon Energy cannot touch, and it won 17
of 40; with Primarina behind the same leads it won 68 of 80 (20-21 Dec).

With the switch, against a team that has one of `THREATS`, a four without an
answer takes one in place of one of its back two. The leads, their order and
their values never change: Week 21's answers rule put a worse lead first to
keep an answer, and won 17 of 200 against 81 without it.

What makes way is a second Mega Stone holder if the four has two (one Pokemon
a game Mega Evolves), otherwise the less usual of the back two, never the only
holder.

    python -m wpa.bring_for --out reports\\bring_for --cores 3

looks at the pool's teams with a threat (about 45 seconds each, no games) and
writes which of them the switch changes our four against: the teams worth
playing to test it."""

from __future__ import annotations

import argparse
import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from wpa.team_sheets import to_id

# a Pokemon whose main attack one type cannot be hit by, and that type
THREATS = {"regidrago": "Fairy"}  # Dragon Energy


def answers(theirs: Iterable[str], ours: Sequence[str], dex) -> set[int]:
    """Our sheet positions that a threat on their team cannot touch; none when
    they have no threat."""
    types = {THREATS[to_id(s)] for s in theirs if to_id(s) in THREATS}
    return {
        i
        for i, s in enumerate(ours)
        if types & set(dex.species.get(to_id(s), {}).get("types") or ())
    }


def bring_for(
    choices: Sequence[tuple[Any, float, float]],
    answer: Collection[int],
    odds: Sequence[float],
    hold: Collection[int] = (),
) -> list[tuple[Any, float, float]]:
    """Team preview's choices, each four without one of `answer` taking the
    likeliest of them (`odds`: how usual each of ours is). `hold`: our Mega
    Stone holders."""
    from wpa.advise import Pick

    if not answer:
        return list(choices)
    add = max(sorted(answer), key=lambda i: odds[i])
    out = []
    for pick, *rest in choices:
        four = {*pick.leads, *pick.back}
        holders = four & set(hold)
        spare = [i for i in pick.back if holders != {i}]
        if four & set(answer) or not spare:
            out.append((pick, *rest))
            continue
        second = [i for i in spare if i in holders] if len(holders) > 1 else []
        drop = min(second or spare, key=lambda i: odds[i])
        back = tuple(sorted({*pick.back, add} - {drop}))
        out.append((Pick(pick.leads, back), *rest))
    return out


# --------------------------------------------------------------------------
# The look at the pool: which teams the switch matters against
# --------------------------------------------------------------------------


def differ(rows: Iterable[Mapping]) -> list[Mapping]:
    """The looked-at teams the switch changes our four against, the most
    played first."""
    got = [r for r in rows if set(r["own"]) != set(r["ruled"])]
    return sorted(got, key=lambda r: (-r["count"], r["team"]))


def played_most(path: Path, n: int) -> list[int]:
    """The pool numbers of the `n` most played of them, for `--against`."""
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    return [r["team"] for r in differ(rows)[:n]]


def look(pool, ours: int, tools, fmt: str) -> list[dict]:  # pragma: no cover
    """Our four against each of the pool's teams with a threat, without and
    with the switch, as the bot chooses it at the start of a game. Needs the
    models."""
    from wpa.advise import bring_odds, played_preview
    from wpa.answers import stone_holders
    from wpa.bot import paste_from_packed, think_time

    dex = tools.dexes[fmt]
    paste = paste_from_packed(pool[ours]["packed"])
    six = [e.split("|")[1] or e.split("|")[0] for e in pool[ours]["packed"].split("]")]
    hold = stone_holders(paste, dex)
    own_tools = tools.for_format(fmt)
    out = []
    for n, team in enumerate(pool):
        got = answers(team["species"], six, dex)
        if n == ours or not got:
            continue
        theirs = [e.split("|")[1] or e.split("|")[0] for e in team["packed"].split("]")]
        adv = played_preview(
            paste, theirs, fmt, tools, think_time(420, preview=True), mega=True
        )
        odds = bring_odds(own_tools, fmt, [to_id(s) for s in six], theirs)
        ruled = bring_for(adv.choices, got, odds, hold)
        own, new = adv.choices[0][0], ruled[0][0]
        row = {
            "team": n + 1,
            "count": team["count"],
            "species": team["species"],
            "own": [int(i) for i in (*own.leads, *own.back)],
            "ruled": [int(i) for i in (*new.leads, *new.back)],
        }
        out.append(row)
        names = [[six[i] for i in row[k]] for k in ("own", "ruled")]
        print(f"team {n + 1} (played {team['count']}): {', '.join(team['species'])}")
        print(f"   own four  {' + '.join(names[0][:2])}, behind {names[0][2:]}")
        same = "the same" if set(row["own"]) == set(row["ruled"]) else names[1][2:]
        print(f"   switch    behind {same}", flush=True)
    return out


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--format", default="regmd")
    p.add_argument("--pool", type=Path, default=Path("reports/bot/pool_regmd.json"))
    p.add_argument("--team", type=int, default=5, help="ours, the pool's number")
    p.add_argument("--cores", type=int, default=3)
    p.add_argument("--most", type=int, default=3, help="teams to write for the test")
    p.add_argument("--out", type=Path, default=Path("reports/bring_for"))
    a = p.parse_args(argv)
    from wpa import matches as M

    M._use_format(a.format)
    tools: Any = M._tools()
    if a.cores:
        tools = M.with_cores(tools, a.cores)
    pool = json.loads(a.pool.read_text(encoding="utf-8"))
    rows = look(pool, a.team - 1, tools, a.format)
    a.out.mkdir(parents=True, exist_ok=True)
    probe = a.out / "probe.json"
    probe.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    teams = played_most(probe, a.most)
    (a.out / "teams.txt").write_text("".join(f"{n}\n" for n in teams))
    print(f"\nThe switch changes our four against {len(differ(rows))} of {len(rows)}")
    print(f"To play: {', '.join(map(str, teams)) or 'none'} (in {a.out / 'teams.txt'})")


if __name__ == "__main__":  # pragma: no cover
    main()
