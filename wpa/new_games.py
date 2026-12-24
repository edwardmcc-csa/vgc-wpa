"""Issue 56: the games downloaded since the corpus (`wpa.fetch_replays`), made
ready to train on beside the corpus, which is never written to.

    python -m wpa.new_games --corpus battle_logs_md --new reports\\md_fresh
        --out data_md2 --hold-from 2026-12-18

Writes, under `--out`:

- `battle_logs\\logs_<format>.json`: the corpus and the new games before the
  held-back days, the shape `wpa.reparse` and `wpa.features` read;
- `held_out\\logs_<format>.json`: the games from `--hold-from` (a UTC day) on,
  for comparing the current and the retrained models. A best-of-three set
  that runs into those days is held back whole; a held-back game whose set
  has a game in the corpus is left out, since the current models learnt from
  that set;
- `held_out\\new_pairing.json`: the held-back games whose exact team pairing
  is in neither the corpus nor the new games kept. DEFINITIONS section 13
  never tests on a pairing that was trained on, so the comparison counts
  these; the others can only be reported beside them;
- `counts.json`: how many of each, and why games were left out.

The held-back games are not put in the split file: they are a fourth group
that no model and no choice of settings may use."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from wpa.formats import UnknownFormatError, format_of

_SET = re.compile(r'href="/game-bestof\d+-([a-z0-9-]+)"')
_POKE = re.compile(r"^\|poke\|(p[12])\|([^,|\n]*)", re.M)


@dataclass
class Intake:
    keep: dict[str, list] = field(default_factory=dict)  # {tag: [time, log]}
    held: dict[str, list] = field(default_factory=dict)
    left_out: Counter = field(default_factory=Counter)  # why -> games


def cutoff(day: str) -> int:
    """The first second of a UTC day, 'YYYY-MM-DD'."""
    at = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return int(at.timestamp())


def set_of(log: str) -> str | None:
    """The best-of-three set a game belongs to, from its own link."""
    m = _SET.search(log)
    return m.group(1) if m else None


def pairing(log: str) -> tuple:
    """The two six-species teams, whichever side each sat on."""
    teams: dict[str, list[str]] = {"p1": [], "p2": []}
    for role, species in _POKE.findall(log):
        teams[role].append(species)
    return tuple(sorted(tuple(sorted(t)) for t in teams.values()))


def intake(
    new: Iterable[Mapping],
    corpus: Collection[str],
    hold_from: int,
    corpus_sets: Collection[str] = (),
) -> Intake:
    """The downloaded games to keep and to hold back, each once, and why the
    rest were left out. `new`: {"id", "uploadtime", "log"} records."""
    got = Intake()
    fresh: dict[str, list] = {}
    for r in new:
        tag, log = r["id"], r["log"]
        if tag in corpus or tag in fresh:
            got.left_out["already there"] += 1
            continue
        try:
            format_of(tag)
        except UnknownFormatError:
            got.left_out["a name the repo cannot read"] += 1
            continue
        if log.count("|showteam|") < 2:
            got.left_out["no two team sheets"] += 1
            continue
        fresh[tag] = [int(r["uploadtime"]), log]
    sets = {tag: set_of(log) for tag, (_when, log) in fresh.items()}
    late = {
        sets[tag] or tag for tag, (when, _log) in fresh.items() if when >= hold_from
    }
    for tag, game in fresh.items():
        if (sets[tag] or tag) not in late:
            got.keep[tag] = game
        elif sets[tag] in corpus_sets:
            got.left_out["held-back day, but its set is in the corpus"] += 1
        else:
            got.held[tag] = game
    return got


def unseen(held: Mapping[str, Sequence], *trained: Mapping[str, Sequence]) -> list[str]:
    """The held-back games whose team pairing is in none of `trained`."""
    known = {pairing(log) for games in trained for _when, log in games.values()}
    return sorted(t for t, (_when, log) in held.items() if pairing(log) not in known)


def _records(folder: Path, left_out: Counter) -> Iterable[dict]:
    """The downloader's lines, one log file after another; a line cut off by
    a stopped download is counted and left out."""
    for path in sorted(folder.glob("logs_*.jsonl")):
        with path.open(encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    yield json.loads(line)
                except ValueError:
                    left_out["a cut line"] += 1


def _write(folder: Path, games: Mapping[str, Sequence]) -> None:
    """`logs_<name>.json` for each log name, newest first."""
    folder.mkdir(parents=True, exist_ok=True)
    by_name: dict[str, dict] = {}
    for tag, game in sorted(games.items(), key=lambda x: (-x[1][0], x[0])):
        by_name.setdefault(tag.split("-")[0], {})[tag] = game
    for name, data in by_name.items():
        text = json.dumps(data, ensure_ascii=False)
        (folder / f"logs_{name}.json").write_text(text, encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--corpus", type=Path, required=True, help="only read")
    p.add_argument("--new", type=Path, required=True, help="the download's folder")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--hold-from", required=True, help="a UTC day, YYYY-MM-DD")
    a = p.parse_args(argv)
    if a.out.resolve() in (a.corpus.resolve(), a.new.resolve()):
        raise SystemExit("--out must not be the corpus or the download's folder")

    corpus: dict[str, list] = {}
    for path in sorted(a.corpus.glob("logs_*.json")):
        corpus.update(json.loads(path.read_text(encoding="utf-8")))
    if not corpus:
        raise SystemExit(f"no games in {a.corpus} (logs_*.json)")
    corpus_sets = {s for _when, log in corpus.values() if (s := set_of(log))}
    cut: Counter = Counter()
    got = intake(_records(a.new, cut), corpus, cutoff(a.hold_from), corpus_sets)
    got.left_out.update(cut)
    clean = unseen(got.held, corpus, got.keep)

    _write(a.out / "battle_logs", {**corpus, **got.keep})
    _write(a.out / "held_out", got.held)
    listed = a.out / "held_out" / "new_pairing.json"
    listed.write_text(json.dumps(clean), encoding="utf-8")
    counts = {
        "corpus": len(corpus),
        "kept": len(got.keep),
        "held_out": len(got.held),
        "held_out_new_pairing": len(clean),
        "hold_from": a.hold_from,
        "left_out": dict(got.left_out),
    }
    text = json.dumps(counts, indent=1)
    (a.out / "counts.json").write_text(text, encoding="utf-8")
    print(f"corpus {len(corpus):,} games, new games kept {len(got.keep):,}")
    print(
        f"held back from {a.hold_from}: {len(got.held):,}, of them "
        f"{len(clean):,} with a team pairing not trained on"
    )
    for why, n in got.left_out.most_common():
        print(f"left out, {why}: {n:,}")


if __name__ == "__main__":  # pragma: no cover
    main()
