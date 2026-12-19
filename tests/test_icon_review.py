import pytest

from wpa.icon_review import evaluate, identify, signature


def roster():
    return {
        "p2:1": dict(species="Sneasler", nickname="Ace", shiny=True, icon=[40] * 12),
        "p2:2": dict(
            species="Meowth", form="Alola", nickname="Ace", shiny=False, icon=[80] * 12
        ),
        "p2:3": dict(species="Sneasler", nickname="B", shiny=False, icon=[130] * 12),
        "p2:4": dict(species="Golisopod", form="Mega", icon=[205] * 12),
    }


def test_shiny_and_lookalikes():
    team = roster()
    assert identify(team, dict(icon=[41] * 12, nickname="Ace")) == "p2:1"
    assert identify(team, dict(nickname="Ace")) is None
    assert identify(team, dict(species="Sneasler", shiny=False)) == "p2:3"
    assert identify(team, dict(icon=[81] * 12, species="Sneasler")) is None
    assert identify(team, dict(form="Mega")) == "p2:4"
    assert identify(team, dict(icon=[0] * 12)) is None
    team["p2:2"]["icon"] = [41] * 12
    assert identify(team, dict(icon=[40] * 12)) is None


def test_score():
    data = [
        dict(observed={"nickname": "Ace"}, truth="p2:1", correction="p2:1"),
        dict(observed={"form": "Mega"}, truth="p2:3"),
    ]
    score = evaluate(roster(), data)
    assert score["raw"]["abstained"] == 1
    assert score["reviewed"]["accuracy"] == 0.5
    assert score["raw"]["false_matches"] == 1
    with pytest.raises(ValueError):
        evaluate(roster(), [dict(data[0], correction="p2:6")])


def test_crop(tmp_path):
    image = pytest.importorskip("PIL.Image")
    path = tmp_path / "icon.png"
    image.new("RGB", (24, 24), (100, 20, 10)).save(path)
    assert signature(path) == [100, 20, 10] * 144
