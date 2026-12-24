// The recording page in a real browser (#9), with a made-up card that shows messages.
//   node capture/live_check.cjs URL      as wpa.live_capture serves it
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require("playwright-core");

function devices() {
  const W = 1280, H = 720, TOP = 64, canvas = document.createElement("canvas"), card = window.card = {text: "", plugged: true};
  canvas.width = W; canvas.height = H;
  const pen = canvas.getContext("2d");
  let tick = 0;
  setInterval(() => {   // a phone's picture, 1280 by 592, with bars above and below
    tick++;
    pen.fillStyle = "#000"; pen.fillRect(0, 0, W, H);
    for (let i = 0; i < 8; i++) { pen.fillStyle = `hsl(${100 + 15 * i} 30% ${24 + 4 * ((tick + i) % 4)}%)`; pen.fillRect(i * 160, TOP, 160, 592); }
    if (card.text) {
      pen.fillStyle = "rgba(20,24,40,.8)"; pen.fillRect(240, TOP + 390, 800, 70);
      pen.fillStyle = "#fff"; pen.font = "600 27px Arial, sans-serif"; pen.textBaseline = "middle"; pen.fillText(card.text, 285, TOP + 425);
    }
  }, 40);
  const media = new EventTarget();
  media.enumerateDevices = async () => card.plugged ? [{kind: "videoinput", deviceId: "card", label: "USB3 HDMI Capture"}] : [];
  media.getUserMedia = async () => {
    const track = canvas.captureStream(25).getVideoTracks()[0];
    Object.defineProperty(track, "label", {value: "USB3 HDMI Capture"});
    card.unplug = () => { card.plugged = false; track.stop(); track.dispatchEvent(new Event("ended")); };
    return new MediaStream([track]);
  };
  Object.defineProperty(navigator, "mediaDevices", {value: media});
}

(async () => {
  const url = process.argv[2];
  const browser = await chromium.launch({executablePath: process.env.CHROME || undefined});
  try {
    for (const width of [375, 1280]) {
      const p = await (await browser.newContext({viewport: {width, height: 900}})).newPage();
      const wrong = [];
      p.on("pageerror", e => wrong.push(e.message));
      p.on("request", r => { if (!r.url().startsWith(url) && !/^(blob|data):/.test(r.url())) wrong.push("fetched " + r.url()); });
      await p.addInitScript(devices);
      await p.goto(url + "live.html?quick=6");
      const text = id => p.locator("#" + id).innerText();
      const fits = async () => assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), width + ": wider than the screen");
      const lines = () => p.locator("#list li").allInnerTexts();
      const say = async (message, ms = 1500) => { await p.evaluate(t => { window.card.text = t; }, message); await p.waitForTimeout(ms); await p.evaluate(() => { window.card.text = ""; }); await p.waitForTimeout(500); };
      const until = n => p.waitForFunction(n => document.querySelectorAll("#list li").length >= n, n, {timeout: 20000});

      // the speed test needs no card
      await p.click("#test");
      await p.waitForFunction(() => /read exactly|was read|stopped/.test(document.getElementById("result").textContent), null, {timeout: 60000});
      const speed = await text("result");
      assert.match(speed, /^[56] of 6 read exactly/);
      await fits();

      // not before it is called practice
      assert.equal(await p.locator("#start").isDisabled(), true);
      await p.check("#practice");
      await p.click("#start");
      await p.waitForSelector("#game:not([hidden])");
      await p.waitForTimeout(800);
      await say("Garchomp used Protect!");
      await until(1);
      await p.click("#turn");
      await say("The opposing Whimsicott used Tailwind!");
      await say("Garchomp used Protect!");
      await until(4);
      const got = (await lines()).map(l => l.replace(/\s+/g, " "));
      assert.match(got[0], /0:0\d Garchomp used Protect! Correct/);
      assert.match(got[1], /Turn 1/);
      assert.match(got[2], /The opposing Whimsicott used Tailwind!/);
      assert.match(got[3], /Garchomp used Protect!/);
      assert.equal(got.length, 4);
      assert.match(await text("pace"), /seconds after they appear/);
      await fits();

      // a correction, and what was read stays in the file
      await p.locator("#list li").nth(3).getByRole("button").click();
      await p.getByLabel("Move").fill("Detect");
      await p.getByRole("button", {name: "Save"}).click();
      await p.waitForFunction(() => /used Detect/.test(document.getElementById("list").textContent));
      assert.match((await lines())[3], /corrected by you/);
      await fits();

      // the cable out and in: a marked hole, and it goes on
      await p.evaluate(() => window.card.unplug());
      await p.waitForSelector("#lost:not([hidden])");
      await p.evaluate(() => { window.card.plugged = true; });
      await p.waitForSelector("#lost[hidden]", {state: "attached", timeout: 15000});
      await until(5);
      assert.match((await lines())[4], /Nothing came in for \d+ seconds/);
      await say("The opposing Whimsicott fainted!");
      await until(6);
      if (process.env.SHOTS) await p.screenshot({path: path.join(process.env.SHOTS, `live-${width}.png`), fullPage: true});
      const file = (await text("file")).replace("Saved in ", "");
      const record = JSON.parse(fs.readFileSync(file, "utf8"));
      assert.equal(record.events.length, 7);
      assert.equal(record.events[3].data.text, "Garchomp used Protect!");
      assert.equal(record.events.find(e => e.supersedes).data.move, "Detect");
      // nothing on the page is advice
      assert.doesNotMatch(await p.locator("main").innerText(), /win chance|best|should/i);
      await p.click("#stop");
      assert.equal(await p.isVisible("#before"), true);
      assert.equal(await p.locator("#start").isDisabled(), true);   // ticked anew for every game
      assert.deepEqual(wrong, []);
      console.log(`${width}: ok. ${speed}`);
    }
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exit(1); });
