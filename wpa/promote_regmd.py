"""Put the new Reg M-D models into use, or bring the old ones back (issue 106).

    python -m wpa.promote_regmd promote    models_md2 becomes what the bot plays with
    python -m wpa.promote_regmd rollback   the models from before come back
    python -m wpa.promote_regmd check      are the numbers those of models_md2?

Double-click `training\\promote_regmd.cmd` or `training\\rollback_regmd.cmd`. Only
Reg M-D's own folders change: the bot, the advice and the reviews all read them. The
old ones are kept in `reports\\regmd_before_promotion`. Everything is copied and tried
first, and put back if a step fails."""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

CANDIDATE = "models_md2"
# where the bot reads: the choice, bring, lead and switch models with the strength,
# the win model, and the win model with their sheet hidden
SOURCES = {
    "models_v4": "regmd",
    "models_v4_avg": "win/regmd",
    "models_v4_preview": "hidden/regmd",
}
TARGETS = tuple(SOURCES)
POLICY_FILES = (
    "bring.json",
    "policy.json",
    "leads.json",
    "replace.json",
    "strength.json",
    "strength_by_rating.json",
)
BACKUP = Path("reports/regmd_before_promotion")
BASELINE = Path("reports/baseline_regmd.json")
GAMES = Path("tests/fixtures/md_games")
# five fixed positions: a real game of the project's tests, and a turn of it
FIXED = (
    ("gen9championsvgc2026regmdbo3-2723356241", 3),
    ("gen9championsvgc2026regmdbo3-2723356241", 6),
    ("gen9championsvgc2026regmdbo3-2723356241", 9),
    ("gen9championsvgc2026regmdbo3-2723672443", 3),
    ("gen9championsvgc2026regmdbo3-2723672443", 6),
)
GROUPS = "ABCDEFGHIJ"
# this project's jobs: they may have a model open, or load half old and half new
JOBS = re.compile(r"wpa|multiprocessing|build[\\/]w\d|train", re.I)


def jobs(listing: str, mine: frozenset[int] = frozenset()) -> list[str]:
    """The jobs of this project in a list of processes, one a line: its number, name
    and command line with tabs between. One whose command line can't be read counts."""
    out = []
    for line in listing.splitlines():
        pid, _, rest = line.strip().partition("\t")
        name, _, command = rest.partition("\t")
        if pid.isdigit() and int(pid) not in mine:
            if not command.strip() or JOBS.search(command):
                out.append(f"{name} {pid}: {command.strip()[:100] or '?'}")
    return out


def ensure_idle() -> None:  # pragma: no cover - asks Windows
    """Stops when a bot, a training or another job of this project is running."""
    if os.name != "nt":
        raise ValueError("Use the click files on the Windows PC that has the models.")
    command = (
        "Get-CimInstance Win32_Process -ErrorAction Stop | "
        "Where-Object { $_.Name -match '^python' } | ForEach-Object "
        '{ "$($_.ProcessId)`t$($_.Name)`t$($_.CommandLine)" }'
    )
    listing = subprocess.check_output(
        ["powershell", "-NoProfile", "-Command", command], text=True
    )
    found = jobs(listing, frozenset({os.getpid(), os.getppid()}))
    if found:
        raise ValueError(
            "Another job is still running. Wait for it or close its window, then "
            "click this again:\n  " + "\n  ".join(found)
        )


def validate_models(candidate: Path) -> None:
    """Loads the new models the way the engine does, before anything is replaced."""
    import numpy as np

    from wpa.attribution import wp_model
    from wpa.bring import BringModel
    from wpa.features import columns
    from wpa.lead_model import LeadModel
    from wpa.policy import PolicyModel
    from wpa.replace_model import ReplaceModel

    if not (candidate / "win/regmd" / f"{GROUPS}.ensemble.json").is_file():
        raise ValueError("The new win model isn't finished.")
    for folder in ("win", "hidden"):
        predict = wp_model(candidate / folder, "regmd", GROUPS)
        value = predict(np.zeros((1, len(columns(GROUPS))), dtype=np.float32))
        if not np.all(np.isfinite(value)):
            raise ValueError(f"The new model in {folder} gives no number.")
    for name, loader in (
        ("bring", BringModel),
        ("policy", PolicyModel),
        ("leads", LeadModel),
        ("replace", ReplaceModel),
    ):
        loader.load(candidate / "regmd" / f"{name}.json")
    for name in ("strength.json", "strength_by_rating.json"):
        json.loads((candidate / "regmd" / name).read_text(encoding="utf-8"))


def manifest(old: dict) -> dict:
    from wpa.baseline_manifest import snapshot

    return snapshot(old["settings"], list(old["inputs"]))


def _complete(candidate: Path) -> None:
    for inner in SOURCES.values():
        folder = candidate / inner
        if not folder.is_dir() or not any(folder.iterdir()):
            raise ValueError(f"The new models aren't complete: {folder} is empty.")
    missing = [
        n for n in POLICY_FILES if not (candidate / SOURCES["models_v4"] / n).is_file()
    ]
    if missing:
        raise ValueError(f"The new models aren't complete: {', '.join(missing)}.")


def change(root: Path, action: str) -> None:
    """Copies everything first, then swaps the three folders; keeps the originals."""
    ensure_idle()
    backup, baseline = root / BACKUP, root / BASELINE
    old = json.loads(baseline.read_text(encoding="utf-8"))
    if action == "promote" and backup.exists():
        raise ValueError(
            "The new models are in use already. To bring the old ones back, click "
            "training\\rollback_regmd.cmd."
        )
    if action == "rollback" and not backup.is_dir():
        raise ValueError("The old models are in use already: nothing to bring back.")
    active = {name: root / name / "regmd" for name in TARGETS}
    if not all(path.is_dir() for path in active.values()):
        raise ValueError("One of the bot's three Reg M-D folders is missing.")
    if action == "promote":
        candidate = root / CANDIDATE
        _complete(candidate)
        validate_models(candidate)
        source = {name: candidate / inner for name, inner in SOURCES.items()}
    else:
        source = {name: backup / name for name in TARGETS}
    # a folder on the same disk makes each swap a single step
    with tempfile.TemporaryDirectory(dir=root / "reports") as folder:
        stage = Path(folder)
        for name, src in source.items():
            shutil.copytree(src, stage / name)
        ensure_idle()
        if action == "promote":
            backup.mkdir()
            try:
                for name, path in active.items():
                    shutil.copytree(path, backup / name)
                shutil.copy2(baseline, backup / "baseline.json")
            except BaseException:
                shutil.rmtree(backup)
                raise
        moved = []
        try:
            for name, path in active.items():
                path.rename(stage / ("old-" + name))
                moved.append((name, path))
                (stage / name).rename(path)
            fresh = stage / "baseline.json"
            fresh.write_text(json.dumps(manifest(old), indent=2), encoding="utf-8")
            fresh.replace(baseline)
        except BaseException:
            for name, path in reversed(moved):
                if path.exists():
                    shutil.rmtree(path)
                (stage / ("old-" + name)).rename(path)
            if action == "promote":
                shutil.rmtree(backup)
            raise
    if action == "rollback":
        backup.rename(backup.with_name(f"{backup.name}-{time.time_ns()}"))


def numbers(tools, root: Path = Path(".")) -> dict[str, list[float]]:
    """The engine's numbers on five fixed positions, each with their team sheet open
    and hidden (two models): the win chances of the likeliest three plays of each side
    against each other, and how likely each of those plays is."""
    from wpa import advise as AD
    from wpa.bot import paste_from_packed
    from wpa.replay import with_sheets

    out = {}
    for tag, turn in FIXED:
        path = root / GAMES / f"{tag}.json"
        log = json.loads(path.read_text(encoding="utf-8"))["log"]
        sheet = re.search(r"^\|showteam\|p1\|(.*)$", log, re.M)
        if sheet is None:
            raise ValueError(f"{path} shows no team sheet.")
        bare = re.sub(r"^\|showteam\|.*\n", "", log, flags=re.M)
        hidden = with_sheets(bare, "p1", paste_from_packed(sheet[1]))
        # the bot guesses their sheet (one win model); a review may know it (another)
        views = (
            ("open", log, dataclasses.replace(tools, hidden=None)),
            ("hidden", hidden, tools),
        )
        for name, seen, theirs in views:
            cut = AD.up_to_turn(seen, turn)
            _pt, tv, _turn, full, _plain, _kept = AD._turn_mixes(
                tag, cut, "regmd", AD._own(theirs, "regmd", cut), "p1", None
            )
            best = {
                r: sorted(full[r], key=lambda x: (-x[1], repr(x[0])))[:3]
                for r in ("p1", "p2")
            }
            out[f"{tag[-10:]} turn {turn}, {name}"] = [
                *(float(tv(a, b)) for a, _ in best["p1"] for b, _ in best["p2"]),
                *(float(p) for r in ("p1", "p2") for _, p in best[r]),
            ]
    return out


def differ(ours: dict, theirs: dict) -> list[str]:
    """The positions on which two sets of numbers aren't exactly the same."""
    names = [*ours, *(k for k in theirs if k not in ours)]
    return [k for k in names if ours.get(k) != theirs.get(k)]


def check() -> bool:  # pragma: no cover - loads the models
    """Does the engine as it is now give exactly the numbers of `models_md2`?"""
    from wpa import matches as M

    now, new = numbers(M._tools()), numbers(M._tools(CANDIDATE))
    off = differ(now, new)
    if off:
        print(f"The engine's numbers are NOT those of {CANDIDATE}: {', '.join(off)}.")
    else:
        print(f"Checked on five positions: the engine's numbers are {CANDIDATE}'s.")
    return not off


def main() -> None:  # pragma: no cover
    p = argparse.ArgumentParser(description="The new Reg M-D models, in and out.")
    p.add_argument("action", choices=("promote", "rollback", "check"))
    a = p.parse_args()
    try:
        if a.action != "check":
            change(Path.cwd(), a.action)
            done = (
                "The new models are" if a.action == "promote" else "The old models are"
            )
            print(f"{done} in use for Reg M-D: the bot, the advice and the reviews.")
        if a.action != "rollback" and not check():
            raise SystemExit(1)
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        raise SystemExit(f"{e}\nThe models are as they were before.") from None


if __name__ == "__main__":  # pragma: no cover
    main()
