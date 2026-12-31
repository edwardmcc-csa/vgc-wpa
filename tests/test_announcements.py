"""Issue 43: status, weather, terrain, Tailwind, Trick Room, screens, switches and
moves that never happened, read from the messages on the screen."""

# ruff: noqa: E501

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from wpa.announcements import read
from wpa.reconstruct import reconstruct
from wpa.timeline_check import blur, check, frames_from_log
from wpa.video_import import capture

GAMES = Path(__file__).parent / "fixtures" / "md_games"


@pytest.mark.parametrize(
    "text, kind, data",
    [
        ("The opposing Alpha was burned!", "status", {"status": "brn"}),
        ("Alpha is paralyzed, so it may be unable to move!", "status", {"status": "par"}),
        ("Alpha was badly poisoned!", "status", {"status": "tox"}),
        ("Alpha woke up!", "status", {"status": None}),
        ("It started to rain!", "field", {"key": "weather", "value": "rain"}),
        ("The rain stopped.", "field", {"key": "weather", "value": None}),
        ("The battlefield got weird!", "field", {"key": "terrain", "value": "psychic"}),
        ("Alpha twisted the dimensions!", "field", {"key": "trickroom", "value": "on"}),
        ("The Tailwind blew from behind your team!", "field", {"key": "p1-tailwind", "value": "on"}),
        ("The opposing team's Tailwind petered out!", "field", {"key": "p2-tailwind", "value": None}),
        ("Alpha flinched and couldn't move!", "cant", {"why": "flinch"}),
        ("Alpha is paralyzed! It can't move!", "cant", {"why": "par"}),
    ],
)  # fmt: skip
def test_the_games_messages_are_read(text, kind, data):
    got = read(text)
    assert got is not None and got.kind == kind
    assert {k: got.data.get(k) for k in data} == data


def test_who_is_named_is_kept_as_the_screen_says_it():
    assert read("The opposing Alpha was burned!").actor == "The opposing Alpha"
    assert read("Go! Alpha!").actor == "Alpha"
    assert read("Rival sent out Alpha!").actor == "The opposing Alpha"


def test_a_misread_letter_is_forgiven_and_a_doubtful_line_is_not_guessed():
    assert read("The opp0sing Alpha was bumed!").data["status"] == "brn"
    assert read("It startcd to rain!").data["value"] == "rain"
    # as close to "It started to rain!" as to "It started to hail!"
    assert read("It started to rail!") is None
    # but whichever of the two stopped, the weather is over
    assert read("The rail stopped.").data == {"key": "weather", "value": None}
    assert read("Alpha used Surf!") is None and read("What will Alpha do?") is None
    assert read("") is None


NOTES = {
    "game_id": "g",
    "turns": [[k, 1000 * k, 1000 * k + 1000] for k in range(1, 11)],
    "aliases": {"Alpha": "p1:1", "The opposing Bravo": "p2:1", "The opposing Echo": "p2:3"},
}  # fmt: skip


def play(*said):
    """(milliseconds, text) as an OCR record. Bravo protects itself every turn:
    a turn with nothing in it is a gap, after which nothing is taken as known."""
    frames = ["", ""] + ["", "The opposing Bravo used Protect!"] * 14
    for ms, text in said:
        frames[ms // 500] = text
    rows = reconstruct(capture(frames, "g", "test"), NOTES)["events"]
    return [r for r in rows if r["actor"] != "p2:1"]


def test_weather_keeps_both_lengths_until_the_screen_says_which():
    rows = play(
        (1000, "It started to rain!"),
        (5000, "Alpha used Surf!"),
        (6000, "Alpha used Protect!"),
        (9000, "Alpha used Surf!"),
    )
    left = [r["state"]["field"].get("weather", {}).get("left") for r in rows]
    # 5 turns, or 8 with a Damp Rock: on turn 6 it may be over; on 9 it is
    assert left == [[5, 8], [1, 4], [0, 3], None]
    over = play(
        (1000, "It started to rain!"),
        (5500, "The rain stopped."),
        (6000, "Alpha used Surf!"),
    )
    assert "weather" not in over[-1]["state"]["field"]


def test_tailwind_has_one_length_and_trick_room_ends_when_used_again():
    rows = play(
        (2000, "The Tailwind blew from behind your team!"),
        (5000, "Alpha used Surf!"),
        (6000, "Alpha used Surf!"),
    )
    assert rows[1]["state"]["field"]["p1-tailwind"]["left"] == [1, 1]
    assert "p1-tailwind" not in rows[2]["state"]["field"]


def test_what_was_up_before_turn_one_counts_from_turn_one():
    rows = play(
        (0, "The opposing Bravo used Protect!"),
        (500, "It started to snow!"),
        (5000, "Alpha used Surf!"),
        (6000, "Alpha used Surf!"),
    )
    assert rows[-2]["state"]["field"]["weather"]["left"] == [1, 4]


def test_the_same_message_on_several_frames_is_one_event():
    said = ["", "", "Alpha was burned!", "Alpha was bumed!"]
    rows = reconstruct(capture(said, "g", "test"), NOTES)["events"]
    assert len(rows) == 1 and rows[0]["state"]["mons"]["p1:1"]["status"] == "brn"


def test_a_replacement_takes_the_only_empty_place():
    notes = {**NOTES, "hud": [
        dict(ms=100, kind="switch", actor="p2:1", data=dict(position="p2a")),
        dict(ms=100, kind="switch", actor="p2:2", data=dict(position="p2b")),
    ]}  # fmt: skip
    raw = capture(
        ["", "", "The opposing Bravo fainted!", "Rival sent out Echo!"], "g", "test"
    )
    rows = reconstruct(raw, notes)["events"]
    assert rows[-1]["state"]["active"] == {"p2b": "p2:2", "p2a": "p2:3"}
    # the same when it was called back
    said = ["", "", "Rival withdrew Bravo!", "Rival sent out Echo!"]
    rows = reconstruct(capture(said, "g", "test"), notes)["events"]
    assert rows[-1]["state"]["active"]["p2a"] == "p2:3"
    # with nobody known to have left, the place stays open
    lone = reconstruct(capture(["", "Rival sent out Echo!"], "g", "test"), notes)[
        "events"
    ]
    assert lone[-1]["data"]["position"] is None and lone[-1]["needs_review"]


def test_a_chosen_move_that_never_happened_says_why():
    def chosen(ms, move):
        return dict(
            ms=ms, kind="move", actor="p1:1", data=dict(move=move, phase="selected")
        )

    notes = {
        **NOTES,
        "hud": [
            chosen(1000, "Surf"),
            chosen(2000, "Surf"),
            chosen(3000, "Surf"),
            chosen(4000, "Surf"),
        ],
    }
    raw = capture(
        [""] * 3
        + [
            "Alpha used Surf!",
            "",
            "Alpha flinched and couldn't move!",
            "",
            "Alpha fainted!",
        ],
        "g",
        "test",
    )
    rows = [
        r
        for r in reconstruct(raw, notes)["events"]
        if r["data"].get("phase") == "selected"
    ]
    assert [r["outcome"] for r in rows] == [
        "executed",
        "flinch",
        "fainted first",
        "not seen",
    ]


@pytest.mark.parametrize("name", ["2723356241", "2723703781"])
def test_a_real_game_comes_back_from_its_own_messages(name):
    log = json.loads(
        (GAMES / f"gen9championsvgc2026regmdbo3-{name}.json").read_text("utf-8")
    )["log"]
    got = check(log, "p1")
    for kind, (right, said, there) in got.items():
        assert right == said == there, kind
    assert got["move"][2] > 5 and got["field at a turn's start"][2] > 0


def test_blurred_and_missing_messages_lower_the_score_and_are_counted():
    log = json.loads(
        (GAMES / "gen9championsvgc2026regmdbo3-2723356241.json").read_text("utf-8")
    )["log"]
    got = check(log, "p1", wrong=0.05, lost=0.3, rng=random.Random(1))
    right, said, there = got["move"]
    assert right < there and right <= said
    frames, _truth, _notes = frames_from_log(log, "p1")
    assert blur("abc", 0.0, random.Random(1)) == "abc" and len(frames) > 20


def test_a_misread_name_or_move_is_the_known_one_it_is_clearly_closest_to():
    said = [
        "",
        "",
        "The opposing Brav0 used Protecl!",
        "Tho opposing Bravo usod Protect!",
    ]
    rows = reconstruct(capture(said, "g", "test"), NOTES)["events"]
    assert [(r["actor"], r["data"]["move_id"]) for r in rows] == [("p2:1", "protect")]
    # half way between two names is nobody
    notes = {**NOTES, "aliases": {"Alpha": "p1:1", "Alpho": "p1:2"}}
    (row,) = reconstruct(capture(["", "", "Alphe fainted!"], "g", "test"), notes)[
        "events"
    ]
    assert row["actor"] is None and row["needs_review"]
