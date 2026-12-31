"""The engine as a player (Week 16, Phase 3): it plays whole games on a
Showdown server, on its own.

At each choice it reads its own stream of the game (what Showdown sends that
player), turns it into the log a spectator sees (`live_log`), and asks the
advice for its best play by win chance (`wpa.advise`): the same engine as the
replay report. The opponent's sheet is hidden (the bot denies open team
sheets), so their sets are believed from the usage statistics and what the
game shows. Its own sets, stat points included, it knows.

Only choices Showdown's own request allows are sent: the engine's choice is
looked up among them (`order_for`); one it cannot find is replaced by a legal
choice at random, and the reason kept. The bot never stalls: if the advice
fails, a legal choice is sent and the failure kept. Week 17: if the advice
has not answered 50 seconds into a turn, a legal choice is sent then
(`answer_within`), and a choice whose request has passed is never sent
(`Requests`), so one late turn cannot put the bot out of step.

This module needs poke_env (as `wpa.battle` does) but not vgc_bench."""

from __future__ import annotations

import asyncio
import random
import re
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from wpa.advise import Pick

# --------------------------------------------------------------------------
# The log as a spectator sees it
# --------------------------------------------------------------------------

_HP = re.compile(r"(\d+)/(\d+)((?: \w+)?)")
_ROLE = re.compile(r"(p[12])[a-d]?: ")


def public_hp(token: str) -> str:
    """A hit-point token of the player's own stream ("37/175 par") as the other
    player and a replay show it. Champions shows floor(100 * hp / max), at
    least 1 while standing, marked at 20 (y over a fifth, r at or under) and
    at 50 (g over half, y at or under): Showdown's `Pokemon.getHealth`."""
    m = _HP.fullmatch(token)
    if not m:
        return token
    hp, top, status = int(m[1]), int(m[2]), m[3]
    if hp == 0:
        return token
    pct = 100 * hp // top or 1
    shown = f"{pct}/100"
    if pct == 20:
        shown += "y" if hp * 5 > top else "r"
    elif pct == 50:
        shown += "g" if hp * 2 > top else "y"
    return shown + status


def public_line(line: str, role: str) -> str | None:
    """One line of the player's stream as a spectator gets it, or None for a
    line only the player gets: a request, the open team sheet question and its
    answers, the private clock line. The player's own hit points are exact in
    its stream and shown as a spectator sees them (`public_hp`)."""
    if not line.startswith("|") or line.startswith("|request|"):
        return None
    if "otsrequest" in line or line.startswith("|inactive|Time left:"):
        return None
    p = line.split("|")
    who = _ROLE.match(p[2]) if len(p) > 3 else None
    if who and who.group(1) == role:
        p = p[:3] + [public_hp(x) for x in p[3:]]
    return "|".join(p)


def live_log(lines: Iterable[str], role: str) -> str:
    """The game so far as a replay's log shows it."""
    kept = (public_line(x, role) for x in lines)
    return "\n".join(x for x in kept if x is not None)


# --------------------------------------------------------------------------
# The bot's own team
# --------------------------------------------------------------------------

_SP_NAMES = ("HP", "Atk", "Def", "SpA", "SpD", "Spe")


def paste_from_packed(packed: str) -> str:
    """A team in Showdown's packed form as a team paste (`replay.parse_team`
    reads it), stat points written as EVs, as Showdown exports them."""
    blocks = []
    for entry in packed.split("]"):
        f = (entry.split("|") + [""] * 12)[:12]
        name, species, item, ability, moves, nature, evs, gender = f[:8]
        head = f"{name} ({species})" if species and species != name else name
        head += f" ({gender})" if gender else ""
        head += f" @ {item}" if item else ""
        out = [head, f"Ability: {ability}", f"Level: {f[10] or 50}"]
        points = [int(x or 0) for x in evs.split(",")] if evs else []
        if any(points):
            out.append(
                "EVs: " + " / ".join(f"{n} {s}" for n, s in zip(points, _SP_NAMES) if n)
            )
        if nature:
            out.append(f"{nature} Nature")
        out += [f"- {m}" for m in moves.split(",") if m]
        blocks.append("\n".join(out))
    return "\n\n".join(blocks)


def team_message(pick: Pick) -> str:
    """Team preview's answer: the four by sheet position, the leads first."""
    return "/team " + "".join(str(i + 1) for i in (*pick.leads, *pick.back))


def engine_tag(battle_tag: str) -> str:
    """The engine's name for a live game: its room without "battle-"."""
    return battle_tag.removeprefix("battle-")


def their_species(lines: Iterable[str], role: str) -> list[str]:
    """The other side's six, as team preview shows them."""
    other = "p2" if role == "p1" else "p1"
    out = []
    for x in lines:
        p = x.split("|")
        if x.startswith("|poke|") and len(p) > 3 and p[2] == other:
            out.append(p[3].split(",")[0].strip())
    return out


def sheet_idents(request: Mapping) -> list[str]:
    """The player's six as Showdown names them ("p1: Arcanine"), in sheet
    order: team preview's request lists them so."""
    return [p["ident"] for p in request["side"]["pokemon"]]


def fixed_pick(order: str) -> Pick:
    """A team preview given in Showdown's team order ("1346": the 1st and
    3rd of the sheet lead, the 4th and 6th behind)."""
    n = [int(c) - 1 for c in order]
    if len(n) != 4 or len(set(n)) != 4 or not all(0 <= i < 6 for i in n):
        raise ValueError(f"a team preview is four different places, 1 to 6: {order}")
    return Pick((n[0], n[1]), (n[2], n[3]))


def own_species(request: Mapping) -> list[str]:
    """The player's six species in sheet order, from team preview's request
    ("Froslass, L50, F" -> "Froslass")."""
    return [
        (p.get("details") or p.get("ident", "").split(": ", 1)[-1]).split(",")[0]
        for p in request["side"]["pokemon"]
    ]


def _name(ident: str) -> str:
    return ident.split(": ", 1)[-1]


# --------------------------------------------------------------------------
# What the bot says to Showdown
# --------------------------------------------------------------------------


def decision_kind(log: str, force_switch: Sequence[bool]) -> str:
    """ "turn" (a turn's start), "replacement" (a switch after something fell,
    at the turn's end) or "pivot" (a switch asked for during the turn: a
    switching move, an Eject Button)."""
    if not any(force_switch):
        return "turn"
    lines = log.rstrip("\n").split("\n")
    starts = [i for i, x in enumerate(lines) if x.startswith("|turn|")]
    after = lines[starts[-1] + 1 :] if starts else lines
    return "replacement" if "|upkeep" in after else "pivot"


def own_places(request: Mapping, idents: Sequence[str]) -> dict[int, int]:
    """Each of the player's Pokemon on the field (sheet position) and its place
    (0: a, 1: b), from Showdown's request: its first two listed are there."""
    out = {}
    for place, p in enumerate(request.get("side", {}).get("pokemon", [])[:2]):
        if p.get("active") and p["ident"] in idents:
            out[idents.index(p["ident"])] = place
    return out


def foe_targets(log: str, role: str, table) -> dict[int, int]:
    """The other side's Pokemon on the field (their sheet position) and
    Showdown's target number for each (1: place a, 2: place b), from the
    engine's own board, so the bot aims where the engine meant."""
    from wpa import decisions as D

    game = D.build_game(log.rstrip("\n") + "\n|\n", table)
    states = game.states.get(role) or []
    if not states:
        return {}
    out = {}
    for j, m in enumerate(states[-1]["opp_pokemon"]):
        if m.get("active") and not m.get("fainted") and m.get("slot") in ("a", "b"):
            out[j] = 1 if m["slot"] == "a" else 2
    return out


LOCKED_RANDOM_TARGET = frozenset({"outrage", "petaldance", "thrash", "ragingfury"})


def _valid_orders(battle):
    """Use a move number when a locked random-target request omits its target.

    poke-env names these moves even though Showdown accepts the numbered choice.
    Keep the request's move object and flags so joint choice checks still work.
    """
    from poke_env.battle import Move
    from poke_env.player.battle_order import SingleBattleOrder

    class LockedOrder(SingleBattleOrder):
        @property
        def message(self):
            return "/choose move 1"

    active = battle.last_request.get("active", [])
    valid = battle.valid_orders
    result = []
    for place, options in enumerate(valid):
        request = active[place] if place < len(active) else None
        moves = (request or {}).get("moves", [])
        locked = (
            request
            and request.get("trapped")
            and len(moves) == 1
            and moves[0].get("id") in LOCKED_RANDOM_TARGET
            and "target" not in moves[0]
        )
        result.append(
            [
                LockedOrder(
                    o.order, o.mega, o.z_move, o.dynamax, o.terastallize, o.move_target
                )
                if locked and isinstance(o.order, Move) and o.order.id == moves[0]["id"]
                else o
                for o in options
            ]
        )
    return result


def legal_orders(battle) -> list:
    """Every choice Showdown's request allows now, as poke_env reads it."""
    from poke_env.player.battle_order import DoubleBattleOrder

    return DoubleBattleOrder.join_orders(*_valid_orders(battle))


def _describe(a, idents: Sequence[str]) -> str:
    def who(i: int | None) -> str:
        if i is not None and 0 <= i < len(idents):
            return _name(idents[i])
        return f"#{i}"

    if a.kind == "switch":
        return f"{who(a.user)} switching to {who(a.switch_to)}"
    aim = f" at {a.target[0]} {a.target[1]}" if a.target else ""
    return f"{who(a.user)} using {a.move}{aim}" + (" with Mega" if a.mega else "")


def _single(a, place: int, options: Sequence, foes, places, idents):
    """The order among `options` (one place's) that is action `a`, or None."""
    from poke_env.battle import Move, Pokemon

    if a.kind == "switch":
        if a.switch_to is None or a.switch_to >= len(idents):
            return None
        name = _name(idents[a.switch_to])
        return next(
            (
                o
                for o in options
                if isinstance(o.order, Pokemon) and o.order.name == name
            ),
            None,
        )
    if a.target is None:  # no target to choose, or itself
        aims: tuple[int, ...] = (0, -(place + 1))
    elif a.target[0] == "foe":
        aims = (foes[a.target[1]],) if a.target[1] in foes else ()
    else:
        ally = places.get(a.target[1])
        aims = (-(ally + 1),) if ally is not None else ()
    for aim in aims:
        for o in options:
            if (
                isinstance(o.order, Move)
                and o.order.id == a.move
                and o.move_target == aim
                and bool(o.mega) == bool(a.mega)
            ):
                return o
    return None


MISMATCHED = ("is not among Showdown's choices", "its two choices do not go together")


def order_from(choices: Sequence, battle, idents: Sequence[str], foes, tries: int = 12):
    """The engine's best play that Showdown's request allows: its plays
    (`Advice.choices`, best first) in order, the first whose actions are all
    among Showdown's choices; with none in the first `tries`, the best play
    with a place filled at random, as `order_for` does. Its order, why it is
    not exactly the engine's best ("" when it is), and the play sent (Week 20:
    a Fake Out gone after a flinch was the engine's best play 10 times in the
    M-D team choice, and its place got a random choice)."""
    first = None
    for n, c in enumerate(list(choices)[:tries]):
        order, why = order_for(c[0], battle, idents, foes)
        if first is None:
            first = (order, why, c[0])
        if not any(x in why for x in MISMATCHED):
            if n == 0:
                return order, why, c[0]
            note = f"the engine's next best play Showdown allows (its number {n + 1})"
            return order, "; ".join(x for x in (first[1], note, why) if x), c[0]
    if first is None:
        return None, "", None
    return first


def _fill(chosen: list, valid: Sequence[Sequence]) -> Any:
    """The order with each place left empty filled by a legal choice at
    random that goes with the other; None when none does."""
    from poke_env.player.battle_order import DoubleBattleOrder

    allowed = {
        o.message for o in DoubleBattleOrder.join_orders(list(valid[0]), list(valid[1]))
    }
    firsts = (
        [chosen[0]] if chosen[0] is not None else random.sample(valid[0], len(valid[0]))
    )
    seconds = (
        [chosen[1]] if chosen[1] is not None else random.sample(valid[1], len(valid[1]))
    )
    for x in firsts:
        for y in seconds:
            order = DoubleBattleOrder(x, y)
            if order.message in allowed:
                return order
    return None


def order_for(joint, battle, idents: Sequence[str], foes: Mapping[int, int]):
    """The engine's choice (a joint of `wpa.choices.Action`, sheet positions)
    as one of the choices Showdown's request allows, and why it is not exactly
    the engine's ("" when it is). A place whose action is not among Showdown's
    choices gets a legal one at random; the other place keeps the engine's."""
    from poke_env.player.battle_order import DoubleBattleOrder

    valid = _valid_orders(battle)
    places = own_places(battle.last_request, idents)
    chosen: list = [None, None]
    why = []
    for a in joint:
        place = places.get(a.user)
        o = None
        if place is not None:
            o = _single(a, place, valid[place], foes, places, idents)
        if o is None or place is None:
            # Commander occupies a slot but Showdown asks it to pass.
            # The engine may still describe Tatsugiri's action on its board.
            commanding = (
                isinstance(a.user, int)
                and 0 <= a.user < len(idents)
                and _name(idents[a.user]).lower().startswith("tatsugiri")
                and place is not None
                and valid[place]
                and all(x.message == "/choose pass" for x in valid[place])
            )
            if not commanding:
                why.append(f"{_describe(a, idents)} is not among Showdown's choices")
        else:
            chosen[place] = o
    for place in (0, 1):  # a place the engine gave nothing: pass, if allowed
        if chosen[place] is None and all(
            o.message == "/choose pass" for o in valid[place]
        ):
            chosen[place] = valid[place][0]
    order = _fill(chosen, valid)
    if order is None:  # the engine's two do not go together
        why.append("its two choices do not go together")
        order = _fill([None, None], valid)
    if order is None:
        return (
            DoubleBattleOrder(),
            "Showdown's request allows nothing",
        )  # pragma: no cover
    if any(c is None for c in chosen) and not why and _completions(chosen, valid) > 1:
        why.append("a place without an action was given one at random")
    return order, "; ".join(why)


def _completions(chosen: list, valid: Sequence[Sequence]) -> int:
    """How many of Showdown's choices keep the places already chosen (one:
    the empty place had no choice, as when the last Pokemon left fills one
    of two empty places and the other passes)."""
    from poke_env.player.battle_order import DoubleBattleOrder

    fixed = [c.message if c is not None else None for c in chosen]
    n = 0
    for o in DoubleBattleOrder.join_orders(list(valid[0]), list(valid[1])):
        parts = (o.first_order, o.second_order)
        if all(
            f is None or (p is not None and p.message == f)
            for f, p in zip(fixed, parts)
        ):
            n += 1
    return n


def pivot_plan(joint, request: Mapping, idents: Sequence[str]) -> dict[int, int]:
    """Remember destinations by actor's field slot, even if active right now."""
    places = own_places(request, idents)
    return {
        places[a.user]: a.switch_to
        for a in joint
        if a.kind == "move" and a.switch_to is not None and a.user in places
    }


def pivot_candidates(battle, idents: Sequence[str]) -> dict:
    """Map legal request orders to engine switches, without sampling."""
    from poke_env.battle import Pokemon

    from wpa.choices import Action

    request = battle.last_request.get("side", {}).get("pokemon", [])
    names = {_name(ident): i for i, ident in enumerate(idents)}
    out = {}
    for order in legal_orders(battle):
        joint = []
        for place, part in enumerate((order.first_order, order.second_order)):
            if not battle.force_switch[place]:
                continue
            if part is None or not isinstance(part.order, Pokemon):
                continue
            if place >= len(request):
                break
            who = names.get(_name(request[place]["ident"]))
            to = names.get(part.order.name)
            if who is None or to is None:
                break
            joint.append(Action(who, "switch", switch_to=to))
        else:
            if joint:
                out[tuple(joint)] = order
    return out


def pivot_order(battle, plan: Mapping[int, int], idents: Sequence[str]):
    """A switch asked for during a turn: each place asked brings in the one its
    switching move planned (`plan`: place to sheet position) when Showdown
    allows it; otherwise a legal one at random, with why."""
    from poke_env.battle import Pokemon

    valid = battle.valid_orders
    chosen: list = [None, None]
    why = []
    for place in (0, 1):
        if not battle.force_switch[place]:
            continue
        want = plan.get(place)
        if want is None:
            why.append(f"no planned switch for place {'ab'[place]}")
            continue
        name = _name(idents[want])
        o = next(
            (
                x
                for x in valid[place]
                if isinstance(x.order, Pokemon) and x.order.name == name
            ),
            None,
        )
        if o is None:
            why.append(f"{name} cannot come in")
        chosen[place] = o
    order = _fill(chosen, valid)
    return order, "; ".join(why)


def random_order(battle):
    from poke_env.player import Player

    return Player.choose_random_doubles_move(battle)


def safe_order(battle, rng: random.Random | None = None):
    """Week 20 (the PO, 13 Dec): the stand-in choice, when the advice has not
    answered in time. One of Showdown's choices at random, but never a switch
    for a Pokemon Showdown says may be trapped (an unrevealed Shadow Tag: its
    list still offers the switch, and refuses it once sent), and never an
    attack aimed at the bot's own partner. A place where nothing else is
    allowed keeps Showdown's whole list."""
    from poke_env.battle import Move, MoveCategory, Pokemon
    from poke_env.player.battle_order import DoubleBattleOrder

    rng = rng or random.Random()
    valid = _valid_orders(battle)
    stuck = [bool(battle.maybe_trapped[i] or battle.trapped[i]) for i in (0, 1)]

    def ok(o, place: int) -> bool:
        if isinstance(o.order, Pokemon):
            return not stuck[place]
        if isinstance(o.order, Move):
            partner = -(2 - place)  # place a's partner is -2, place b's -1
            return not (
                o.move_target == partner and o.order.category != MoveCategory.STATUS
            )
        return True

    kept = []
    for place in (0, 1):
        k = [o for o in valid[place] if ok(o, place)]
        kept.append(k if k or not valid[place] else list(valid[place]))
    joint = DoubleBattleOrder.join_orders(kept[0], kept[1])
    joint = joint or DoubleBattleOrder.join_orders(*valid)
    return rng.choice(joint) if joint else random_order(battle)


# --------------------------------------------------------------------------
# The clock (Week 16 Task 2)
# --------------------------------------------------------------------------

# Showdown's VGC Timer (its data/rulesets.ts): 7 minutes in all for a player's
# choices, at most 55 seconds a turn and 90 for team preview, taken in ticks
# of 5 seconds (server/room-battle.ts) while a choice is awaited
BANK, TURN_MAX, PREVIEW_MAX, TICK = 420, 55, 90, 5
MAX_THINK = 45  # the brief: never over 45 seconds a turn
SHARE = 6  # a turn's time is at most a sixth of what is left
MARGIN = 10  # seconds kept for the setup, the last batch and the message

_LEFT = re.compile(r"\|inactive\|Time left: \d+ sec this turn \| (\d+) sec total")


def think_time(left: float, preview: bool = False) -> float:
    """The time for one choice: a share of the game's clock left, never over
    45 seconds nor so long that the turn's own limit is near; always a moment."""
    limit = (PREVIEW_MAX if preview else TURN_MAX) - MARGIN
    return max(1.0, min(MAX_THINK, limit, left / SHARE))


def clock_left(lines: Iterable[str]) -> int | None:
    """The player's time left in all, as Showdown last told it (a line only the
    player gets, with the timer on); None when it has not."""
    got = None
    for x in lines:
        m = _LEFT.match(x)
        if m:
            got = int(m.group(1))
    return got


def ticks(seconds: float) -> int:
    """What Showdown takes from the clock for a choice made in `seconds`."""
    return int(seconds // TICK) * TICK


class Deadline:
    """The search's stop for one choice (`advise`'s `stop`), called before each
    batch: true once the time is up, or when one more batch half as long
    again as the longest so far would end past it (batches vary)."""

    def __init__(self, budget: float, clock=time.monotonic) -> None:
        self.clock = clock
        self.end = clock() + budget
        self.last: float | None = None
        self.longest = 0.0

    def __call__(self) -> bool:
        now = self.clock()
        if self.last is not None:
            self.longest = max(self.longest, now - self.last)
        self.last = now
        return now + 1.5 * self.longest > self.end

    def over(self) -> bool:
        """The time is up (Week 18: looked at inside a step; no count kept)."""
        return self.clock() > self.end


class _Stop:
    """The search's stop: the time is up, or the request has passed. `hard`
    (Week 18) is looked at inside a step, and keeps no count."""

    def __init__(self, deadline: Deadline, live: Callable[[], bool]) -> None:
        self.deadline, self.live = deadline, live

    def __call__(self) -> bool:
        return self.deadline() or not self.live()

    def hard(self) -> bool:
        return self.deadline.over() or not self.live()


HARD_LIMIT = 50  # Week 17: a legal choice by then, whatever the advice is doing


def split_time(budget: float | None, two_turns: bool) -> tuple[float | None, float]:
    """Week 19, Task 6 (the PO, 29 Nov: "just start with the first 2 turns"):
    a turn's time between the search and the second turn looked at
    (`advise`'s `second`): a third kept for it when it is on."""
    from wpa.advise import SECOND_SHARE

    if budget is None or not two_turns:
        return budget, 0.0
    kept = budget * SECOND_SHARE
    return budget - kept, kept


def request_id(request: Mapping | None) -> Any:
    """Showdown's id for a request (`rqid`); None when it has none."""
    return (request or {}).get("rqid")


class Requests:
    """Which request each game's choice is being worked out for (Week 17: back
    in step). A choice is sent only while its request is still the latest: a
    newer request (Showdown chose for the bot after a late turn, or asked
    again), or the hard limit giving it up, makes it stale. Its search sees
    that at its next look at the clock and stops, and nothing is sent
    (`NOTHING`: poke_env sends no empty message)."""

    class _Nothing:
        message = ""

    NOTHING = _Nothing()

    def __init__(self) -> None:
        self._now: dict[str, tuple[object, Any]] = {}

    def begin(self, tag: str, request: Mapping | None) -> object:
        token = object()
        self._now[tag] = (token, request_id(request))
        return token

    def current(self, tag: str, token: object, request: Mapping | None) -> bool:
        now = self._now.get(tag)
        return now is not None and now[0] is token and now[1] == request_id(request)

    def abandon(self, tag: str) -> None:
        self._now.pop(tag, None)


class Asked:
    """Week 20 (the PO, 13 Dec): when each game's open request was first
    asked. Showdown's turn limit runs from then: a refused choice brings the
    same request again (Showdown's update, marked "update", whose timer runs
    on; or poke_env asking again, the same rqid), and it keeps its first
    time. A new request starts a new turn's time."""

    def __init__(self) -> None:
        self._at: dict[str, tuple[Any, float]] = {}
        self._answers: dict[tuple[str, Any], int] = {}

    def answer(self, tag: str, request: Mapping | None) -> bool:
        """Whether this request may have one more answer: a few at most
        (`MOST_ANSWERS`), so a refusal cannot become a stream of choices."""
        key = (tag, request_id(request))
        self._answers[key] = self._answers.get(key, 0) + 1
        return self._answers[key] <= MOST_ANSWERS

    def began(self, tag: str, request: Mapping | None, now: float) -> float:
        rq = request_id(request)
        last = self._at.get(tag)
        if last is not None and (rq == last[0] or (request or {}).get("update")):
            self._at[tag] = (rq, last[1])
            return last[1]
        self._at[tag] = (rq, now)
        return now


QUICK = 6  # seconds: asked again with less of the hard limit left, no search
MOST_ANSWERS = 3  # answers to one request, however often poke_env asks again
_NOT_WAITING = ("There's nothing to choose", "Sorry, too late")


def answer_again(lines: Sequence[str]) -> bool:
    """Whether to answer when poke_env asks: not when the last thing Showdown
    said was that it waits for no choice (poke_env asks again after every
    invalid choice; an answer would only be refused again)."""
    if not lines or not lines[-1].startswith("|error|"):
        return True
    return not any(x in lines[-1] for x in _NOT_WAITING)


KEEP = 5  # seconds of the turn kept for sending the answer after a search


def answer_plan(began: float, now: float) -> tuple[float, bool]:
    """The seconds an answer may take (what is left of the hard limit since the
    request was first asked), and whether to answer at once with the stand-in
    choice because too little is left for a search."""
    left = HARD_LIMIT - (now - began)
    return left, left < QUICK


def capped_budget(budget: float | None, left: float) -> float | None:
    """The search's time for a choice, within what is left of the turn: a
    request asked again does not get a whole turn's time (Week 20)."""
    if budget is None:
        return None
    return min(budget, max(1.0, left - KEEP))


def fallback_order(requests: Requests, tag: str, token, battle, rng=None):
    """The stand-in choice for a search that has not answered in time: nothing
    if its request has passed (Showdown chose for the bot, or a newer request
    came: an answer now would land on the wrong one); otherwise `safe_order`,
    and the search is given up, so it sends nothing later."""
    if not requests.current(tag, token, battle.last_request):
        return Requests.NOTHING
    requests.abandon(tag)
    return safe_order(battle, rng)


async def answer_within(work, limit: float | None, fallback) -> tuple[Any, bool]:
    """`work()` in a thread, waited for at most `limit` seconds (None: no
    limit). Returns (its answer, False), or (`fallback()`, True) when it has
    not answered in time. The thread cannot be stopped from outside: it is left
    to finish, and its search stops itself at its next look at the clock."""
    task = asyncio.ensure_future(asyncio.to_thread(work))
    try:
        return await asyncio.wait_for(asyncio.shield(task), limit), False
    except asyncio.TimeoutError:  # the built-in TimeoutError only from Python 3.11
        return fallback(), True


class Clock:
    """One game's clock as the bot counts it, and as Showdown last told it."""

    def __init__(self, bank: int = BANK) -> None:
        self.bank, self.spent = bank, 0

    def spend(self, seconds: float) -> None:
        self.spent += ticks(seconds)

    def left(self, lines: Iterable[str] = ()) -> int:
        own = self.bank - self.spent
        told = clock_left(lines)
        return own if told is None else min(own, told)


# --------------------------------------------------------------------------
# The player
# --------------------------------------------------------------------------


def _player_base():  # pragma: no cover - poke_env imported only to play
    from poke_env.player import Player

    return Player


class EngineBot(_player_base()):  # type: ignore[misc]  # pragma: no cover
    """The engine on a Showdown server. Each choice is worked out in a thread,
    so the connection is answered while it thinks. `timed`: each turn's search
    stops at its time (`think_time`; untimed, the full advice, as measured
    first). `records` gets one row per choice: the game, the kind, seconds, the
    time it had and the clock left, how many plays were compared, valued
    against every reply and against the likeliest only, whether the time ran
    out, and why the choice sent is not exactly the engine's (empty when it
    is). `shortcuts` (Week 17): plays that cannot work left out
    (`wpa.shortcuts`); `value_last`: rare plays valued last too (off by
    default, the PO's call of 22 Nov). Each turn's record counts both."""

    def __init__(
        self,
        tools,
        packed: str,
        fmt: str = "regmc",
        *,
        records=None,
        timed: bool = True,
        shortcuts: bool = True,
        value_last: bool = False,
        ahead: int = 0,
        mega_four: bool = False,
        mix_leads: bool = False,
        lead_turns: bool = False,
        two_turns: bool = False,
        fixed_preview: str | None = None,
        answers: bool = False,
        bring_for: bool = False,
        **kw,
    ):
        kw.setdefault("battle_format", f"gen9championsvgc2026{fmt}")
        kw.setdefault("accept_open_team_sheet", False)  # it denies them
        super().__init__(team=packed, **kw)
        self.tools, self.fmt, self.paste = tools, fmt, paste_from_packed(packed)
        self.timed = timed
        self.shortcuts = shortcuts  # the move-list shortcuts (Week 17, Task 2)
        self.value_last = value_last  # their value-last order: off (22 Nov)
        self.ahead = ahead  # turns looked at further in the endgame (Week 19)
        # team preview (Week 19, Task 11): a four with no Mega takes one; leads
        # within a point of the best chosen between at random
        self.mega_four, self.mix_leads = mega_four, mix_leads
        self.lead_turns = lead_turns  # leads valued by playing turn 1
        self.two_turns = two_turns  # the best plays valued over two turns
        # Week 20 (PO, 10 Dec): the four and the leads fixed for a run, as
        # Showdown's team order ("1346": the 1st and 3rd lead, the 4th and
        # 6th behind); none: the advice chooses
        self.fixed_preview = fixed_preview
        self.answers = answers  # team preview's answers rule: off (issue 140)
        self.bring_for = bring_for  # an answer to Regidrago behind the leads
        self.rng = random.Random()
        self.records: list[dict] = records if records is not None else []
        self.lines: dict[str, list[str]] = {}
        self.idents: dict[str, list[str]] = {}
        self.four: dict[str, set[int]] = {}
        self.plan: dict[str, dict[int, int]] = {}
        self.clocks: dict[str, Clock] = {}
        self.requests = Requests()
        self.asked = Asked()  # when each open request was first asked (Week 20)

    def set_team(self, packed: str) -> None:
        """The team for its next game."""
        self.update_team(packed)
        self.paste = paste_from_packed(packed)

    async def _handle_battle_message(self, split_messages):
        tag = split_messages[0][0].lstrip(">")
        if tag.startswith("battle-"):
            got = self.lines.setdefault(tag, [])
            got.extend("|".join(m) for m in split_messages[1:] if m)
        await super()._handle_battle_message(split_messages)

    # team preview ---------------------------------------------------------

    def teampreview(self, battle):
        return asyncio.to_thread(self._preview, battle)

    def _preview(self, battle) -> str:
        tag, role = battle.battle_tag, battle.player_role or "p1"
        self.idents[tag] = sheet_idents(battle.last_request)
        start, why, compared, note = time.monotonic(), "", 0, ""
        clock = self.clocks.setdefault(tag, Clock())
        left = clock.left(self.lines.get(tag, []))
        fixed = getattr(self, "fixed_preview", None)
        try:
            if fixed:  # the run's own (Week 20, PO 10 Dec): no advice asked
                pick, note = fixed_pick(fixed), f"the run's fixed team preview, {fixed}"
            else:
                pick, compared, note = self._advised_pick(battle, role, left)
        except Exception as e:  # never stall: the first four, as listed
            pick, why = Pick((0, 1), (2, 3)), f"the advice failed: {e!r}"
        self.four[tag] = {*pick.leads, *pick.back}
        team = list(battle.team.values())
        for i in self.four[tag]:
            if i < len(team):
                team[i]._selected_in_teampreview = True
        msg = team_message(pick)
        self._record(
            battle, "preview", start, msg, why, compared=compared, left=left, note=note
        )
        clock.spend(time.monotonic() - start)
        return msg

    def _advised_pick(self, battle, role: str, left) -> tuple[Pick, int, str]:
        """Team preview's advice: the pick, how many were compared, the note."""
        from wpa.advise import (
            advise_bring,
            avoid_lost_leads,
            pick_near,
            played_preview,
            preview_log,
        )
        from wpa.book import record_against

        tag = battle.battle_tag
        species = their_species(self.lines.get(tag, []), role)
        name = battle.opponent_username or "Opponent"
        if self.lead_turns:
            budget = think_time(left, preview=True) if self.timed else 300.0
            adv = played_preview(
                self.paste,
                species,
                self.fmt,
                self.tools,
                budget,
                opponent=name,
                mega=self.mega_four,
            )
        else:
            ptag, plog = preview_log(self.paste, species, self.fmt, opponent=name)
            adv = advise_bring(
                ptag, plog, self.fmt, self.tools, "p1", mega=self.mega_four
            )
        # Week 20 (PO, 10 Dec): not a lead that has lost to this player twice
        # (the opponent book's record of our leads against them); the advice
        # stands if the record cannot be read
        try:
            record = record_against(self.tools, name)
            choices = avoid_lost_leads(
                adv.choices, own_species(battle.last_request), record
            )
        except Exception:
            choices = list(adv.choices)
        note = getattr(adv, "note", "")  # the lead values played out (29 Nov)
        if len(choices) < len(adv.choices):
            note = (
                note + "; " if note else ""
            ) + "leads that lost to them twice left out"
        # Week 21 (PO, 14 Dec): the four keeps an answer to each Pokemon this
        # player brings most, not led into their lead (`wpa.answers`); the
        # advice stands if it cannot be worked out. Off unless the run asks for
        # it: it lost its test (issue 140)
        try:
            from wpa.answers import answers_for, keep_answers, stone_holders

            store = getattr(self.tools, "hidden", None)
            if not getattr(self, "answers", False) or not hasattr(store, "player"):
                raise LookupError("off for this run, or no opponent book")
            got = answers_for(self.tools, self.fmt, self.paste, species, name)
            if got.answers:
                hold = stone_holders(self.paste, self.tools.dexes[self.fmt])
                choices = keep_answers(choices, got.answers, got.exposed, hold)
            if got.note:
                note = (note + "; " if note else "") + got.note
        except LookupError:
            pass
        except Exception as e:
            note = (note + "; " if note else "") + f"answers rule failed: {e!r}"
        if getattr(self, "bring_for", False):  # off unless the run asks for it
            try:
                choices, said = self._bring_for(choices, battle, species)
            except Exception as e:  # the advice stands
                said = f"bring for failed: {e!r}"
            if said:
                note = (note + "; " if note else "") + said
        pick = choices[0][0]
        if self.mix_leads:
            pick = pick_near(choices, self.rng)
        return pick, len(adv.choices), note

    def _bring_for(self, choices, battle, theirs) -> tuple[list, str]:
        """`wpa.bring_for`: the choices with an answer to their threats behind
        the leads, and what it did for the game's record."""
        from wpa import bring_for as BF
        from wpa.advise import bring_odds
        from wpa.answers import stone_holders
        from wpa.team_sheets import to_id

        dex = self.tools.dexes[self.fmt]
        six = own_species(battle.last_request)
        got = BF.answers(theirs, six, dex)
        if not got:
            return list(choices), ""
        tools = self.tools.for_format(self.fmt)
        odds = bring_odds(tools, self.fmt, [to_id(s) for s in six], theirs)
        new = BF.bring_for(choices, got, odds, stone_holders(self.paste, dex))
        changed = new[0][0] != choices[0][0]
        return new, f"bring for: {'changed' if changed else 'already there'}"

    # turns and switches ---------------------------------------------------

    def choose_move(self, battle):
        return self._answer(battle)

    async def _answer(self, battle) -> Any:
        """The advice's choice, or a legal one if it has not answered within the
        hard limit (Week 17); nothing for a request that has passed. Week 20:
        the hard limit runs from when the request was first asked, so a
        request asked again after a refused choice is answered within the
        turn, at once when little is left; the stand-in choice never switches
        a Pokemon that may be trapped (`safe_order`)."""
        tag, start = battle.battle_tag, time.monotonic()
        why = ""
        if not answer_again(self.lines.get(tag, [])):
            why = "Showdown waits for no choice"
        elif not self.asked.answer(tag, battle.last_request):
            why = f"{MOST_ANSWERS} answers to this request already"
        if why:  # nothing sent (Week 20)
            self._record(battle, "stale", start, "", why)
            return Requests.NOTHING
        began = self.asked.began(tag, battle.last_request, start)
        left, at_once = answer_plan(began, start)
        token = self.requests.begin(tag, battle.last_request)

        def fallback():
            order = fallback_order(self.requests, tag, token, battle, self.rng)
            if order is Requests.NOTHING:
                why = "the request passed before the stand-in choice"
                self._record(battle, "stale", start, "", why)
                return order
            if at_once:
                kind = "again"
                why = f"asked again {start - began:.0f} s in: answered at once"
            else:
                kind = "late"
                why = f"the advice had not answered in {left:.0f} s"
            self._record(battle, kind, start, order.message, why)
            self.clocks.setdefault(tag, Clock()).spend(time.monotonic() - start)
            return order

        if not self.timed:
            order, _late = await answer_within(
                lambda: self._decide(battle, token), None, fallback
            )
            return order
        if at_once:
            return fallback()
        order, _late = await answer_within(
            lambda: self._decide(battle, token, left), left, fallback
        )
        return order

    def _decide(self, battle, token=None, left_in_turn: float | None = None):
        from wpa.advise import (
            advise,
            advise_pivot,
            advise_replacement,
            unexpected_pivot,
            up_to_switch,
            up_to_turn,
        )
        from wpa.replay import with_sheets

        tag, role = battle.battle_tag, battle.player_role
        idents = self.idents.get(tag) or []
        start, joint, why, adv, log = time.monotonic(), None, "", None, ""
        kind = "turn"
        lines = list(self.lines.get(tag, []))
        clock = self.clocks.setdefault(tag, Clock())
        left = clock.left(lines)
        budget = think_time(left) if self.timed else None
        if left_in_turn is not None:  # asked again: what is left of the turn
            budget = capped_budget(budget, left_in_turn)
        first, second = split_time(budget, self.two_turns)
        stop: _Stop | None = None
        if first:
            stop = _Stop(
                Deadline(first - (time.monotonic() - start)),
                lambda: self._live(tag, token, battle),
            )

        etag = engine_tag(tag)
        try:
            log = with_sheets(live_log(lines, role), role, self.paste)
            kind = decision_kind(log, battle.force_switch)
            if kind == "turn":
                adv = advise(
                    etag,
                    up_to_turn(log, None),
                    self.fmt,
                    self.tools,
                    role,
                    self.four.get(tag),
                    stop=stop,
                    shortcuts=self.shortcuts,
                    value_last=self.value_last,
                    ahead=self.ahead,
                    second=second,
                )
            elif kind == "replacement":
                adv = advise_replacement(
                    etag,
                    up_to_switch(log, None),
                    self.fmt,
                    self.tools,
                    role,
                    self.four.get(tag),
                )
            if adv is not None:
                joint = adv.choices[0][0]
        except Exception as e:
            why = f"the advice failed: {e!r}"
        if kind == "pivot":
            plan = self.plan.get(tag, {})
            order, w = pivot_order(battle, plan, idents)
            if w or unexpected_pivot(log, role):
                try:
                    candidates = pivot_candidates(battle, idents)
                    if candidates:
                        ranked = advise_pivot(
                            etag,
                            log,
                            self.fmt,
                            self.tools,
                            role,
                            list(candidates),
                            stop,
                        )
                        if ranked:
                            order, w = candidates[ranked[0][0]], ""
                        elif not w:
                            w = "unexpected pivot not valued before time limit"
                except Exception as e:
                    why = f"the advice failed: {e!r}"
        elif joint is not None:
            foes = (
                foe_targets(log, role, self.tools.tables[self.fmt])
                if kind == "turn"
                else {}
            )
            choices = adv.choices if adv is not None else [(joint,)]
            order, w, joint = order_from(choices, battle, idents, foes)
            if joint and kind == "turn" and self._live(tag, token, battle):
                self.plan[tag] = pivot_plan(joint, battle.last_request, idents)
        else:
            order, w = random_order(battle), ""
        why = "; ".join(x for x in (why, w) if x)
        if order is None:  # pragma: no cover - nothing fits: Showdown's default
            order, why = random_order(battle), why or "no legal choice was found"
        if not self._live(tag, token, battle):  # its request has passed
            self._record(
                battle, "stale", start, "", "the request passed while it thought"
            )
            return Requests.NOTHING
        if kind == "pivot":
            for place, forced in enumerate(battle.force_switch):
                if forced:
                    self.plan.get(tag, {}).pop(place, None)
        self._record(
            battle,
            kind,
            start,
            order.message,
            why,
            left=left,
            budget=budget,
            compared=adv.compared or len(adv.choices) if adv else 0,
            valued=adv.valued if adv else 0,
            screened=adv.screened if adv else 0,
            stopped=adv.stopped if adv else False,
            weighed=adv.weighed if adv else 0,
            wp=round(adv.wp, 4) if adv else None,
            removed=dict(getattr(adv, "removed", {}) or {}),
            last=getattr(adv, "last", 0) if adv else 0,
            second=getattr(adv, "second", 0) if adv else 0,
            **(
                {"eligible": adv.eligible} if adv is not None and kind == "turn" else {}
            ),
        )
        clock.spend(time.monotonic() - start)
        return order

    def _live(self, tag: str, token, battle) -> bool:
        """Its request is still the one to answer (always, outside `_answer`)."""
        return token is None or self.requests.current(tag, token, battle.last_request)

    def _record(self, battle, kind, start, message, why, **more) -> None:
        self.records.append(
            {
                "battle": battle.battle_tag,
                "turn": battle.turn,
                "kind": kind,
                "seconds": round(time.monotonic() - start, 2),
                "choice": message,
                "why": why,
                **more,
            }
        )
