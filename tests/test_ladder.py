"""Week 19, Task 1 (Phase 5's tool): ladder mode. The bot searches the ladder
and plays one game at a time, on Showdown's own server as chasemunk or, for a
trial, on the local server. The password is read from a file the PO writes
outside the repo, and is never printed. Every game is kept with its decisions,
time and the rating after it; the run stops after the games asked, or at the
first crash, refused choice or timeout."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from wpa import ladder as L

# -- the password file -------------------------------------------------------


def test_the_password_is_the_files_first_line(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    f = tmp_path / "showdown_password.txt"
    f.write_bytes("﻿hunter2 \r\n".encode())  # as Notepad may save it
    assert L.read_password(f, repo=repo) == "hunter2"


def test_a_missing_password_file_says_how_to_make_it(tmp_path):
    f = tmp_path / "showdown_password.txt"
    with pytest.raises(SystemExit) as e:
        L.read_password(f, repo=tmp_path / "repo")
    assert str(f) in str(e.value) and "notepad" in str(e.value)


def test_an_empty_password_file_is_refused(tmp_path):
    f = tmp_path / "showdown_password.txt"
    f.write_text("\n\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        L.read_password(f, repo=tmp_path / "repo")


def test_a_password_file_inside_the_repo_is_refused_unread(tmp_path):
    repo = tmp_path / "repo"
    (repo / "secrets").mkdir(parents=True)
    f = repo / "secrets" / "showdown_password.txt"
    f.write_text("hunter2\n", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        L.read_password(f, repo=repo)
    assert "outside" in str(e.value) and "hunter2" not in str(e.value)


def test_the_default_password_file_is_in_your_user_folder():
    assert L.default_password_file() == Path.home() / "showdown_password.txt"


def test_the_password_file_is_also_kept_out_of_git():
    ignored = (Path(__file__).resolve().parents[1] / ".gitignore").read_text(
        encoding="utf-8"
    )
    assert "showdown_password.txt" in ignored.splitlines()


# -- the options -------------------------------------------------------------


def test_the_trial_is_local_and_the_pilot_is_chasemunk():
    a = L.settings(L.parser().parse_args([]))
    assert (a.server, a.games, a.team, a.name) == ("local", 1, 40, "WPA Ladder")
    assert a.out == Path("reports/ladder_trial_regmc")
    a = L.settings(L.parser().parse_args(["--server", "showdown", "--games", "50"]))
    assert (a.server, a.games, a.name) == ("showdown", 50, "chasemunk")
    assert a.out == Path("reports/pilot_regmc")
    a = L.settings(L.parser().parse_args(["--server", "showdown", "--format", "regmd"]))
    assert a.out == Path("reports/pilot_regmd")


def test_on_the_ladder_the_opponent_book_is_kept_unless_asked_not_to():
    """Week 19, Task 8: on Showdown the bot keeps the opponent book (each game
    added to it) and uses it; not in the local trial, or with --no-book."""
    live = ["--server", "showdown"]
    a = L.settings(L.parser().parse_args(live))
    assert a.book == Path("reports/opponent_book_regmc.json")
    assert L.settings(L.parser().parse_args(live + ["--no-book"])).book is None
    assert L.settings(L.parser().parse_args([])).book is None
    a = L.settings(L.parser().parse_args(live + ["--book", "elsewhere.json"]))
    assert a.book == Path("elsewhere.json")


# -- the rating after a game ---------------------------------------------------

LINES = [
    "|win|chasemunk",
    "|raw|Someone&#39;s Alt's rating: 1104 &rarr; <strong>1088</strong>"
    "<br />(-16 for losing)",
    "|raw|Chasemunk's rating: 1000 &rarr; <strong>1023</strong><br />(+23 for winning)",
]


def test_the_ratings_are_read_from_the_end_of_the_game():
    got = L.ratings(LINES)
    assert got["chasemunk"] == (1000, 1023)
    assert got["someonesalt"] == (1104, 1088)
    assert L.ratings(["|win|chasemunk"]) == {}


# -- one game's row ------------------------------------------------------------


def _row(n=1, lines=LINES, **kw):
    base: dict[str, Any] = dict(
        me="chasemunk",
        opponent="Someone's Alt",
        won=True,
        finished=True,
        turns=7,
        seconds=300.0,
        decisions=[{"battle": "b", "kind": "turn", "seconds": 30.0}],
        crashed="",
        team=39,
    )
    base.update(kw)
    return L.game_row(n, "battle-x-1", lines, **base)


def test_a_games_row_keeps_the_result_time_decisions_and_rating():
    r = _row()
    assert (r["n"], r["tag"], r["won"], r["turns"]) == (1, "battle-x-1", True, 7)
    assert (r["rating_before"], r["rating"]) == (1000, 1023)
    assert r["opp_rating"] == 1104 and r["opponent"] == "Someone's Alt"
    assert r["vs"] == "the ladder" and r["bot_team"] == 39
    assert r["errors"] == [] and r["inactive"] is None and r["crashed"] == ""


def test_who_lost_on_time_is_kept():
    r = _row(lines=["|-message|chasemunk lost due to inactivity."])
    assert r["inactive"] == "bot" and r["rating"] is None
    r = _row(lines=["|-message|Someone's Alt lost due to inactivity."])
    assert r["inactive"] == "opponent"


# -- when the run stops ----------------------------------------------------------


def test_the_run_stops_at_a_crash_a_refused_choice_or_a_timeout():
    assert L.stop_reason(_row()) == ""
    assert "crash" in L.stop_reason(_row(crashed="KeyError('x')"))
    assert "crash" in L.stop_reason(_row(finished=False))
    refused = ["|error|[Invalid choice] Can't move: Kingambit can't use"] + LINES
    assert "refused" in L.stop_reason(_row(lines=refused))
    lost = ["|-message|chasemunk lost due to inactivity."]
    assert "timeout" in L.stop_reason(_row(lines=lost))
    slow = [{"battle": "b", "kind": "turn", "seconds": 80.0}]
    assert "timeout" in L.stop_reason(_row(decisions=slow))


def test_the_opponents_timeout_or_an_unavailable_choice_is_not_a_stop():
    lost = ["|-message|Someone's Alt lost due to inactivity."]
    assert L.stop_reason(_row(lines=lost)) == ""
    hidden = ["|error|[Unavailable choice] Can't move: disabled"] + LINES
    assert L.stop_reason(_row(lines=hidden)) == ""


# -- the pilot folder ------------------------------------------------------------


def test_a_new_run_carries_on_the_numbering(tmp_path):
    assert L.next_number(tmp_path) == 1
    rows = [_row(1), _row(2)]
    (tmp_path / "games.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )
    assert L.next_number(tmp_path) == 3


def test_the_summary_gives_the_record_and_the_rating():
    rows = [
        _row(1),
        {**_row(2, won=False), "rating_before": 1023, "rating": 1007},
        {**_row(3), "rating_before": 1007, "rating": 1031},
    ]
    text = L.pilot_summary(rows)
    assert "Against the ladder: 2 wins of 3 games" in text
    assert "Rating: 1000 before game 1, 1031 after game 3" in text
    assert "lowest 1007, highest 1031" in text
    assert "Crashes: 0. Illegal choices: 0. Timeouts: 0." in text
    stopped = rows + [_row(4, crashed="RuntimeError()")]
    assert "Stopped after game 4: a crash" in L.pilot_summary(stopped)


# -- the connection to Showdown ----------------------------------------------


def test_showdowns_connection_is_checked_against_certifis_list(monkeypatch):
    """On the PO's computer, Windows' store holds an expired Let's Encrypt
    cross-certificate (ISRG Root X2 by X1, to 15 Sep 2025) that Python uses
    for Showdown's battle server; certifi's list verifies it. Verification
    stays on; only where the trusted roots come from changes, and a caller
    that names its own stays as it was."""
    import ssl

    seen = []

    def fake(purpose=ssl.Purpose.SERVER_AUTH, **kw):
        seen.append(kw)
        return "context"

    monkeypatch.setattr(ssl, "create_default_context", fake)
    L.verify_with("bundle.pem")
    assert ssl.create_default_context() == "context"
    ssl.create_default_context(cafile="own.pem")
    assert seen == [
        {"cafile": "bundle.pem", "capath": None, "cadata": None},
        {"cafile": "own.pem", "capath": None, "cadata": None},
    ]


def test_a_choice_sent_after_the_game_ended_is_not_a_refused_choice():
    """Pilot game 14: the opponent forfeited while the bot was thinking, and
    its choice reached the server after the game had ended."""
    ended = LINES + ["|l|vc54", "|error|[Invalid choice] There's nothing to choose"]
    r = _row(lines=ended)
    assert r["errors"] == [] and L.stop_reason(r) == ""
    during = ["|error|[Invalid choice] Can't move"] + LINES
    assert "refused" in L.stop_reason(_row(lines=during))


# -- a dropped connection (Week 21, 14 Dec) ----------------------------------------
#
# Twice the PC's connection to Showdown dropped (Windows' "semaphore timeout")
# while the bot waited for an opponent; it stopped, and the first time it never
# ended. Now a drop between games is seen at once, the bot logs in again and the
# same game is searched for, up to three times a run; a drop in a game is kept as
# that game's crash and the run stops.


class _Client:
    def __init__(self, done: bool = False) -> None:
        import concurrent.futures

        self._listening_coroutine = concurrent.futures.Future()
        if done:
            self._listening_coroutine.set_result(None)


class _Bot:
    """A bot whose search never ends; its connection drops after `drop` s,
    and a game begins after `game` s."""

    def __init__(self, drop: float | None, game: float | None = None) -> None:
        import time

        self.ps_client = _Client()
        self.battles: dict[str, Any] = {}
        self.t0, self.drop, self.game = time.time(), drop, game

    async def ladder(self, n: int) -> None:
        import asyncio
        import time

        while True:
            now = time.time() - self.t0
            if self.game is not None and now > self.game:
                self.battles.setdefault("battle-1", object())
            done = self.ps_client._listening_coroutine.done()
            if self.drop is not None and now > self.drop and not done:
                self.ps_client._listening_coroutine.set_result(None)
            await asyncio.sleep(0.05)


def test_a_dropped_connection_is_seen():
    import types

    assert not L.connection_lost(types.SimpleNamespace(ps_client=_Client()))
    assert L.connection_lost(types.SimpleNamespace(ps_client=_Client(done=True)))
    assert not L.connection_lost(types.SimpleNamespace())  # no client yet


def test_a_drop_while_searching_ends_the_search_at_once():
    import asyncio
    import time

    t = time.time()
    tag, lost = asyncio.run(asyncio.wait_for(L._game(_Bot(drop=0.3), None, 15), 10))
    assert (tag, lost) == ("", True) and time.time() - t < 5


def test_a_drop_in_a_game_ends_the_wait_for_it():
    import asyncio

    game = L._game(_Bot(drop=0.6, game=0.2), None, 15)
    tag, lost = asyncio.run(asyncio.wait_for(game, 10))
    assert (tag, lost) == ("battle-1", True)


def test_after_a_drop_between_games_the_bot_logs_in_again_up_to_three_times():
    assert L.after_search("battle-1", "", False, 0, 3) == "play"
    assert L.after_search("", "", True, 0, 3) == "log in again"
    assert L.after_search("", "OSError(121)", True, 2, 3) == "log in again"
    assert L.after_search("", "", True, 3, 3) == "stop"
    assert L.after_search("", "", False, 0, 3) == "stop"  # no game in 15 minutes
    assert L.after_search("", "KeyError('x')", False, 0, 3) == "stop"
    assert L.after_search("battle-1", "", True, 0, 3) == "play"  # kept, then stops


def test_a_drop_in_a_game_is_kept_as_its_crash():
    assert "crash" in L.stop_reason(_row(crashed=L.DROPPED_IN_GAME))


def test_the_ladder_logs_in_again_three_times_unless_asked():
    assert L.parser().parse_args([]).reconnects == 3
    assert L.parser().parse_args(["--reconnects", "0"]).reconnects == 0


# -- a drop during a game (Week 21, 15 Dec) ----------------------------------------
#
# A drop during a game (game 223) used to stop the run. Now the game is kept as
# lost, the bot logs in again (counted against the same --reconnects) and carries
# on. After logging in again it looks for a short while for the game's room: if
# Showdown sent it again, the bot waits for it to end and keeps its result.


def _dropped(**kw):
    return _row(won=None, finished=False, crashed=L.DROPPED_IN_GAME, **kw)


def test_a_drop_after_the_games_end_is_not_the_games_crash():
    assert L.game_crash("", True, True) == ""
    assert L.game_crash("", True, False) == L.DROPPED_IN_GAME
    assert L.game_crash("", False, False) == ""
    assert L.game_crash("KeyError('x')", True, False) == "KeyError('x')"


def test_a_game_lost_to_a_drop_is_a_loss_not_no_result():
    assert _dropped()["won"] is False
    assert _row(won=True)["won"] is True
    assert _row(won=False)["won"] is False
    assert _row(won=None, finished=False, crashed="KeyError('x')")["won"] is None


def test_after_a_drop_in_a_game_the_bot_logs_in_again_up_to_the_same_limit():
    assert L.after_game(_row(), 0, 3, False) == "play"
    assert L.after_game(_dropped(), 0, 3, False) == "log in again"
    assert L.after_game(_dropped(), 2, 3, False) == "log in again"
    assert L.after_game(_dropped(), 3, 3, False) == "stop"
    assert L.after_game(_dropped(), 0, 0, False) == "stop"  # local runs, or 0
    assert L.after_game(_dropped(), 0, 3, True) == "stop"  # the last game asked
    assert L.after_game(_row(crashed="KeyError('x')"), 0, 3, False) == "stop"
    slow = [{"battle": "b", "kind": "turn", "seconds": 80.0}]
    assert L.after_game(_row(decisions=slow), 0, 3, False) == "stop"


def test_a_drop_does_not_hide_a_refused_choice_in_the_same_game():
    refused = ["|error|[Invalid choice] Can't move: Kingambit can't use"]
    assert L.after_game(_dropped(lines=refused), 0, 3, False) == "stop"


def test_the_summary_counts_a_game_lost_to_a_drop_as_a_loss():
    text = L.pilot_summary([_row(1), _dropped(n=2)])
    assert "1 wins of 2 games" in text
    assert "Crashes: 0" in text
    assert "Dropped connection during a game (counted as lost): 1" in text
    assert "Dropped connection" not in L.pilot_summary([_row(1)])


def _rejoin_run(back, ends, won=True, drop=None, look=0.4, cap=1.0):
    import asyncio
    import types

    async def go():
        bot = types.SimpleNamespace(ps_client=_Client(), battles={})
        battle = types.SimpleNamespace(finished=False, won=None)

        async def script():
            if back is not None:
                await asyncio.sleep(back)
                bot.battles["battle-1"] = battle
            if ends is not None:
                await asyncio.sleep(ends)
                battle.finished, battle.won = True, won
            if drop is not None:
                await asyncio.sleep(drop)
                bot.ps_client._listening_coroutine.set_result(None)

        asyncio.ensure_future(script())
        return await L._rejoin(bot, "battle-1", look=look, cap=cap, step=0.02)

    return asyncio.run(go())


def test_a_game_room_that_does_not_come_back_is_a_lost_game():
    assert _rejoin_run(None, None) == (False, None)


def test_a_game_room_that_comes_back_is_waited_for_and_its_result_kept():
    assert _rejoin_run(0.1, 0.1, won=True) == (True, True)
    assert _rejoin_run(0.1, 0.1, won=False) == (True, False)


def test_a_room_that_comes_back_but_never_ends_or_drops_again_has_no_result():
    assert _rejoin_run(0.1, None, cap=0.3) == (True, None)
    assert _rejoin_run(0.1, None, drop=0.1) == (True, None)
