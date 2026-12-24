"""Issue 56: are the models trained on the newer games better than the present ones?

    python -m wpa.compare_models prepare --data data_md2 --out data_md2\\compare
    python -m wpa.compare_models report --out reports\\retrain_regmd

Both sets of models answer the same questions about the same games, and every answer
is paired: the difference is taken row by row, and its 95% interval draws whole sets,
since the turns of one set are not separate evidence. Two groups of games are used,
and neither is the test split:

- **validation**: the validation games of the new split. Neither set was fitted on
  them, but the new win model stopped its training by them, which favours it a little.
- **hold-out**: the games of the days held back (`wpa.new_games`), of those only the
  ones whose pair of teams was never trained on (DEFINITIONS section 13). Nothing was
  chosen by them, so this is the fairer of the two.

The rule is the ticket's: the new models are recommended when the win model is better
on both groups, in Brier score and in log loss, with the whole interval on the good
side, and no measure over all games is worse with its whole interval on the bad side.
Turns and ratings are reported beside it and decide nothing. The product owner decides.

`training\\retrain_regmd.cmd` runs everything. Nothing here writes to the present
models."""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

FMT = "regmd"
GROUPS = "ABCDEFGHIJ"
TURNS = (("turn 1", 1, 1), ("turns 2-3", 2, 3), ("turns 4-6", 4, 6), ("turn 7+", 7, 99))
RATED = (("1300+", 1300), ("1500+", 1500))
PARTS = ("validation", "hold-out")
FEW = 30
HIGHER = {"log chance", "likeliest right"}  # more is better; for the rest, less

Choice = tuple[Sequence[float], int]  # the chance of every option, and the one chosen


# --------------------------------------------------------------------------
# Two answers to the same question
# --------------------------------------------------------------------------


def losses(p: Any, y: Any) -> dict[str, np.ndarray]:
    """What each row costs: the squared error, and the log loss."""
    p = np.clip(np.asarray(p, dtype=np.float64), 1e-6, 1 - 1e-6)
    y = np.asarray(y, dtype=np.float64)
    return {
        "brier": (p - y) ** 2,
        "log loss": -(y * np.log(p) + (1 - y) * np.log(1 - p)),
    }


def _by_set(values: np.ndarray, unit: Any) -> tuple[np.ndarray, np.ndarray]:
    _names, where = np.unique(np.asarray(unit), return_inverse=True)
    n = int(where.max()) + 1 if len(where) else 0
    return np.bincount(where, values, n), np.bincount(where, minlength=n)


def _draws(n: int, draws: int, seed: int) -> Iterable[np.ndarray]:
    """How often each of `n` sets is drawn, `draws` times over."""
    rng = np.random.default_rng(seed)
    for _ in range(draws):
        yield np.bincount(rng.integers(0, n, n), minlength=n)


def difference(
    diff: np.ndarray, unit: Any, draws: int = 1000, seed: int = 0
) -> dict[str, Any]:
    """The mean of a paired difference, with a 95% interval that draws whole sets."""
    sums, counts = _by_set(np.asarray(diff, dtype=np.float64), unit)
    if not len(sums):
        return {"difference": 0.0, "low": 0.0, "high": 0.0, "sets": 0, "rows": 0}
    boot = [float(w @ sums) / float(w @ counts) for w in _draws(len(sums), draws, seed)]
    return {
        "difference": float(np.mean(diff)),
        "low": float(np.percentile(boot, 2.5)),
        "high": float(np.percentile(boot, 97.5)),
        "sets": len(sums),
        "rows": int(counts.sum()),
    }


def says(d: Mapping[str, float], higher: bool = False) -> str:
    """Better or worse only with the whole interval on one side of zero. An interval
    from a handful of sets means nothing."""
    if d.get("sets", FEW) < FEW:
        return "too few sets"
    if d["low"] > 0:
        return "better" if higher else "worse"
    if d["high"] < 0:
        return "worse" if higher else "better"
    return "not told apart"


def _measure(new: np.ndarray, old: np.ndarray, unit: Any, name: str) -> dict[str, Any]:
    d = difference(new - old, unit)
    return {
        "new": float(np.mean(new)),
        "old": float(np.mean(old)),
        **d,
        "says": says(d, name in HIGHER),
    }


def _gap(p: np.ndarray, y: np.ndarray, w: np.ndarray, bins: int = 10) -> float:
    """How far what it says is from what happens, over ten equal steps of chance."""
    at = np.minimum((p * bins).astype(int), bins - 1)
    off = np.abs(np.bincount(at, (p - y) * w, bins))
    return float(off.sum() / w.sum())


def calibration(p: Any, q: Any, y: Any, unit: Any, draws: int = 300) -> dict[str, Any]:
    p, q, y = (np.asarray(v, dtype=np.float64) for v in (p, q, y))
    _names, where = np.unique(np.asarray(unit), return_inverse=True)
    n = int(where.max()) + 1
    boot = []
    for drawn in _draws(n, draws, 0):
        w = drawn[where].astype(np.float64)
        boot.append(_gap(p, y, w) - _gap(q, y, w))
    one = np.ones(len(y))
    new, old = _gap(p, y, one), _gap(q, y, one)
    d = {
        "difference": new - old,
        "low": float(np.percentile(boot, 2.5)),
        "high": float(np.percentile(boot, 97.5)),
        "sets": n,
        "rows": len(y),
    }
    return {"new": new, "old": old, **d, "says": says(d)}


def win_model(
    new: Any, old: Any, y: Any, unit: Any, turn: Any, rating: Any
) -> dict[str, dict[str, dict]]:
    """The two win models: over all rows, by turn, and for higher rated games. A
    rating of 0 means that the log shows none."""
    new, old, y, unit = (np.asarray(v) for v in (new, old, y, unit))
    turn, rating = np.asarray(turn), np.asarray(rating)
    groups = {"all": np.ones(len(y), dtype=bool)}
    groups |= {name: (turn >= a) & (turn <= b) for name, a, b in TURNS}
    groups |= {name: rating >= least for name, least in RATED}
    a, b = losses(new, y), losses(old, y)
    out: dict[str, dict[str, dict]] = {}
    for name, rows in groups.items():
        if rows.any():
            out[name] = {k: _measure(a[k][rows], b[k][rows], unit[rows], k) for k in a}
    out["all"]["calibration"] = calibration(new, old, y, unit)
    return out


def choices(
    new: Sequence[Choice], old: Sequence[Choice], unit: Sequence[str]
) -> dict[str, dict]:
    """Two models of what players choose, on the same choices: the log of the chance
    given to what was chosen, and how often the likeliest option was chosen."""
    if len(new) != len(old) or len(new) != len(unit):
        raise ValueError("not the same choices")
    rows: dict[str, tuple[list, list]] = {k: ([], []) for k in sorted(HIGHER)}
    for (p, c), (q, d) in zip(new, old):
        if c != d or len(p) != len(q):
            raise ValueError("not the same choices")
        for side, chances in enumerate((p, q)):
            chances = np.asarray(chances, dtype=np.float64)
            rows["log chance"][side].append(math.log(max(float(chances[c]), 1e-12)))
            rows["likeliest right"][side].append(float(np.argmax(chances) == c))
    return {
        k: _measure(np.array(a), np.array(b), np.array(unit), k)
        for k, (a, b) in rows.items()
    }


# --------------------------------------------------------------------------
# The rule
# --------------------------------------------------------------------------


def verdict(parts: Mapping[str, Mapping[str, Mapping[str, Mapping]]]) -> dict[str, Any]:
    """The ticket's rule over `{part: {model: {group: {measure: result}}}}`."""
    why = []
    for part, models in parts.items():
        win = models["win model"]["all"]
        short = [k for k in ("brier", "log loss") if win[k]["says"] != "better"]
        if short:
            why.append(
                f"{part}: the win model isn't clearly better ({', '.join(short)})"
            )
        for model, groups in models.items():
            bad = [
                k
                for k, m in groups["all"].items()
                if m["says"] == "worse"
                and not (model == "win model" and k in ("brier", "log loss"))
            ]
            why += [f"{part}, {model}, all: {k}" for k in bad]
    return {"recommend": not why, "why": why}


def in_words(result: Mapping[str, Any]) -> str:
    v = result["verdict"]
    lines = [
        "The new models are better by the ticket's rule."
        if v["recommend"]
        else "The new models do NOT pass the ticket's rule:",
        *(f"  - {w}" for w in v["why"]),
        "The product owner decides. The present models have not been changed.",
        "",
        "Each line: new, present, the difference with its 95% interval (whole sets",
        "drawn), and what that says of the new models.",
    ]
    for part, models in result["parts"].items():
        lines += ["", f"=== {part} ==="]
        for model, groups in models.items():
            for group, measures in groups.items():
                some = next(iter(measures.values()))
                lines.append(
                    f"{model}, {group} ({some['rows']:,} rows, {some['sets']:,} sets)"
                )
                for name, m in measures.items():
                    label = "Brier score" if name == "brier" else name
                    lines.append(
                        f"  {label:16} {m['new']:8.4f} {m['old']:8.4f}   "
                        f"{m['difference']:+.4f} ({m['low']:+.4f} to {m['high']:+.4f})"
                        f"  {m['says']}"
                    )
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# The held-back games, put where the feature builder can read them
# --------------------------------------------------------------------------


def prepare(data: Path, out: Path, shards: int = 16) -> dict[str, int]:
    """Two folders of games to compare on, each in shards with a split file that calls
    them all validation, only for building their features:

    - `held`: the held-back games with a pair of teams nobody trained on. They stay
      out of the split file that models learn from.
    - `val`: the validation games of the new split. Test games are never copied."""
    from wpa.features import split_logs_into_shards
    from wpa.formats import format_of
    from wpa.policy_data import _iter_logs

    held = data / "held_out"
    fresh = json.loads((held / "new_pairing.json").read_text(encoding="utf-8"))
    known = json.loads((data / "splits.json").read_text(encoding="utf-8"))["games"]
    both = [t for t in fresh if t in known]
    if both:
        is_ = "game is" if len(both) == 1 else "games are"
        raise ValueError(f"{len(both)} held-back {is_} in the split file")

    def held_games() -> Iterable[tuple[str, str]]:
        for f in sorted(held.glob("logs_*.json")):
            for tag, (_when, log) in json.loads(f.read_text(encoding="utf-8")).items():
                yield tag, log

    def write(name: str, games: Iterable, keep: dict[str, str]) -> dict[str, int]:
        got = split_logs_into_shards(games, keep, out / name / "logs", shards)
        text = json.dumps({"games": keep})
        (out / name / "splits.json").write_text(text, encoding="utf-8")
        return got

    first = write("held", held_games(), dict.fromkeys(fresh, "validation"))
    mine = [t for t, s in known.items() if s == "validation" and format_of(t) == FMT]
    second = write("val", _iter_logs(data / "logs"), dict.fromkeys(mine, "validation"))
    return {
        "hold-out": first["games"],
        "validation": second["games"],
        "a pairing that was trained on": first["unassigned"],
    }


# --------------------------------------------------------------------------
# The whole comparison
# --------------------------------------------------------------------------


def _ratings(logs: Path, tags: set[str]) -> dict[str, int]:
    from wpa.policy_data import _iter_logs
    from wpa.ratings import game_rating, ratings_from_log

    return {
        tag: game_rating(ratings_from_log(log)) or 0
        for tag, log in _iter_logs(logs)
        if tag in tags
    }


def _win(
    folders: tuple[Path, Path], load: Sequence[Callable], ratings: Mapping[str, int]
) -> dict[str, dict[str, dict]]:  # pragma: no cover - needs built features
    """`folders`, `load`: the new models' first. Each reads the features built with its
    own bring model, as it does in a game."""
    from wpa.evaluate import aligned, load_table, select

    tables = [select(load_table(f, FMT, "validation"), GROUPS) for f in folders]
    at = aligned(tables[0], tables[1])
    p, q = (
        np.asarray(model(list(t.columns)).predict(t.X[i]), dtype=np.float64)
        for model, t, i in zip(load, tables, at)
    )
    t, i = tables[0], at[0]
    rating = np.array([ratings.get(str(tag), 0) for tag in t.tag[i]])
    return win_model(p, q, t.y[i], t.unit[i], t.turn[i], rating)


def _others(
    logs: Path, splits: Path, new: Path, old: Path, a: argparse.Namespace
) -> dict[str, dict[str, dict]]:  # pragma: no cover - needs built models
    """The bring, lead, choice and forced-switch models on the same games."""
    from wpa import corpus_checks as K
    from wpa.bring import BringModel, set_chances
    from wpa.bring import examples_from_logs as bring_examples
    from wpa.damage import Calc, for_format
    from wpa.features import unit_of
    from wpa.formats import format_of
    from wpa.lead_model import LeadModel, groups_for
    from wpa.lead_model import examples_from_logs as lead_examples
    from wpa.policy import PolicyModel
    from wpa.policy_data import _iter_logs, examples_for_game
    from wpa.replace_model import ReplaceModel
    from wpa.replace_model import examples_for_game as replace_examples
    from wpa.spreads import UsageStore

    where = json.loads(splits.read_text(encoding="utf-8"))["games"]
    mine = {t for t, s in where.items() if s == "validation" and format_of(t) == FMT}
    games = [(t, log) for t, log in _iter_logs(logs) if t in mine]
    brings = [BringModel.load(d / "bring.json") for d in (new, old)]
    leads = [LeadModel.load(d / "leads.json") for d in (new, old)]
    policies = [PolicyModel.load(d / "policy.json") for d in (new, old)]
    replaces = [ReplaceModel.load(d / "replace.json") for d in (new, old)]
    dex, table, moves = K._choice_tools(a)
    store = UsageStore(a.usage)
    kinds = ("bring", "leads", "choices", "forced switches")
    got: dict[str, tuple[list, list]] = {k: ([], []) for k in kinds}
    unit: dict[str, list[str]] = {k: [] for k in kinds}
    # the choice models are slow to ask: the same games for both, at most this many
    few = {t for t, _log in games[:: max(1, len(games) // a.choice_games)]}
    with Calc() as base:
        calc = for_format(base, FMT)
        for tag, log in games:
            u = unit_of(tag, log)[0]
            one = {tag: "validation"}
            sides = bring_examples([(tag, log)], one).get("validation", [])
            for ex in sides:
                for m, out in zip(brings, got["bring"]):
                    sets = set_chances(m.odds(ex.format, ex.sheet, ex.prev), ())
                    order = sorted(sets, key=lambda s: tuple(sorted(s)))
                    out.append(([sets[s] for s in order], order.index(ex.brought)))
                unit["bring"].append(u)
            lx = lead_examples([(tag, log)], one).get("validation", [])
            for m, out in zip(leads, got["leads"]):
                out += [(m.chances_x(X), c) for X, c in groups_for(lx, m.rates)]
            unit["leads"] += [u] * len(lx)
            if tag not in few:
                continue
            asked = []
            for m, b in zip(policies, brings):
                rows = examples_for_game(
                    tag, log, FMT, dex, moves, table, calc, store, b, m.rates[FMT]
                )
                asked.append([(m.chances(X), c) for X, c in rows])
            sent = [
                [
                    (m.chances(X), c)
                    for X, c in replace_examples(
                        tag, log, FMT, dex, table, calc, store, b
                    )
                ]
                for m, b in zip(replaces, brings)
            ]
            for kind, pair in (("choices", asked), ("forced switches", sent)):
                if len(pair[0]) == len(pair[1]):
                    for out, rows in zip(got[kind], pair):
                        out += rows
                    unit[kind] += [u] * len(pair[0])
    return {k: {"all": choices(*got[k], unit[k])} for k in kinds if unit[k]}


def report(a: argparse.Namespace) -> str:  # pragma: no cover - needs built models
    from wpa.ensemble import load_averaged
    from wpa.model import load

    def averaged(folder: Path) -> Callable:
        return lambda cols: load_averaged(folder, FMT, GROUPS, cols)

    def hidden(folder: Path) -> Callable:
        return lambda cols: load(folder / FMT / f"{GROUPS}.pkl", cols)

    new, old = a.new, a.old
    parts: dict[str, dict] = {}
    for part, logs, splits in (
        ("validation", a.compare / "val/logs", a.compare / "val/splits.json"),
        ("hold-out", a.compare / "held/logs", a.compare / "held/splits.json"),
    ):
        where = json.loads(splits.read_text(encoding="utf-8"))["games"]
        ratings = _ratings(logs, {t for t, s in where.items() if s == "validation"})
        short = "val" if part == "validation" else "held"
        seen = (a.features / f"{short}_new", a.features / f"{short}_old")
        blank = tuple(f.with_name(f"{f.name}_blank") for f in seen)
        if part == "validation":  # built with the training features
            seen = (a.features / "train", seen[1])
            blank = (a.features / "train_blank", blank[1])
        print(f"{part}: the win models", flush=True)
        parts[part] = {
            "win model": _win(
                seen, (averaged(new / "win"), averaged(old["win"])), ratings
            ),
            "win model, their sheet hidden": _win(
                (blank[0], blank[1]),
                (hidden(new / "hidden"), hidden(old["hidden"])),
                ratings,
            ),
        }
        print(f"{part}: what players choose", flush=True)
        parts[part] |= _others(logs, splits, new / FMT, old["others"] / FMT, a)
    result = {"parts": parts, "verdict": verdict(parts)}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "comparison.json").write_text(json.dumps(result, indent=1), "utf-8")
    text = in_words(result)
    (a.out / "comparison.txt").write_text(text, encoding="utf-8")
    return text


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    p = argparse.ArgumentParser(description="The present models against new ones")
    sub = p.add_subparsers(dest="do", required=True)
    s = sub.add_parser("prepare", help="the held-back games, ready for features")
    s.add_argument("--data", type=Path, default=Path("data_md2"))
    s.add_argument("--out", type=Path, default=Path("data_md2/compare"))
    s = sub.add_parser("report", help="the comparison, and what the rule says")
    s.add_argument("--compare", type=Path, default=Path("data_md2/compare"))
    s.add_argument("--features", type=Path, default=Path("data_md2/features"))
    s.add_argument("--new", type=Path, default=Path("models_md2"))
    s.add_argument("--old-win", type=Path, default=Path("models_v4_avg"))
    s.add_argument("--old-hidden", type=Path, default=Path("models_v4_preview"))
    s.add_argument("--old-others", type=Path, default=Path("models_v4"))
    s.add_argument("--choice-games", type=int, default=600)
    s.add_argument("--usage", type=Path, default=Path("usage_stats"))
    s.add_argument("--showdown", type=Path, default=Path("pokemon-showdown"))
    s.add_argument("--moves-dir", type=Path, default=None)
    s.add_argument("--out", type=Path, default=Path("reports/retrain_regmd"))
    a = p.parse_args(argv)
    if a.do == "prepare":
        print(prepare(a.data, a.out))
        return
    a.format = FMT
    a.old = {"win": a.old_win, "hidden": a.old_hidden, "others": a.old_others}
    print(report(a))


if __name__ == "__main__":
    main()
