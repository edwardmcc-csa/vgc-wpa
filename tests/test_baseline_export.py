import json

import pytest

from wpa.baseline_export import summarize


def test_counts_and_redacts():
    rows = [
        {
            "tag": "a",
            "won": True,
            "rating_before": 1200,
            "rating": 1220,
            "opp_rating": 1300,
            "opponent": "private",
            "errors": [],
        },
        {
            "tag": "b",
            "won": False,
            "rating": 1200,
            "opp_rating": 1500,
            "crashed": "connection dropped",
            "inactive": "bot",
            "errors": ["x"],
        },
        {"tag": "c", "won": None},
    ]
    result = summarize(rows)
    assert result["games"] == 3
    assert result["wins"] == 1
    assert result["losses"] == 1
    assert result["undecided"] == 1
    assert result["win_rate_decided"] == 0.5
    assert result["peak_rating"] == 1220
    assert result["crashed_games"] == 1
    assert result["bot_inactivity_games"] == 1
    assert result["games_with_errors"] == 1
    assert result["opponent_bands"]["1500+"]["losses"] == 1
    assert "private" not in json.dumps(result)


def test_duplicates_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        summarize([{"tag": "a"}, {"tag": "a"}])


def test_empty():
    assert summarize([])["win_rate_decided"] is None


def test_operational_counts_are_separate_and_private():
    from wpa.ladder import DROPPED_IN_GAME

    rows = [
        {
            "tag": "a",
            "won": False,
            "crashed": DROPPED_IN_GAME,
            "errors": ["[Invalid choice] private", "[Unavailable choice] private"],
            "decisions": [
                {"kind": "preview", "seconds": 90},
                {"kind": "turn", "seconds": 54, "stopped": True},
                {"kind": "turn", "seconds": 56},
                {"kind": "stale", "seconds": 99},
            ],
        },
        {"tag": "b", "won": None, "crashed": "private", "inactive": "opponent"},
        {"tag": "c", "won": False, "inactive": "bot"},
    ]
    result = summarize(rows)
    assert result["disconnect_games"] == 1
    assert result["other_crash_games"] == 1
    assert result["illegal_choices"] == 2
    assert result["unavailable_choices"] == 1
    assert result["late_decisions"] == result["search_stops"] == 1
    assert result["bot_inactivity_games"] == result["opponent_inactivity_games"] == 1
    assert result["losses"] == 2
    assert result["games_with_decision_logs"] == 1
    assert "private" not in json.dumps(result)
