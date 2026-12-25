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


def test_the_workers_leave_out_the_same_boards_as_the_bot(monkeypatch):
    """With `--cores` the pairs are worked out by processes that have tools of
    their own: `--skip-rare` has to go with the turn."""
    from dataclasses import dataclass
    from types import SimpleNamespace

    from wpa import advise as AD
    from wpa import cores as K

    @dataclass
    class Tools:
        rare: float = 0.0
        hidden: object = None

    seen = []
    pt = SimpleNamespace(rv=None, sides={"p1": [], "p2": []}, fld=None, bw=None)

    def point(_tag, _log, _fmt, tools, *_a):
        seen.append(tools.rare)
        return pt

    monkeypatch.setattr(AD, "_own", lambda tools, _fmt, _log: tools)
    monkeypatch.setattr(AD, "_point", point)
    K.build_turn(Tools(), K.Turn("t", "", "regmd", "p1", rare=1e-5))
    K.build_turn(Tools(), K.Turn("t", "", "regmd", "p1"))
    assert seen == [1e-5, 0.0]
