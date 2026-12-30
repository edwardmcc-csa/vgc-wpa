"""Issue 1: a baseline manifest that can be made on the PC the bot plays on,
and checked again later. `freeze_run` alone refused any checkout with a changed
file and took one model folder; the bot loads three, and that PC always has
some edited file."""

from __future__ import annotations

import json
import subprocess

import pytest

from wpa.baseline_manifest import (
    INPUTS,
    changed_files,
    differences,
    folder_digest,
    freeze_id,
    main,
    run_settings,
    snapshot,
)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A small git checkout with a model folder."""

    def git(*args):
        who = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "gc.auto=0"]
        subprocess.run(["git", *who, *args], cwd=tmp_path, check=True)

    git("init", "-q", "-b", "main")
    (tmp_path / "wpa").mkdir()
    (tmp_path / "wpa" / "bot.py").write_text("x = 1\n")
    (tmp_path / ".gitignore").write_text("models/\n")
    git("add", "-A")
    git("commit", "-q", "-m", "one")
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "win.json").write_text("{}")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_a_changed_file_is_written_down_not_refused(repo):
    assert snapshot({}, ["models"])["changed_files"] == {}
    (repo / "wpa" / "bot.py").write_text("x = 2\n")
    (repo / "wpa" / "new.py").write_text("y = 1\n")  # not in git: still loaded
    (repo / "notes.txt").write_text("mine")  # not code: not the engine
    got = changed_files()
    assert set(got) == {"wpa/bot.py", "wpa/new.py"}
    assert all(len(v) == 64 for v in got.values())


def test_the_same_checkout_has_no_differences_and_an_edit_has_one(repo):
    first = snapshot({"cores": 3}, ["models"])
    assert differences(first, snapshot({"cores": 3}, ["models"])) == []
    (repo / "models" / "win.json").write_text('{"a": 1}')
    assert differences(first, snapshot({"cores": 3}, ["models"])) == [
        "inputs.models: changed"
    ]
    (repo / "models" / "win.json").write_text("{}")
    (repo / "wpa" / "bot.py").write_text("x = 2\n")
    found = differences(first, snapshot({"cores": 2}, ["models"]))
    assert "settings.cores: 3 -> 2" in found
    assert any(d.startswith("changed_files.wpa/bot.py") for d in found)


def test_a_missing_input_is_named_not_skipped(repo):
    got = snapshot({}, ["models", "usage_stats"])
    assert got["inputs"]["usage_stats"] is None


def test_caches_the_run_writes_itself_do_not_count(repo):
    before = folder_digest(repo / "models")
    (repo / "models" / "x.cache.pkl").write_bytes(b"1")
    (repo / "models" / "__pycache__").mkdir()
    (repo / "models" / "__pycache__" / "a.pyc").write_bytes(b"1")
    assert folder_digest(repo / "models") == before


def test_settings_are_the_runs_own_flags_with_every_default_and_no_secret():
    got = run_settings("wpa.ladder", ["--format", "regmd", "--cores", "3"])
    assert got["format"] == "regmd" and got["cores"] == 3
    assert got["no_answers"] is False  # a default is written down too
    assert not {"password_file", "name", "games", "out"} & set(got)
    with pytest.raises(ValueError, match="wpa.nothing"):
        run_settings("wpa.nothing", [])


def test_the_command_writes_once_and_checks(repo, capsys):
    out = repo / "baseline.json"
    args = ["--inputs", "models", "--out", str(out)]
    main([*args, "--", "wpa.ladder", "--format", "regmd"])
    record = json.loads(out.read_text())
    assert record["settings"]["format"] == "regmd"
    assert record["dependencies"] and record["python"] and record["commit"]
    with pytest.raises(FileExistsError):
        main([*args, "--", "wpa.ladder", "--format", "regmd"])
    main(["--check", str(out)])
    assert "nothing has changed" in capsys.readouterr().out
    (repo / "models" / "win.json").write_text("other")
    with pytest.raises(SystemExit) as e:
        main(["--check", str(out)])
    assert e.value.code == 1
    assert "inputs.models: changed" in capsys.readouterr().out


def test_the_freeze_id_is_the_files_own_hash(tmp_path):
    p = tmp_path / "f.json"
    p.write_text("{}")
    assert freeze_id(p) == freeze_id(p) and len(freeze_id(p)) == 64


def test_every_folder_the_bot_loads_is_an_input():
    assert {"models_v4_avg", "models_v4", "models_v4_preview", "usage_stats"} <= set(
        INPUTS
    )


def test_opt_in_hidden_usage_artifact_is_frozen(repo):
    path = repo / "hidden_usage.json"
    path.write_text('{"games": 2}')
    settings = {"training_hidden_usage": path.as_posix()}
    first = snapshot(settings, ["models"])
    assert first["inputs"][path.as_posix()]
    path.write_text('{"games": 3}')
    assert differences(first, snapshot(settings, ["models"])) == [
        f"inputs.{path.as_posix()}: changed"
    ]
