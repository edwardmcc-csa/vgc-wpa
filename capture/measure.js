// What the capture check works out from frames and times (#46). No browser needed.
"use strict";
(function (root, make) {
  if (typeof module === "object" && module.exports) module.exports = make();
  else root.Measure = make();
})(typeof self === "undefined" ? this : self, () => {
  const DARK = 24;           // a black bar through a capture card is not quite 0
  const COLUMNS = 8, ROWS = 5, BITS = 24, TURN = 2 ** BITS;
  const EDGE = 0.04;         // the clock's light border, as a share of its picture
  const SYNC = [1, 0, 1, 1, 0, 0, 1, 0];
  const LOST = 2000;         // no frame for this long: the source is gone

  // ---- the picture ----

  // Where the game is, from a few grey frames: a row or column belongs to a black bar
  // only if it is dark all along, in every frame. null for a black picture.
  function picture(frames, w, h) {
    const row = new Uint8Array(h), column = new Uint8Array(w);
    for (const g of frames) {
      const r = new Uint16Array(h), c = new Uint16Array(w);
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (g[y * w + x] > DARK) { r[y]++; c[x]++; }
      for (let y = 0; y < h; y++) if (r[y] > w * 0.02) row[y] = 1;
      for (let x = 0; x < w; x++) if (c[x] > h * 0.02) column[x] = 1;
    }
    const y = row.indexOf(1), x = column.indexOf(1);
    if (x < 0 || y < 0) return null;
    return {x, y, w: column.lastIndexOf(1) - x + 1, h: row.lastIndexOf(1) - y + 1};
  }

  function shape(w, h) {
    const ratio = w / h;
    if (ratio < 1.1) return "upright: turn the phone on its side";
    if (ratio < 1.6) return "4:3, stretched or an old adapter";
    if (ratio < 1.9) return "16:9, a Switch or a TV";
    return "a phone on its side";
  }

  // How crisp edges are, whatever the brightness and contrast: how much of the
  // picture's variation is between neighbours.
  function sharpness(g, w, h) {
    let mean = 0;
    for (const v of g) mean += v;
    mean /= g.length;
    let spread = 0, edge = 0, n = 0;
    for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) {
      const i = y * w + x, v = g[i];
      spread += (v - mean) ** 2;
      edge += (4 * v - g[i - 1] - g[i + 1] - g[i - w] - g[i + w]) ** 2;
      n++;
    }
    return spread < n ? 0 : Math.sqrt(edge / spread);
  }

  // ---- frames in time ----

  // `times`: when each frame was shown, in ms. A missed frame is a gap of about two or
  // more of the usual waits.
  function frames(times) {
    if (times.length < 10) return null;
    const waits = times.slice(1).map((t, i) => t - times[i]);
    const usual = [...waits].sort((a, b) => a - b)[Math.floor(waits.length / 2)];
    const missed = waits.reduce((n, d) => n + Math.max(0, Math.round(d / usual) - 1), 0);
    return {
      fps: Math.round(1000 / usual), missed, share: missed / (waits.length + missed),
      longest: Math.round(Math.max(...waits)), seconds: Math.round((times.at(-1) - times[0]) / 1000),
    };
  }

  // ---- the delay, from a time drawn as light and dark squares ----

  const sum = v => (v ^ (v >> 8) ^ (v >> 16) ^ 0xa5) & 255;

  function code(now) {
    const v = Math.floor(now) % TURN, cells = [...SYNC];
    for (let i = BITS - 1; i >= 0; i--) cells.push((v >> i) & 1);
    for (let i = 7; i >= 0; i--) cells.push((sum(v) >> i) & 1);
    return cells;
  }

  // The time in a grey picture, or null when it can't be read for certain: two
  // half-drawn times, for one, must not be taken for a third.
  function read(g, w, h, box) {
    const cw = box.w / COLUMNS, ch = box.h / ROWS, light = [];
    for (let r = 0; r < ROWS; r++) for (let c = 0; c < COLUMNS; c++) {
      let s = 0, n = 0;
      const x0 = Math.ceil(box.x + (c + 0.3) * cw), x1 = Math.max(x0 + 1, Math.floor(box.x + (c + 0.7) * cw));
      const y0 = Math.ceil(box.y + (r + 0.3) * ch), y1 = Math.max(y0 + 1, Math.floor(box.y + (r + 0.7) * ch));
      for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { s += g[y * w + x]; n++; }
      light.push(s / n);
    }
    const of = bit => SYNC.reduce((a, b, i) => b === bit ? [a[0] + light[i], a[1] + 1] : a, [0, 0]);
    const [on, off] = [1, 0].map(b => { const [s, n] = of(b); return s / n; });
    if (on - off < 40) return null;
    const bits = [];
    for (const v of light) {
      const p = (v - off) / (on - off);
      if (p > 0.3 && p < 0.7) return null;
      bits.push(p > 0.5 ? 1 : 0);
    }
    if (SYNC.some((b, i) => b !== bits[i])) return null;
    const number = part => part.reduce((v, b) => v * 2 + b, 0);
    const v = number(bits.slice(8, 8 + BITS));
    return number(bits.slice(8 + BITS)) === sum(v) ? v : null;
  }

  // The clock somewhere in a phone's screen, among its browser's own bars. `size`: the
  // clock page's share of the screen, which the phone says itself.
  function search(g, w, h, size) {
    const STEP = 0.02, places = most => { const p = []; for (let v = 0; v < most; v += STEP) p.push(v); return [...p, most]; };
    for (const y of places(1 - size.h)) for (const x of places(1 - size.w)) {
      const box = {x: (x + EDGE * size.w) * w, y: (y + EDGE * size.h) * h, w: size.w * w * (1 - 2 * EDGE), h: size.h * h * (1 - 2 * EDGE)};
      const shown = read(g, w, h, box);
      if (shown !== null) return shown;
    }
    return null;
  }

  // How far another computer's clock is ahead, from [sent, its time, received]: the
  // quickest answer has the least room for error.
  function offset(asked) {
    if (!asked.length) return null;
    const [sent, theirs, back] = asked.reduce((a, b) => b[2] - b[0] < a[2] - a[0] ? b : a);
    return theirs - (sent + back) / 2;
  }

  const behind = (shown, now) => ((Math.floor(now) - shown) % TURN + TURN) % TURN;

  function delay(readings) {
    if (readings.length < 5) return null;
    const s = [...readings].sort((a, b) => a - b);
    return {typical: s[Math.floor(s.length / 2)], slow: s[Math.ceil(0.95 * s.length) - 1], readings: s.length};
  }

  // ---- a source that goes away ----

  function watch(start) {
    let last = start, away = null;
    const losses = [];
    // a picture still on its way when the cable came out doesn't mean that it is back
    const back = now => { if (away !== null && now - away > 300) { losses.push(now - away); away = null; } };
    return {
      frame(now) { back(now); last = now; },
      gone(now) { if (away === null) away = now; },
      look(now) {
        if (away === null && now - last > LOST) away = last;
        return away === null ? "fine" : "lost";
      },
      losses: () => ({times: losses.length + (away === null ? 0 : 1), longest: Math.round(Math.max(0, ...losses))}),
    };
  }

  // The same device after it was plugged in again: by its id, else by its exact name.
  const same = (was, devices) =>
    devices.find(d => d.deviceId && d.deviceId === was.deviceId) || devices.find(d => d.label && d.label === was.label) || null;

  const CARD = /capture|hdmi|cam ?link|usb ?video|elgato|avermedia|obs|game/i;
  const order = devices => [...devices].sort((a, b) => CARD.test(b.label) - CARD.test(a.label));

  // Another console or phone on the same card: another size, or the game elsewhere.
  // Crops are shares of the frame.
  const changed = (before, now) => before.width !== now.width || before.height !== now.height ||
    [..."xywh"].some(k => Math.abs(before.crop[k] - now.crop[k]) > 0.02);

  const crisp = share => share > 1.1 ? "The letters are crisper than in your recording." :
    share >= 0.9 ? "The letters are about as crisp as in your recording." : `The letters are at ${Math.round(100 * share)}% of your recording's crispness.`;

  // ---- good enough? ----

  // The limits are a start, not measured on real hardware yet: messages stay about
  // two seconds, and small letters need about 500 lines of picture.
  function judge(r) {
    const line = (name, value, good, ok, bad) =>
      value === undefined || value === null ? {name, says: "not measured", why: ""} : {name, says: good ? "good" : "poor", why: good ? ok : bad};
    const p = r.picture, f = r.frames, d = r.delay, l = r.losses;
    return [
      line("Size", p, p && p.h >= 500, `${p && p.w} by ${p && p.h}`,
        `The game is only ${p && p.h} lines high, which is too small for the text. Choose 1080p on the console or in OBS.`),
      line("Text", r.sharp, r.sharp >= 0.6, crisp(r.sharp),
        `${crisp(r.sharp)} Choose a higher resolution or another USB port.`),
      line("Frames", f, f && f.fps >= 25 && f.share <= 0.02 && f.longest <= 500, `${f && f.fps} a second, ${f && (100 * f.share).toFixed(1)}% missed`,
        `${f && f.fps} a second, ${f && (100 * f.share).toFixed(1)}% missed, longest wait ${f && f.longest} ms. Plug the card straight into a USB 3 port and close other programs that use it.`),
      line("Delay", d, d && d.slow <= 500, `${d && d.typical} ms, at worst about ${d && d.slow} ms`,
        `${d && d.typical} ms, at worst about ${d && d.slow} ms. For wireless that is usual; a cable is faster.`),
      line("Connection", l, l && l.times === 0, "It never went away.",
        `It went away ${l && l.times} time${l && l.times === 1 ? "" : "s"}, for up to ${l && (l.longest / 1000).toFixed(1)} seconds. Try another cable or port.`),
    ];
  }

  return {picture, shape, sharpness, frames, code, read, search, offset, behind, delay, watch, same, order, changed, crisp, judge, COLUMNS, ROWS, TURN, EDGE};
});
