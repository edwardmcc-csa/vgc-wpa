import pytest

from wpa.video_holdout import evaluate


def test_independent(tmp_path):
    dev = tmp_path / "a.mp4"
    test = tmp_path / "b.mov"
    dev.write_bytes(b"one")
    test.write_bytes(b"one")
    labels = {"game_id": "second", "events": [[500, "A", "Surf"]]}
    with pytest.raises(ValueError):
        evaluate(dev, test, labels, "first", lambda p: [])
    test.write_bytes(b"two")
    with pytest.raises(ValueError):
        evaluate(dev, test, labels, "second", lambda p: [])
    result = evaluate(
        dev, test, labels, "first", lambda p: [(0, ""), (500, "B used Surf!")]
    )
    assert result["move"]["recall"] == 1
    assert result["actor"]["recall"] == 0
    assert result["stats"]["text_coverage"] == 0.5
    assert "Surf" not in str(result)
