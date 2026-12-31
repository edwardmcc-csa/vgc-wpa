"""Video to battle events (VGC-44). The players and nicknames here are made up."""

import base64
import json

import pytest

import wpa.read_recording as R
from wpa.battle_events import payload_problems
from wpa.event_board import boards


class Film:
    """Readings as the text reader would give them, two a second."""

    def __init__(self):
        self.ms = 0
        self.rows = []

    def show(self, seconds, *now, **boxes):
        for _ in range(int(seconds * 2)):
            for place, text in now:
                self.rows.append(R.Line(self.ms, place, text))
            for place, (name, hp, *full) in boxes.items():
                self.rows.append(R.Line(self.ms, f"name {place}", name))
                self.rows.append(R.Line(self.ms, f"hp {place}", str(hp)))
                if full:
                    self.rows.append(R.Line(self.ms, f"of {place}", str(full[0])))
            self.ms += 500
        return self

    def say(self, text, seconds=1.5, **boxes):
        self.show(seconds, ("message", text), **boxes)
        return self.show(1)

    def choose(self, **boxes):
        return self.show(5, **boxes)


def battle():
    f = Film()
    team = ["Rex", "Dot", "| Am Iron", "Pip", "Primarina", "Zed"]
    listed = [(f"team {n + 1}", name) for n, name in enumerate(team)]
    f.show(3, *listed, ("kit 3", "Leftovcrs"), ("kit 4", "= ,,"))
    f.say("Rival sent out Lucario and Latios!")
    f.say("Go! | Am Iron and Ann’s Dot!")
    f.choose(
        p1a=("/ Am Iron", 187, 187),
        p1b=("Dot", 202, 202),
        p2a=("Latios", 100),
        p2b=("Lucarlo", 100),
    )
    f.say("The opposing Lucario used Detect!")
    f.say("The opposing Lucario protected itself!")
    f.say("Dot used Flare Blitz!")
    f.say("The opposing Lucario protected itself!")
    f.say("| Am Iron used lron Defense!")
    f.say("| Am Iron’s Defense rose sharply!")
    f.choose(
        p1a=("I Am Iron", 187, 187),
        p1b=("Dot", 202, 202),
        p2a=("Latios", 100),
        p2b=("Lucario", 100),
    )
    f.say("The opposing Latios used Thunder Wave!")
    f.say("Dot is paralyzed, so it may be unable to move!")
    f.say("The opposing Lucario used Aura Sphere!")
    f.show(0.5, p1a=("I Am Iron", 140, 187)).show(2, p1a=("I Am Iron", 95, 187))
    f.say("Dot used Flare Blitz!")
    f.show(2, p2b=("Lucario", 0))
    f.say("The opposing Lucario fainted!")
    # Recoil: one box on each side for a moment, which is not a new turn.
    f.show(1, p1b=("Dot", 150, 202), p2b=("Lucario", 0))
    f.say("Dot was damaged by the recoil!")
    f.show(2, ("pop-up p1", "I Am Iron's Leftovers"), p1a=("I Am Iron", 106, 187))
    f.say("Dot used Parting Shot!")
    f.say("The opposing Latios’s Attack and Sp. Atk fell!")
    f.say("Dot went back to Me!")
    f.choose(p1a=("I Am Iron", 106, 187), p2a=("Latios", 100))  # who comes in
    f.say("Go! Pip the Rank Master!")
    f.say("Rival sent out Rillaboom!")
    f.choose(
        p1a=("I Am Iron", 106, 187),
        p1b=("Pip", 177, 177),
        p2a=("Latios", 100),
        p2b=("Rillaboom", 100),
    )
    f.say("Pip has Mega Evolved into Mega Froslass!")
    f.say("Something nobody wrote a rule for happened!")
    f.say("You defeated Rival!")
    return f.rows


@pytest.fixture(scope="module")
def record():
    return R.game(battle(), "made-up", "regmd")


def moves(record):
    return [
        (e["turn"], e["actor"], e["data"]["move"], e["targets"])
        for e in record["events"]
        if e["kind"] == "move"
    ]


def test_every_move_has_its_turn_user_and_target(record):
    assert moves(record) == [
        (1, "p2:1", "Detect", []),
        (1, "p1:2", "Flare Blitz", ["p2:1"]),
        (1, "p1:3", "Iron Defense", []),
        (2, "p2:2", "Thunder Wave", ["p1:2"]),
        (2, "p2:1", "Aura Sphere", ["p1:3"]),
        (2, "p1:2", "Flare Blitz", ["p2:1"]),
        (2, "p1:2", "Parting Shot", ["p2:2"]),
    ]


def test_recoil_and_choosing_who_comes_in_do_not_start_turns(record):
    assert R.summary(record)["turns"] == 3


def test_the_events_add_up_to_the_board(record):
    third = boards(record)[3]
    assert third["p1:3"].place == "p1a"
    assert third["p1:3"].lower == pytest.approx(106 / 187, abs=1e-3)
    assert third["p1:2"].place is None and third["p1:2"].status == "par"
    assert third["p1:4"].place == "p1b"
    assert third["p2:1"].fainted
    assert third["p2:3"].place == "p2b"


def test_only_values_the_box_rested_on_are_kept(record):
    shown = [e["data"]["display"] for e in record["events"] if e["kind"] == "hp"]
    assert "95/187" in shown and "140/187" not in shown


def test_what_is_not_known_is_said(record):
    team = {e["actor"]: e["data"] for e in record["events"] if e["kind"] == "preview"}
    assert team["p1:3"] == {
        "name": "I Am Iron",
        "item": "Leftovers",
        "needs_review": True,
    }
    assert "item" not in team["p1:4"]
    assert team["p1:4"]["details"] == "Froslass"  # from its Mega Evolution
    assert any(
        "p" in p and "details is not known" in p for p in payload_problems(record)
    )
    odd = [e["data"]["text"] for e in record["events"] if e["kind"] == "unknown"]
    assert odd == ["Something nobody wrote a rule for happened!"]


def test_scenery_is_not_a_pokemon():
    noise = [R.Line(n * 9000, "name p2b", "Entei") for n in range(5)]
    team = {e["actor"] for e in R.game(battle() + noise, "g", "regmd")["events"]}
    assert "p2:4" not in team


def test_a_video_without_a_battle_is_refused():
    with pytest.raises(R.RecordingError, match="No moves"):
        R.game([R.Line(0, "message", "Holiday video, day one!")], "g", "regmd")


@pytest.mark.parametrize(
    ("text", "kind", "data"),
    [
        ("Rex used Bady Press!", "move", {"move": "Body Press"}),
        ("The opposing Rilfaboom used Wood Hamme!", "move", {"move": "Wood Hammer"}),
        ("It's super etfective on | Am Iron!", "effect", {"effect": "super effective"}),
        ("lt started to snow!", "field",
         {"field": "weather", "name": "snow", "state": "start"}),
        ("Rex's Lucarionite Z 1s reacting to Rival's Omni Ring!", "item",
         {"item": "Lucarionite Z"}),
        ("The opposing Latios was burned!", "status",
         {"status": "brn", "state": "set"}),
        ("Rex's Sp. Atk fell harshly!", "boost", [{"stat": "spa", "change": -2}]),
        ("You lost to Rival!", "result", {"winner": "p2"}),
    ],
)  # fmt: skip
def test_messages(text, kind, data):
    got = R.parse(text)
    assert got and (got["kind"], got["data"]) == (kind, data)


def drawn(places, high=592):
    """A frame with HP numbers drawn from the saved shapes."""
    PIL = pytest.importorskip("PIL.Image")
    saved = json.loads(R.DIGITS.read_text(encoding="utf-8"))
    frame = PIL.new("L", (1280, 592), 40)
    for place, text in places.items():
        left, top, size, step, white = R.UNITS[place]
        for back, digit in enumerate(reversed(text)):
            shape = PIL.frombytes(
                "L", (saved["width"], saved["height"]),
                base64.b64decode(saved["digits"][digit]),
            )  # fmt: skip
            shape = shape.point([white + v * (250 - white) // 255 for v in range(256)])
            shape = shape.resize((round(16 * size), round(22 * size)))
            at = (round(left - back * step), round(top))
            mask = shape.point([255 if v > white + 3 else 0 for v in range(256)])
            frame.paste(shape, at, mask)
    wide = round(1280 * high / 592)
    return frame.resize((wide, high)) if high != 592 else frame


@pytest.mark.parametrize("high", [592, 720])
@pytest.mark.parametrize("text", ["187", "202", "95", "36", "40", "7", "0"])
def test_hp_numbers(text, high):
    frame = drawn({"hp p1a": text, "hp p2b": text}, high)
    assert R.number(frame, "hp p1a") == text
    assert R.number(frame, "hp p2b") == text
    assert R.number(frame, "hp p1b") is None


def test_an_empty_place_is_not_read():
    frame = pytest.importorskip("PIL.Image").new("L", (1280, 592), 40)
    called = []
    assert not list(
        R.lines([(0, frame)], lambda i: called.append(i) or "x", lambda _: None)
    )
    assert not called
