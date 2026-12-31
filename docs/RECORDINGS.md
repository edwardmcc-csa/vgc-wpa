# Reviewing a recording of your own (#44)

Turns a video of a Champions game into the events the review page shows, on this computer.

## Use it

1. Double-click `review\review_recording.cmd`. The page opens in your browser.
2. Choose the video (MP4 or MOV) and press **Read this video**.
3. Go through the moments. "Replay from evidence" plays the video from just before each one. Correct what is wrong and press **Export review with history**.

The first time, it may fetch Pillow, the picture library. The reading is also saved in `reports\recordings`. The video itself is not kept and never leaves the computer. For finished games only.

Without the page: `python -m wpa.read_recording Capture.mp4 --out capture.json`.

## What the recording must show

- The whole game screen, in English, on its side, from the team preview to the result.
- It was made for a phone recording (1280 x 592). Other shapes are placed by the middle of the screen and the height, which has not been tried on a real one.

## What it reads

| From | It gets |
|---|---|
| Your team list at the preview | names and items |
| The message strip | moves, switches, faints, Mega Evolution, boosts, status, weather, terrain, the result |
| The pop-ups at the sides | abilities and items |
| The four HP boxes | HP after every hit and heal, and who stands where |

- **Turns** start where both sides' HP boxes stay on screen: that is when you choose.
- **Targets** come from what follows the move: "super effective on", "protected itself", a lowered stat, or whose HP box dropped.
- The record is a capture as in `docs/BATTLE-EVENTS.md`, so `wpa.event_board` can work out the board from it. Every event has the time in the video and `needs_review`.

## What it can't know

- **The species behind your nicknames.** The list shows a picture only. It is filled in when the nickname is the species or when that Pokemon Mega Evolves; otherwise it is left unknown.
- **The two of theirs that stay home,** which are pictures only. Theirs are numbered as they come in, not as in the preview.
- Your moves that were never used, and stat points.

## How it was checked

One recorded game (9:52, seven turns). Nobody's action is missing, all 25 moves agree with the messages and HP boxes on who used them on whom, and all 48 HP readings match their frames, looked at one by one. The ten digit shapes in `data/hp_digits.json` were cut from that same recording, so a second recording is still needed to know how well it does in general. That run used Tesseract on Linux; on Windows it uses Windows' own text reader, which has not been run on it yet.

`data/battle_names.json` holds the move, item, ability and species names from Showdown's data.
