# The review page (#8)

A finished game, turn by turn: your win chance before and after, what happened, how much of the change was your choice, their choice, luck or the position, and what else you could have done. It works on a phone and on a desktop.

## Use it

| To | Do |
|---|---|
| See it with an example | Double-click `review\index.html`, then "open the example game" |
| Review a game | Drag a saved replay onto `review\review_game.cmd` and type your Showdown name. About 10 minutes. The page opens by itself |
| Read it on a phone | Double-click `review\open_on_phone.cmd` and open the address it shows in Safari. The phone must be on the same Wi-Fi |

Don't review a game while the bot is playing: both want the whole processor.

Every game you review is kept as one small file in `reports\review_page` and is in the page from then on. `reports\review_page\page.html` is the page with all of them in one file, which you can copy anywhere.

## Reading it

- **The line** is your win chance. Drag along it to move through the game. The arrow keys work too.
- **What moved your win chance** has four parts that add up to the change, as in DEFINITIONS 3 and 4.
- **Other choices** lists the best six, on the three turns that cost you most. Elsewhere it names the best one.
- **How sure this is** says when the engine's figure is rough and why. Under 3 points is too small to trust (DEFINITIONS 10.2). Two choices that close are called too close to tell apart.

## Privacy

- The page asks for nothing from the internet. The one link out, to the replay on Pokémon Showdown, opens only when you tap it.
- No player is named: the page says "you" and "they".
- Games stay in the page until you close it, or in that browser if you press "Keep games".
- `open_on_phone.cmd` gives the page to your home network only, at a new address each time that can't be guessed, until you close the window. The connection isn't encrypted, so don't use it on a Wi-Fi you share with strangers.

## What it reads

| `schema` | From |
|---|---|
| `vgc-review-2` | `wpa.review_page`: everything above |
| `vgc-engine-1` | a finished `replay` answer of `wpa.engine_api`: the numbers, without names, words or other choices |
| `vgc-review-1`, or bare records | exports made before this page |

## Not yet

- Installing it as an app that works away from home needs an https address. The page is ready for that (manifest, icons, offline copy), but putting it online is a decision for the PO.
- It has been tested in Chrome at the size of an iPhone, with touch. It has not been tested on an iPhone.
- The four parts and the other choices are the engine's estimates, with the limits in `docs/MECHANICS-CERTIFICATION.md`.
