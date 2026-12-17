from wpa.ladder_review import opening


def test_opening_counts_both_sides_and_ignores_later_faints():
    log = """|player|p1|Them
|player|p2|Us
|turn|1
|faint|p2a: A
|faint|p1b: B
|turn|2
|faint|p2b: C"""
    assert opening(log, "Them") == 0
    assert opening(log.replace("|faint|p1b: B", ""), "Them") == -1
