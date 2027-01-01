"""Ladder mode (Week 19, Phase 5): the bot searches the ladder and plays one
game at a time, on Showdown's own server or, for a trial, on your local one.

    python -m wpa.ladder --server local --games 20        # the trial
    python -m wpa.ladder --server showdown --games 50     # the pilot

On Showdown it logs in as chasemunk with the password in your password file:
one line, the password, in `showdown_password.txt` in your user folder (make
it with `notepad %USERPROFILE%\\showdown_password.txt`). The file is read, never
printed, and refused if it is inside the repo. On the local server (started
as for the local runs) a sparring partner searches the ladder too, with the
pool's teams in turn, so the same code is tried before any real game.

The bot plays the pool's team 40 unless `--team` says otherwise, denies open
team sheets, and plays on Showdown's timer. Each game is kept in the pilot
folder (`reports/pilot_regmc`, or `reports/ladder_trial_regmc` for the trial):
`games.jsonl` (the result, the rating after it, the bot's decisions and time)
and the game's log in `logs/`, with the bot's own sheet. The run stops after
the games asked, or at the first crash, refused choice or timeout; running it
again carries on the numbering, and `summary.txt` covers every game so far."""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from wpa.capture_context import require_showdown
from wpa.matches import LIMITS, SETS_BOOK, TEAMS_BOOK, summary

REPO = Path(__file__).resolve().parents[1]
VS = "the ladder"
RATING = re.compile(r"^\|raw\|(.+?)'s rating: (\d+) &rarr; <strong>(\d+)</strong>")


def default_password_file() -> Path:
    return Path.home() / "showdown_password.txt"


def read_password(path: Path, repo: Path = REPO) -> str:
    """The password: the file's first line. The file must be outside the repo
    (so it can never be committed); it is not read if it is inside. Messages
    name the file, never what is in it."""
    path = Path(path)
    if path.resolve().is_relative_to(Path(repo).resolve()):
        raise SystemExit(
            f"The password file {path} is inside the repo: move it outside "
            "(your user folder is the default) and run this again."
        )
    if not path.exists():
        raise SystemExit(
            f"No password file at {path}. Make it with: notepad {path}\n"
            "Type the password on the first line, save, close, and run this again."
        )
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    first = next((x.strip() for x in lines if x.strip()), "")
    if not first:
        raise SystemExit(f"The password file {path} is empty.")
    return first


def to_id(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def ratings(lines: Iterable[str]) -> dict[str, tuple[int, int]]:
    """Each player's rating before and after the game, from the lines the
    server sends when a rated game ends; by the player's id."""
    out = {}
    for x in lines:
        m = RATING.match(x)
        if m:
            out[to_id(html.unescape(m.group(1)))] = (int(m.group(2)), int(m.group(3)))
    return out


def game_row(
    n: int,
    tag: str,
    lines: Sequence[str],
    *,
    me: str,
    opponent: str,
    won,
    finished: bool,
    turns: int,
    seconds: float,
    decisions: Sequence[Mapping],
    crashed: str,
    team: int,
) -> dict:
    """One game in the pilot folder, in the local runs' shape (so their
    summary reads it), with the ratings and the opponent's name."""
    quit_ = [x for x in lines if "lost due to inactivity" in x]
    inactive = None
    if quit_:
        inactive = "bot" if to_id(me) in to_id(quit_[0]) else "opponent"
    got = ratings(lines)
    mine, theirs = got.get(to_id(me)), got.get(to_id(opponent))
    if crashed == DROPPED_IN_GAME and not finished and won is None:
        won = False  # Showdown counts the game as lost (Week 21, game 223)
    return {
        "n": n,
        "k": n - 1,
        "vs": VS,
        "tag": tag,
        "time": time.strftime("%Y-%m-%d %H:%M"),
        "bot_team": team,
        "opponent": opponent,
        "won": won,
        "turns": turns,
        "seconds": seconds,
        "rating_before": mine[0] if mine else None,
        "rating": mine[1] if mine else None,
        "opp_rating": theirs[0] if theirs else None,
        "decisions": list(decisions),
        "errors": [x for x in _until_the_end(lines) if x.startswith("|error|")],
        "inactive": inactive,
        "crashed": crashed or ("" if finished else "unfinished"),
    }


def _until_the_end(lines: Sequence[str]) -> list[str]:
    """The game's lines up to its result: a choice that reaches the server
    after the game ended (an opponent who forfeited while the bot thought,
    pilot game 14) is refused there, but nothing was refused in the game."""
    out = []
    for x in lines:
        if x.startswith(("|win|", "|tie")):
            break
        out.append(x)
    return out


# Week 21 (14 Dec): twice the PC's connection to Showdown dropped while the bot
# waited for an opponent (Windows' "semaphore timeout"); the bot stopped, and the
# first time it never ended.
DROPPED_IN_GAME = "the connection to Showdown dropped during the game"
WAIT_BEFORE_LOGIN = 30  # seconds before logging in again, for the network to settle


def connection_lost(player) -> bool:
    """Whether the player's connection to the server has ended: poke_env's
    listening stops when the websocket closes, and nothing starts it again."""
    listening = getattr(
        getattr(player, "ps_client", None), "_listening_coroutine", None
    )
    return listening is not None and listening.done()


def after_search(tag: str, crashed: str, lost: bool, reconnects: int, most: int) -> str:
    """What the run does after a search: "play" (a game began; a drop during it
    is that game's crash, and the run stops), "log in again" (the connection
    dropped before a game began, and the run may still log in again), or
    "stop" (no game within the search's minutes, a crash, or no more logins)."""
    if tag:
        return "play"
    if lost and reconnects < most:
        return "log in again"
    return "stop"


def game_crash(crashed: str, lost: bool, finished: bool) -> str:
    """A game's crash: what was raised, or (when nothing was) the connection
    dropping before the game ended. A drop after the game's end is no crash of
    it: the next search sees the dead connection and logs in again."""
    if crashed or not lost or finished:
        return crashed
    return DROPPED_IN_GAME


def after_game(row: Mapping, reconnects: int, most: int, last: bool) -> str:
    """What the run does after a game's row: "play" (carry on), "log in again"
    (the connection dropped during the game, which is kept as lost; this counts
    against the same limit as a drop between games) or "stop"."""
    if not stop_reason(row):
        return "play"
    if (
        row.get("crashed") == DROPPED_IN_GAME
        and not stop_reason({**row, "crashed": ""})
        and reconnects < most
        and not last
    ):
        return "log in again"
    return "stop"


# After logging in again, how long to look for the dropped game's room (Showdown
# keeps it open, and may send it again), and how long to wait for it to end.
REJOIN_LOOK = 20.0
REJOIN_CAP = 20 * 60.0


async def _rejoin(
    bot,
    tag: str,
    look: float = REJOIN_LOOK,
    cap: float = REJOIN_CAP,
    step: float = 0.25,
) -> tuple[bool, bool | None]:
    """Whether the dropped game's room came back to the new bot within `look`
    seconds and, if so, how it ended: (came back, won), with won None when it
    did not end within `cap` seconds or the connection dropped again."""
    import asyncio

    start = time.time()
    while tag not in bot.battles:
        if time.time() - start > look or connection_lost(bot):
            return False, None
        await asyncio.sleep(step)
    battle = bot.battles[tag]
    while not battle.finished:
        if time.time() - start > cap or connection_lost(bot):
            return True, None
        await asyncio.sleep(step)
    return True, battle.won


def stop_reason(row: Mapping) -> str:
    """Why the run stops after this game: a crash, a choice the server
    refused, or a timeout (the bot lost on time, or a choice took longer than
    the local runs allow); empty to carry on. The opponent's timeout, and a
    choice the server could not take for what the bot could not know (a
    disabled move), do not stop it."""
    if row.get("crashed"):
        return f"a crash ({row['crashed']})"
    if any("[Invalid choice]" in e for e in row.get("errors", [])):
        return "a refused choice (see the game's log)"
    if row.get("inactive") == "bot":
        return "a timeout: the bot lost on time"
    for d in row.get("decisions", []):
        if d.get("kind") != "stale" and d["seconds"] > LIMITS.get(d["kind"], 55):
            return f"a timeout: a {d['kind']} choice took {d['seconds']:.0f} s"
    return ""


def pilot_rows(folder: Path) -> list[dict]:
    path = Path(folder) / "games.jsonl"
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    return [json.loads(x) for x in text.splitlines() if x.strip()]


def next_number(folder: Path) -> int:
    return 1 + len(pilot_rows(folder))


def pilot_summary(rows: Sequence[Mapping]) -> str:
    """The local runs' summary (record, crashes, illegal choices, timeouts,
    the clock), then the rating and why the last run stopped, if it did."""
    for row in rows:
        require_showdown(row)
    drops = [r for r in rows if r.get("crashed") == DROPPED_IN_GAME]
    # a game lost to a drop is a game lost, not a crash (Week 21)
    counted = [{**r, "crashed": ""} if r in drops else r for r in rows]
    out = [summary(counted)]
    if drops:
        out.append(f"Dropped connection during a game (counted as lost): {len(drops)}")
    rated = [r for r in rows if r.get("rating") is not None]
    if rated:
        first, last = rated[0], rated[-1]
        seen = [r["rating"] for r in rated]
        out.append(
            f"Rating: {first['rating_before']} before game {first['n']}, "
            f"{last['rating']} after game {last['n']} "
            f"(lowest {min(seen)}, highest {max(seen)})"
        )
    if rows and stop_reason(rows[-1]):
        out.append(f"Stopped after game {rows[-1]['n']}: {stop_reason(rows[-1])}")
    return "\n".join(out)


def packed_six(packed: str) -> list[str]:
    """A packed team's species in sheet order (the species field, or the name
    when the name is the species)."""
    out = []
    for entry in packed.split("]"):
        f = entry.split("|")
        out.append((f[1] if len(f) > 1 and f[1] else f[0]).strip())
    return out


def pick_records(rows: Sequence[Mapping], six: Sequence[str]) -> str:
    """Week 19, Task 11: the record of each lead and each four the bot picked
    (team preview's "/team 1623": sheet positions from 1, the first two
    leading), games with a result only. Kept, not used (the PO: "the sample
    size can complicate things")."""
    by: dict[str, dict[str, list[int]]] = {"lead": {}, "four": {}}
    for r in rows:
        if r.get("won") is None:
            continue
        pre = [d for d in r.get("decisions") or () if d.get("kind") == "preview"]
        msg = pre[0].get("choice", "") if pre else ""
        nums = [int(c) - 1 for c in msg.removeprefix("/team ").strip() if c.isdigit()]
        if len(nums) < 4 or max(nums) >= len(six):
            continue
        names = [six[i] for i in nums[:4]]
        for kind, key in (
            ("lead", " + ".join(sorted(names[:2]))),
            ("four", ", ".join(sorted(names))),
        ):
            rec = by[kind].setdefault(key, [0, 0])
            rec[0] += 1
            rec[1] += bool(r["won"])
    out = []
    for kind, title in (("lead", "By lead:"), ("four", "By four:")):
        if by[kind]:
            out.append(title)
            for key, (n, w) in sorted(by[kind].items(), key=lambda kv: -kv[1][0]):
                out.append(f"  {key}: {n} games, won {w}")
    return "\n".join(out)


def verify_with(bundle: str) -> None:
    """TLS connections made without naming their trusted roots (Showdown's
    battle server, through poke_env and asyncio) are checked against this CA
    bundle (certifi's, Mozilla's list) instead of the computer's own store.
    On the PO's computer the Windows store holds an expired Let's Encrypt
    cross-certificate that Python picks for the battle server's chain.
    Verification stays on; a caller that names its own roots is unchanged."""
    import ssl

    base = getattr(ssl.create_default_context, "base", ssl.create_default_context)

    def create_default_context(
        purpose=ssl.Purpose.SERVER_AUTH, *, cafile=None, capath=None, cadata=None
    ):
        if cafile is None and capath is None and cadata is None:
            cafile = bundle
        return base(purpose, cafile=cafile, capath=capath, cadata=cadata)

    create_default_context.base = base  # type: ignore[attr-defined]
    setattr(ssl, "create_default_context", create_default_context)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="The bot on the ladder.")
    p.add_argument("--server", choices=["local", "showdown"], default="local")
    p.add_argument("--games", type=int, default=1, help="games to play this run")
    p.add_argument("--team", type=int, default=40, help="the pool's team, 1 to 40")
    p.add_argument("--season", help="Optional Showdown ladder period")
    p.add_argument("--format", default="regmc", help="regmc or regmd")
    p.add_argument("--name", default=None, help="chasemunk on Showdown")
    p.add_argument("--password-file", type=Path, default=None)
    p.add_argument("--out", type=Path, default=None, help="the pilot folder")
    p.add_argument("--port", type=int, default=8000, help="the local server's")
    p.add_argument(
        "--ahead",
        type=int,
        default=0,
        help="turns the bot looks further in the endgame (Week 19; 0: off)",
    )
    p.add_argument(
        "--search-minutes", type=float, default=15, help="stop if no game starts"
    )
    p.add_argument(
        "--answers",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="team preview's answers rule against players in the book (Week 21; "
        "off since issue 140: it won 8%% of 200 local games, 40%% without it)",
    )
    p.add_argument(
        "--reconnects",
        type=int,
        default=3,
        help="times a run logs in again after the connection drops, between games "
        "or during one (Week 21; on Showdown)",
    )
    p.add_argument(
        "--book",
        type=Path,
        default=None,
        help="the opponent book (Week 19): on Showdown, "
        "reports/opponent_book_<format>.json",
    )
    p.add_argument("--no-book", action="store_true", help="play without the book")
    p.add_argument(
        "--mega-four",
        action="store_true",
        help="team preview: a four with no Mega takes one (Week 19, Task 11)",
    )
    p.add_argument(
        "--mix-leads",
        action="store_true",
        help="team preview: leads within a point of the best mixed (Week 19)",
    )
    p.add_argument(
        "--lead-turns",
        action="store_true",
        help="team preview: leads valued by playing turn 1 (Week 19, Task 11; "
        "on by default on Showdown)",
    )
    p.add_argument(
        "--no-lead-turns", action="store_true", help="team preview as before"
    )
    p.add_argument(
        "--two-turns",
        action="store_true",
        help="the best plays valued over two turns (Week 19, Task 6)",
    )
    p.add_argument(
        "--cores",
        type=int,
        default=0,
        help="the bot's pairs worked out on this many worker processes at once "
        "(Week 19, Task 9; 0: on one core)",
    )
    p.add_argument(
        "--ranker",
        action="store_true",
        help="the bot's search goes the plays in the ranker's order (Week 20, "
        "Task 5; fitted with `python -m wpa.ranker fit`)",
    )
    from wpa import guards, hidden_usage

    hidden_usage.add_switch(p)
    guards.add_switch(p)
    p.add_argument(
        "--whole-sets",
        nargs="?",
        type=Path,
        const=SETS_BOOK,
        default=None,
        metavar="FILE",
        help="the opponent's hidden sets guessed whole, every play counted by the "
        "chance that they can make it (issue 81; built with "
        "`python -m wpa.set_inference build`)",
    )
    p.add_argument(
        "--damage-clues",
        action="store_true",
        help="with --whole-sets: damage and turn order count in the guess at a "
        "hidden set too, such as an Assault Vest or a Choice item (issue 131)",
    )
    p.add_argument(
        "--known-teams",
        nargs="?",
        type=Path,
        const=TEAMS_BOOK,
        default=None,
        metavar="FILE",
        help="with --whole-sets: six Pokemon that another player was seen with "
        "before probably have the same sets (issue 103; built with "
        "`python -m wpa.known_teams build`)",
    )
    # in Reg M-D these four are on unless left out (`settings`)
    p.add_argument(
        "--no-training-hidden-usage",
        action="store_true",
        help="guess hidden sets from the usage statistics, not this season's games",
    )
    p.add_argument(
        "--no-whole-sets",
        action="store_true",
        help="one guess at each hidden set (this leaves out the damage clues and the "
        "known teams too)",
    )
    p.add_argument(
        "--no-damage-clues",
        action="store_true",
        help="whole sets without what damage and turn order say",
    )
    p.add_argument(
        "--no-known-teams",
        action="store_true",
        help="whole sets without the teams that other players were seen with",
    )
    p.add_argument(
        "--duels",
        action="store_true",
        help="with one Pokemon left on each side, the win chance counted turn by "
        "turn to the end (issue 82)",
    )
    p.add_argument(
        "--skip-rare",
        action="store_true",
        help="boards less likely than 1 in 100,000 are left out while a turn is "
        "worked out: turns with several spread moves go two to four times faster "
        "(issue 90)",
    )
    p.add_argument(
        "--no-skip-rare",
        action="store_true",
        help="keep all boards while a turn is worked out",
    )
    p.add_argument(
        "--adaptive",
        action="store_true",
        help="the bot's turn searched by `wpa.adaptive_search`: a short look at many "
        "plays, and the time to those that may be the best (issue 123)",
    )
    p.add_argument(
        "--no-adaptive",
        action="store_true",
        help="the search from before issue 123 (the new one is on in Reg M-D)",
    )
    p.add_argument(
        "--freeze",
        type=Path,
        default=None,
        help="the run's manifest (`wpa.baseline_manifest`): written before the "
        "first game; later runs play under it only while nothing has changed",
    )
    return p


def settings(a: argparse.Namespace) -> argparse.Namespace:
    """The options with their defaults filled in for the server chosen."""
    from wpa import hidden_usage

    live = a.server == "showdown"
    if a.name is None:
        a.name = "chasemunk" if live else "WPA Ladder"
    if a.password_file is None:
        a.password_file = default_password_file()
    if a.out is None:
        kind = "pilot" if live else "ladder_trial"
        a.out = Path(f"reports/{kind}_{a.format}")
    # the PO, 28 Nov: "I do want the turn 1 lead valuing on"
    a.lead_turns = (a.lead_turns or live) and not a.no_lead_turns
    a.skip_rare = not a.no_skip_rare
    # the PO, 31 Dec: this season's numbers, whole sets and damage clues are on.
    # Their files hold Reg M-D teams only.
    known = a.format == hidden_usage.FORMAT
    if a.no_training_hidden_usage:
        a.training_hidden_usage = None
    elif a.training_hidden_usage is None and known:
        a.training_hidden_usage = hidden_usage.DEFAULT
    if a.no_whole_sets:
        a.whole_sets = None
    elif a.whole_sets is None and known:
        a.whole_sets = SETS_BOOK
    a.damage_clues = not a.no_damage_clues and (
        a.damage_clues or (known and a.whole_sets is not None)
    )
    # the PO, 1 Jan: the teams seen before and the new search are on as well, the
    # search before its games against the twin had proven it (issue 123). Both were
    # measured in Reg M-D only. The ranker has an order of its own.
    if a.no_known_teams or a.whole_sets is None:
        a.known_teams = None
    elif a.known_teams is None and known:
        a.known_teams = TEAMS_BOOK
    a.adaptive = not a.no_adaptive and (a.adaptive or (known and not a.ranker))
    if a.no_book or (a.book is None and not live):
        a.book = None
    elif a.book is None:
        from wpa.book import DEFAULT

        a.book = Path(DEFAULT.format(fmt=a.format))
    return a


def check_guess_files(a: argparse.Namespace) -> None:
    """Stops before the login when a file that the bot guesses hidden sets with is
    missing, instead of playing without it."""
    lacking = [
        f"  {path}\n    make it:       python -m {how}\n    or without it: {off}"
        for path, how, off in (
            (
                a.training_hidden_usage,
                "wpa.hidden_usage build",
                "--no-training-hidden-usage",
            ),
            (a.whole_sets, "wpa.set_inference build", "--no-whole-sets"),
            (a.known_teams, "wpa.known_teams build", "--no-known-teams"),
        )
        if path is not None and not Path(path).is_file()
    ]
    if lacking:
        raise SystemExit(
            "No game was played. The bot guesses hidden sets with files that are "
            "not here:\n" + "\n".join(lacking)
        )


def frozen(a: argparse.Namespace) -> str | None:
    """Issue 2: the id of the engine this run plays as, for each game's row
    (None without `--freeze`). The manifest is written if it is not there yet;
    if it is, the run stops unless everything is still as it says."""
    if a.freeze is None:
        return None
    from wpa import baseline_manifest as BM

    now = BM.snapshot(BM.settings_of("wpa.ladder", a))
    if not a.freeze.exists():
        BM.write_once(a.freeze, now)
        print(f"Froze this engine in {a.freeze}")
        return BM.freeze_id(a.freeze)
    found = BM.differences(json.loads(a.freeze.read_text(encoding="utf-8")), now)
    if found:
        raise SystemExit(
            f"Not the engine of {a.freeze}, so no game was played:\n  "
            + "\n  ".join(found)
            + "\nPut it back as it was, or give --freeze a new file."
        )
    return BM.freeze_id(a.freeze)


async def _on(player, name: str, seconds: float = 60) -> None:  # pragma: no cover
    import asyncio

    for _ in range(int(seconds * 5)):
        if player.ps_client.logged_in.is_set():
            return
        await asyncio.sleep(0.2)
    raise SystemExit(
        f"Could not log in as {name} within {seconds:.0f} s. On Showdown, check "
        "the password file and that the name is right."
    )


async def _game(bot, sparring, limit: float) -> tuple[str, bool]:
    """One ladder search and its game: the tag of the game ("" if none started
    within the search limit) and whether the connection dropped (the wait ends
    at once, in the search or in the game)."""
    import asyncio

    before = set(bot.battles)
    plays = [bot.ladder(1)] + ([sparring.ladder(1)] if sparring else [])
    task = asyncio.ensure_future(asyncio.gather(*plays))
    start = time.time()

    def started() -> list[str]:
        return [t for t in bot.battles if t not in before]

    while not task.done():
        if connection_lost(bot):
            task.cancel()
            return (started() or [""])[0], True
        if not started() and time.time() - start > limit * 60:
            task.cancel()
            return "", False
        await asyncio.sleep(0.25)
    task.result()  # a crash in either side is raised here
    return (started() or [""])[0], False


async def _run(a) -> None:  # pragma: no cover - plays on a server
    import asyncio

    from poke_env.ps_client import AccountConfiguration, ShowdownServerConfiguration

    from wpa import matches as M
    from wpa.bot import EngineBot
    from wpa.play import kept_game

    M._use_format(a.format)
    pool = json.loads(Path(f"reports/bot/pool_{a.format}.json").read_text("utf-8"))
    if not 1 <= a.team <= len(pool):
        raise SystemExit(f"--team must be 1 to {len(pool)}")
    packed = pool[a.team - 1]["packed"]
    engine = frozen(a)  # before the login: a changed engine plays no game
    if a.server == "showdown":
        import certifi

        verify_with(certifi.where())
        read_password(a.password_file)  # a missing or empty file stops the run here
        server = ShowdownServerConfiguration
    else:  # the local server was checked before this
        server = M._server(a.port)
    print("Loading the engine (about a minute) ...")
    tools = M._tools()
    if a.training_hidden_usage:
        from wpa.hidden_usage import with_training_usage

        tools = with_training_usage(tools, a.training_hidden_usage)
    book = None
    logs = a.out / "logs"
    if a.book is not None:  # the opponent book (Week 19, Task 8)
        from dataclasses import replace

        from wpa import book as BK
        from wpa.damage import for_format

        dex, table = tools.dexes[a.format], tools.tables[a.format]
        hits_calc = for_format(tools.calc, a.format)  # Week 21: items from hits
        book = BK.load(a.book)
        for tag, text in BK.kept_logs([logs] if logs.exists() else []):
            BK.add_game(book, tag, text, dex, table, [a.name], calc=hits_calc)
        BK.save(book, a.book)
        tools = replace(tools, hidden=BK.BookStore(tools.hidden, book, dex, [a.name]))
        print(
            f"The opponent book ({a.book}): {len(book.players)} players, "
            f"{len(book.games)} games"
        )
    if a.cores:  # the pairs on several cores (Week 19, Task 9)
        tools = M.with_cores(tools, a.cores)
    if a.ranker:  # the ranker's order (Week 20, Task 5)
        tools = M.with_ranker(tools, a.format)
    if a.whole_sets:  # the opponent's sets, whole (issue 81)
        from wpa.whole_sets import with_whole_sets

        tools = with_whole_sets(tools, a.whole_sets)
    if a.damage_clues:  # and read from damage and turn order (issue 131)
        from wpa.whole_sets import with_clues

        tools = with_clues(tools, a.format)
    if a.known_teams:  # and a team seen before (issue 103)
        from wpa.whole_sets import with_known_teams

        tools = with_known_teams(tools, a.known_teams)
    if a.guards:  # when a foe will guard (issue 94)
        from wpa.guards import with_guards

        tools = with_guards(tools, a.guards)
    if a.duels:  # the last two counted (issue 82)
        tools = M.with_duels(tools)
    if a.skip_rare:  # next to impossible boards (issue 90)
        tools = M.without_rare(tools)
    if M.search_of(a):  # the search of issue 12 (issue 123)
        tools = M.with_adaptive(tools)

    def new_bot():
        """The bot, logged in afresh (at the start, and after a dropped
        connection): the password is read from its file each time."""
        live = a.server == "showdown"
        account = AccountConfiguration(
            a.name, read_password(a.password_file) if live else None
        )
        return EngineBot(
            tools,
            packed,
            a.format,
            account_configuration=account,
            server_configuration=server,
            start_timer_on_battle_start=True,
            ahead=a.ahead,
            mega_four=a.mega_four,
            mix_leads=a.mix_leads,
            lead_turns=a.lead_turns,
            two_turns=a.two_turns,
            answers=a.answers,
            log_level=30,  # Showdown's popups (a team refused) are shown
        )

    bot = new_bot()
    await _on(bot, a.name)
    sparring = None
    if a.server == "local":
        from wpa.opponents import StrongestMovePlayer

        sparring = StrongestMovePlayer(
            team=pool[0]["packed"],
            seed=19,
            account_configuration=AccountConfiguration("WPA Sparring", None),
            battle_format=M.format_id(a.format),
            server_configuration=server,
            accept_open_team_sheet=False,
            log_level=40,
        )
        await _on(sparring, "WPA Sparring")
    logs.mkdir(parents=True, exist_ok=True)
    n = next_number(a.out)
    print(
        f"Logged in as {a.name}. The bot plays team {a.team}: "
        f"{', '.join(pool[a.team - 1]['species'])}"
    )
    most = a.reconnects if a.server == "showdown" else 0
    played = reconnects = 0
    while played < a.games:
        if sparring is not None:
            sparring.update_team(pool[(n - 1) % len(pool)]["packed"])
        print(f"Game {n}: searching the ladder ...")
        start, crashed, tag, lost = time.time(), "", "", False
        try:
            tag, lost = await _game(bot, sparring, a.search_minutes)
        except Exception as e:  # kept, and the run stops
            crashed, lost = repr(e), connection_lost(bot)
        step = after_search(tag, crashed, lost, reconnects, most)
        if step == "log in again":
            reconnects += 1
            print(
                f"The connection to Showdown dropped before game {n} began: "
                f"logging in again in {WAIT_BEFORE_LOGIN} s ({reconnects} of {most})"
            )
            await asyncio.sleep(WAIT_BEFORE_LOGIN)
            bot = new_bot()
            try:
                await _on(bot, a.name, seconds=120)
            except SystemExit as e:  # the next search sees the dead connection
                print(e)
            continue
        if step == "stop" and lost:
            times = reconnects + 1
            print(f"The connection to Showdown dropped {times} times: stopped.")
            break
        if step == "stop" and not crashed:
            print(f"No game started within {a.search_minutes:.0f} minutes: stopped.")
            break
        # a crash in the search is kept as a game's row, and the run stops (as before)
        battle = bot.battles.get(tag)
        finished = bool(battle and battle.finished)
        crashed = game_crash(crashed, lost, finished)
        for _ in range(0 if lost else 40):  # the rating comes after the game ends
            if any("s rating: " in x for x in bot.lines.get(tag, [])):
                break
            await asyncio.sleep(0.5)
        lines = list(bot.lines.get(tag, []))
        row = game_row(
            n,
            tag,
            lines,
            me=bot.username,
            opponent=(battle.opponent_username or "") if battle else "",
            won=battle.won if battle else None,
            finished=finished,
            turns=battle.turn if battle else 0,
            seconds=round(time.time() - start, 1),
            decisions=[d for d in bot.records if d["battle"] == tag],
            crashed=crashed,
            team=a.team - 1,
        )
        row.update(
            platform="showdown", format=a.format, season=a.season, match_format="bo1"
        )
        if engine is not None:  # issue 2: which frozen engine played it
            row["freeze"] = engine
        step = after_game(row, reconnects, most, played + 1 >= a.games)
        if step == "log in again":  # the connection dropped during the game
            reconnects += 1
            print(
                f"The connection to Showdown dropped during game {n}: logging in "
                f"again in {WAIT_BEFORE_LOGIN} s ({reconnects} of {most})"
            )
            await asyncio.sleep(WAIT_BEFORE_LOGIN)
            bot = new_bot()
            try:
                await _on(bot, a.name, seconds=120)
                back, result = await _rejoin(bot, tag)
            except SystemExit as e:  # the next search sees the dead connection
                print(e)
                back, result = False, None
            row["rejoin"] = "room came back" if back else "room did not come back"
            print(f"Game {n}: Showdown's room {row['rejoin'].removeprefix('room ')}")
            if result is not None:  # the game ended after all: its result stands
                row["won"] = result
        with (a.out / "games.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        if battle is not None:
            text = kept_game(lines, battle.player_role or "p1", packed)
            (logs / f"{n:05d}-{tag}.log").write_text(text, encoding="utf-8")
            if book is not None and a.book is not None:  # for the next game
                from wpa import book as BK

                fmt = a.format
                from wpa.damage import for_format

                BK.add_game(
                    book,
                    tag,
                    text,
                    tools.dexes[fmt],
                    tools.tables[fmt],
                    [a.name],
                    calc=for_format(tools.calc, fmt),
                )
                BK.save(book, a.book)
        won = {True: "won", False: "lost", None: "no result"}[row["won"]]
        rating = f", rating {row['rating']}" if row["rating"] is not None else ""
        print(
            f"Game {n}: {won} against {row['opponent']} in {row['turns']} turns "
            f"({row['seconds']:.0f} s){rating}"
        )
        if step == "stop":
            print(f"Stopped: {stop_reason(row)}")
            break
        n += 1
        played += 1
    rows = pilot_rows(a.out)
    text = pilot_summary(rows)
    picks = pick_records(
        [r for r in rows if r.get("bot_team") == a.team - 1], packed_six(packed)
    )
    text += "\n" + picks if picks else ""
    (a.out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    print("\n" + text)


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    import asyncio

    from wpa.matches import _use_format, check_server

    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    a = settings(parser().parse_args(argv))
    check_guess_files(a)
    if a.server == "local":
        _use_format(a.format)
        check_server(a.port)
    asyncio.run(_run(a))


if __name__ == "__main__":  # pragma: no cover
    main()
