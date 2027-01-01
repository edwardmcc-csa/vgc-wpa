"""The ladder bot guesses hidden sets with this season's numbers, whole sets and the
clues from damage unless told otherwise (the PO, 31 December; issues 81, 98, 131), and
since 1 January with the teams seen before (103) and the new search (123)."""

from __future__ import annotations

from pathlib import Path

import pytest

from wpa import baseline_manifest as BM
from wpa import ladder as L
from wpa.hidden_usage import DEFAULT as SEASON
from wpa.known_teams import DEFAULT as TEAMS
from wpa.set_inference import DEFAULT as BOOK


def asked(*flags, fmt="regmd", server="local"):
    line = ["--server", server, "--format", fmt, *flags]
    return L.settings(L.parser().parse_args(line))


def guesses(a):
    return a.training_hidden_usage, a.whole_sets, a.damage_clues


@pytest.mark.parametrize("server", ["local", "showdown"])
def test_all_three_are_on_for_reg_md(server):
    assert guesses(asked(server=server)) == (SEASON, BOOK, True)


def test_each_can_be_left_out():
    assert guesses(asked("--no-training-hidden-usage")) == (None, BOOK, True)
    assert guesses(asked("--no-damage-clues")) == (SEASON, BOOK, False)
    # the clues are read into whole sets, so they go with them
    assert guesses(asked("--no-whole-sets")) == (SEASON, None, False)


@pytest.mark.parametrize("server", ["local", "showdown"])
def test_known_teams_and_the_new_search_are_on_for_reg_md(server):
    a = asked(server=server)
    assert a.known_teams == TEAMS and a.adaptive is True


def test_known_teams_can_be_left_out():
    assert asked("--no-known-teams").known_teams is None
    assert asked("--no-known-teams").adaptive is True
    # they lean on the whole sets, so they go with them
    assert asked("--no-whole-sets").known_teams is None
    assert asked("--known-teams", "mine.json").known_teams == Path("mine.json")


def test_the_new_search_can_be_left_out():
    from wpa.matches import search_of

    a = asked("--no-adaptive")
    assert a.adaptive is False and a.known_teams == TEAMS
    # the ranker has an order of its own: asking for it takes the old search
    assert asked("--ranker").adaptive is False and search_of(asked("--ranker")) is False
    with pytest.raises(SystemExit, match="--ranker"):
        search_of(asked("--ranker", "--adaptive"))


def test_both_stay_off_where_they_were_not_measured():
    from wpa import matches as M

    other = asked(fmt="regmc")
    assert other.known_teams is None and other.adaptive is False
    assert asked("--adaptive", fmt="regmc").adaptive is True
    local = M.parser().parse_args(["--format", "regmd"])
    assert local.known_teams is None and local.adaptive is False


def test_a_file_that_is_named_is_kept(tmp_path):
    mine, book = tmp_path / "mine.json", tmp_path / "book.json"
    flags = ["--training-hidden-usage", str(mine), "--whole-sets", str(book)]
    assert guesses(asked(*flags)) == (mine, book, True)


def test_other_formats_and_the_twin_games_stay_as_they_were():
    from wpa import matches as M

    # both files hold Reg M-D teams only
    assert guesses(asked(fmt="regmc")) == (None, None, False)
    assert guesses(M.parser().parse_args(["--format", "regmd"])) == (None, None, False)


def test_a_missing_file_stops_the_run_and_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as stop:
        L.check_guess_files(asked())
    said = str(stop.value)
    assert "python -m wpa.hidden_usage build" in said
    assert "--no-training-hidden-usage" in said
    assert "python -m wpa.set_inference build" in said and "--no-whole-sets" in said
    assert "python -m wpa.known_teams build" in said and "--no-known-teams" in said

    for path in (SEASON, BOOK, TEAMS):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text("{}", encoding="utf-8")
    L.check_guess_files(asked())
    BOOK.unlink()
    with pytest.raises(SystemExit) as stop:
        L.check_guess_files(asked())
    assert "hidden_usage" not in str(stop.value)
    L.check_guess_files(asked("--no-whole-sets"))


def test_a_frozen_run_notices_another_book_of_sets(tmp_path, monkeypatch):
    monkeypatch.setattr(BM, "_clock", lambda: {})
    monkeypatch.setattr(BM, "_git", lambda *_a: "")
    monkeypatch.setattr(BM, "changed_files", lambda: [])
    book = tmp_path / "book.json"
    book.write_text("one", encoding="utf-8")
    a = asked("--whole-sets", str(book), "--no-training-hidden-usage")
    before = BM.snapshot(BM.settings_of("wpa.ladder", a), inputs=())
    assert list(before["inputs"]) == [book.as_posix(), TEAMS.as_posix()]
    book.write_text("two", encoding="utf-8")
    after = BM.snapshot(BM.settings_of("wpa.ladder", a), inputs=())
    assert before["inputs"] != after["inputs"]
