// The page in a real browser, at an iPhone's size with touch and at a desktop's.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
require("./capture.test.cjs");
const page = process.argv[2] || "file://" + __dirname + "/index.html";
const SIZES = [
  {name: "phone", viewport: {width: 375, height: 667}, isMobile: true, hasTouch: true},
  {name: "small phone", viewport: {width: 320, height: 568}, isMobile: true, hasTouch: true},
  {name: "desktop", viewport: {width: 1280, height: 800}},
];
const row = turn => ({turn, role: "p1", kind: "turn", before: 0.7, after: 0.6, choice: -0.05, dice: -0.01, position: 0, theirs: -0.04});
const file = (name, data) => ({name, mimeType: "application/json", buffer: Buffer.from(typeof data === "string" ? data : JSON.stringify(data))});
const team = "Alcremie @ Leftovers\nAbility: Aroma Veil\nCalm Nature\n- Decorate\n- Protect\n";

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME || undefined});
  try {
    for (const {name, ...size} of SIZES) {
      const context = await browser.newContext(size);
      const p = await context.newPage();
      const wrong = [];
      p.on("pageerror", e => wrong.push(e.message));
      p.on("request", r => { if (/^https?:/.test(r.url())) wrong.push("asked for " + r.url()); });
      const text = id => p.textContent("#" + id);
      const fits = async () => {
        assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name + ": wider than the screen");
        // no one-word button is broken over two lines
        const broken = await p.evaluate(() => [...document.querySelectorAll("button")].filter(b => {
          if (!b.offsetParent || /\s/.test(b.textContent.trim())) return false;
          const r = document.createRange();
          r.selectNodeContents(b);
          return new Set([...r.getClientRects()].map(x => Math.round(x.top))).size > 1;
        }).map(b => b.textContent));
        assert.deepEqual(broken, [], name + ": a button's word is broken");
      };
      await p.goto(page);

      // the example is a real review: every part of it has something to show
      assert.match(await text("empty"), /No games yet/);
      await p.click("#demo");
      assert.match(await text("result"), /You won in 11 turns, against Dondozo/);
      assert.equal(await text("turn"), "Team preview");
      await fits(); // the longest heading a turn can have
      assert(await p.isDisabled("#prev"));
      await p.click("#next");
      await p.click("#next");
      assert.equal(await text("turn"), "Turn 2");
      assert.equal(await text("wp"), "67% to 76%");
      assert.match(await text("happened"), /You: Alcremie Entrainment/);
      assert.match(await text("parts"), /Your choice\+7Their choice−2Luck\+22The position−17/);
      assert.match(await text("best"), /12 points more/);
      assert.match(await p.textContent("#others li"), /Regigigas Protect.*67%/);
      assert.match(await text("doubts"), /under 3 points is too small to trust/);
      await fits();
      for (const b of await p.locator("button:visible, .button:visible").all()) {
        const box = await b.boundingBox();
        assert(box.height >= 44 || (await b.getAttribute("class")) === "link", name + ": too small to touch");
      }

      // the line moves you: touch its end, then the arrow keys
      const line = await p.locator("#chart").boundingBox();
      const spot = [line.x + line.width - 4, line.y + line.height / 2];
      if (size.hasTouch) await p.touchscreen.tap(...spot);
      else await p.mouse.click(...spot);
      assert.equal(await text("turn"), "Turn 11");
      assert(await p.isDisabled("#next"));
      await p.focus("#chart");
      await p.keyboard.press("ArrowLeft");
      assert.equal(await text("turn"), "After turn 10 (switch-ins)");
      assert.match(await p.getAttribute("#chart", "aria-valuetext"), /After turn 10 \(switch-ins\), 94% to 95%/);

      // the costliest turns, and the table of all of them
      await p.click("#lessons button");
      assert.equal(await text("turn"), "Turn 10");
      await p.click("#whole summary");
      assert.equal(await p.locator("#table tr").count(), 17);
      await fits();

      // your own files; one that is wrong says why and stops nothing
      await p.click("#back");
      await p.setInputFiles("#files", [
        file("mine.jsonl", [1, 2].map(t => JSON.stringify(row(t))).join("\n")),
        file("holiday.json", "not a game"),
        file("trick.json", [{...row(1), tag: "<img src=x onerror=boom()>", events: ["move|<b>x</b>|Surf|"]}]),
      ]);
      await p.waitForSelector("#error:not([hidden])");
      assert.equal(await p.locator("#games-list li").count(), 3);
      assert.match(await text("error"), /holiday\.json was not added/);
      assert.equal(await p.locator("#games-list img, #happened b b").count(), 0);
      await p.click("text=mine.jsonl");
      assert.equal(await text("wp"), "70% to 60%");
      assert.match(await text("happened"), /does not say/);
      await p.click("#remove");
      assert.equal(await p.locator("#games-list li").count(), 2);

      // your team
      await p.click("#team-edit summary");
      await p.fill("#team-text", "nothing");
      await p.click("#team-save");
      assert.match(await text("error"), /team was not added/);
      await p.fill("#team-text", team);
      await p.click("#team-save");
      assert.match(await text("team-list"), /Alcremie, Leftovers.*Decorate, Protect/);
      assert.match(await text("team-games"), /None of these games/);
      await fits();

      // kept only when you say so, and gone when you say so
      await p.reload();
      assert.equal(await p.locator("#games-list li").count(), 0);
      await p.click("#demo");
      await p.click("#back");
      await p.click("#save");
      await p.waitForTimeout(500); // the browser writes it down in its own time
      await p.reload();
      assert.equal(await p.locator("#games-list li").count(), 1);
      await p.click("#clear");
      await p.waitForTimeout(500);
      await p.reload();
      assert.equal(await p.locator("#games-list li").count(), 0);

      // a recording of your own: a page beside this one, so not in the one file
      if (!process.argv[2]) {
        await p.click("#recordings a");
        await p.waitForSelector("#how:not([hidden])");
        assert(await p.isDisabled("#read"));
        assert.match(await text("how"), /review_recording\.cmd/);
        await p.click("#demo");
        await p.fill("#targets", "p2:2");
        await p.click("#save");
        assert.match(await text("play"), /p2:2/);
        const [download] = await Promise.all([p.waitForEvent("download"), p.click("#export")]);
        const buffer = require("node:fs").readFileSync(await download.path());
        await p.reload();
        await p.setInputFiles("#file", {name: "capture.json", mimeType: "application/json", buffer});
        await p.waitForSelector("#panel");
        assert.match(await text("play"), /p2:2/);
        assert.match(await text("audit"), /"targets": null/);
        await fits();
      } else {
        assert.equal(await p.locator("#recordings").count(), 0);
      }
      assert.deepEqual(wrong, [], name);
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exit(1); });
