// What the live page decides by itself (#9): node capture/watch.test.cjs
"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const W = require("./watch.js");

test("the message area sits by the middle and the height, inside the game", () => {
  // measured on a phone recording of 1280 by 592
  assert.deepEqual(W.area(1280, 592, {x: 0, y: 0, w: 1, h: 1}), {x: 262, y: 398, w: 750, h: 54});
  // the same game on a 1080p card, with black bars above and below
  const a = W.area(1920, 1080, {x: 0, y: 96 / 1080, w: 1, h: 888 / 1080});
  assert.deepEqual([a.x, a.y, a.w, a.h].map(Math.round), [393, 693, 1125, 81]);
  // a narrow picture is not left
  assert(W.area(900, 592, {x: 0, y: 0, w: 1, h: 1}).x >= 0);
});

const strip = (w, h, paint) => { const g = new Uint8Array(w * h); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) g[y * w + x] = paint(x, y); return g; };
const words = shift => (x, y) => y > 18 && y < 36 && x > 40 && x < 400 && (x + shift) % 9 < 3 ? 250 : 0;

test("white letters are kept, whatever moves behind them", () => {
  const one = W.letters(strip(750, 54, (x, y) => Math.max(words(0)(x, y), 60 + x % 50)), 750, 54);
  const two = W.letters(strip(750, 54, (x, y) => Math.max(words(0)(x, y), 110 - y)), 750, 54);
  assert.equal(one.blank, false);
  assert.equal(W.differ(one.cells, two.cells), false);
  assert.equal(one.page[20 * 750 + 45] < 40, true);   // a letter: black
  assert.equal(one.page[5 * 750 + 5], 255);           // behind it: white
  const other = W.letters(strip(750, 54, words(4)), 750, 54);
  assert.equal(W.differ(one.cells, other.cells), true);
});

test("no letters, or a white flash, is an empty area", () => {
  assert.equal(W.letters(strip(750, 54, () => 90), 750, 54).blank, true);
  assert.equal(W.letters(strip(750, 54, () => 255), 750, 54).blank, true);
});

// a made-up picture of a message: other words, other cells
const cells = name => { let v = 7; for (const c of name) v = (v * 31 + c.charCodeAt(0)) >>> 0; return Uint8Array.from({length: 64}, () => (v = (v * 1103515245 + 12345) >>> 0) >> 16 & 1); };
const see = (pace, name, at) => pace.look(name === "" ? {blank: true} : {blank: false, cells: cells(name)}, at);

test("a message is sent once it stands still, with the time it appeared", () => {
  const p = W.pace();
  assert.equal(see(p, "", 0), null);
  assert.equal(see(p, "surf", 100), null);
  assert.deepEqual(see(p, "surf", 200), {at: 100, blank: false});
  for (let t = 300; t < 3000; t += 100) assert.equal(see(p, "surf", t), null);   // and only once
  assert.deepEqual(see(p, "", 3000), {at: 3000, blank: true});                    // gone: said at once
  assert.equal(see(p, "", 3100), null);
  assert.equal(see(p, "surf", 3200), null);
  assert.deepEqual(see(p, "surf", 3300), {at: 3200, blank: false});               // the same words again
});

test("one that keeps changing is not waited for for ever", () => {
  const p = W.pace(), sent = [];
  for (let t = 0; t <= 2000; t += 100) { const s = see(p, "message " + "abcdefghijklmnopqrstuvwxyz"[(t / 100) % 26].repeat(1 + t / 100), t); if (s) sent.push(s.at); }
  assert(sent.length >= 2 && sent.length <= 4, String(sent));
});

test("readings go one after the other, and the queue says how far behind it is", async () => {
  const order = [];
  let free;
  const q = W.queue(async x => { order.push(x); if (x === 1) await new Promise(r => { free = r; }); if (x === 2) throw new Error("no"); return x * 10; });
  const all = [q.add(1), q.add(2).catch(e => e.message), q.add(3)];
  assert.equal(q.waiting(), 3);
  await new Promise(r => setTimeout(r, 5));
  assert.deepEqual(order, [1]);
  free();
  assert.deepEqual(await Promise.all(all), [10, "no", 30]);   // one that fails doesn't stop the rest
  assert.equal(q.waiting(), 0);
});
