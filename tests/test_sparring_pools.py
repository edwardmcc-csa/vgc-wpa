"""Issue 13: one pool file per sparring style, the bot's team first and the
sparring partner's real team second (`--team 1 --against 2`)."""

from __future__ import annotations

import json

import pytest

from wpa.sparring_players import STYLES
from wpa.sparring_pools import OURS, TEAMS, build


def fake(species, packed="x"):
    return {"species": sorted(species), "count": 1, "packed": packed}


def pool():
    got = [fake(OURS, "ours")]
    got += [fake(t, f"theirs-{s}") for s, t in TEAMS.items()]
    return got


def test_every_style_has_a_team():
    assert sorted(TEAMS) == sorted(STYLES)
    assert all(len(t) == 6 for t in TEAMS.values())
    assert all(sorted(t) != sorted(OURS) for t in TEAMS.values())


def test_build_writes_one_file_per_style_with_ours_first(tmp_path):
    src = tmp_path / "pool.json"
    src.write_text(json.dumps(pool()))
    got = build(src, tmp_path / "out")
    assert sorted(got) == sorted(STYLES)
    for style, path in got.items():
        two = json.loads(path.read_text())
        assert [t["packed"] for t in two] == ["ours", f"theirs-{style}"]


def test_a_team_missing_from_the_pool_is_named(tmp_path):
    src = tmp_path / "pool.json"
    src.write_text(json.dumps(pool()[:-1]))  # the last style's team is gone
    with pytest.raises(SystemExit, match=list(TEAMS)[-1]):
        build(src, tmp_path / "out")
