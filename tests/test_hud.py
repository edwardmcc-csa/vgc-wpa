from wpa.hud import countdowns, hp_rows
from wpa.hud_demo import demo
from wpa.reconstruct import reconstruct
from wpa.video_import import capture


def readings(*strings):
    return [(i * 1000, str(i), s) for i, s in enumerate(strings)]


def test_clock_and_hp():
    result = demo()
    assert [r["turn"] for r in result["events"]] == [1, 1, 2]
    assert all(r["needs_review"] for r in result["events"])
    hp = result["events"][1]
    assert hp["data"]["lower"] == hp["data"]["upper"] == 0.5
    assert hp["actor"] is None and len(hp["refs"]) == 2


def test_static_clock_and_after_match():
    assert not countdowns(readings("07:00", "07:00", "07:00"), [3500])
    assert not countdowns(readings("07:00", "06:59", "06:58"), [])


def test_replacement_menu_does_not_split():
    samples = readings("6:30", "6:29", "6:28", "", "6:27", "6:26", "6:25")
    assert len(countdowns(samples, [8000])) == 1


def test_hp():
    samples = readings("78/160", "78/160", "8/160", "8/160")
    assert len(hp_rows(samples, {})) == 1
    assert hp_rows(samples, {"p1:1": 160, "p1:2": 160})[0]["actor"] is None
    assert hp_rows(samples, {"p1:2": 160})[0]["actor"] == "p1:2"
    assert not hp_rows(readings("99/160", "999/160", "20/20", "20/20"), {})
    assert not hp_rows(readings("Ability 123/160", "Held Item 123/160"), {})


def test_manual_windows_win():
    raw = capture(["06:30", "06:29", "06:28", "Alpha used Surf!"], "a", "test")
    notes = {"game_id": "a", "turns": [[4, 0, 4000]]}
    result = reconstruct(raw, notes, auto_hud=True)
    assert not result["inferred_turns"]
    assert result["events"][0]["turn"] == 4


def test_no_clock_or_long_gap():
    raw = capture(
        ["06:30", "06:29", "06:28", "Alpha used Surf!", "Bravo used Dig!"], "a", "test"
    )
    raw["events"][-1]["evidence"]["ref"] = "ms:75000"
    assert [
        e["turn"] for e in reconstruct(raw, {"game_id": "a"}, auto_hud=True)["events"]
    ] == [1, 0]
    assert all(e["turn"] == 0 for e in reconstruct(raw, {"game_id": "a"})["events"])
