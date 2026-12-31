"""Files the PO double-clicks: they must run with the Python his PC has. The project
folder there has no `.venv`, and a file that names it only prints an error."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LISTED = subprocess.run(
    ["git", "ls-files", "*.cmd"], cwd=ROOT, capture_output=True, text=True, check=True
).stdout.split("\n")
OURS = [n for n in LISTED if n and not n.startswith(("pokemon-", "vgc_bench/"))]


def test_there_are_some():
    assert "review/review_game.cmd" in OURS


@pytest.mark.parametrize("name", OURS)
def test_it_runs_without_a_venv_folder(name):
    data = (ROOT / name).read_bytes()
    lines = data.decode("utf-8").splitlines()
    for line in lines:
        if ".venv" in line:
            assert line.startswith("if exist .venv\\"), f"{name}: {line}"
    # cmd.exe can lose its place in a file with bare line feeds
    assert data.count(b"\n") == data.count(b"\r\n"), f"{name}: line endings"
