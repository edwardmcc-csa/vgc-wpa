// The capture check in a real browser (#46), with a made-up card: a picture with black
// bars that arrives late, freezes and goes away on command.
//   node capture/check.cjs URL      the page as wpa.capture_page serves it
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs"), os = require("node:os"), path = require("node:path");
const {chromium} = require("playwright-core");

const LATE = 150;  // ms

// what the page sees in place of real devices
function devices(late) {
  const W = 960, H = 540;
  const canvas = document.createElement("canvas"); canvas.width = W; canvas.height = H;
  const pen = canvas.getContext("2d");
  const card = window.card = {mode: "game", plugged: true, asked: 0};
  let tick = 0;
  setInterval(() => {
    if (card.mode === "frozen") return;
    tick++;
    pen.fillStyle = "#000"; pen.fillRect(0, 0, W, H);
    if (card.mode === "phone") {  // a phone's browser: its bars, and the clock page between them
      const M = window.Measure, X = 0.06 * W, Y = 48 + 0.2 * 444, PW = 0.88 * W, PH = 0.78 * 444, ex = PW * M.EDGE, ey = PH * M.EDGE, cw = (PW - 2 * ex) / M.COLUMNS, ch = (PH - 2 * ey) / M.ROWS;
      pen.fillStyle = "#c8c8d0"; pen.fillRect(0, 48, W, 444); pen.fillStyle = "#fff"; pen.fillRect(X, Y, PW, PH);
      M.code(performance.timeOrigin + performance.now() - late).forEach((on, i) => {
        pen.fillStyle = on ? "#fff" : "#000";
        pen.fillRect(X + ex + (i % M.COLUMNS) * cw, Y + ey + Math.floor(i / M.COLUMNS) * ch, cw + 1, ch + 1);
      });
      return;
    }
    if (card.mode === "clock") {
      const M = window.Measure, ex = W * M.EDGE, ey = H * M.EDGE, cw = (W - 2 * ex) / M.COLUMNS, ch = (H - 2 * ey) / M.ROWS;
      pen.fillStyle = "#fff"; pen.fillRect(0, 0, W, H);
      M.code(performance.timeOrigin + performance.now() - late).forEach((on, i) => {
        pen.fillStyle = on ? "#fff" : "#000";
        pen.fillRect(ex + (i % M.COLUMNS) * cw, ey + Math.floor(i / M.COLUMNS) * ch, cw + 1, ch + 1);
      });
      return;
    }
    // a phone's shape: bars above and below
    pen.fillStyle = "#4a7a4a"; pen.fillRect(0, 48, W, H - 96);
    pen.fillStyle = "#ddd"; pen.fillRect((tick * 7) % W, 120, 60, 60);
    pen.fillStyle = "#223"; pen.fillRect(80, 372, W - 160, 100);
    pen.fillStyle = "#fff"; pen.font = "28px sans-serif"; pen.fillText("The opposing Whimsicott used Tailwind!", 110, 430);
  }, 33);
  const found = [
    {kind: "videoinput", deviceId: "cam", label: "Integrated Webcam"},
    {kind: "videoinput", deviceId: "card", label: "USB3 HDMI Capture"},
    {kind: "audioinput", deviceId: "mic", label: "Microphone"}];
  const media = new EventTarget();
  media.enumerateDevices = async () => found.filter(d => d.deviceId !== "card" || card.plugged);
  media.getUserMedia = async ask => {
    card.asked++;
    if (ask.audio) throw new Error("asked for sound");
    if (!card.plugged) throw Object.assign(new Error("gone"), {name: "NotFoundError"});
    if (card.busy) throw Object.assign(new Error("busy"), {name: "NotReadableError"});
    const stream = canvas.captureStream(30), track = stream.getVideoTracks()[0];
    Object.defineProperty(track, "label", {value: "USB3 HDMI Capture"});
    card.unplug = () => { card.plugged = false; track.stop(); track.dispatchEvent(new Event("ended")); };
    return stream;
  };
  Object.defineProperty(navigator, "mediaDevices", {value: media});
}

// a recording of the same screen, made in the browser: sharp or soft
const recording = (page, blur) => page.evaluate(async blur => {
  const c = document.createElement("canvas"); c.width = 960; c.height = 444;
  const pen = c.getContext("2d");
  let n = 0;
  const paint = () => {
    pen.filter = blur ? `blur(${blur}px)` : "none";
    pen.fillStyle = "#4a7a4a"; pen.fillRect(0, 0, 960, 444); pen.fillStyle = "#223"; pen.fillRect(80, 324, 800, 100);
    pen.fillStyle = "#fff"; pen.font = "28px sans-serif"; pen.fillText("The opposing Whimsicott used Tailwind!", 110, 382);
    pen.fillStyle = "#ddd"; pen.fillRect((n++ * 7) % 960, 72, 60, 60);
  };
  paint();
  const draw = setInterval(paint, 33), rec = new MediaRecorder(c.captureStream(30), {videoBitsPerSecond: 8e6}), parts = [];
  rec.ondataavailable = e => parts.push(e.data);
  rec.start(); await new Promise(r => setTimeout(r, 1500));
  const stopped = new Promise(r => { rec.onstop = r; });
  rec.stop(); await stopped; clearInterval(draw);
  const b = new Uint8Array(await new Blob(parts).arrayBuffer());
  let s = ""; for (const v of b) s += String.fromCharCode(v);
  return btoa(s);
}, blur);

(async () => {
  const url = process.argv[2];
  const browser = await chromium.launch({executablePath: process.env.CHROME || undefined});
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "capture-"));
  try {
    for (const width of [375, 1280]) {
      const p = await (await browser.newContext({viewport: {width, height: 900}})).newPage();
      const wrong = [];
      p.on("pageerror", e => wrong.push(e.message));
      p.on("request", r => { if (!r.url().startsWith(url) && !/^(blob|data):/.test(r.url())) wrong.push("fetched " + r.url()); });
      await p.addInitScript(devices, LATE);
      await p.goto(url + "?quick=1");
      const text = id => p.locator("#" + id).innerText();
      const fits = async () => assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), width + ": wider than the screen");

      // the capture card comes first, and nothing is used before it is asked for
      await p.waitForFunction(() => document.querySelectorAll("#device option").length === 2);
      assert.deepEqual(await p.locator("#device option").allInnerTexts(), ["USB3 HDMI Capture", "Integrated Webcam"]);
      assert.equal(await p.evaluate(() => window.card.asked), 0);
      assert.match(await text("result"), /Not measured yet/);
      await fits();

      // another program has it: said how to help, and it can be tried again
      await p.evaluate(() => { window.card.busy = true; });
      await p.click("#show");
      await p.waitForSelector("#trouble:not([hidden])");
      assert.match(await text("trouble"), /Another program is using it/);
      await p.evaluate(() => { window.card.busy = false; });
      await p.click("#show");
      await p.waitForFunction(() => /960 by/.test(document.getElementById("picture").textContent));
      assert.match(await text("picture"), /960 by 44\d: a phone on its side\./);
      await fits();

      // the text against a sharp recording and against a softer picture
      for (const [blur, says] of [[0, /about as crisp|at (8|9)\d%|crisper/], [3, /crisper than in your recording/]]) {
        const file = path.join(folder, `r${blur}.webm`);
        fs.writeFileSync(file, Buffer.from(await recording(p, blur), "base64"));
        await p.setInputFiles("#recording", file);
        await p.waitForFunction(() => document.getElementById("old").readyState >= 2);
        await p.evaluate(() => new Promise(done => { const v = document.getElementById("old"); v.onseeked = done; v.currentTime = 0.4; }));
        await p.click("#compare");
        assert.match(await text("text"), says);
      }

      // half a minute (three seconds here), with the cable out in the middle
      await p.click("#measure");
      await p.waitForFunction(() => /frames a second/.test(document.getElementById("frames").textContent), null, {timeout: 15000});
      const fps = Number(/(\d+) frames/.exec(await text("frames"))[1]);
      assert(fps >= 24 && fps <= 36, fps + " frames a second");
      await p.evaluate(() => window.card.unplug());
      await p.waitForSelector("#lost:not([hidden])");
      assert.match(await text("lost"), /Nothing comes in from USB3 HDMI Capture/);
      await p.evaluate(() => { window.card.plugged = true; });
      await p.waitForSelector("#lost[hidden]", {state: "attached", timeout: 10000});

      // no clock on the screen: said so, not guessed
      await p.click("#time");
      await p.waitForFunction(() => /can't be read/.test(document.getElementById("delay").textContent), null, {timeout: 15000});
      await p.evaluate(() => { window.card.mode = "clock"; });
      await p.waitForTimeout(300);
      await p.click("#time");
      await p.waitForFunction(() => /readings/.test(document.getElementById("delay").textContent), null, {timeout: 15000});
      const delay = Number(/^(\d+) ms/.exec(await text("delay"))[1]);
      assert(delay >= LATE && delay < LATE + 120, "delay " + delay);

      // the same from a phone, whose browser has bars of its own
      await p.route("**/phone", r => r.fulfill({json: {url: null, size: {w: 0.88, h: 0.78}}}));
      await p.evaluate(() => { window.card.mode = "phone"; document.getElementById("delay").textContent = ""; });
      await p.waitForTimeout(300);
      await p.click("#time");
      await p.waitForFunction(() => /readings/.test(document.getElementById("delay").textContent), null, {timeout: 15000});
      const far = Number(/^(\d+) ms/.exec(await text("delay"))[1]);
      assert(far >= LATE && far < LATE + 150, "a phone's delay " + far);

      const result = await text("result");
      assert.match(result, /It went away 1 time,/);
      assert.match(result, /only 44\d lines high/);  // the game's picture, not the clock's
      assert.match(result, /Delay\s+Good/);
      await p.click("#keep");
      await p.waitForSelector("#others:not([hidden])");
      assert.match(await text("devices"), /USB3 HDMI Capture/);
      await fits();
      assert.deepEqual(wrong, []);
      if (process.env.SHOTS) await p.screenshot({path: path.join(process.env.SHOTS, `capture-${width}.png`), fullPage: true});
      console.log(`${width}: ok (${fps} frames a second, ${delay} ms)`);
    }
    // the clock page draws a time that can be read back
    const c = await (await browser.newContext({viewport: {width: 640, height: 400}})).newPage();
    await c.goto(url + "clock.html");
    const back = await c.evaluate(() => {
      document.getElementById("full").hidden = true;
      const M = window.Measure, k = document.getElementById("code"), w = k.width, h = k.height, d = k.getContext("2d").getImageData(0, 0, w, h).data;
      const g = new Uint8Array(w * h); for (let i = 0; i < g.length; i++) g[i] = d[4 * i];
      const shown = M.read(g, w, h, {x: w * M.EDGE, y: h * M.EDGE, w: w * (1 - 2 * M.EDGE), h: h * (1 - 2 * M.EDGE)});
      return shown === null ? null : M.behind(shown, performance.timeOrigin + performance.now());
    });
    assert(back !== null && back < 500, "clock " + back);

    // the phone's clock, when the page was started with --phone
    const {url: at} = await (await fetch(url + "phone")).json();
    if (at) {
      const f = await (await browser.newContext({viewport: {width: 740, height: 320}, screen: {width: 844, height: 390}, isMobile: true, hasTouch: true, deviceScaleFactor: 2})).newPage();
      await f.goto(at.replace(/\/\/[^:/]+/, "//127.0.0.1"));
      await f.waitForFunction(() => document.getElementById("say").hidden);
      const shown = await f.evaluate(() => {
        const M = window.Measure, k = document.getElementById("code"), w = k.width, h = k.height, d = k.getContext("2d").getImageData(0, 0, w, h).data;
        const g = new Uint8Array(w * h); for (let i = 0; i < g.length; i++) g[i] = d[4 * i];
        const s = M.search(g, w, h, {w: 1, h: 1});
        return s === null ? null : M.behind(s, Date.now());
      });
      assert(shown !== null && (shown < 500 || shown > 2 ** 24 - 50), "the phone's clock " + shown);
      const {size} = await (await fetch(url + "phone")).json();
      assert(Math.abs(size.w - 740 / 844) < 0.01 && Math.abs(size.h - 320 / 390) < 0.01, JSON.stringify(size));
      await f.setViewportSize({width: 390, height: 740});
      await f.waitForFunction(() => /on its side/.test(document.getElementById("say").textContent));
      console.log("phone clock: ok");
    }
  } finally { await browser.close(); fs.rmSync(folder, {recursive: true}); }
})().catch(e => { console.error(e); process.exit(1); });
