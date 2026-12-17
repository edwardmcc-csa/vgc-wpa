"""Freeze prospective evaluation inputs locally before play. Never upload the file."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
from importlib.metadata import distributions
from pathlib import Path
from typing import Any


def digest_tree(root: Path) -> str:
    """Hash relative names and file contents, independent of the host directory."""
    digest = hashlib.sha256()
    found = False
    if root.is_symlink():
        raise ValueError("Expected a regular file or directory")
    for path in sorted(root.rglob("*")) if root.is_dir() else [root]:
        if path.is_symlink():
            raise ValueError("Symlink in input tree")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError("Invalid input file")
        found = True
        item = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                item.update(block)
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(item.digest())
    if not found:
        raise ValueError("Empty input directory")
    return digest.hexdigest()


def write_once(path: Path, record: dict[str, Any]) -> None:
    data = json.dumps(record, sort_keys=True, indent=2, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8") as stream:
        stream.write(data)


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).rstrip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("models", "usage", "team", "search", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--regulation", required=True)
    parser.add_argument("--main-ref", default="main")
    args = parser.parse_args()
    if _git("status", "--porcelain"):
        raise ValueError("Freeze from a clean checkout")
    submodules = _git("submodule", "status", "--recursive").splitlines()
    if any(not line.startswith(" ") for line in submodules):
        raise ValueError("Missing or mismatched submodule")
    search = json.loads(args.search.read_text(encoding="utf-8"))
    if not isinstance(search, dict) or not search:
        raise ValueError("Expected a nonempty search configuration")
    pins = sorted((d.metadata["Name"], d.version) for d in distributions())
    record = {
        "schema": 1,
        "prospective": True,
        "engine": _git("rev-parse", "HEAD"),
        "main": _git("rev-parse", "--verify", "--end-of-options", args.main_ref),
        "submodules": [line.split()[:2] for line in submodules],
        "dependencies": pins,
        "python": platform.python_version(),
        "hardware": [platform.machine(), platform.processor(), os.cpu_count()],
        "regulation": args.regulation,
        "search": search,
        "models_sha256": digest_tree(args.models),
        "usage_sha256": digest_tree(args.usage),
        "team_sha256": digest_tree(args.team),
    }
    write_once(args.out, record)


if __name__ == "__main__":
    main()
