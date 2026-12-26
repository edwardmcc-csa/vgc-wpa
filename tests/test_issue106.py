"""Model promotion touches Reg M-D only and can be reversed."""

import json
from pathlib import Path

import pytest

from wpa import promote_regmd as P


def setup_models(root):
    for name in P.TARGETS:
        for fmt in ("regmd", "regmc"):
            folder = root / name / fmt
            folder.mkdir(parents=True)
            (folder / "old").write_text(fmt)
    for name in ("win", "hidden"):
        folder = root / "models_md2" / name / "regmd"
        folder.mkdir(parents=True)
        (folder / "ABCDEFGHIJ.pkl").write_text(name)
    folder = root / "models_md2/regmd"
    folder.mkdir()
    for name in P.POLICY_FILES:
        (folder / name).write_text("{}")
    (folder / "policy.txt").write_text("new")
    manifest = root / "reports/baseline_regmd.json"
    manifest.parent.mkdir()
    manifest.write_text(json.dumps({"settings": {}, "inputs": {}}))


@pytest.fixture
def models(tmp_path, monkeypatch):
    setup_models(tmp_path)
    monkeypatch.setattr(P, "ensure_idle", lambda: None)
    monkeypatch.setattr(P, "validate_models", lambda candidate: None)
    monkeypatch.setattr(P, "manifest", lambda old: {"new": True})
    return tmp_path


def _files(root):
    return {
        p.relative_to(root).as_posix(): p.read_text()
        for name in P.TARGETS
        for p in (root / name).rglob("*")
        if p.is_file()
    }


def test_promotion_and_rollback(models):
    before = _files(models)
    P.change(models, "promote")
    assert (models / "models_v4/regmd/policy.json").exists()
    assert (models / "models_v4_avg/regmd/ABCDEFGHIJ.pkl").read_text() == "win"
    assert (models / "models_v4_preview/regmd/ABCDEFGHIJ.pkl").read_text() == "hidden"
    assert not (models / "models_v4/regmd/old").exists()
    for name in P.TARGETS:
        assert (models / name / "regmc/old").read_text() == "regmc"
    P.change(models, "rollback")
    assert _files(models) == before


def test_each_folder_gets_the_kind_of_file_it_had(models):
    """The win model lives in `models_v4_avg` only, and the notes that say what a
    model was fitted on come along with it."""
    P.change(models, "promote")
    got = {p.name for p in (models / "models_v4/regmd").iterdir()}
    assert got == {*P.POLICY_FILES, "policy.txt"}


def test_a_failed_step_puts_everything_back(models, monkeypatch):
    before = _files(models)

    def broken(old):
        raise ValueError("no manifest")

    monkeypatch.setattr(P, "manifest", broken)
    with pytest.raises(ValueError):
        P.change(models, "promote")
    assert _files(models) == before
    assert not (models / P.BACKUP).exists()


def test_incomplete_candidate_leaves_current_models_untouched(models):
    (models / "models_md2/regmd/policy.json").unlink()
    with pytest.raises(ValueError, match="policy.json"):
        P.change(models, "promote")
    assert (models / "models_v4/regmd/old").exists()


def test_a_second_click_says_what_to_do(models):
    P.change(models, "promote")
    with pytest.raises(ValueError, match="in use already"):
        P.change(models, "promote")
    P.change(models, "rollback")
    with pytest.raises(ValueError, match="nothing to bring back"):
        P.change(models, "rollback")


def test_only_this_projects_jobs_are_in_the_way():
    listing = "\n".join(
        [
            "10\tpython.exe\tpython -m wpa.promote_regmd promote",
            "11\tpython.exe\tpython -m wpa.ladder --server showdown",
            "12\tpython.exe\tC:\\Python\\python.exe -c from multiprocessing.spawn",
            "13\tpython.exe\tpython C:\\tools\\some_other_program.py",
            "14\tpythonw.exe\t",
            "",
        ]
    )
    got = P.jobs(listing, frozenset({10}))
    assert [x.split(":")[0] for x in got] == [
        "python.exe 11",
        "python.exe 12",
        "pythonw.exe 14",
    ]


def test_one_other_number_is_enough_to_say_so():
    assert P.differ({"a": [0.5, 0.2]}, {"a": [0.5, 0.2]}) == []
    assert P.differ({"a": [0.5, 0.2]}, {"a": [0.5, 0.2000001]}) == ["a"]
    assert P.differ({"a": [0.5]}, {"a": [0.5], "b": [0.1]}) == ["b"]


def test_the_click_files_are_for_windows():
    folder = Path(__file__).parent.parent / "training"
    for name in ("promote_regmd.cmd", "rollback_regmd.cmd"):
        raw = (folder / name).read_bytes()
        assert raw.count(b"\n") == raw.count(b"\r\n") > 10
