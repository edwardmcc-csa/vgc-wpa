from wpa.opponent_hud import observe, suggest


def test_stable_intervals_and_candidates():
    samples = [
        (0, ["100%", "80%"]),
        (500, ["100%", "80%"]),
        (1000, ["80%", "80%"]),
        (1500, ["80%", "80%"]),
    ]
    rows = observe(samples)
    assert len(rows) == 3
    assert rows[-1]["data"]["lower"] == 0.79
    events = [dict(kind="move", ms=750, turn=1, targets=None, data={"move": "Hit"})]
    assert suggest(events, rows)[0]["positions"] == ["p2a"]
    assert events[0]["targets"] is None


def test_uncertain_damage():
    assert not observe([(0, ["110%", "10% 50%"]), (1000, ["110%", "10% 50%"])])
    assert not observe([(0, ["20%", ""]), (4000, ["20%", ""])])
    assert not suggest([], [])


def test_immunity():
    from wpa.opponent_hud import immunity_hints

    record = {
        "events": [
            {
                "data": {"text": "It doesn't affect A..."},
                "evidence": {"ref": f"ms:{ms}"},
            }
            for ms in [500, 1000]
        ]
    }
    action = dict(ms=0, kind="move", data={})
    assert immunity_hints([action], record)[0]["target_text"] == "A"
    assert not immunity_hints([action, dict(action, kind="switch")], record)
