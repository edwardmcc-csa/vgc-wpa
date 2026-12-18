"""Run a synthetic postgame review without a recording or network access."""

from wpa.capture_context import histories
from wpa.video_import import capture


def main() -> None:
    preview = {"p2:1": {"species": "Sneasler", "shiny": True}}
    frames = ["The opposing Meowth used Protect!"]
    raw = capture(frames, "demo", "regmd", preview=preview)
    fixed = capture(
        frames, "demo", "regmd", preview=preview, corrections={"ocr-0": "p2:1"}
    )
    print("Initial reading:", raw["events"][0]["data"]["identity_source"])
    data = fixed["events"][0]["data"]
    mon = data["identity"]
    print("Reviewed:", "shiny" if mon["shiny"] else "standard", mon["species"])
    print("Original evidence:", data["text"])
    example = {"season": "sample", "format": "regmd", "match_format": "bo1"}
    for group in histories(
        [
            {**example, "platform": "champions", "rating": 1688.125},
            {**example, "platform": "showdown", "rating": 1250},
        ]
    ):
        print(group["platform"], group["last_rating"])


if __name__ == "__main__":
    main()
