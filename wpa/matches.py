"""The bot's matches on the local server (Week 16, Task 4).

Both sides draw from one pool of popular Reg M-C teams: the 40 commonest teams
of training games rated 1500 and up (`build/w15/team_pool_raw.json`), each
Pokemon given the stat points players most often run with its nature (sheets
show natures, not stat points). Every pairing is played from both sides, so
neither gets the better teams.

Each worker is two processes: the bot's side, which challenges, and the
opponent's, which accepts; each plays its share of the games one at a time,
the Showdown clock on. One row per game goes to `<out>/part-<w>.jsonl`; a run
stopped part way carries on where it was. Each game's log, with both teams
exactly, goes to `battle_logs_bot/<vs>/` for the resolver check.

    python -m wpa.matches --vs random --games 200 --workers 6
    python -m wpa.matches --vs random --summary

Choosing the bot's team (Week 18, Task 5): one run per candidate, the bot always
playing the pool's team N, the engine itself on the other side; then the table.

    python -m wpa.matches --vs engine --team 14 --games 80 --workers 3
    python -m wpa.matches --vs engine --table"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
import time
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from wpa.known_teams import DEFAULT as TEAMS_BOOK
from wpa.set_inference import DEFAULT as SETS_BOOK

FORMAT = "gen9championsvgc2026regmc"
FMT = "regmc"
OPPONENTS = {
    "random": "random choices",
    "strongest": "the strongest move",
    "typical": "the choice model (as people typically play)",
    "engine0": "the engine at strength 0",
    # Week 17, Task 2: the bot head to head with itself without the shortcuts
    "nocuts": "the same engine without the shortcuts",
    # Week 18, Task 5: the same strength on both sides, so the team is what differs
    "engine": "the engine itself",
    # Issue 56: the bot as it is, with other switches and models (`--theirs`)
    "twin": "the same bot with its own switches",
    # Week 18: the same engine with last week's choice model and strength
    "before": "the engine with the earlier choice model and strength",
    # Week 20 (the PO, 12 Dec): Perish Trap as SilverGale24 played it
    "perish": "a scripted Perish Trap player",
    # Issue 13: scripted players of the ladder's archetypes
    "sun": "a scripted sun player",
    "rain": "a scripted rain player",
    "sand": "a scripted sand player",
    "snow": "a scripted snow player",
    "room": "a scripted Trick Room player",
    "balance": "a scripted balance player",
    "offense": "a scripted hyper offense player",
    "setup": "a scripted setup (protect the queen) player",
}
LIMITS = {"preview": 90, "turn": 55, "replacement": 55, "pivot": 55}
VS_CODE = {
    "random": 1,
    "strongest": 2,
    "typical": 3,
    "engine0": 4,
    "nocuts": 5,
    "engine": 6,
    "before": 7,
    "perish": 8,
    "sun": 9,
    "rain": 10,
    "sand": 11,
    "snow": 12,
    "room": 13,
    "balance": 14,
    "offense": 15,
    "setup": 16,
    "twin": 17,
}


def format_id(fmt: str) -> str:
    """Showdown's name of a Champions regulation: regmc, regmd, ..."""
    return f"gen9championsvgc2026{fmt}"


def format_label(fmt: str) -> str:
    """How Showdown lists it: "Reg M-C" for regmc."""
    return f"Reg M-{fmt[-1].upper()}"


def _use_format(fmt: str) -> None:
    """The regulation this process plays (`--format`; Reg M-C by default)."""
    global FORMAT, FMT
    FORMAT, FMT = format_id(fmt), fmt


# --------------------------------------------------------------------------
# The teams
# --------------------------------------------------------------------------


def with_usual_points(packed: str, usage: Mapping, dex) -> str:
    """A packed team with each Pokemon's stat points the likeliest spread the
    usage statistics give it with its nature (`spreads.prior`)."""
    from wpa.spreads import prior
    from wpa.team_sheets import sheets_from_log

    mons = sheets_from_log("|showteam|p1|" + packed)["p1"]
    out = []
    for entry, mon in zip(packed.split("]"), mons):
        f = (entry.split("|") + [""] * 12)[:12]
        cands = prior(usage, mon, dex)
        if cands:
            best = max(cands, key=lambda c: c.weight)
            f[6] = ",".join(str(x) for x in best.sps)
        out.append("|".join(f))
    return "]".join(out)


def make_pool(raw: Sequence[Mapping], usage: Mapping, dex) -> list[dict]:
    """The pool: each popular team with the stat points players most often run."""
    return [
        {
            "species": t["species"],
            "count": t.get("count", 0),
            "packed": with_usual_points(t["packed"], usage, dex),
        }
        for t in raw
    ]


def pairings(n_teams: int, games: int, seed: int = 16) -> list[tuple[int, int]]:
    """`games` games: pairings of two different teams drawn without repeats,
    each played from both sides one after the other (the same every run)."""
    every = [(a, b) for a in range(n_teams) for b in range(a + 1, n_teams)]
    random.Random(seed).shuffle(every)
    out: list[tuple[int, int]] = []
    for a, b in every[: (games + 1) // 2]:
        out += [(a, b), (b, a)]
    return out[:games]


def team_games(
    team: int, n_teams: int, games: int, seed: int = 18, against: int | None = None
):
    """The games of one candidate (Week 18, Task 5): the bot always plays the
    pool's team `team` (from 0); its opponent plays each of the pool's teams
    once, in a shuffled order, then each once more, and so on (the same every
    run), so a run stopped part way still has the whole field. `against`
    (Week 20): the opponent plays that team (from 0) every game instead."""
    if against is not None:
        return [(team, against)] * games
    rng = random.Random(seed)
    out: list[tuple[int, int]] = []
    while len(out) < games:
        order = list(range(n_teams))
        rng.shuffle(order)
        out += [(team, t) for t in order]
    return out[:games]


# --------------------------------------------------------------------------
# What is kept of each game
# --------------------------------------------------------------------------


def kept_log(lines: Iterable[str], role: str, mine: str, theirs: str) -> str:
    """The game as a spectator's log, with both players' sheets exactly (stat
    points too): what the resolver check reads (`wpa.resolver_check`)."""
    from wpa.bot import live_log

    log = live_log(lines, role)
    other = "p2" if role == "p1" else "p1"
    show = [f"|showteam|{role}|{mine}", f"|showteam|{other}|{theirs}"]
    out = []
    for x in log.split("\n"):
        out.append(x)
        if x.startswith("|teampreview"):
            out += show
    return "\n".join(out)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """The 95% interval of a win rate of k in n (Wilson's)."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z / (1 + z * z / n) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, centre - half), min(1.0, centre + half)


def done_games(folder: Path) -> set[int]:
    """The games a run has already played (its rows)."""
    out = set()
    for path in Path(folder).glob("part-*.jsonl"):
        for x in path.read_text(encoding="utf-8").splitlines():
            if x.strip():
                out.add(int(json.loads(x)["k"]))
    return out


def rows_of(folder: Path) -> list[dict]:
    return [
        json.loads(x)
        for path in sorted(Path(folder).glob("part-*.jsonl"))
        for x in path.read_text(encoding="utf-8").splitlines()
        if x.strip()
    ]


def calibration(rows: Sequence[Mapping]) -> dict:
    """The bot's own win chance at each turn's start (its engine's, with the
    opponent's sheet hidden) against the game's result: the Brier score, and
    by tenths of predicted chance how often it won. Games without a result, or
    left out of the win rate, are left out here too."""
    pts = [
        (float(d["wp"]), 1.0 if r.get("won") else 0.0)
        for r in rows
        if r.get("won") is not None
        and r.get("inactive") != "opponent"
        and not r.get("crashed")
        for d in r.get("decisions", [])
        if d.get("kind") == "turn" and d.get("wp") is not None
    ]
    if not pts:
        return {"turns": 0, "brier": float("nan"), "bins": []}
    bins = []
    for b in range(10):
        got = [(p, y) for p, y in pts if min(int(p * 10), 9) == b]
        if got:
            bins.append(
                {
                    "bin": f"{10 * b}% to {10 * b + 10}%",
                    "n": len(got),
                    "predicted": sum(p for p, _ in got) / len(got),
                    "won": sum(y for _, y in got) / len(got),
                }
            )
    brier = sum((p - y) ** 2 for p, y in pts) / len(pts)
    return {"turns": len(pts), "brier": brier, "bins": bins}


def pack_for_check(logs_root: Path, vs: str, out: Path) -> tuple[Path, Path]:
    """The bot's kept games as the resolver check reads games: a logs folder
    (one shard) and a sample naming them, each with a tag of its own
    ("<format>-9<opponent><game>")."""
    import gzip

    shards = Path(out) / "shards"
    shards.mkdir(parents=True, exist_ok=True)
    tags = []
    with gzip.open(shards / "part-000.jsonl.gz", "wt", encoding="utf-8") as f:
        for path in sorted((Path(logs_root) / vs).glob("*.log")):
            tag = f"{FORMAT}-9{VS_CODE[vs]}{int(path.stem):07d}"
            tags.append(tag)
            log = path.read_text(encoding="utf-8")
            f.write(json.dumps({"tag": tag, "log": log}) + "\n")
    sample = Path(out) / "resolver_sample.json"
    sample.write_text(json.dumps({"games": {FMT: tags}}, indent=1), encoding="utf-8")
    return shards, sample


def _pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def opponent_note(folder: Path) -> str:
    """How often the engine opponent used a stand-in, including advice errors."""
    rows = [
        json.loads(x)
        for path in sorted(Path(folder).glob("opp-part-*.jsonl"))
        for x in path.read_text(encoding="utf-8").splitlines()
        if x.strip()
    ]
    ds = [d for row in rows for d in row["decisions"]]
    if not ds:
        return ""
    n = sum(1 for d in ds if d.get("why"))
    note = (
        f"  The opponent's choices replaced by a legal one at random: {n} of {len(ds)}"
    )
    failures = advice_failures(rows, "opp_team")
    return note + ("\n  Opponent " + failures if failures else "")


def advice_failures(rows: Sequence[Mapping], team_key: str = "bot_team") -> str:
    """Count genuine advice exceptions by team (one-based pool number)."""
    teams: Counter[str] = Counter()
    for row in rows:
        team = row.get(team_key)
        label = f"team {team + 1}" if isinstance(team, int) else "unknown team"
        teams[label] += sum(
            str(d.get("why", "")).startswith("the advice failed:")
            for d in row.get("decisions", [])
        )
    failures = ", ".join(f"{team}: {n}" for team, n in sorted(teams.items()) if n)
    return f"Advice failures: {sum(teams.values())} ({failures})" if failures else ""


def summary(rows: Sequence[Mapping]) -> str:
    """The gate's numbers: the win rate with its 95% interval, and the counts
    of crashes, illegal choices and timeouts; how often the clock stopped the
    search. A game whose opponent's side stopped (it lost on time, or its
    process ended) is left out of the win rate."""
    by: dict[str, list[Mapping]] = {}
    for r in rows:
        by.setdefault(r["vs"], []).append(r)
    out = []
    for vs, rs in by.items():
        # a twin that runs out of time has lost: it is the bot too (issue 56)
        twin = vs.startswith("twin")
        left_out = [r for r in rs if r.get("inactive") == "opponent" and not twin]
        counted = [r for r in rs if r not in left_out and not r.get("crashed")]
        wins = sum(1 for r in counted if r.get("won"))
        lo, hi = wilson(wins, len(counted))
        n = len(counted)
        rate = _pct(wins / n) if n else "-"
        name = vs.replace("-untimed", " (untimed: the full advice, no clock)")
        out.append(
            f"Against {name}: {wins} wins of {n} games ({rate}, 95% interval "
            f"{_pct(lo)} to {_pct(hi)})"
        )
        if left_out:
            s = "s" if len(left_out) > 1 else ""
            out.append(
                f"  {len(left_out)} game{s} left out: the opponent's side stopped"
            )
        every = [d for r in rs for d in r.get("decisions", [])]
        # Week 17: a choice dropped because its request had passed sent nothing
        decisions = [d for d in every if d["kind"] != "stale"]
        hard = sum(1 for d in decisions if d["kind"] == "late")
        again = sum(1 for d in decisions if d["kind"] == "again")  # Week 20
        dropped = len(every) - len(decisions)
        # Week 20: a switch refused for a trapped Pokemon is "[Unavailable choice]"
        illegal = sum(
            1
            for r in rs
            for e in r.get("errors", [])
            if "[Invalid choice]" in e or "[Unavailable choice]" in e
        )
        late = sum(
            1 for d in decisions if d["seconds"] > LIMITS.get(d["kind"], 55)
        ) + sum(1 for r in rs if r.get("inactive") == "bot")
        crashes = sum(1 for r in rs if r.get("crashed"))
        swapped = sum(1 for d in decisions if d.get("why"))
        turns = [d for d in decisions if d["kind"] == "turn"]
        stopped = sum(1 for d in turns if d.get("stopped"))
        out.append(
            f"  Crashes: {crashes}. Illegal choices: {illegal}. Timeouts: {late}."
        )
        if hard or dropped or again:
            at_once = f"Answered at once when asked again: {again}. " if again else ""
            out.append(
                f"  Answered by the hard limit: {hard}. {at_once}"
                f"Dropped, their request passed: {dropped}"
            )
        out.append(
            f"  Choices not exactly the engine's (replaced by a legal one): "
            f"{swapped} of {len(decisions)}; searches stopped by the clock: "
            f"{stopped} of {len(turns)}"
        )
        if failures := advice_failures(rs):
            out.append(f"  {failures}")
        cuts: Counter = Counter()
        for d in turns:
            cuts.update(d.get("removed") or {})
        fired = sum(1 for d in turns if d.get("removed"))
        last = sum(d.get("last", 0) for d in turns)
        if cuts or last:
            rules = ", ".join(f"{k} {n}" for k, n in sorted(cuts.items()))
            out.append(
                f"  Shortcuts: plays left out {rules or 'none'} "
                f"(on {fired} of {len(turns)} turns); valued last {last}"
            )
        cut = [d for d in turns if d.get("stopped") and d.get("compared")]
        if cut:
            left = [
                (d["compared"] - d.get("valued", 0) - d.get("screened", 0))
                / d["compared"]
                for d in cut
            ]
            full = [d.get("valued", 0) for d in cut]
            out.append(
                f"  When the clock stopped it: on average {_pct(sum(left) / len(left))}"
                f" of the plays left unvalued, and {sum(full) / len(full):.0f} valued "
                "against every reply"
            )
        if turns:
            secs = sorted(d["seconds"] for d in turns)
            mid = secs[len(secs) // 2]
            slow = secs[min(len(secs) - 1, int(0.99 * len(secs)))]
            out.append(f"  Seconds a turn: typical {mid:.0f}, slowest 1% {slow:.0f}")
            games = sorted(
                sum(d["seconds"] for d in r.get("decisions", [])) for r in rs
            )
            out.append(
                f"  Thinking in a whole game: typical {games[len(games) // 2]:.0f} s, "
                f"longest {games[-1]:.0f} s (the clock allows {420} s)"
            )
        cal = calibration(rs)
        if cal["turns"]:
            out.append(
                f"  Its win chance at each turn, against the results: Brier "
                f"{cal['brier']:.3f} over {cal['turns']} turns"
            )
            for b in cal["bins"]:
                out.append(
                    f"    predicted {b['bin']}: {b['n']} turns, won "
                    f"{_pct(b['won'])} (predicted {_pct(b['predicted'])})"
                )
    return "\n".join(out)


def round_robin(folder: Path, pool: Sequence[Mapping], vs: str) -> str:
    """The candidates' table (Week 18, Task 5): from each `<vs>-team<N>` run in
    `folder`, the bot's wins with team N, its 95% interval, best first. As in
    the summary, a game whose opponent's side stopped, or that crashed, is
    left out. A folder's name may carry the run's settings after the team's
    number (`run_name`: engine-team3-mega-leads-cores3, Week 20)."""
    lines = []
    for run in sorted(Path(folder).glob(f"{vs}-team*")):
        m = re.match(r"(\d+)(-|$)", run.name[len(f"{vs}-team") :])
        if not m:
            continue
        number = m.group(1)
        rows = [
            r
            for r in rows_of(run)
            if r.get("inactive") != "opponent" and not r.get("crashed")
        ]
        wins, n = sum(1 for r in rows if r.get("won")), len(rows)
        lo, hi = wilson(wins, n)
        rate = wins / n if n else 0.0
        species = ", ".join(pool[int(number) - 1]["species"])
        text = (
            f"Team {number}: {wins} of {n} ({_pct(rate)}, 95% interval "
            f"{_pct(lo)} to {_pct(hi)}) - {species}"
        )
        lines.append((-rate, -wins, text))
    if not lines:
        return ""
    head = f"Each candidate as the bot's team, against {OPPONENTS[vs]} with the pool:"
    return "\n".join([head] + [x for *_k, x in sorted(lines)])


# --------------------------------------------------------------------------
# Playing
# --------------------------------------------------------------------------


async def _formats(port: int) -> str:  # pragma: no cover - asks the server
    import asyncio

    import websockets

    async with websockets.connect(f"ws://localhost:{port}/showdown/websocket") as ws:
        for _ in range(10):
            got = str(await asyncio.wait_for(ws.recv(), 5))
            if "|formats|" in got:
                return got
    return ""


def check_server(port: int) -> None:  # pragma: no cover - asks the server
    """Stop with a plain message unless a Showdown server with the format
    answers."""
    label = format_label(FMT)
    import asyncio

    try:
        formats = asyncio.run(_formats(port))
    except Exception:
        raise SystemExit(
            f"No Showdown server answers on port {port}: start the {label} one "
            "(Runbook Section 29, step 1)"
        ) from None
    if f"VGC 2026 {label}" not in formats:
        raise SystemExit(
            f"The Showdown server on port {port} has no {label}: close it and "
            "start the one that has (Runbook Section 29, step 1)"
        )


def _server(port: int):  # pragma: no cover
    from poke_env.ps_client import ServerConfiguration

    return ServerConfiguration(
        f"ws://localhost:{port}/showdown/websocket",
        "https://play.pokemonshowdown.com/action.php?",
    )


def engine_options(models=None) -> argparse.Namespace:
    """What the bot's engine is loaded with. `models`: a folder of models as the
    training writes it (docs/RETRAIN-REGMD.md) in place of today's."""
    from wpa import replay as RP

    ns = argparse.Namespace(
        dex_tables=None, moves_dir=None, models=None, hidden=True, public_models=None
    )
    o = RP._options(ns)
    if models:
        folder = Path(models)
        o.models, o.public_models = folder / "win", folder / "hidden"
        for name in ("bring", "policy", "leads", "replace"):
            setattr(o, name, folder / f"{name}.json")
    return o


def check_models(folder) -> None:
    """Stops with a plain message when `folder` holds no trained models."""
    folder = Path(folder)
    if not (folder / "win").is_dir() or not (folder / "policy.json").exists():
        raise SystemExit(f"There are no trained models in {folder}.")


def _tools(models=None):  # pragma: no cover - loads the models
    from wpa import attribution as A

    return A._tools(engine_options(models))


def with_models(tools, fmt: str, folder) -> object:
    """`tools` with `fmt`'s choice model and strength from `folder` (its
    policy.json and strength.json; Week 18: the backups kept before the
    refit), and the rest as they were. `tools` itself is not changed."""
    import dataclasses

    from wpa.policy import PolicyModel

    folder = Path(folder)
    own = dict(tools.by_format.get(fmt, {}))
    own["policy"] = PolicyModel.load(folder / "policy.json")
    own["strength"] = float(
        json.loads((folder / "strength.json").read_text(encoding="utf-8"))["strength"]
    )
    own.pop("rating_line", None)
    old = dataclasses.replace(tools)
    old.by_format = {**tools.by_format, fmt: own}
    return old


def with_cores(tools, n: int, models=None):  # pragma: no cover - starts the workers
    """`tools` with `n` worker processes for a turn's pairs (Week 19, Task 9),
    once they have loaded the engine, with the models of the folder `models`."""
    import dataclasses
    from functools import partial

    from wpa.cores import Cores, default_tools

    cores = Cores(n, partial(default_tools, models))
    print(f"Started {cores.warm()} workers for the bot's pairs")
    return dataclasses.replace(tools, cores=cores)


def with_ranker(tools, fmt: str, root: Path = Path(".")):
    """`tools` with the format's ranker (Week 20, Task 5): the bot's search
    goes the plays in its order. It is fitted on this computer
    (`python -m wpa.ranker fit`)."""
    import dataclasses

    from wpa import ranker as K

    path = Path(root) / "models_v4" / fmt / "ranker.pkl"
    model = K.load(path)
    if model is None:
        raise SystemExit(
            f"No ranker at {path}: run `python -m wpa.ranker features`, then "
            "`python -m wpa.ranker fit` (RUNBOOK section 39)"
        )
    print(f"The bot's search goes the ranker's order ({path})")
    return dataclasses.replace(tools, ranker=model)


def with_duels(tools):
    """`tools` counting to the end with one Pokemon left on each side (issue 82)."""
    import dataclasses

    from wpa.duel import MOST

    print("One against one is counted to the end")
    return dataclasses.replace(tools, duels=MOST)


RARE = 1e-5  # a board less likely than this is left out with --skip-rare


def without_rare(tools):
    """`tools` leaving out boards that almost never happen (issue 90)."""
    import dataclasses

    print("Boards less likely than 1 in 100,000 are left out")
    return dataclasses.replace(tools, rare=RARE)


def search_of(a) -> bool:
    """Does the run ask for the new search (issue 123)? It has an order of its own, so
    it doesn't go with the ranker's."""
    if getattr(a, "adaptive", False) and getattr(a, "ranker", False):
        raise SystemExit("--adaptive has its own order: leave out --ranker")
    return bool(getattr(a, "adaptive", False))


def with_adaptive(tools):
    """`tools` searching a turn with `wpa.adaptive_search` (issue 123)."""
    import dataclasses

    print("The new search is on: a short look at many plays (issue 123)")
    return dataclasses.replace(tools, adaptive=True)


# what the bot and its twin can differ in (issue 56)
TWIN = (
    "models",
    "whole_sets",
    "damage_clues",
    "known_teams",
    "duels",
    "skip_rare",
    "adaptive",
    "training_hidden_usage",
    "guards",
)


def twin_of(a) -> argparse.Namespace:
    """The settings of the bot's twin (`--vs twin`): the bot's own, but for the
    things under test (`TWIN`), which are on only when `--theirs` says so."""
    theirs = str(getattr(a, "theirs", "") or "").split()
    own, plain = parser().parse_args(theirs), parser().parse_args([])
    for key, value in vars(own).items():
        if key not in TWIN and value != getattr(plain, key):
            raise SystemExit(
                f"--theirs: --{key.replace('_', '-')} is the same for both sides"
            )
    return argparse.Namespace(**{**vars(a), **{k: getattr(own, k) for k in TWIN}})


def _under_test(a) -> str:
    """The part of a run's name that says what a side has on."""
    name = f"-{Path(a.models).name}" if getattr(a, "models", None) else ""
    if getattr(a, "whole_sets", None):
        name += "-wholesets"
    if getattr(a, "damage_clues", False):
        name += "-clues"
    if getattr(a, "known_teams", None):
        name += "-knownteams"
    if getattr(a, "training_hidden_usage", None):
        name += "-trainingusage"
    if getattr(a, "guards", None):
        name += "-guards"
    if getattr(a, "duels", False):
        name += "-duels"
    if getattr(a, "skip_rare", False):
        name += "-skiprare"
    if getattr(a, "adaptive", False):
        name += "-adaptive"
    return name


def run_name(a) -> str:
    """A run's folder: the opponent, "-untimed" for the measuring run,
    "-team<N>" for a candidate's run (Week 18), "-ahead<N>" for the bot
    looking further in the endgame, "-mega" and "-mix" for team preview's
    switches, "-cores<N>" for the bot on N cores (Week 19), "-ranker" for
    its search in the ranker's order (Week 20), "-wholesets" for the
    opponent's sets guessed whole (issue 81), "-duels" for one against one
    counted to the end (issue 82), "-skiprare" for boards that almost never
    happen left out (issue 90), "-adaptive" for the new search (issue 123),
    "-<folder>" for its models (issue 56). Against its twin: "-against" and what
    the twin has on, "-plain" for nothing. With an opponent book: "-answers" or
    "-no-answers" for team preview's rule (issue 140; with neither, a run of
    December with the rule on)."""
    name = a.vs + ("-untimed" if getattr(a, "untimed", False) else "")
    if getattr(a, "team", None):
        name += f"-team{a.team}"
    if getattr(a, "against", None):
        name += f"-vs{a.against}"
    if getattr(a, "old_timers", False):
        name += "-oldtimers"
    if getattr(a, "fixed_preview", None):
        name += f"-preview{a.fixed_preview}"
    if getattr(a, "ahead", 0):
        name += f"-ahead{a.ahead}"
    if getattr(a, "mega_four", False):
        name += "-mega"
    if getattr(a, "mix_leads", False):
        name += "-mix"
    if getattr(a, "lead_turns", False):
        name += "-leads"
    if getattr(a, "two_turns", False):
        name += "-two"
    if getattr(a, "cores", 0):
        name += f"-cores{a.cores}"
    if getattr(a, "ranker", False):
        name += "-ranker"
    name += _under_test(a)
    if a.vs == "twin":
        name += "-against" + (_under_test(twin_of(a)) or "-plain")
    if getattr(a, "opponent_is", ""):  # Week 21
        from wpa.team_sheets import to_id

        name += f"-as-{to_id(a.opponent_is)}"
    if getattr(a, "book", None):  # the answers rule needs one (issue 140)
        name += "-answers" if getattr(a, "answers", False) else "-no-answers"
    if getattr(a, "bring_for", False):
        name += "-bringfor"
    return name


def _names(run: str, w: int) -> tuple[str, str]:
    return f"wpabot{run}w{w}", f"wpaopp{run}w{w}"


def _opponent(
    vs: str, packed: str, name: str, port: int, w: int, before: str = ""
):  # pragma: no cover
    from poke_env.player import RandomPlayer
    from poke_env.ps_client import AccountConfiguration

    kw: dict[str, Any] = dict(
        account_configuration=AccountConfiguration(name, None),
        battle_format=FORMAT,
        server_configuration=_server(port),
        accept_open_team_sheet=False,
        log_level=40,
    )
    if vs == "random":
        return RandomPlayer(team=packed, **kw)
    from wpa import opponents as O

    if vs == "strongest":
        return O.StrongestMovePlayer(team=packed, seed=w, **kw)
    if vs == "perish":
        from wpa.perish_player import PerishPlayer

        return PerishPlayer(team=packed, seed=w, **kw)
    from wpa.sparring_players import STYLES, SparringPlayer

    if vs in STYLES:
        return SparringPlayer(team=packed, seed=w, style=vs, **kw)
    tools = _tools()
    if vs == "typical":
        return O.TypicalBot(tools, packed, FMT, seed=w, **kw)
    if vs == "nocuts":
        return O.EngineBot(tools, packed, FMT, shortcuts=False, **kw)
    if vs == "engine":
        return O.EngineBot(tools, packed, FMT, **kw)
    if vs == "before":
        return O.EngineBot(with_models(tools, FMT, before), packed, FMT, **kw)
    return O.EngineBot(O.at_strength_zero(tools), packed, FMT, **kw)


def _ready(a, w: int) -> Path:
    """The file the opponent's side makes once it is on the server: the bot's
    side waits for it before its first challenge."""
    return Path(a.out) / run_name(a) / f"ready-{a.run}-{w}"


async def _play_opponent(a, w: int, games, pool, done) -> None:  # pragma: no cover
    import asyncio

    bot_name, opp_name = _names(a.run, w)
    player = None
    for k, (_mine, theirs) in games:
        if k in done:
            continue
        packed = pool[theirs]["packed"]
        if player is None:
            if a.vs == "twin":  # issue 56
                b = twin_of(a)
                player = engine_bot(b, side_tools(b), packed, opp_name)
            else:
                player = _opponent(
                    a.vs, packed, opp_name, a.port, w, getattr(a, "before", "")
                )
            # poke_env logs in on its own loop: its event is read, not awaited
            while not player.ps_client.logged_in.is_set():
                await asyncio.sleep(0.2)
            _ready(a, w).write_text("on the server\n", encoding="utf-8")
        else:
            player.update_team(packed)
            set_team = getattr(player, "set_team", None)
            if set_team is not None:  # the engine's own copy of its team
                set_team(packed)
        await player.accept_challenges(bot_name, 1)
        got = getattr(player, "records", None)  # the engine opponents' choices
        if got:
            out = Path(a.out) / run_name(a) / f"opp-part-{w}.jsonl"
            with out.open("a", encoding="utf-8") as f:
                f.write(
                    json.dumps({"k": k, "opp_team": theirs, "decisions": list(got)})
                    + "\n"
                )
            got.clear()


def side_tools(a):  # pragma: no cover - loads the models
    """The engine of the bot's side of a run, with what the run asks for."""
    models = getattr(a, "models", None)
    tools = _tools(models)
    if getattr(a, "training_hidden_usage", None):
        from wpa.hidden_usage import with_training_usage

        tools = with_training_usage(tools, a.training_hidden_usage)
    if getattr(a, "cores", 0):  # the pairs on several cores (Week 19, Task 9)
        tools = with_cores(tools, a.cores, models)
    if getattr(a, "ranker", False):  # the ranker's order (Week 20, Task 5)
        tools = with_ranker(tools, a.format)
    if getattr(a, "whole_sets", None):  # the opponent's sets, whole (issue 81)
        from wpa.whole_sets import with_whole_sets

        tools = with_whole_sets(tools, a.whole_sets)
    if getattr(a, "damage_clues", False):  # read from the damage too (issue 131)
        from wpa.whole_sets import with_clues

        tools = with_clues(tools, a.format)
    if getattr(a, "known_teams", None):  # a team seen before (issue 103)
        from wpa.whole_sets import with_known_teams

        tools = with_known_teams(tools, a.known_teams)
    if getattr(a, "guards", None):  # when a foe will guard (issue 94)
        from wpa.guards import with_guards

        tools = with_guards(tools, a.guards)
    if getattr(a, "duels", False):  # the last two counted (issue 82)
        tools = with_duels(tools)
    if getattr(a, "skip_rare", False):  # next to impossible boards (issue 90)
        tools = without_rare(tools)
    if search_of(a):  # the search of issue 12 (issue 123)
        tools = with_adaptive(tools)
    return tools


def engine_bot(a, tools, packed: str, name: str):  # pragma: no cover
    """The bot of a run, or its twin: the engine with the run's settings."""
    from poke_env.ps_client import AccountConfiguration

    from wpa.bot import EngineBot

    return EngineBot(
        tools,
        packed,
        FMT,
        account_configuration=AccountConfiguration(name, None),
        server_configuration=_server(a.port),
        start_timer_on_battle_start=not a.untimed,
        timed=not a.untimed,
        shortcuts=not a.no_shortcuts,
        value_last=a.value_last,
        ahead=getattr(a, "ahead", 0),
        mega_four=getattr(a, "mega_four", False),
        mix_leads=getattr(a, "mix_leads", False),
        lead_turns=getattr(a, "lead_turns", False),
        two_turns=getattr(a, "two_turns", False),
        fixed_preview=getattr(a, "fixed_preview", None),
        answers=getattr(a, "answers", False),
        bring_for=getattr(a, "bring_for", False),
        log_level=40,
    )


async def _play_bot(
    a, w: int, games, pool, done, out: Path
) -> None:  # pragma: no cover
    import asyncio

    bot_name, opp_name = _names(a.run, w)
    tools = side_tools(a)
    if getattr(a, "book", None):  # Week 21: the book, the sparring taken for a player
        from dataclasses import replace

        from wpa import book as BK

        tools = replace(
            tools,
            hidden=BK.BookStore(
                tools.hidden,
                BK.load(a.book),
                tools.dexes[FMT],
                ["wpabot"],
                as_player=getattr(a, "opponent_is", ""),
            ),
        )
    logs = Path(a.logs) / run_name(a)
    logs.mkdir(parents=True, exist_ok=True)
    bot = None
    for k, (mine, theirs) in games:
        if k in done:
            continue
        packed = pool[mine]["packed"]
        if bot is None:
            bot = engine_bot(a, tools, packed, bot_name)
        else:
            bot.set_team(packed)
        before, start, crashed = set(bot.battles), time.time(), ""
        for _ in range(1200):  # its opponent on the server first (10 minutes)
            if _ready(a, w).exists():
                break
            await asyncio.sleep(0.5)
        try:
            await bot.send_challenges(opp_name, 1)
        except Exception as e:  # kept, and the run goes on
            crashed = repr(e)
        new = [t for t in bot.battles if t not in before]
        tag = new[0] if new else ""
        battle = bot.battles.get(tag)
        lines = bot.lines.get(tag, [])
        quit_ = [x for x in lines if "lost due to inactivity" in x]
        inactive = None
        if quit_:
            inactive = "bot" if bot.username in quit_[0] else "opponent"
        row = {
            "k": k,
            "vs": run_name(a),
            "tag": tag,
            "bot_team": mine,
            "opp_team": theirs,
            "role": battle.player_role if battle else None,
            "won": battle.won if battle else None,
            "turns": battle.turn if battle else 0,
            "seconds": round(time.time() - start, 1),
            "decisions": [d for d in bot.records if d["battle"] == tag],
            "errors": [x for x in lines if x.startswith("|error|")],
            "inactive": inactive,
            "crashed": crashed or ("" if battle and battle.finished else "unfinished"),
        }
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        if battle is not None:
            role = battle.player_role or "p1"
            text = kept_log(lines, role, packed, pool[theirs]["packed"])
            (logs / f"{k:05d}.log").write_text(text, encoding="utf-8")
        won = {True: "won", False: "lost", None: "no result"}[row["won"]]
        print(f"game {k + 1}: {won} in {row['turns']} turns ({row['seconds']:.0f} s)")


def _worker(a, w: int, side: str) -> None:  # pragma: no cover
    import asyncio

    pool = json.loads(Path(a.pool).read_text(encoding="utf-8"))
    if side == "bot" and getattr(a, "old_timers", False):
        # the bot's search with the timers as before 10 Dec, for measuring the
        # change; read where the boards are valued, by its worker processes too
        import os

        os.environ["WPA_OLD_TIMERS"] = "1"
    if a.team:  # one candidate's run (Week 18, Task 5)
        against = a.against - 1 if getattr(a, "against", None) else None
        every = list(
            enumerate(team_games(a.team - 1, len(pool), a.games, against=against))
        )
    else:
        every = list(enumerate(pairings(len(pool), a.games, a.seed)))
    mine = [g for g in every if g[0] % a.workers == w]
    out = Path(a.out) / run_name(a)
    out.mkdir(parents=True, exist_ok=True)
    done = done_games(out)
    if side == "bot":
        asyncio.run(_play_bot(a, w, mine, pool, done, out / f"part-{w}.jsonl"))
    else:
        asyncio.run(_play_opponent(a, w, mine, pool, done))


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="The bot's matches on the local server.")
    p.add_argument("--vs", choices=sorted(OPPONENTS), default="random")
    p.add_argument("--games", type=int, default=200)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--seed", type=int, default=16)
    p.add_argument("--pool", type=Path, default=Path("reports/bot/pool_regmc.json"))
    p.add_argument("--out", type=Path, default=Path("reports/bot"))
    p.add_argument("--logs", type=Path, default=Path("battle_logs_bot"))
    p.add_argument("--summary", action="store_true", help="the results so far")
    p.add_argument(
        "--team",
        type=int,
        default=None,
        help="the bot always plays the pool's team N, 1 to 40 (Week 18, Task 5)",
    )
    p.add_argument(
        "--table",
        action="store_true",
        help="the candidates' win rates, from every --team run so far",
    )
    p.add_argument(
        "--before",
        default="models_v4/regmc_w17_backup",
        help="for --vs before: the folder with the earlier policy.json and "
        "strength.json (Week 18)",
    )
    p.add_argument(
        "--format",
        default="regmc",
        help="the regulation: regmc (the default), regmd, ...",
    )
    p.add_argument(
        "--no-shortcuts",
        action="store_true",
        help="the bot without the move-list shortcuts (Week 17, Task 2)",
    )
    p.add_argument(
        "--ahead",
        type=int,
        default=0,
        help="turns the bot looks further in the endgame (Week 19; 0: off)",
    )
    p.add_argument(
        "--mega-four",
        action="store_true",
        help="team preview: a four with no Mega takes one (Week 19, Task 11)",
    )
    p.add_argument(
        "--mix-leads",
        action="store_true",
        help="team preview: leads within a point of the best mixed (Week 19)",
    )
    p.add_argument(
        "--lead-turns",
        action="store_true",
        help="team preview: leads valued by playing turn 1 (Week 19, Task 11)",
    )
    p.add_argument(
        "--two-turns",
        action="store_true",
        help="the best plays valued over two turns (Week 19, Task 6)",
    )
    p.add_argument(
        "--cores",
        type=int,
        default=0,
        help="the bot's pairs worked out on this many worker processes at once "
        "(Week 19, Task 9; 0: on one core)",
    )
    p.add_argument(
        "--ranker",
        action="store_true",
        help="the bot's search goes the plays in the ranker's order (Week 20, "
        "Task 5; fitted with `python -m wpa.ranker fit`)",
    )
    from wpa import guards, hidden_usage

    hidden_usage.add_switch(p)
    guards.add_switch(p)
    p.add_argument(
        "--whole-sets",
        nargs="?",
        type=Path,
        const=SETS_BOOK,
        default=None,
        metavar="FILE",
        help="the opponent's hidden sets guessed whole, every play counted by the "
        "chance that they can make it (issue 81; built with "
        "`python -m wpa.set_inference build`)",
    )
    p.add_argument(
        "--damage-clues",
        action="store_true",
        help="with --whole-sets: damage and turn order count in the guess at a "
        "hidden set too, such as an Assault Vest or a Choice item (issue 131)",
    )
    p.add_argument(
        "--known-teams",
        nargs="?",
        type=Path,
        const=TEAMS_BOOK,
        default=None,
        metavar="FILE",
        help="with --whole-sets: six Pokemon that another player was seen with "
        "before probably have the same sets (issue 103; built with "
        "`python -m wpa.known_teams build`)",
    )
    p.add_argument(
        "--duels",
        action="store_true",
        help="with one Pokemon left on each side, the win chance counted turn by "
        "turn to the end (issue 82)",
    )
    p.add_argument(
        "--skip-rare",
        action="store_true",
        help="boards less likely than 1 in 100,000 are left out while a turn is "
        "worked out: turns with several spread moves go two to four times faster "
        "(issue 90)",
    )
    p.add_argument(
        "--adaptive",
        action="store_true",
        help="the bot's turn searched by `wpa.adaptive_search`: a short look at many "
        "plays, and the time to those that may be the best (issue 123)",
    )
    p.add_argument(
        "--models",
        default=None,
        metavar="FOLDER",
        help="the bot's models from this folder, as the training writes it, in "
        "place of today's (issue 56: models_md2)",
    )
    p.add_argument(
        "--theirs",
        default="",
        metavar="SWITCHES",
        help="with --vs twin: what the bot's twin has on, written with an equals "
        'sign: --theirs="--whole-sets --duels"; also --models FOLDER and '
        "--skip-rare, --adaptive and --guards (all else is as the bot has it)",
    )
    p.add_argument(
        "--value-last",
        action="store_true",
        help="the bot values rare plays last too (off since 22 Nov)",
    )
    p.add_argument(
        "--untimed",
        action="store_true",
        help="the full advice at every turn, the clock off: to measure its time",
    )
    p.add_argument(
        "--for-resolver-check",
        action="store_true",
        help="pack the kept games for the resolver check (Task 5)",
    )
    p.add_argument(
        "--make-pool",
        type=Path,
        default=None,
        help="make the pool from the popular teams (build/w15/team_pool_raw.json)",
    )
    p.add_argument(
        "--against",
        type=int,
        default=None,
        help="with --team: the opponent plays the pool's team N every game (Week 20)",
    )
    p.add_argument(
        "--old-timers",
        action="store_true",
        help="the bot's search with the timers as before 10 Dec (Week 20: to "
        "measure the Perish Song fix)",
    )
    p.add_argument(
        "--fixed-preview",
        default=None,
        help="the bot's four and leads every game, in Showdown's team order "
        "(Week 20: 1346, the 1st and 3rd lead, the 4th and 6th behind)",
    )
    p.add_argument(
        "--book",
        type=Path,
        default=None,
        help="the opponent book the bot reads (Week 21: with --opponent-is)",
    )
    p.add_argument(
        "--opponent-is",
        default="",
        help="the book's player the sparring account is taken for (Week 21: "
        "SunRainCoach, to test the answers rule against their team)",
    )
    p.add_argument(
        "--answers",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="team preview's answers rule, with --book (Week 21; off since issue 140)",
    )
    p.add_argument(
        "--bring-for",
        action="store_true",
        help="against Regidrago, one of ours it cannot touch behind the leads "
        "(`wpa.bring_for`; off by default)",
    )
    p.add_argument("--run", default=None, help=argparse.SUPPRESS)
    p.add_argument("--side", choices=("bot", "opponent"), help=argparse.SUPPRESS)
    p.add_argument("--worker", type=int, help=argparse.SUPPRESS)
    return p


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    import subprocess

    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    a = parser().parse_args(argv)
    _use_format(a.format)
    if a.make_pool:
        from wpa.spreads import UsageStore
        from wpa.team_sheets import load_dexes

        raw = json.loads(a.make_pool.read_text(encoding="utf-8"))
        usage = UsageStore("usage_stats").for_game(
            f"{FORMAT}-0", f"|t:|{int(time.time())}\n"
        )
        dex = load_dexes(Path("pokemon-showdown"))[FMT]
        a.pool.parent.mkdir(parents=True, exist_ok=True)
        a.pool.write_text(
            json.dumps(make_pool(raw, usage, dex), indent=1), encoding="utf-8"
        )
        print(f"The pool: {len(raw)} teams, in {a.pool}")
        return
    if a.table:
        pool = json.loads(Path(a.pool).read_text(encoding="utf-8"))
        print(round_robin(Path(a.out), pool, a.vs) or "No candidate's games yet.")
        return
    if a.team is not None:
        n = len(json.loads(Path(a.pool).read_text(encoding="utf-8")))
        if not 1 <= a.team <= n:
            raise SystemExit(f"--team must be 1 to {n}")
        if a.against is not None and not 1 <= a.against <= n:
            raise SystemExit(f"--against must be 1 to {n}")
    if a.fixed_preview:
        from wpa.bot import fixed_pick

        try:
            fixed_pick(a.fixed_preview)
        except ValueError as e:
            raise SystemExit(f"--fixed-preview: {e}") from None
    if a.summary:
        folder = Path(a.out) / run_name(a)
        print(summary(rows_of(folder)) or "No games played yet.")
        if note := opponent_note(folder):
            print(note)
        return
    if a.for_resolver_check:
        out = Path(a.out) / a.vs / "resolver"
        shards, sample = pack_for_check(a.logs, a.vs, out)
        n = len(json.loads(sample.read_text(encoding="utf-8"))["games"][FMT])
        print(f"{n} games packed. The check:")
        print(
            f"  python -m wpa.resolver_check --logs {shards} --sample {sample} "
            f"--out-dir {out / 'check'}"
        )
        return
    for side in (a, twin_of(a)):
        if side.models:
            check_models(side.models)
    if a.side:  # one worker's side
        _worker(a, a.worker, a.side)
        return
    check_server(a.port)
    run = a.run or str(int(time.time()) % 100000)
    left = a.games - len(done_games(Path(a.out) / run_name(a)))
    which = f" with the pool's team {a.team}" if a.team else ""
    print(
        f"Playing {left} games{which} against {OPPONENTS[a.vs]} on {a.workers} workers "
        f"(each game a few minutes; a stopped run carries on where it was)."
    )
    base = [sys.executable, "-m", "wpa.matches", *(argv or sys.argv[1:]), "--run", run]
    procs = []
    for w in range(a.workers):
        for side in ("opponent", "bot"):
            procs.append(subprocess.Popen([*base, "--side", side, "--worker", str(w)]))
            time.sleep(1)
    for p in procs:
        p.wait()
    print(summary(rows_of(Path(a.out) / run_name(a))))


if __name__ == "__main__":  # pragma: no cover
    main()
