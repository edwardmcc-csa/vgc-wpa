"""Promote or roll back the local Reg M-D models after PO approval (#106)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

TARGETS = ("models_v4", "models_v4_avg", "models_v4_preview")
POLICY_FILES = (
    "bring.json",
    "policy.json",
    "leads.json",
    "replace.json",
    "strength.json",
    "strength_by_rating.json",
)


def ensure_idle() -> None:
    """Fail closed on Windows if any other Python job is running."""
    if os.name != "nt":
        raise ValueError("Use the click files on the Windows model PC.")
    command = (
        "Get-CimInstance Win32_Process -ErrorAction Stop | "
        f"Where-Object {{ $_.ProcessId -notin @({os.getpid()}, {os.getppid()}) -and "
        "$_.Name -match '^(python|pythonw|node).*\\.exe$' } | "
        "Select-Object -ExpandProperty ProcessId"
    )
    running = subprocess.check_output(
        ["powershell", "-NoProfile", "-Command", command], text=True
    )
    if running.strip():
        raise ValueError("Other Python/Node jobs are running; stop them first.")


def validate_models(candidate: Path) -> None:
    """Exercise the same loaders as the engine before replacing live models."""
    import numpy as np

    from wpa.attribution import wp_model
    from wpa.bring import BringModel
    from wpa.features import columns
    from wpa.lead_model import LeadModel
    from wpa.policy import PolicyModel
    from wpa.replace_model import ReplaceModel

    groups = "ABCDEFGHIJ"
    ensemble = candidate / "win/regmd" / f"{groups}.ensemble.json"
    if not ensemble.is_file():
        raise ValueError("Candidate win ensemble has not been finished.")
    for folder in ("win", "hidden"):
        predict = wp_model(candidate / folder, "regmd", groups)
        value = predict(np.zeros((1, len(columns(groups))), dtype=np.float32))
        if not np.all(np.isfinite(value)):
            raise ValueError(f"Invalid {folder} prediction.")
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


def change(root: Path, action: str) -> None:
    """Stage all files before changing any active directory; keep the originals."""
    ensure_idle()
    backup = root / "reports/regmd_before_promotion"
    baseline = root / "reports/baseline_regmd.json"
    old = json.loads(baseline.read_text(encoding="utf-8"))
    if action == "promote" and backup.exists():
        raise ValueError("Backup already exists. Roll back before promoting again.")
    if action == "rollback" and not backup.is_dir():
        raise ValueError("No promotion backup exists.")
    active = [root / name / "regmd" for name in TARGETS]
    if not all(path.is_dir() for path in active):
        raise ValueError("All three active Reg M-D directories must exist.")
    candidate = root / "models_md2"
    source = [candidate / "win/regmd"] * 2 + [candidate / "hidden/regmd"]
    if action == "promote":
        if not all(p.is_dir() and any(p.iterdir()) for p in source):
            raise ValueError("Incomplete candidate win/hidden models.")
        if not all((candidate / "regmd" / n).is_file() for n in POLICY_FILES):
            raise ValueError("Incomplete candidate policy models.")
        validate_models(candidate)
    else:
        source = [backup / name for name in TARGETS]
    # A staging directory on the same volume makes the individual swaps atomic.
    with tempfile.TemporaryDirectory(dir=root / "reports") as folder:
        stage = Path(folder)
        for name, src in zip(TARGETS, source):
            shutil.copytree(src, stage / name)
        if action == "promote":
            for name in POLICY_FILES:
                shutil.copy2(candidate / "regmd" / name, stage / TARGETS[0] / name)
        ensure_idle()
        if action == "promote":
            backup.mkdir()
            try:
                for name, path in zip(TARGETS, active):
                    shutil.copytree(path, backup / name)
                shutil.copy2(baseline, backup / "baseline.json")
            except BaseException:
                shutil.rmtree(backup)
                raise
        moved = []
        try:
            for name, path in zip(TARGETS, active):
                path.rename(stage / ("old-" + name))
                moved.append((name, path))
                (stage / name).rename(path)
            record = manifest(old)
            new_manifest = stage / "baseline.json"
            new_manifest.write_text(json.dumps(record, indent=2), encoding="utf-8")
            new_manifest.replace(baseline)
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("promote", "rollback"))
    parser.add_argument("--po-approved", action="store_true")
    args = parser.parse_args()
    if not args.po_approved:
        parser.error("Explicit PO approval is required.")
    change(Path.cwd(), args.action)
    print(f"Reg M-D {args.action} completed; rerun fixed-position verification.")


if __name__ == "__main__":
    main()
