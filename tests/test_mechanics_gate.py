import pytest

from wpa.mechanics_gate import assess


def row(turn):
    return {
        "tag": "g",
        "format": "regmd",
        "turn": turn,
        "found": True,
        "partial": [],
        "capped": False,
    }


def test_partial_capped_skipped_and_missing_are_not_successes():
    rows = [row(i) for i in range(1, 6)]
    rows[1]["partial"] = ["unmodelled"]
    rows[2]["capped"] = True
    rows[3]["found"] = False
    rows[4]["skipped"] = "no setup"
    report = assess(rows, "regmd")
    assert report["eligible_turns"] == 5
    assert report["clean_matches"] == 1
    assert report["clean_match_rate"] == 0.2
    assert report["skipped"] == 1
    assert report["certified"] is False


def test_duplicate_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        assess([row(1), row(1)], "regmd")


def test_no_data_not_pass():
    assert assess([], "regmd")["clean_match_rate"] is None


def test_missing_cap_evidence_not_success():
    record = row(1)
    del record["capped"]
    assert assess([record], "regmd")["clean_matches"] == 0
