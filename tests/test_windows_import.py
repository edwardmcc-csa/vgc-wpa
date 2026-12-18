import copy

import pytest

from wpa.windows_benchmark import benchmark
from wpa.windows_frames import crop_size
from wpa.windows_import import extract


@pytest.mark.parametrize("dimensions", [(1920, 1080), (1280, 592), (1440, 1080)])
def test_crop(dimensions):
    width, height = dimensions
    assert crop_size(width, height) == (0, height * 58 // 100, width, height)


@pytest.mark.parametrize("dimensions", [(0, 0), (720, 1280), (640, 100), (1800, 200)])
def test_bad_crop(dimensions):
    with pytest.raises(ValueError):
        crop_size(*dimensions)


def test_synthetic_holdout():
    # Independent synthetic game. A repeated move after a blank counts twice.
    samples = [
        (31, "Alpha used Surf!"),
        (510, "Alpha used Surf!"),
        (1030, ""),
        (1510, "Alpha used Surf!"),
        (4001, "B3ta used Protect!"),
        (7050, "Gamma used Ic3!"),
        (8030, "weather"),
    ]
    raw, stats = extract(samples, "synthetic-b", "test")
    assert stats["text_coverage"] == 6 / 7
    assert raw["events"][1]["evidence"]["ref"] == "ms:1510"
    raw["events"][2]["actor"] = "Beta"
    before = copy.deepcopy(raw)
    truth = [
        (30, "Alpha", "Surf"),
        (4000, "Beta", "Protect"),
        (7050, "Gamma", "Ice"),
        (9900, "Delta", "Dig"),
    ]
    result = benchmark(raw, truth)
    assert raw == before
    assert result["move"]["matches"] == result["actor"]["matches"] == 2
    assert result["both"]["matches"] == 1
    assert result["both"]["false_positives"] == 3
    assert result["both"]["missed"] == 3
    assert result["both"]["precision"] == result["both"]["recall"] == 0.25
    assert result["both"]["unknown"] == 1


def test_order_and_window():
    raw, _ = extract([(0, "A used X!"), (500, "B used Y!")], "a", "test")
    assert benchmark(raw, [(0, "B", "Y"), (500, "A", "X")])["both"]["matches"] == 1
    assert benchmark(raw, [(2001, "A", "X")])["both"]["matches"] == 0
