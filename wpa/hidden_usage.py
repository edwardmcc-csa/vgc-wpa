"""Issue 98: current-season marginal hidden-set statistics from training only.

The artifact is separate from usage_stats: no stat points, model inputs,
player identities or replay logs. The old store supplies only families the
training sheet sample did not cover.

Each player's team counts once, in the numbers and in the check: a few players
have hundreds of games with the same six Pokemon, and counted by the game their
sets passed for what everybody plays.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from wpa import hidden as H
from wpa.formats import format_of
from wpa.team_sheets import Dex, SheetMon, sheets_from_log

DEFAULT = Path("reports/hidden_usage_regmd.json")
FORMAT = "regmd"
SCHEMA = 2  # 2: each player's team counted once


def add_switch(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--training-hidden-usage",
        nargs="?",
        type=Path,
        const=DEFAULT,
        default=None,
        metavar="FILE",
        help="guess hidden Reg M-D sets with training-only statistics (issue 98); "
        "does not change the win model's usage statistics",
    )


def split_games(logs: Path, splits: Path, split: str) -> Iterable[tuple[str, str]]:
    """Read only the requested partition's M-D games into the estimator.

    Shards contain all partitions. Check the tag against the explicit split
    before touching its sheet or battle events; never infer a split from dates.
    """
    if split not in ("train", "validation"):
        raise ValueError("test split is never used for hidden usage")
    where = json.loads(splits.read_text(encoding="utf-8"))["games"]
    if not isinstance(where, dict) or not where:
        raise ValueError("splits must contain a nonempty games mapping")
    paths = sorted(logs.glob("part-*.jsonl.gz"))
    if not paths:
        raise ValueError(f"no split log shards in {logs}")
    seen = set()
    for path in paths:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                tag = row["tag"]
                if where.get(tag) != split or format_of(tag) != FORMAT:
                    continue
                if tag in seen:
                    raise ValueError(f"duplicate {split} game in shards")
                seen.add(tag)
                yield tag, row["log"]


def form(mon: SheetMon, dex: Dex) -> str:
    """A Mega stone's species gets its own count even if it never evolved."""
    return next(
        (
            mega
            for stone, mega in H.megas_of(dex).get(mon.species, ())
            if stone == mon.item
        ),
        mon.species,
    )


def players_of(log: str) -> dict[str, str]:
    """Side -> player, as the log names them. Only compared, never written."""
    out: dict[str, str] = {}
    for line in log.splitlines():
        p = line.split("|")
        if len(p) > 3 and p[1] == "player" and p[3].strip():
            out.setdefault(p[2], p[3].strip().lower())
    return out


class Once:
    """Which sides of a game show a team that wasn't counted yet: a player with the
    same six Pokemon counts the first time only."""

    def __init__(self) -> None:
        self.seen: set[tuple[str, frozenset[str]]] = set()
        self.teams = self.repeats = 0

    def new(self, log: str, sheets: Mapping[str, Sequence[SheetMon]]) -> set[str]:
        names, out = players_of(log), set()
        for side, mons in sheets.items():
            who = names.get(side)
            key = (who or "", frozenset(m.species for m in mons))
            if who and key in self.seen:
                self.repeats += 1
                continue
            self.seen.add(key)
            self.teams += 1
            out.add(side)
        return out


def build(logs: Path, splits: Path, dex: Dex) -> dict:
    data: dict[str, dict] = {}
    read = games = slots = incomplete = 0
    once = Once()
    for _tag, log in split_games(logs, splits, "train"):
        read += 1
        sheets = sheets_from_log(log)
        if set(sheets) != {"p1", "p2"} or not all(sheets.values()):
            continue
        games += 1
        fresh = once.new(log, sheets)
        for side, mons in sheets.items():
            if side not in fresh:
                continue
            for mon in mons:
                if not mon.species or not mon.ability or len(set(mon.moves)) != 4:
                    incomplete += 1
                    continue
                slots += 1
                counts = data.setdefault(
                    form(mon, dex),
                    {
                        "Raw count": 0,
                        "Items": Counter(),
                        "Moves": Counter(),
                        "Abilities": Counter(),
                        "Pre-Mega abilities": True,
                    },
                )
                counts["Raw count"] += 1
                counts["Items"][mon.item or "nothing"] += 1
                counts["Moves"].update(mon.moves)
                # Count the ability shown on the pre-Mega team sheet, once
                # per sheet slot. _ability already handles the Mega variant.
                counts["Abilities"][mon.ability] += 1
    if not slots:
        raise ValueError("no complete training sheet slots; refusing empty statistics")
    return {
        "schema": SCHEMA,
        "format": FORMAT,
        "split": "train",
        "split_sha256": hashlib.sha256(splits.read_bytes()).hexdigest(),
        "games_read": read,
        "games": games,
        "teams": once.teams,
        "repeats": once.repeats,
        "slots": slots,
        "incomplete_slots": incomplete,
        "data": data,
    }


def write(data: Mapping, path: Path) -> None:
    path = Path(path)
    if "usage_stats" in path.resolve().parts:
        raise ValueError("hidden usage must not be written inside usage_stats")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Atomic replacement so a stopped build cannot leave a partial artifact.
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
    temp.replace(path)


def load(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") == 1:
        raise ValueError(
            f"{path} counts every game, not each player's team once: build it again "
            "with python -m wpa.hidden_usage build"
        )
    if (
        data.get("schema") != SCHEMA
        or data.get("format") != FORMAT
        or data.get("split") != "train"
        or not data.get("data")
        or not data.get("games")
    ):
        raise ValueError("not a nonempty Reg M-D training hidden-usage artifact")
    for entry in data["data"].values():
        count = entry["Raw count"]
        if (
            count <= 0
            or sum(entry["Abilities"].values()) != count
            or sum(entry["Items"].values()) != count
            or sum(entry["Moves"].values()) != 4 * count
            or "Spreads" in entry
        ):
            raise ValueError("invalid hidden-usage counts")
    return data


class TrainingSetStore:
    """Overlay current statistics for M-D only, on the hidden-set store.

    A trained family replaces the entire old family (including Mega variants
    not observed). Otherwise the old usage counts dwarf unweighted training
    counts and spuriously win the variant selection. Never merge stale items
    into a trained species.
    """

    def __init__(self, base, path: Path, dex: Dex) -> None:
        self.base = base
        artifact = load(path)
        self.sets = H.set_usages(artifact["data"])
        self.games = artifact["games"]
        self.covered = set(self.sets)
        for species, stones in H.megas_of(dex).items():
            family = {species, *(mega for _stone, mega in stones)}
            if family & self.covered:
                self.covered.update(family)
        self._cache: dict[int, tuple[Mapping, dict]] = {}

    def for_game(self, tag: str, log: str):
        if format_of(tag) != FORMAT:
            return self.base.for_game(tag, log)
        if isinstance(self.base, H.SetStore):  # its notice is about the gaps only
            base = self.base.for_game(tag, log, gaps_only=True)
        else:
            base = self.base.for_game(tag, log)
        key = id(base)
        if key not in self._cache:
            if len(self._cache) >= 8:
                self._cache.clear()
            combined = {sp: u for sp, u in base.items() if sp not in self.covered}
            self._cache[key] = (base, {**combined, **self.sets})
        return self._cache[key][1]


def with_training_usage(tools, path: Path):
    """Only the hidden store changes. An open-sheet engine remains open-sheet."""
    if tools.hidden is None:
        return tools
    hidden = TrainingSetStore(tools.hidden, path, tools.dexes[FORMAT])
    print(
        f"Hidden Reg M-D usage: {hidden.games} training games, "
        f"{len(hidden.sets)} Pokemon/forms ({path}); "
        "old usage only for missing families"
    )
    return replace(tools, hidden=hidden)


def _probability(mon: SheetMon, item: str, sets, dex: Dex) -> float:
    return dict(H._items(H._variant(mon, sets, dex))).get(item, 0.0)


def _rate(n, total):
    return n / total if total else None


def evaluate(
    games: Iterable[tuple[str, str]], stores: Mapping, dex: Dex, table, turns=None
) -> dict:
    """Score held-out decisions without feeding their answers into a guess.

    If all four brought are known, count only those four; otherwise count all
    possible surviving sheet slots and report how often that occurs. The
    full log selects the scoring population only; the guess gets public facts
    at the decision. Report probabilities before item-clause assignment.
    Each player's team is guessed at in its first game only, unless `turns` are named.
    """
    from wpa.advise import up_to_turn
    from wpa.bring import brought_from_log
    from wpa.decisions import build_game
    from wpa.features import public_sheet
    from wpa.replay import ReplayError

    counts: dict[str, dict[str, float]] = {name: defaultdict(float) for name in stores}
    seen = set()
    games_read = positions = uncertain = 0
    once = Once()
    requested = None if turns is None else set(turns)
    by_tag: dict[str, set[int]] = defaultdict(set)
    for tag, turn, _role in requested or ():
        by_tag[tag].add(turn)
    for tag, log in games:
        if requested is not None and tag not in by_tag:
            continue
        sheets = sheets_from_log(log)
        if set(sheets) != {"p1", "p2"}:
            continue
        fresh = once.new(log, sheets) if requested is None else set(sheets)
        if not fresh:
            continue
        brought = brought_from_log(log)
        sources = {name: store.for_game(tag, log) for name, store in stores.items()}
        games_read += 1
        # At team preview only: raw item share among non-Mega sheet slots.
        for side in fresh:
            for mon in sheets[side]:
                if form(mon, dex) != mon.species:
                    continue
                for name, sets in sources.items():
                    own = H.own_set(mon.species, sets, dex)
                    p = own.items.get(mon.item, 0.0) if own else 0.0
                    counts[name]["rare_total"] += 1
                    counts[name]["rare"] += p < 0.005
        # Match live advice: parse the log only through the chosen turn.
        # The actual four are used solely to select scored slots, not to guess.
        requested_turns = (
            sorted(by_tag[tag])
            if requested is not None
            else [
                int(line.split("|")[2])
                for line in log.splitlines()
                if line.startswith("|turn|")
            ]
        )
        for turn in requested_turns:
            try:
                prefix = up_to_turn(log, turn)
            except ReplayError:
                continue
            game = build_game(prefix, table)
            for role, states in game.states.items():
                other = "p2" if role == "p1" else "p1"
                if other not in fresh:
                    continue
                known = brought.get(other, set())
                key = (tag, turn, role)
                if requested is not None and key not in requested:
                    continue
                state = next(
                    (
                        s
                        for s in reversed(states)
                        if s["moment"] == "turn_start" and s["turn"] == turn
                    ),
                    None,
                )
                if state is None or key in seen:
                    continue
                seen.add(key)
                positions += 1
                uncertain += len(known) != 4
                side = state["opp_pokemon"]
                public = public_sheet(sheets[other], side)
                for name, sets in sources.items():
                    c = counts[name]
                    guessed = H.belief_sheet(public, sets, dex)
                    for i, (real, shown, guess, board) in enumerate(
                        zip(sheets[other], public, guessed, side)
                    ):
                        if board["fainted"] or (len(known) == 4 and i not in known):
                            continue
                        if not shown.item:
                            c["item_total"] += 1
                            c["item_right"] += guess.item == real.item
                            c["real_item_probability_sum"] += _probability(
                                shown, real.item, sets, dex
                            )
                            if real.item == "assaultvest":
                                c["av_total"] += 1
                                c["av_missed"] += guess.item != real.item
                        if not shown.ability:
                            c["ability_total"] += 1
                            c["ability_right"] += guess.ability == real.ability
                        unknown = set(real.moves) - set(shown.moves)
                        c["moves_total"] += len(unknown)
                        c["moves_right"] += len(unknown & set(guess.moves))
    if requested is not None and seen != requested:
        raise ValueError(f"{len(requested - seen)} requested turns not in validation")
    if not positions:
        raise ValueError("no validation decision points")
    result = {}
    for name, c in counts.items():
        result[name] = {
            **dict(c),
            "rare_item_rate": _rate(c["rare"], c["rare_total"]),
            "item_accuracy": _rate(c["item_right"], c["item_total"]),
            "av_miss_rate": _rate(c["av_missed"], c["av_total"]),
            "move_accuracy": _rate(c["moves_right"], c["moves_total"]),
            "ability_accuracy": _rate(c["ability_right"], c["ability_total"]),
            "mean_real_item_probability": _rate(
                c["real_item_probability_sum"], c["item_total"]
            ),
        }
    return {
        "games": games_read,
        "teams": once.teams,
        "repeats": once.repeats,
        "positions": positions,
        "positions_with_incomplete_brought": uncertain,
        "scores": result,
    }


def main(argv: Sequence[str] | None = None) -> None:
    from wpa.durations import FORMAT_MODS, load_all, showdown_for
    from wpa.team_sheets import load_dex

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("what", choices=("build", "check", "build-check"))
    p.add_argument("--logs", type=Path, default=Path("data_md2/logs"))
    p.add_argument("--splits", type=Path, default=Path("data_md2/splits.json"))
    p.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    p.add_argument("--usage", type=Path, default=Path("usage_stats"))
    p.add_argument("--file", type=Path, default=DEFAULT)
    p.add_argument(
        "--report", type=Path, default=Path("reports/hidden_usage_check.json")
    )
    p.add_argument(
        "--turns", type=Path, help="optional validation tag/turn/role manifest"
    )
    a = p.parse_args(argv)
    dex = load_dex(showdown_for(FORMAT, a.showdown), FORMAT_MODS[FORMAT])
    if a.what in ("build", "build-check"):
        data = build(a.logs, a.splits, dex)
        write(data, a.file)
        print(
            f"{data['games_read']} training games read; {data['games']} with sheets; "
            f"{data['teams']} teams counted once each ({data['repeats']} repeats); "
            f"{data['slots']} complete sheet slots; {len(data['data'])} Pokemon/forms; "
            f"{data['incomplete_slots']} incomplete slots skipped. Saved {a.file}"
        )
    if a.what in ("check", "build-check"):
        artifact = load(a.file)
        if (
            artifact["split_sha256"]
            != hashlib.sha256(a.splits.read_bytes()).hexdigest()
        ):
            raise ValueError(
                "validation split differs from the training artifact's split"
            )
        turns = None
        if a.turns:
            rows = json.loads(a.turns.read_text(encoding="utf-8"))
            turns = [(r["tag"], r["turn"], r["role"]) for r in rows]
            if len(turns) != len(set(turns)) or not turns:
                raise ValueError("turn manifest must be nonempty with unique positions")
        base = H.SetStore(a.usage)
        fresh = TrainingSetStore(base, a.file, dex)
        report = evaluate(
            split_games(a.logs, a.splits, "validation"),
            {"old": base, "training": fresh},
            dex,
            load_all(a.showdown)[FORMAT],
            turns,
        )
        scores = report["scores"]
        old, new = scores["old"], scores["training"]

        def at_most(field, target):
            return new[field] is not None and new[field] <= target

        def at_least(field, target):
            return (
                new[field] is not None and target is not None and new[field] >= target
            )

        report["gates"] = {
            "rare_item_rate_at_most_5pct": at_most("rare_item_rate", 0.05),
            "item_accuracy_at_least_65pct": at_least("item_accuracy", 0.65),
            "av_miss_rate_at_most_20pct": at_most("av_miss_rate", 0.2),
            "moves_no_worse": at_least("move_accuracy", old["move_accuracy"]),
            "abilities_no_worse": at_least("ability_accuracy", old["ability_accuracy"]),
            "at_least_530_positions": report["positions"] >= 530,
        }
        report["gates_pass"] = all(report["gates"].values())
        report["explicit_manifest"] = a.turns is not None
        if a.report.resolve() == a.file.resolve():
            raise ValueError("--report must be separate from the statistics file")
        write(report, a.report)
        print(json.dumps(report, indent=2))
        if not report["gates_pass"]:
            raise SystemExit("Validation thresholds not met; keep the switch off.")


if __name__ == "__main__":
    main()
