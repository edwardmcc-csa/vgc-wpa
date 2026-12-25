"""Issue 90: boards that almost never happen are left out while a turn is worked
out, so that turns with several spread moves don't use up the bot's time. (What
the resolver does with them: `tests/test_resolver.py`.)"""

from __future__ import annotations


def test_the_runs_and_the_ladder_can_ask_for_it():
    from wpa import ladder as L
    from wpa import matches as M

    plain = M.parser().parse_args(["--vs", "engine"])
    assert not plain.skip_rare and M.run_name(plain) == "engine"
    a = M.parser().parse_args(["--vs", "engine", "--skip-rare"])
    assert a.skip_rare and M.run_name(a) == "engine-skiprare"
    assert L.parser().parse_args(["--skip-rare"]).skip_rare


def test_the_engine_leaves_out_nothing_unless_told():
    from dataclasses import fields

    from wpa.attribution import Tools

    assert next(f for f in fields(Tools) if f.name == "rare").default == 0.0
