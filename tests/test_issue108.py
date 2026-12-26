"""Forced replacement after upkeep and unplanned mid-turn switch scoring."""

from types import SimpleNamespace

import pytest

from wpa import advise as AD
from wpa.choices import Action


def test_late_perish_faint_is_included_without_revealing_replacement():
    log = (
        "|turn|4\n|move|p1a: A|Protect|p1a: A\n|upkeep\n|\n"
        "|faint|p1a: A\n|\n|switch|p1a: B|B|100/100\n|turn|5"
    )
    out = AD.up_to_switch(log, 4)
    assert "|faint|p1a: A" in out
    assert "|switch|" not in out
    assert "|turn|5" not in out


@pytest.mark.parametrize("trigger", ["Emergency Exit", "Wimp Out", "Eject Button"])
def test_unplanned_switch_is_ranked_from_live_board(monkeypatch, trigger):
    # Both actions are legal according to the current request.
    low = (Action(0, "switch", switch_to=2),)
    high = (Action(0, "switch", switch_to=3),)
    pt = SimpleNamespace(wp=0.4, hidden=True, sides={}, fld=None, bw=None, rv=None)
    monkeypatch.setattr(AD, "_point", lambda *a: pt)
    from wpa import attribution as A

    class Values:
        def __init__(self, *args):
            pass

        def prepare(self, pairs, stop=None):
            return True

        def for_role(self, role):
            return lambda a, b: 0.8 if a == high else 0.2

    monkeypatch.setattr(A, "TurnValues", Values)
    ranked = AD.advise_pivot(
        "tag",
        f"|turn|4\n|-activate|p1a: A|{trigger}",
        "regmd",
        object(),
        "p1",
        [low, high],
        lambda: False,
    )
    assert ranked[0][0] == high


def test_timed_pivot_uses_real_turn_values(monkeypatch):
    low = (Action(0, "switch", switch_to=2),)
    high = (Action(0, "switch", switch_to=3),)

    class RV:
        def replace(self, sides, fld, actions):
            return [SimpleNamespace(prob=1.0, winner=None, choice=actions["p1"])]

    class Stop:
        def __call__(self):
            return False

        def hard(self):
            return False

    pt = SimpleNamespace(
        wp=0.4,
        hidden=True,
        sides={},
        fld=None,
        rv=RV(),
        bw=lambda outcomes: [0.8 if o.choice == high else 0.2 for o in outcomes],
    )
    monkeypatch.setattr(AD, "_point", lambda *a: pt)
    assert (
        AD.advise_pivot("tag", "", "regmd", object(), "p1", [low, high], Stop())[0][0]
        == high
    )


def test_unexpected_trigger_ignores_an_existing_stale_plan():
    from wpa.advise import unexpected_pivot

    log = "|turn|4\n|-activate|p1a: Golisopod|ability: Emergency Exit"
    assert unexpected_pivot(log, "p1")
    assert not unexpected_pivot(log, "p2")
    assert not unexpected_pivot(log + "\n|switch|p1a: A|A|100/100", "p1")
    assert not unexpected_pivot(log + "\n|turn|5", "p1")


def test_pivot_candidates_map_real_showdown_request():
    pytest.importorskip("poke_env")
    from tests.test_bot import IDENTS, _battle_until
    from wpa.bot import legal_orders, pivot_candidates

    battle, _ = _battle_until(3)
    got = pivot_candidates(battle, IDENTS)
    assert got
    assert {o.message for o in got.values()} == {
        o.message for o in legal_orders(battle)
    }
    assert all(j[0].user == 4 for j in got)
