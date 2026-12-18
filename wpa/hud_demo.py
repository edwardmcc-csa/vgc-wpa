"""Synthetic, self-contained postgame check with no manual turn windows."""

from wpa.reconstruct import reconstruct
from wpa.video_import import capture


def demo():
    record = capture(
        [
            "07:00",
            "06:59",
            "06:58",
            "Alpha used Surf!",
            "A | 80/160",
            "B | 80/160",
            "06:57",
            "06:56",
            "06:55",
            "Bravo used Protect!",
        ],
        "demo",
        "test",
    )
    # Simulate one OCR sample per second.
    for e in record["events"]:
        e["evidence"]["ref"] = f"ms:{int(e['id'][4:]) * 1000}"
    return reconstruct(record, {"game_id": "demo"}, auto_hud=True)


if __name__ == "__main__":
    result = demo()
    print("Estimated turns", len(result["clock_anchors"]))
    for row in result["events"]:
        d = row["data"]
        label = (
            d["move"] if row["kind"] == "move" else f"HP {d['current']}/{d['maximum']}"
        )
        print(f"T{row['turn']} {label}")
