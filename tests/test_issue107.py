"""Focused twin configurations and seat/eligibility reporting."""

from wpa import twins as T


def test_settled_switches_can_be_left_out():
    runs = T.runs(("duels", "whole-sets"))
    assert len(runs) == 4
    for run in runs:
        assert set(run.ours) | set(run.theirs) == {"duels", "whole-sets"}
        assert not set(run.ours) & set(run.theirs)


def test_seat_and_eligible_counts_do_not_treat_missing_data_as_false():
    rows = [
        {"role": "p1", "won": True, "decisions": [{"eligible": ["duels"]}]},
        {"role": "p2", "won": False, "decisions": [{"eligible": []}]},
        {"role": "p1", "won": True, "decisions": []},
    ]
    assert T.seat_counts(rows) == {"p1": (2, 2), "p2": (0, 1)}
    assert T.eligible_game(rows[0], [], "duels") is True
    assert T.eligible_game(rows[1], [], "duels") is None
    assert T.eligible_game(rows[2], [], "duels") is None
    assert T.eligible_game(rows[1], [{"eligible": []}], "duels") is False


def _game(n: int, sheets: tuple[str, str]) -> tuple[str, str]:
    lines = []
    for role, sheet in zip(("p1", "p2"), sheets):
        lines += [f"|player|{role}|P{role}|x|1200", f"|showteam|{role}|{sheet}"]
    return f"g{n}", "\n".join([*lines, "|win|Pp1"])


def _sheet(item: str) -> str:
    mons = ("Abra", "Bagon", "Cubone", "Doduo", "Eevee", "Finneon")
    return "]".join(f"{m}||{item}|x|tackle||||||50|" for m in mons)


def test_ladder_teams_come_from_games_nothing_learned_from():
    """The book of sets (`--whole-sets`) knows every team of the training games: with
    those it would look better than it is on the ladder."""
    games = [
        _game(1, (_sheet("known"), _sheet("known"))),
        _game(2, (_sheet("a"), _sheet("rare"))),
        _game(3, (_sheet("a"), _sheet("closed"))),
    ]
    splits = {"g1": "train", "g2": "validation", "g3": "test"}
    pool = T.ladder_pool(games, splits)
    assert {p["packed"] for p in pool} == {_sheet("a"), _sheet("rare")}


def test_ladder_teams_come_up_as_often_as_on_the_ladder():
    """Drawn game by game: no half of the pool is kept for the popular ones."""
    games = [_game(n, (_sheet("popular"), _sheet(f"own{n}"))) for n in range(300)]
    splits = {f"g{n}": "validation" for n in range(300)}
    pool = T.ladder_pool(games, splits, limit=50)
    assert len(pool) == 50 == len({p["packed"] for p in pool})
    assert pool == T.ladder_pool(games, splits, limit=50)
    counts = {p["packed"]: p["count"] for p in pool}
    assert counts[_sheet("popular")] == 300
    assert sum(1 for n in counts.values() if n == 1) == 49


def test_two_spread_moves_make_a_turn_where_rare_boards_matter():
    from types import SimpleNamespace

    from wpa.advise import several_spread
    from wpa.choices import Action

    data = {
        "heatwave": {"target": "allAdjacentFoes", "category": "Special"},
        "tackle": {"target": "normal", "category": "Physical"},
        "stringshot": {"target": "allAdjacentFoes", "category": "Status"},
    }
    rv = SimpleNamespace(move=lambda m: data[m])

    def side(*moves):
        return [(tuple(Action(i, "move", move=m) for i, m in enumerate(moves)), 1.0)]

    wave = side("heatwave", "tackle")
    assert several_spread(rv, {"p1": wave, "p2": wave})
    assert several_spread(rv, {"p1": side("heatwave", "heatwave"), "p2": []})
    assert not several_spread(rv, {"p1": wave, "p2": side("tackle", "stringshot")})
    assert not several_spread(None, {"p1": wave, "p2": wave})


def _written(folder, run, wins: int, games: int, eligible):
    import json

    from wpa import matches as M

    a = M.parser().parse_args(T.argv(run, games, folder, folder))
    out = folder / M.run_name(a)
    out.mkdir(parents=True)
    d = {"kind": "turn", "seconds": 1.0, "why": "", "stopped": False}
    ours, theirs = [], []
    for k in range(games):
        x = d if eligible is None else {**d, "eligible": eligible(k)}
        row = {"k": k, "vs": out.name, "role": "p1", "won": k < wins, "crashed": ""}
        ours.append(json.dumps({**row, "decisions": [x]}))
        theirs.append(json.dumps({"k": k, "decisions": [x]}))
    (out / "part-0.jsonl").write_text("\n".join(ours))
    (out / "opp-part-0.jsonl").write_text("\n".join(theirs))


def test_the_report_shows_the_games_in_which_a_switch_could_act(tmp_path):
    def eligible(k):
        return ["models", "whole-sets", *(["duels"] if k < 10 else [])]

    _written(tmp_path, T.runs()[0], 30, 40, eligible)
    text = T.report(tmp_path)
    part = text.split("Only the games in which it could make a difference:")[1]
    assert "Last two counted to the end" in part.split("\n\n")[0]
    assert "10 of 10" in part and "The new models" not in part.split("\n\n")[0]
    assert "The side that sends the challenge won 30 of 40 (75%" in text


def test_older_games_say_nothing_about_it(tmp_path):
    _written(tmp_path, T.runs()[0], 30, 40, None)
    assert "Only the games" not in T.report(tmp_path)


def test_an_uneven_share_of_the_seats_needs_a_reason_after_600_games(tmp_path):
    _written(tmp_path / "few", T.runs()[0], 340, 599, None)
    assert "find the reason" not in T.report(tmp_path / "few")
    _written(tmp_path / "many", T.runs()[0], 340, 600, None)
    assert "find the reason" in T.report(tmp_path / "many")
    _written(tmp_path / "even", T.runs()[0], 310, 600, None)
    assert "find the reason" not in T.report(tmp_path / "even")


def test_models_that_are_in_use_already_are_noticed(tmp_path):
    for name, text in (("new", "a"), ("live", "b")):
        (tmp_path / name / "regmd").mkdir(parents=True)
        (tmp_path / name / "regmd" / "policy.json").write_text(text)
    assert not T.in_use(tmp_path / "new", tmp_path / "live")
    (tmp_path / "live" / "regmd" / "policy.json").write_text("a")
    assert T.in_use(tmp_path / "new", tmp_path / "live")
    assert not T.in_use(tmp_path / "gone", tmp_path / "live")


def test_endgame_start_requires_three_faints_each_before_the_turn():
    from wpa.twin_endgames import ending_turn

    log = (
        "|turn|1\n"
        + "\n".join(f"|faint|{role}a: {n}" for role in ("p1", "p2") for n in range(3))
        + "\n|turn|2"
    )
    assert ending_turn(log) == 2
    assert ending_turn(log.replace("|faint|p2a: 2", "")) is None


def test_endings_come_from_unseen_games_only():
    from wpa.twin_endgames import discover

    assert list(discover([("t", "|turn|1")], {"t": "train"})) == []
    assert list(discover([("t", "|turn|1")], {})) == []


def test_every_pair_of_plays_is_counted_before_a_play_is_chosen(monkeypatch):
    """All boards after the turn go into one count (as with `--duels`), and only the
    side with the count on takes its numbers from it."""
    from types import SimpleNamespace

    from wpa import duel as D
    from wpa.choices import Action
    from wpa.twin_endgames import play

    good, bad = (Action(0, "move", move="a"),), (Action(0, "move", move="b"),)

    class Resolver:
        def resolve(self, sides, field, chosen):
            return [SimpleNamespace(prob=1.0, winner=None, sides=chosen, field=field)]

        def move(self, m):
            return {}

    counted = []

    def fake_counted(pt, plays, four, full, most, stop):
        counted.append((most, sorted(full)))
        return "count"

    def fake_values(pt, duel):
        assert duel == "count"
        chance = {good: 0.9, bad: 0.1}

        class Values:
            def for_role(self, r):
                return lambda mine, theirs: chance[mine]

        return Values()

    class Plain:
        def __init__(self, *a):
            pass

        def for_role(self, r):
            return lambda mine, theirs: {good: 0.1, bad: 0.9}[mine]

    from wpa import attribution as A

    monkeypatch.setattr(D, "counted", fake_counted)
    monkeypatch.setattr(D, "turn_values", fake_values)
    monkeypatch.setattr(A, "TurnValues", Plain)
    monkeypatch.setattr(A, "strong_mixes", lambda tv, plain, strength: plain)
    monkeypatch.setattr("wpa.ahead.ended", lambda sides, four: 1.0)
    monkeypatch.setattr("wpa.ahead.left", lambda side, four: 1)
    pt = SimpleNamespace(rv=Resolver(), sides={}, fld=None, bw=None)
    seen = []
    resolve = pt.rv.resolve
    pt.rv.resolve = lambda s, f, c: seen.append(dict(c)) or resolve(s, f, c)
    four = {"p1": {0}, "p2": {0}}
    assert play(pt, four, lambda *_: [bad, good], 1.0, "p2", 1) == ("p1", 1)
    assert counted == [(1500, ["p1", "p2"])]
    assert seen[-1] == {"p1": bad, "p2": good}


def test_the_endings_report_counts_each_position_once():
    from wpa.twin_endgames import report

    def pair(tag, n, one, two):
        base = {"tag": tag, "repeat": n}
        return [
            {**base, "enabled": "p1", "winner": one},
            {**base, "enabled": "p2", "winner": two},
        ]

    rows = [*pair("a", 0, "p1", "p2"), *pair("a", 1, "p1", "p1")]
    rows += [*pair("b", 0, "p2", "p2"), *pair("c", 0, None, "p1")]
    rows += pair("d", 0, "p1", "p1")[:1]  # half a pair: not counted
    text = report(rows)
    assert "2 real positions, 6 endings" in text and "won 62.5%" in text
    assert "won from both seats with the count: 1" in text
    assert "the same side won either way: 2" in text
    assert "(left out): 1" in text
    assert report([]) == "No endings played yet."


def test_endgame_simulation_runs_both_enabled_seats():
    from types import SimpleNamespace

    from wpa.choices import Action
    from wpa.twin_endgames import play

    action = (Action(0, "move", move="tackle"),)

    class Resolver:
        def resolve(self, sides, field, selected):
            return [SimpleNamespace(prob=1.0, winner="p1", sides=sides, field=field)]

    sides = {r: [{"active": True, "fainted": False}] for r in ("p1", "p2")}
    pt = SimpleNamespace(rv=Resolver(), sides=sides, fld=None, bw=lambda _: [])
    four = {r: {0} for r in sides}
    for seat in sides:
        assert play(pt, four, lambda *_: [action], 0.0, seat, 1) == ("p1", 1)
