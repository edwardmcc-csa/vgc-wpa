"""Small synthetic postgame check for Windows and CI."""

from wpa.reconstruct import errors, reconstruct
from wpa.video_import import capture


def demo():
    raw = capture(
        ["", "Alpha used Surf", "Alpha used Surf!", "Bravo fainted!"], "example", "test"
    )
    notes = {
        "game_id": "example",
        "turns": [[1, 0, 2000], [3, 2500, 4000]],
        "aliases": {"Alpha": "p1:1", "Bravo": "p2:1"},
        "links": {"ocr-1": {"target_positions": ["p2a"]}},
        "hud": [
            {"ms": 0, "kind": "switch", "actor": "p2:1", "data": {"position": "p2a"}},
            {
                "ms": 1100,
                "kind": "hp",
                "position": "p2a",
                "data": {"lower": 0, "upper": 0.01},
            },
            {
                "ms": 1700,
                "kind": "switch",
                "actor": "p2:2",
                "data": {"position": "p2a", "forced": True},
            },
        ],
    }
    return reconstruct(raw, notes)


if __name__ == "__main__":
    result = demo()
    for row in result["events"]:
        print(row["ms"], row["kind"], row["actor"], row["data"].get("move", ""))
    print("Missing turns", result["missing_turns"])
    for kind, stats in errors(
        result["events"], {"move": [[500, "Surf"]], "faint": [[1500, "faint"]]}
    ).items():
        print(kind, stats["matches"], "matched,", stats["false_positives"], "extra")
