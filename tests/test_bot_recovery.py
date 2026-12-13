"""Week 20 (the PO, 13 Dec): back in step after a late turn or a refused
choice. In the scripted Perish test (200 games, 12-13 Dec) the bot's search
ran past the hard limit on 50 turns, and the stand-in choice was drawn at
random from Showdown's list. That list still offers a switch while Mega
Gengar's Shadow Tag is unrevealed, so in 10 games the bot tried to switch a
trapped Pokemon. Showdown refused it, and the bot fell out of step: a new
full search for a turn whose time had run out, answers sent for requests
that had passed (51 refused choices), attacks into its own partner.

Now:
- the stand-in choice never switches a Pokemon that Showdown says may be
  trapped, and never aims an attack at its own partner (`safe_order`);
- a request asked again (Showdown's update after a refused choice, or poke_env
  asking again after an invalid one) keeps the time it was first asked, so
  its answer comes within the turn's own limit (`Asked`, `answer_plan`);
- a stand-in choice for a request that has passed is not sent
  (`fallback_order`)."""

from __future__ import annotations

import random

import pytest

from tests.test_bot import _battle_until
from wpa import bot as B


def _orders(b, seeds=300):
    return [B.safe_order(b, random.Random(s)) for s in range(seeds)]


def _aims_at_partner(order, place: int) -> bool:
    from poke_env.battle import Move, MoveCategory

    o = (order.first_order, order.second_order)[place]
    if o is None or not isinstance(o.order, Move):
        return False
    partner = -(2 - place)  # place a's partner is -2, place b's is -1
    return o.move_target == partner and o.order.category != MoveCategory.STATUS


def test_the_stand_in_choice_is_always_one_showdown_offers():
    b, _ = _battle_until(4)  # turn 2's start: Gholdengo and Arcanine in front
    legal = {o.message for o in B.legal_orders(b)}
    assert all(o.message in legal for o in _orders(b))


def test_the_stand_in_choice_never_switches_a_pokemon_that_may_be_trapped():
    b, _ = _battle_until(4)
    assert any("switch" in o.message for o in _orders(b))  # free: it may switch
    b._maybe_trapped = [True, False]  # Showdown: place a may be trapped
    got = _orders(b)
    assert not any(o.first_order and "switch" in o.first_order.message for o in got)
    assert any(o.second_order and "switch" in o.second_order.message for o in got)
    b._maybe_trapped = [True, True]
    assert not any("switch" in o.message for o in _orders(b))


def test_the_stand_in_choice_never_aims_an_attack_at_its_own_partner():
    b, _ = _battle_until(4)
    # Showdown offers attacks into the partner (Shadow Ball at -2 ...)
    assert any("-1" in o.message or "-2" in o.message for o in B.legal_orders(b))
    got = _orders(b)
    assert not any(_aims_at_partner(o, p) for o in got for p in (0, 1))


def test_a_request_asked_again_keeps_the_time_it_was_first_asked():
    asked = B.Asked()
    assert asked.began("battle-1", {"rqid": 5}, 100.0) == 100.0
    # poke_env asks again after an invalid choice: the same request
    assert asked.began("battle-1", {"rqid": 5}, 130.0) == 100.0
    # Showdown's update after a refused choice ("update": its timer runs on)
    assert asked.began("battle-1", {"rqid": 6, "update": True}, 140.0) == 100.0
    # a new request: a new turn's time
    assert asked.began("battle-1", {"rqid": 7}, 150.0) == 150.0
    assert asked.began("battle-2", {"rqid": 7}, 151.0) == 151.0  # its own game


def test_asked_again_late_in_the_turn_answers_at_once():
    # first asked: the whole hard limit, the search's usual time
    assert B.answer_plan(100.0, 100.0) == (B.HARD_LIMIT, False)
    # asked again 20 s in: what is left of the hard limit
    assert B.answer_plan(100.0, 120.0) == (B.HARD_LIMIT - 20, False)
    # asked again with little left: no new search, the stand-in at once
    assert B.answer_plan(100.0, 100.0 + B.HARD_LIMIT - 4)[1] is True
    assert B.answer_plan(100.0, 160.0)[1] is True


def test_the_search_time_fits_in_what_is_left_of_the_turn():
    assert B.capped_budget(45.0, B.HARD_LIMIT) == 45.0
    assert B.capped_budget(45.0, 20.0) == 15.0  # 5 s kept for the answer
    assert B.capped_budget(30.0, 49.0) == 30.0
    assert B.capped_budget(None, 20.0) is None  # untimed: no limit


class _Battle:
    def __init__(self, request) -> None:
        self.last_request = request


def test_a_stand_in_for_a_request_that_has_passed_is_not_sent():
    reqs = B.Requests()
    token = reqs.begin("battle-1", {"rqid": 5})
    passed = _Battle({"rqid": 6})  # Showdown chose for the bot, a new turn came
    got = B.fallback_order(reqs, "battle-1", token, passed, random.Random(1))
    assert got is B.Requests.NOTHING


def test_a_stand_in_for_the_request_still_open_is_sent():
    pytest.importorskip("poke_env")
    b, _ = _battle_until(4)
    reqs = B.Requests()
    token = reqs.begin(b.battle_tag, b.last_request)
    got = B.fallback_order(reqs, b.battle_tag, token, b, random.Random(1))
    assert got.message in {o.message for o in B.legal_orders(b)}
    # and the search it stands in for is given up: it sends nothing later
    assert not reqs.current(b.battle_tag, token, b.last_request)


def test_no_answer_when_showdown_is_not_waiting_for_one():
    """poke_env asks again after any invalid choice. When Showdown said it was
    waiting for nothing ("There's nothing to choose", "too late"), answering
    again would only be refused again, and at once now: so nothing is sent."""
    turn = ["|turn|3", "|request|{}"]
    assert B.answer_again(turn)
    assert B.answer_again(
        turn + ["|error|[Invalid choice] Can't move: You need a switch response"]
    )
    assert not B.answer_again(
        turn + ["|error|[Invalid choice] There's nothing to choose"]
    )
    too_late = (
        "|error|[Invalid choice] Sorry, too late to make a different move; "
        "the next turn has already started"
    )
    assert not B.answer_again(turn + [too_late])
    assert B.answer_again([])


def test_a_request_is_answered_a_few_times_at_most():
    """However often poke_env asks again, a request gets a few answers, so a
    refusal cannot turn into a stream of choices."""
    asked = B.Asked()
    n = sum(asked.answer("battle-1", {"rqid": 5}) for _ in range(10))
    assert n == B.MOST_ANSWERS
    assert asked.answer("battle-1", {"rqid": 6})  # a new request
