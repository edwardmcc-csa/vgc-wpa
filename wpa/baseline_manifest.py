"""Issue 1: what exactly was playing. One file that names the code, the models,
the data, the settings and the machine of a run, and a check that says later
what has changed since.

    python -m wpa.baseline_manifest --out reports\\baseline_regmd.json -- \\
        wpa.ladder --server showdown --format regmd --team 5 --cores 3 --mega-four
    python -m wpa.baseline_manifest --check reports\\baseline_regmd.json

The part after `--` is the command the run is started with, less `python -m`.
Its settings are written down with every default filled in, never typed by
hand; the password file and the account's name are left out.

`wpa.freeze_run` asks for a checkout without a single changed file and one
model folder. The bot loads three, and the PC it plays on always has an edited
file or two. This writes such a file down with its hash instead of refusing:
the record says what was playing, clean or not. It cannot say anything about
runs from before it was made.

Kept locally: it holds no player names, but it does hold hashes of the team
and the opponent book."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import platform
import subprocess
from collections.abc import Mapping, Sequence
from importlib.metadata import distributions
from pathlib import Path
from typing import Any

from wpa.freeze_run import digest_tree, write_once

# what the engine reads that git does not hold
INPUTS = (
    "models_v4_avg",
    "models_v4",
    "models_v4_preview",
    "usage_stats",
    "damage-calc-md/calc/dist",
    "reports/bot/pool_regmd.json",
)
# read at the start and added to after every game: noted, never compared
LEARNS = ("reports/opponent_book_regmd.json",)
CODE = ("wpa/", "vgc_bench/", "calc/", "scripts/")
RUNS = ("wpa.ladder", "wpa.matches")
# where a run is played and how much of it: not how the bot plays
NOT_SETTINGS = frozenset(
    {"name", "password_file", "games", "out", "logs", "port", "freeze", "run", "side"}
    | {"worker", "summary", "table", "make_pool", "for_resolver_check"}
)


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True)


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_id(path: Path) -> str:
    """What a game's row carries to say which manifest it was played under."""
    return file_digest(path)


def _is_cache(name: str) -> bool:
    return name.endswith((".cache.pkl", ".pyc"))


def folder_digest(root: Path) -> str:
    """`freeze_run.digest_tree` without the caches a run writes itself, which
    change without anything the engine reads changing."""
    if root.is_file():
        return digest_tree(root)
    digest, found = hashlib.sha256(), False
    for path in sorted(root.rglob("*")):
        if path.is_dir() or _is_cache(path.name) or "__pycache__" in path.parts:
            continue
        found = True
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(bytes.fromhex(file_digest(path)))
    if not found:
        raise ValueError(f"nothing in {root}")
    return digest.hexdigest()


def changed_files() -> dict[str, str]:
    """The code files that are not as the commit has them, with their hashes:
    edited, or not in git at all. A deleted one has the hash "gone"."""
    out = {}
    listed = _git("status", "--porcelain", "-z", "--untracked-files=all")
    entries = iter(listed.split("\0"))
    for entry in entries:
        if not entry:
            continue
        state, name = entry[:2], entry[3:]
        if "R" in state or "C" in state:
            next(entries, None)  # the old name follows
        if not name.startswith(CODE) or _is_cache(name) or "node_modules/" in name:
            continue
        path = Path(name)
        if path.is_dir():
            continue
        out[name] = file_digest(path) if path.is_file() else "gone"
    return dict(sorted(out.items()))


def _plain(value: Any) -> Any:
    if isinstance(value, Path):
        return value.as_posix()
    return value


def run_settings(module: str, args: Sequence[str]) -> dict[str, Any]:
    """A run's settings from its own command line, every default filled in."""
    if module not in RUNS:
        raise ValueError(f"no settings to read from {module!r}: one of {RUNS}")
    mod = importlib.import_module(module)
    a = mod.parser().parse_args(list(args))
    if hasattr(mod, "settings"):
        a = mod.settings(a)
    return settings_of(module, a)


def settings_of(module: str, a: argparse.Namespace) -> dict[str, Any]:
    """The same from a run's parsed options."""
    got = {k: _plain(v) for k, v in sorted(vars(a).items()) if k not in NOT_SETTINGS}
    return {"run": module, **got, "clock": _clock()}


def _clock() -> dict[str, Any]:
    """The bot's limits on its own thinking, which are not options."""
    from wpa import bot

    names = ("MAX_THINK", "SHARE", "MARGIN", "HARD_LIMIT")
    return {n.lower(): getattr(bot, n) for n in names}


def snapshot(
    settings: Mapping[str, Any], inputs: Sequence[str] = INPUTS
) -> dict[str, Any]:
    """Everything the manifest records, as it is now."""
    submodules = [x.split()[:2] for x in _git("submodule", "status").splitlines()]
    pins = {d.metadata["Name"]: d.version for d in distributions()}
    # Files that a setting names are engine inputs, not books learnt during play.
    for name in ("training_hidden_usage", "whole_sets", "known_teams", "guards"):
        if settings.get(name):
            inputs = tuple(dict.fromkeys((*inputs, settings[name])))
    return {
        "schema": 1,
        "commit": _git("rev-parse", "HEAD").strip(),
        "changed_files": changed_files(),
        "submodules": {name: commit.lstrip("+-U") for commit, name in submodules},
        "inputs": {
            name: folder_digest(Path(name)) if Path(name).exists() else None
            for name in inputs
        },
        "learns_from_games": {
            name: file_digest(Path(name)) for name in LEARNS if Path(name).exists()
        },
        "settings": dict(settings),
        "dependencies": {k: pins[k] for k in sorted(pins, key=str.lower)},
        "python": platform.python_version(),
        "hardware": {
            "machine": platform.machine(),
            "processor": platform.processor(),
            "cores": os.cpu_count(),
            "system": platform.system(),
        },
    }


def differences(then: Mapping[str, Any], now: Mapping[str, Any]) -> list[str]:
    """What is not as it was, one line each; none when nothing has changed."""
    out = []
    for part in sorted({*then, *now} - {"learns_from_games"}):
        a, b = then.get(part), now.get(part)
        if a == b:
            continue
        if not (isinstance(a, Mapping) and isinstance(b, Mapping)):
            out.append(f"{part}: {a} -> {b}")
            continue
        for key in sorted({*a, *b}):
            x, y = a.get(key), b.get(key)
            if x == y:
                continue
            hashes = part in ("inputs", "changed_files") and x and y
            out.append(f"{part}.{key}: " + ("changed" if hashes else f"{x} -> {y}"))
    return out


def main(argv: Sequence[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--out", type=Path, help="the manifest to write, once")
    p.add_argument("--check", type=Path, help="a manifest to compare with now")
    p.add_argument("--inputs", nargs="+", default=list(INPUTS))
    p.add_argument("command", nargs="*", help="after --: the run, less python -m")
    a = p.parse_args(argv)
    if (a.out is None) == (a.check is None):
        raise SystemExit("one of --out and --check")
    if a.check:
        then = json.loads(a.check.read_text(encoding="utf-8"))
        now = snapshot(then["settings"], list(then["inputs"]))
        found = differences(then, now)
        print(f"{a.check}: " + ("nothing has changed" if not found else "changed"))
        for line in found:
            print(f"  {line}")
        if found:
            raise SystemExit(1)
        return
    if not a.command:
        raise SystemExit("give the run after --, such as -- wpa.ladder --format regmd")
    settings = run_settings(a.command[0], a.command[1:])
    record = snapshot(settings, a.inputs)
    write_once(a.out, record)
    missing = [k for k, v in record["inputs"].items() if v is None]
    print(f"wrote {a.out} (freeze id {freeze_id(a.out)[:12]})")
    n = len(record["changed_files"])
    print(f"commit {record['commit'][:10]}, code files not as it has them: {n}")
    for name in missing:
        print(f"  NOT THERE: {name}")


if __name__ == "__main__":  # pragma: no cover
    main()
