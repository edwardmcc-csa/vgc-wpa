# Recording a practice game while you play it (#9)

Double-click `capture\record_practice.cmd`. Choose the capture card, tick "This is a practice game", and press **Start**. Each message of the game shows up in a list, with the time, and can be corrected there.

**Practice only.** It gives no advice and shows no win chances. Don't run it at an official event.

**No real game has been recorded with it.** It was tried with a made-up card that shows messages over a moving picture. Check your card first with `capture\check_capture.cmd` (`docs/CAPTURE-CARD.md`).

## How it works

1. The page looks at the message area eleven times a second. It keeps only the white letters, so the moving battle behind them doesn't count as a change.
2. When a message stands still, a small picture of it goes to a program on the same computer, with the time the message **appeared**. One that keeps changing is sent after 0.6 seconds.
3. Windows' own text reader reads it. A message is written down once, however often it was read. The same words after an empty area are a second message.
4. The game is saved in `reports\live` after every message, as in `docs/BATTLE-EVENTS.md`. No picture is kept.

| Case | What happens |
|---|---|
| a letter is misread the second time | one event, with both readings kept |
| "Latias" and "Latios" | two events: both are known names |
| the cable comes out | it looks for the same card again by itself, and the list says how long nothing came in |
| a message is wrong | press **Correct**. The correction counts, and what was read stays in the file |
| a new turn | press **New turn**. It isn't noticed by itself yet |

## How fast and how right

**Test it** on the page shows 20 made-up messages for half a minute, reads them the same way and says how many were exact, and how long after appearing. It needs no card.

On a busy two-core cloud computer with another text reader (Tesseract): 6 of 6 exact, typically 0.5 to 0.7 seconds after they appeared. **Windows' reader has not been timed.** The test's letters are clean ones, not the game's own, so a real game will do worse.

## What it can't do yet

- It reads the message area only: no HP, no team preview, no species behind a nickname.
- The place of the message area was measured on a phone recording of 1280 by 592. For a Switch it is worked out from that. If the pink frame doesn't sit on the messages, send Claude a picture of the page.
- English only.
- Who and what a message is about is worked out afterwards (`wpa.reconstruct`), which knows few messages until #43's pull request is merged.
