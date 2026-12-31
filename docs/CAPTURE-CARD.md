# Is what the capture card shows good enough? (#46)

Double-click `capture\check_capture.cmd`. A page opens in the browser (Chrome or Edge) and goes through six steps: choose the device, check the picture, compare the text with a recording, watch it for half a minute, measure the delay, and see the result. For practice games only.

**No real card has been tried yet.** The page was checked with a made-up one. The table at the end is for the real ones.

## Connect it

| | Switch 2 | iPhone with a Lightning port |
|---|---|---|
| 1 | Switch in its dock, with its own power supply | Apple's Lightning Digital AV Adapter in the phone, and the charger in the adapter |
| 2 | HDMI cable from the dock to the card's **HDMI IN** | HDMI cable from the adapter to the card's **HDMI IN** |
| 3 | second HDMI cable from the card's **HDMI OUT** to the TV, if you want to play there | turn the phone on its side and start the game |
| 4 | the card in a **USB 3** port of the PC itself, not in a hub | the same |

- The dock sends up to 4K. If the card is a 1080p one, set the Switch's TV output to 1080p in its System Settings.
- Elgato describes both setups: [Switch 2](https://www.elgato.com/us/en/explorer/products/capture/How-to-Stream-or-Record-Nintendo-Switch-2-Gameplay/), [iPhone](https://www.elgato.com/ww/en/explorer/products/capture/how-to-stream-or-record-iphone-gameplay/).
- The Lightning adapter sends up to 1080p, and the picture is compressed on the way: [a teardown](https://www.panic.com/blog/the-lightning-digital-av-adapter-surprise/) found a small computer inside that receives a stream. So look closely at step 3, the text.

## With OBS

A card works for one program at a time. To use OBS as well: in OBS, add the card as a "Video Capture Device", press **Start Virtual Camera**, and choose **OBS Virtual Camera** on the page. In OBS, set both resolutions to 1920x1080 (Settings, Video).

## What it measures

| Step | How | Good enough |
|---|---|---|
| Size | the game without black bars, found from four frames | 500 lines or more |
| Text | how crisp the edges in the message area are, against your own recording | 60% or more |
| Frames | the time between frames for 30 seconds | 25 a second or more, 2% missed at most, no wait over half a second |
| Delay | a clock drawn as squares goes out through this PC's HDMI output and is read back from the card | half a second at worst |
| Connection | how often it went away since you pressed "Show it", and for how long | never |

- **The limits are a first guess.** They should change once real cards have been measured and the text reader (#9) has been tried on them.
- When the source goes away, the page looks for the same device by its id and then by its name, and goes on by itself. When another console or phone is on the card, it finds the edges again.
- The delay is that of the card and the PC. For a phone, its own part can be measured too (`docs/IPHONE-LIVE.md`); for a console it can't.
- Only numbers are kept, in `reports\capture\devices.json`, one result for each device. No picture or video is stored or sent.

## Real devices, to be filled in

| Device | Size | Text | Frames | Delay | Cable out and in | Checked on |
|---|---|---|---|---|---|---|
| Switch 2 through a card | | | | | | open |
| Lightning iPhone through a card | | | | | | open |
| OBS Virtual Camera | | | | | | open |
