// What the capture check works out (#46): node capture/measure.test.cjs
"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const M = require("./measure.js");

// a grey picture: `paint(x, y)` gives 0 to 255
const grey = (w, h, paint) => {
  const g = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) g[y * w + x] = paint(x, y);
  return g;
};
const inside = (x, y, r) => x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h;
const stripes = (x, y) => (Math.floor(x / 3) + Math.floor(y / 3)) % 2 ? 220 : 90;

test("black bars are found, on any side", () => {
  for (const r of [{x: 0, y: 0, w: 320, h: 180}, {x: 0, y: 16, w: 320, h: 148}, {x: 40, y: 0, w: 240, h: 180}, {x: 12, y: 20, w: 290, h: 134}]) {
    const got = M.picture([grey(320, 180, (x, y) => inside(x, y, r) ? stripes(x, y) : 3)], 320, 180);
    for (const k of "xywh") assert(Math.abs(got[k] - r[k]) <= 1, JSON.stringify([r, got]));
  }
});

test("a dark scene is not a black bar, and a black picture has none", () => {
  // the top of the game is dark in one frame and bright in the next
  const one = grey(320, 180, (x, y) => y < 60 ? 4 : stripes(x, y));
  const two = grey(320, 180, stripes);
  assert.deepEqual(M.picture([one, two], 320, 180), {x: 0, y: 0, w: 320, h: 180});
  assert.equal(M.picture([grey(320, 180, () => 2)], 320, 180), null);
  // a little noise in the bar is still a bar
  const noisy = grey(320, 180, (x, y) => y < 20 ? (x * 7 + y) % 14 : stripes(x, y));
  assert.equal(M.picture([noisy], 320, 180).y, 20);
});

test("the shape of the picture is named", () => {
  assert.equal(M.shape(1920, 1080), "16:9, a Switch or a TV");
  assert.equal(M.shape(2532, 1170), "a phone on its side");
  assert.equal(M.shape(1440, 1080), "4:3, stretched or an old adapter");
  assert.equal(M.shape(500, 900), "upright: turn the phone on its side");
});

test("a blurred or shrunken picture reads worse than a sharp one", () => {
  const w = 320, h = 120;
  const letters = (x, y) => (x % 8 < 2 || y % 12 < 2) ? 240 : 40;
  const sharp = grey(w, h, letters);
  const soft = grey(w, h, (x, y) => {
    let s = 0;
    for (let j = -2; j <= 2; j++) for (let i = -2; i <= 2; i++) s += letters(Math.max(0, x + i), Math.max(0, y + j));
    return s / 25;
  });
  assert(M.sharpness(soft, w, h) < 0.6 * M.sharpness(sharp, w, h));
  // brightness and contrast are not sharpness
  const dim = sharp.map(v => v / 2 + 20);
  assert(Math.abs(M.sharpness(dim, w, h) / M.sharpness(sharp, w, h) - 1) < 0.1);
  assert.equal(M.sharpness(grey(w, h, () => 50), w, h), 0);
});

test("frames: how many came, were missed, and the longest wait", () => {
  const every = Array.from({length: 301}, (_, i) => i * 1000 / 60);
  assert.deepEqual(M.frames(every), {fps: 60, missed: 0, share: 0, longest: 17, seconds: 5});
  const gone = every.filter((_, i) => ![50, 51, 52, 200].includes(i));
  const got = M.frames(gone);
  assert.equal(got.missed, 4);
  assert.equal(got.longest, 67);
  assert(Math.abs(got.share - 4 / 300) < 1e-9);
  // 30 a second is a rate, not half of the frames missed
  assert.equal(M.frames(every.filter((_, i) => i % 2 === 0)).missed, 0);
  assert.equal(M.frames([0, 16]), null);
});

test("a time code survives scaling, bars and a soft picture, or is refused", () => {
  const now = 1234567890;
  const cells = M.code(now);
  const w = 480, h = 270, box = {x: 60, y: 30, w: 360, h: 200};
  const paint = (x, y) => {
    if (!inside(x, y, box)) return 12;
    const c = Math.floor((x - box.x) / box.w * M.COLUMNS), r = Math.floor((y - box.y) / box.h * M.ROWS);
    return cells[r * M.COLUMNS + c] ? 225 : 25;
  };
  const clean = grey(w, h, paint);
  assert.equal(M.read(clean, w, h, box), now % 2 ** 24);
  const soft = grey(w, h, (x, y) => (paint(x, y) + paint(Math.min(w - 1, x + 3), y) + paint(x, Math.min(h - 1, y + 3))) / 3);
  assert.equal(M.read(soft, w, h, box), now % 2 ** 24);
  // one cell wrong, a flat picture, and a half-drawn one say nothing
  const bad = grey(w, h, (x, y) => inside(x, y, {x: 60, y: 30, w: 360 / M.COLUMNS, h: 200 / M.ROWS}) ? 250 - paint(x, y) : paint(x, y));
  assert.equal(M.read(bad, w, h, box), null);
  assert.equal(M.read(grey(w, h, () => 128), w, h, box), null);
});

test("a clock in a phone's browser is found among the browser's own bars", () => {
  // the page is 84% of the screen's width and 78% of its height, somewhere in it
  const w = 480, h = 222, size = {w: 0.84, h: 0.78}, now = 7654321, cells = M.code(now);
  for (const at of [{x: 0.06, y: 0.2}, {x: 0.1, y: 0.05}, {x: 0.16, y: 0.22}]) {
    const page = {x: at.x * w, y: at.y * h, w: size.w * w, h: size.h * h}, e = M.EDGE;
    const box = {x: page.x + e * page.w, y: page.y + e * page.h, w: page.w * (1 - 2 * e), h: page.h * (1 - 2 * e)};
    const g = grey(w, h, (x, y) => {
      if (!inside(x, y, page)) return 170 + (x % 5) * 10;   // the address bar
      if (!inside(x, y, box)) return 250;
      return cells[Math.floor((y - box.y) / box.h * M.ROWS) * M.COLUMNS + Math.floor((x - box.x) / box.w * M.COLUMNS)] ? 240 : 15;
    });
    assert.equal(M.search(g, w, h, size), now, JSON.stringify(at));
  }
  assert.equal(M.search(grey(w, h, stripes), w, h, size), null);
});

test("two clocks agree from the quickest answer", () => {
  // sent, answered with the other clock's time, received: the middle of the quickest
  assert.equal(M.offset([[0, 5040, 80], [100, 5111, 122], [200, 5290, 360]]), 5000);
  assert.equal(M.offset([]), null);
});

test("the delay is the shown time against the time it arrived, over the turn of the counter", () => {
  assert.equal(M.behind(1000, 1140), 140);
  assert.equal(M.behind(2 ** 24 - 40, 100), 140);
  assert.deepEqual(M.delay([100, 120, 110, 130, 400]), {typical: 120, slow: 400, readings: 5});
  assert.equal(M.delay([1, 2]), null);
});

test("a source that goes away is noticed, counted, and found again by name", () => {
  const w = M.watch(0);
  w.frame(100); w.frame(130);
  assert.equal(w.look(1000), "fine");
  assert.equal(w.look(2200), "lost");          // no frame for two seconds
  assert.equal(w.look(3000), "lost");
  w.frame(4130);
  assert.equal(w.look(4200), "fine");
  w.gone(5000);                                 // the device says it was unplugged
  w.frame(5030);                                // a picture that was still on its way
  assert.equal(w.look(5001), "lost");
  w.frame(6000);
  assert.deepEqual(w.losses(), {times: 2, longest: 4000});
  const devices = [{deviceId: "b", label: "USB Video (534d:2109)"}, {deviceId: "c", label: "Webcam"}];
  assert.equal(M.same({deviceId: "a", label: "USB Video (534d:2109)"}, devices).deviceId, "b");
  assert.equal(M.same({deviceId: "c", label: "x"}, devices).deviceId, "c");
  assert.equal(M.same({deviceId: "z", label: "OBS Virtual Camera"}, devices), null);
});

test("capture cards are listed before webcams", () => {
  const names = M.order(["Integrated Webcam", "USB3 HDMI Capture", "FaceTime HD Camera", "OBS Virtual Camera", "Cam Link 4K"].map(label => ({label}))).map(d => d.label);
  assert.deepEqual(names.slice(0, 3).sort(), ["Cam Link 4K", "OBS Virtual Camera", "USB3 HDMI Capture"]);
});

test("another source is noticed: another size, or other bars", () => {
  const before = {width: 1920, height: 1080, crop: {x: 0, y: 0, w: 1, h: 1}};
  assert.equal(M.changed(before, {width: 1920, height: 1080, crop: {x: 0.004, y: 0, w: 0.99, h: 1}}), false);
  assert.equal(M.changed(before, {width: 1280, height: 720, crop: before.crop}), true);
  assert.equal(M.changed(before, {width: 1920, height: 1080, crop: {x: 0, y: 0.09, w: 1, h: 0.82}}), true);
});

test("crispness in words, with no share above the recording's own", () => {
  assert.match(M.crisp(12), /crisper than in your recording/);
  assert.match(M.crisp(0.95), /about as crisp/);
  assert.match(M.crisp(0.42), /at 42%/);
});

test("what is good enough, in words, with what was not measured left open", () => {
  const good = {picture: {w: 1920, h: 1080}, sharp: 0.9, frames: {fps: 60, share: 0.002, longest: 40}, delay: {typical: 90, slow: 140}, losses: {times: 0, longest: 0}};
  assert(M.judge(good).every(r => r.says === "good"));
  const poor = {picture: {w: 640, h: 300}, sharp: 0.3, frames: {fps: 12, share: 0.2, longest: 1500}, delay: {typical: 900, slow: 2000}, losses: {times: 3, longest: 9000}};
  assert(M.judge(poor).every(r => r.says === "poor" && r.why.length > 10));
  const open = M.judge({picture: {w: 1920, h: 1080}});
  assert.deepEqual(open.map(r => r.says), ["good", "not measured", "not measured", "not measured", "not measured"]);
});
