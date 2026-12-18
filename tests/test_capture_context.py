import pytest

from wpa.baseline_export import summarize
from wpa.video_import import capture


def test_no_rating_leak():
    with pytest.raises(ValueError, match="Showdown"):
        summarize(
            [{"tag": "a", "won": True, "platform": "champions", "opp_rating": 1755}]
        )


def test_preview():
    preview = {"p2:1": {"species": "Sneasler", "shiny": True, "nickname": "Speedy"}}
    record = capture(["The opposing Speedy used Protect!"], "x", "md", preview=preview)
    assert record["events"][0]["actor"] == "p2:1"


def test_review():
    from wpa.battle_events import validate_capture

    preview = {
        "p2:1": {"species": "Sneasler", "shiny": True},
        "p2:2": {"species": "Archaludon", "form": "Archaludon"},
    }
    frames = ["The opposing Meowth used Protect!"]
    raw = capture(frames, "x", "md", preview=preview)
    assert raw["events"][0]["actor"] is None
    fixed = capture(frames, "x", "md", preview=preview, corrections={"ocr-0": "p2:1"})
    validate_capture(fixed)
    event = fixed["events"][0]
    assert event["data"]["identity"] == preview["p2:1"]
    assert event["data"]["identity_source"] == "manual"
    assert event["data"]["text"] == frames[0]
    assert event["data"]["needs_review"]
    with pytest.raises(ValueError):
        capture(frames, "x", "md", preview=preview, corrections={"ocr-1": "p2:1"})


def test_ambiguous_and_form():
    preview = {
        "p1:1": {"species": "Meganium", "form": "Meganium-Mega", "nickname": "Green"},
        "p2:1": {"species": "Sneasler", "nickname": "Green"},
    }
    events = capture(
        ["Green used Protect!", "Meganium-Mega used Solar Beam!"],
        "x",
        "ma",
        preview=preview,
    )["events"]
    assert [e["actor"] for e in events] == [None, "p1:1"]


def test_ladders():
    from wpa.capture_context import histories

    base = dict(
        platform="champions",
        season="sample",
        format="md",
        match_format="bo1",
        rating=1688.125,
    )
    rows = [
        base,
        dict(base, platform="showdown", rating=1250),
        dict(base, season="next"),
        dict(base, format="ma"),
        dict(base, match_format="bo3"),
        dict(base, rating=1675.375),
    ]
    groups = histories(rows)
    assert len(groups) == 5
    assert groups[0]["last_rating"] == 1675.375
    assert groups[0]["peak_rating"] == 1688.125
    assert groups[1]["peak_rating"] == 1250
    with pytest.raises(ValueError):
        histories([dict(base, season=None)])
    with pytest.raises(ValueError):
        summarize([dict(base, platform="showdown", source="iphone")])
