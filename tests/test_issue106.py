"""Model promotion touches Reg M-D only and can be reversed."""

import json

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
    manifest = root / "reports/baseline_regmd.json"
    manifest.parent.mkdir()
    manifest.write_text(json.dumps({"settings": {}, "inputs": {}}))


def test_promotion_and_rollback(tmp_path, monkeypatch):
    setup_models(tmp_path)
    monkeypatch.setattr(P, "ensure_idle", lambda: None)
    monkeypatch.setattr(P, "validate_models", lambda candidate: None)
    monkeypatch.setattr(P, "manifest", lambda old: {"new": True})
    P.change(tmp_path, "promote")
    assert (tmp_path / "models_v4/regmd/policy.json").exists()
    assert (tmp_path / "models_v4_avg/regmd/ABCDEFGHIJ.pkl").read_text() == "win"
    assert (tmp_path / "models_v4_preview/regmd/ABCDEFGHIJ.pkl").read_text() == "hidden"
    assert not (tmp_path / "models_v4/regmd/old").exists()
    for name in P.TARGETS:
        assert (tmp_path / name / "regmc/old").read_text() == "regmc"
    P.change(tmp_path, "rollback")
    for name in P.TARGETS:
        assert (tmp_path / name / "regmd/old").read_text() == "regmd"


def test_incomplete_candidate_leaves_current_models_untouched(tmp_path, monkeypatch):
    setup_models(tmp_path)
    monkeypatch.setattr(P, "ensure_idle", lambda: None)
    monkeypatch.setattr(P, "validate_models", lambda candidate: None)
    (tmp_path / "models_md2/regmd/policy.json").unlink()
    with pytest.raises(ValueError):
        P.change(tmp_path, "promote")
    assert (tmp_path / "models_v4/regmd/old").exists()
