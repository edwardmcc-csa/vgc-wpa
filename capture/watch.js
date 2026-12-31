// What the live page decides by itself (#9): where the message is, when it changed, and
// what to send to be read. No browser needed.
"use strict";
(function (root, make) {
  if (typeof module === "object" && module.exports) module.exports = make();
  else root.Watch = make();
})(typeof self === "undefined" ? this : self, () => {
  // Measured on a phone recording of 1280 by 592: the message area's box, and how white
  // its letters are. Other screens are placed by the middle and the height.
  const HIGH = 592, MIDDLE = 640, BOX = {left: 262, right: 1012, top: 398, bottom: 452}, WHITE = 165;
  const ACROSS = 94, DOWN = 9;   // cells that two pictures of the area are compared by
  const PATIENCE = 600;          // ms that a message may keep changing before it is sent

  function area(width, height, crop) {
    const s = crop.h * height / HIGH, middle = (crop.x + crop.w / 2) * width, top = crop.y * height;
    const left = Math.max(crop.x * width, middle + (BOX.left - MIDDLE) * s);
    const right = Math.min((crop.x + crop.w) * width, middle + (BOX.right - MIDDLE) * s);
    return {x: left, y: top + BOX.top * s, w: right - left, h: (BOX.bottom - BOX.top) * s};
  }

  // White letters as black on white, and a coarse map of where they are.
  function letters(g, w, h) {
    const page = new Uint8ClampedArray(g.length), sums = new Float32Array(ACROSS * DOWN);
    let ink = 0;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const i = y * w + x, dark = Math.max(0, Math.min(255, (g[i] - WHITE) * 340 / (255 - WHITE)));
      page[i] = 255 - dark;
      if (dark > 127) { ink++; sums[Math.floor(y * DOWN / h) * ACROSS + Math.floor(x * ACROSS / w)]++; }
    }
    const share = ink / g.length, cell = w * h / (ACROSS * DOWN);
    return {page, blank: share < 0.004 || share > 0.35, cells: Uint8Array.from(sums, s => Math.min(255, Math.round(100 * s / cell)))};
  }

  // Another message: more than a twentieth of the letters' weight is somewhere else.
  function differ(a, b) {
    let off = 0, all = 0;
    for (let i = 0; i < a.length; i++) { off += Math.abs(a[i] - b[i]); all += Math.max(a[i], b[i]); }
    return off > all * 0.05;
  }

  // Which pictures are worth reading: a message once it stands still, or after a while
  // if it doesn't, each with the time it appeared; and the moment the area is empty.
  function pace() {
    let sent = null, trying = null, since = 0;   // `sent`: cells, or null when empty
    return {
      look(now, at) {
        if (now.blank) {
          trying = null;
          if (sent === null) return null;
          sent = null;
          return {at, blank: true};
        }
        if (sent && !differ(sent, now.cells)) { trying = null; return null; }
        const still = trying && !differ(trying, now.cells);
        if (!trying) since = at;
        trying = now.cells;
        if (!still && at - since < PATIENCE) return null;
        sent = now.cells; trying = null;
        return {at: since, blank: false};
      },
      forget() { sent = trying = null; },
    };
  }

  function queue(work) {
    let last = Promise.resolve(), n = 0;
    return {
      add(x) {
        n++;
        const mine = last.then(() => work(x));
        last = mine.catch(() => {}).then(() => { n--; });
        return mine;
      },
      waiting: () => n,
    };
  }

  return {area, letters, differ, pace, queue};
});
