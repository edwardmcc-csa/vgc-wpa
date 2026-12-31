# An iPhone's screen on the PC while you play (#18)

Looked up on 24 December 2026. **Practice games only.**

## Short answer

1. **Use a cable:** Apple's HDMI adapter and a USB capture card. It needs no Wi-Fi and no app on the phone, and the PC sees a normal video device, so the capture check (#46) and the recorder (#9) work with it.
2. **Try AirPlay first if you want to spend nothing.** It works with free programs, but over Wi-Fi its delay varies.
3. **Don't build an app of our own.** Apple changed the way apps may record the screen in September 2026, and the cable does the job.
4. **Keep the recording as the fallback.** A screen recording made on the phone and read afterwards (#7, #44) is the sharpest and loses nothing.

Nobody publishes a delay that can be trusted, so there is now a way to measure it (below).

## The routes

| Route | What you need | Picture | Good | Bad |
|---|---|---|---|---|
| **Cable** | Apple's adapter (Lightning, or USB-C from iPhone 15 on) and a capture card | [Lightning up to 1080p, USB-C up to 4K](https://www.elgato.com/ww/en/explorer/products/capture/how-to-stream-or-record-iphone-gameplay/) | no network, no app, the phone can charge | the Lightning adapter [compresses the picture on the way](https://www.panic.com/blog/the-lightning-digital-av-adapter-surprise/): small text can suffer |
| **AirPlay** | a receiver on the PC such as [UxPlay](https://github.com/FDH2/UxPlay) (free, GPL), and OBS | 1080p at 30 a second unless set otherwise | free, no cable | Wi-Fi; Windows' firewall often hides the PC from the phone |
| **Broadcast app** | an app such as [Larix Screencaster](https://softvelum.com/larix/screencaster/) and something on the PC that receives it (OBS, MediaMTX) | set in the app | works over any network | most to set up; the app is a stranger that sees your screen |
| **Own app** | a Mac, Xcode, Apple's developer programme | ours to choose | could read the text on the phone itself | see below |

## Why no app of our own

- Until iOS 26 an app needed a separate "broadcast extension", which iOS stops as soon as it uses [more than 50 MB of memory](https://developer.apple.com/forums/thread/651367).
- From iOS 27, Apple points to another framework, [ScreenCaptureKit, in its place](https://developer.apple.com/forums/thread/831465). It is new: in autumn 2026 a developer reported that App Store Connect [refused the setting](https://developer.apple.com/forums/thread/840821) it needs to go on in the background.
- So an app would have to be written twice, and tested on a Mac that this project doesn't have.

## Privacy

- **Mirroring sends everything on the screen:** messages, notifications, codes. Turn on a Focus before you start.
- Cable: nothing leaves the phone and the PC.
- AirPlay: it stays on your Wi-Fi. Start UxPlay with `-pin`, so that nobody else on it can use the PC as a screen.
- A broadcast app: set the PC as its only destination. By default such apps are made for streaming to the public.
- The capture check and the recorder keep no pictures.

## Not at events

The [tournament rules](https://play.pokemon.com/en-us/resources/documents/play-pokemon-tournament-rules-handbook) don't allow players to use a cellular device or to receive information from outside during a match, unless event staff allow it. The recorder gives no advice and asks each time whether it is a practice game.

## Measure the delay, the phone's part included

1. Double-click `capture\check_phone.cmd`. If Windows asks about the network, allow it on **private** networks only.
2. Connect the phone by cable or AirPlay. On the page, choose the card (or "OBS Virtual Camera") and press **Show it**.
3. Step 5 of the page shows an address. Open it in the phone's browser, on the same Wi-Fi, and turn the phone on its side. It shows black and white squares: this PC's time.
4. Press **Measure the delay**. The answer is how long the picture takes from the phone's screen to this PC.
5. Press **Keep this result**, and do the same with the other route to compare them.

The phone learns the PC's time by asking twelve times and taking the quickest answer. On a home Wi-Fi that should be right to some milliseconds; it hasn't been compared with a camera. The address works only while the black window is open, and it gives out nothing but the clock.

**With AirPlay in OBS:** add a Window Capture of the receiver's window, make it fill the canvas, and press **Start Virtual Camera**.

## What would settle it

| | Cable | AirPlay |
|---|---|---|
| Delay, typical and worst | open | open |
| Text against a recording | open | open |
| Frames missed in 30 seconds | open | open |
| 10 minutes without a break | open | open |

**Good enough** is a first guess: at worst half a second late, and text at 60% of the recording's crispness or better. If neither route gets there, recordings read afterwards stay the way to go.
